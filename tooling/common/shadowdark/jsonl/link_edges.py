#!/usr/bin/env python3
"""Deterministic Shadowdark canonical edge -> Passage JSONL linker (ADR-0001).

Read-only with respect to rulesets/shadowdark/canonical/. Emits:
  - books/shadowdark/<book>/jsonl/edge_passage_links.jsonl (one record per book edge)
  - books/shadowdark/<book>/jsonl/edge_link_report.json (pinned digests, counts, defect audit)
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[4]
_COMMON = str(REPO_ROOT / "tooling" / "common")
if _COMMON not in sys.path:
    sys.path.insert(0, _COMMON)
import validate_passages  # noqa: E402
from shadowdark.assertions import assertion_key, compute_assertion_id, norm_assertion_field  # noqa: E402

EMBEDDED_HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)(?:\s*(?:\[\])?\{#p\d+[^}]*\})?\s*$", re.M)
SPELL_HEADER_RE = re.compile(r"^\*Tier\s+(\d+),\s*([^*\n]+)\*", re.M | re.I)

BOOK_IDS = ("sd", "cs1", "cs2", "cs3")
EXPECTED_SD_SCOPE = ("shadowdark", "sd", "SD", "sd-steward-intake")
DEFAULT_SD_SOURCE_DIR = REPO_ROOT / "books" / "shadowdark" / "sd" / "packets" / "incoming"

# Known spelling alias from Nov 6 audit (source prints "Judgment", canonical node is spell_judgement)
SPELL_NAME_ALIASES = {
    "judgement": "judgment",
}

SD_GEAR_PAGE_RANGE = (34, 37)


def norm_heading(s: str) -> str:
    """Normalize heading/section titles (strips trailing alignment suffixes like '(NEUTRAL)')."""
    s = s.replace("\u02bc", "'").replace("\u2019", "'").replace("\u2018", "'")
    s = re.sub(r"\s*\([^)]*\)\s*$", "", s)
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def norm_no_table(s: str) -> str:
    return re.sub(r"\btables?$", "", norm_heading(s)).strip()


def _entity_search_names(node_id: str, label: str) -> list[str]:
    """Return normalized candidate display names for an entity (handles raw snake_case IDs stored in label)."""
    raw_id_prefix_re = re.compile(r"^(spell|item|weapon|armor|monster|class|ancestry|abil|rule|tbl|cbt|exp)_")
    names: list[str] = []
    candidates: list[str] = []
    if label:
        candidates.append(raw_id_prefix_re.sub("", label) if raw_id_prefix_re.match(label) else label)
    candidates.append(raw_id_prefix_re.sub("", node_id))
    for raw in candidates:
        n = norm_heading(raw)
        if n and n not in names:
            names.append(n)
            alias = SPELL_NAME_ALIASES.get(n)
            if alias and alias not in names:
                names.append(alias)
    return names


def _embedded_headings(passage: dict[str, Any]) -> list[str]:
    return [norm_heading(m.group(1)) for m in EMBEDDED_HEADING_RE.finditer(passage["text"])]


def _disambiguate_single(
    hits: list[dict[str, Any]],
    src_names: list[str],
    tgt_names: list[str],
) -> dict[str, Any] | None:
    """Return a unique passage only if entity names identify exactly one candidate (order-independent)."""
    for nm in (*src_names, *tgt_names):
        sub_sec = [p for p in hits if norm_heading(p["section"]) == nm]
        if len(sub_sec) == 1:
            return sub_sec[0]
    for nm in (*src_names, *tgt_names):
        sub_txt = [p for p in hits if re.search(rf"\b{re.escape(nm)}\b", norm_heading(p["text"]))]
        if len(sub_txt) == 1:
            return sub_txt[0]
    return None


def _nested_drow(candidates, book_id, page, row):
    """DEC-2026-0166 separates the SD monster from its same-page family introduction."""
    if book_id != "sd" or page != 212 or "monster_drow" not in (row["source_id"], row["target_id"]):
        raise ValueError("DROW > DROW requires the Core p. 212 monster")
    hits = [p for p in candidates if p["heading_path"] == ["MONSTERS", "MONSTER STATISTICS", "DROW", "DROW"]]
    if (len(hits) != 1 or hits[0]["unit_type"] != "monster" or hits[0]["section"] != "DROW"
            or hits[0]["passage_id"] != "shadowdark:SD:monsters:monster-statistics:drow:drow"):
        raise ValueError("Missing or ambiguous Core Drow stat block")
    return hits[0]


def _family_drow(candidates, book_id, page, row):
    """DEC-2026-0168 keeps the family sight rule separate from the nested stat block."""
    if book_id != "sd" or page != 212 or "monster_drow" not in (row["source_id"], row["target_id"]):
        raise ValueError("MONSTER STATISTICS > DROW requires the Core p. 212 Drow")
    hits = [p for p in candidates if p["heading_path"] == ["MONSTERS", "MONSTER STATISTICS", "DROW"]]
    if (len(hits) != 1 or hits[0]["unit_type"] != "rule" or hits[0]["section"] != "DROW"
            or hits[0]["passage_id"] != "shadowdark:SD:monsters:monster-statistics:drow"):
        raise ValueError("Missing or ambiguous Core Drow family rule")
    return hits[0]


def _match_on_candidates(
    cands: list[dict[str, Any]],
    cited_section: str,
    src_names: list[str],
    tgt_names: list[str],
    order_rank: dict[str, int],
) -> tuple[dict[str, Any] | None, list[str], str | None]:
    sec = norm_heading(cited_section)
    sec_nt = norm_no_table(cited_section)

    def sorted_ids(ps: list[dict[str, Any]]) -> list[str]:
        return [p["passage_id"] for p in sorted(ps, key=lambda x: order_rank.get(x["passage_id"], 0))]

    # 1a. Exact normalized section title match (before stripping trailing 'TABLE')
    exact_hits = [p for p in cands if norm_heading(p["section"]) == sec]
    if len(exact_hits) == 1:
        return exact_hits[0], [exact_hits[0]["passage_id"]], "exact_page_section"
    if len(exact_hits) > 1:
        uniq = _disambiguate_single(exact_hits, src_names, tgt_names)
        if uniq is not None:
            return uniq, [uniq["passage_id"]], "exact_page_section"
        return None, sorted_ids(exact_hits), "multi_passage_shared"

    # 1b. Section title match after stripping trailing 'TABLE'
    nt_hits = [p for p in cands if norm_no_table(p["section"]) == sec_nt]
    if len(nt_hits) == 1:
        return nt_hits[0], [nt_hits[0]["passage_id"]], "exact_page_section"
    if len(nt_hits) > 1:
        uniq = _disambiguate_single(nt_hits, src_names, tgt_names)
        if uniq is not None:
            return uniq, [uniq["passage_id"]], "exact_page_section"
        return None, sorted_ids(nt_hits), "multi_passage_shared"

    # 2. Embedded subheading inside a combined passage (e.g., FIGHTER TALENTS TABLE inside fighter-class)
    emb_hits = [p for p in cands if any(h == sec for h in _embedded_headings(p))]
    if not emb_hits:
        emb_hits = [p for p in cands if any(norm_no_table(h) == sec_nt for h in _embedded_headings(p))]
    if len(emb_hits) == 1:
        return emb_hits[0], [emb_hits[0]["passage_id"]], "exact_page_embedded"
    if len(emb_hits) > 1:
        uniq = _disambiguate_single(emb_hits, src_names, tgt_names)
        if uniq is not None:
            return uniq, [uniq["passage_id"]], "exact_page_embedded"
        return None, sorted_ids(emb_hits), "multi_passage_shared"

    # 3. Cited parent container heading on the page (e.g., STARTING LEVEL p. 14)
    hp_hits = [p for p in cands if any(norm_heading(h) == sec or norm_no_table(h) == sec_nt for h in p["heading_path"])]
    if len(hp_hits) == 1:
        return hp_hits[0], [hp_hits[0]["passage_id"]], "exact_page_section"
    if len(hp_hits) > 1:
        uniq = _disambiguate_single(hp_hits, src_names, tgt_names)
        if uniq is not None:
            how = "exact_page_section" if any(norm_heading(uniq["section"]) == nm for nm in (*src_names, *tgt_names)) else "exact_page_embedded"
            return uniq, [uniq["passage_id"]], how
        # Do NOT collapse unrelated SPELLS p. 54 placeholders into multi_passage_shared
        if sec != "spells":
            return None, sorted_ids(hp_hits), "multi_passage_shared"

    return None, [], None


def _check_spell_classification_contradiction(
    row: dict[str, str],
    passage: dict[str, Any],
    spell_list_passages: list[dict[str, Any]],
    src_names: list[str],
) -> tuple[str | None, list[str]]:
    """Verify spell CLASSIFIED_AS class/tier edge against the linked spell passage's italic header.

    Returns (defect_reason_or_None, corroborating_spell_list_passage_ids):
      - None: header readable and agrees with edge
      - "source_text_contradiction": header readable and contradicts edge
      - "unreadable_spell_header": spell description lacks a readable tier/class header
    """
    if row["edge_type"] != "CLASSIFIED_AS" or not row["source_id"].startswith("spell_"):
        return None, []

    tgt = row["target_id"].strip()
    if not (tgt.startswith("rule_spell_tier_") or tgt in ("class_priest", "class_wizard", "class_witch", "class_seer")):
        return None, []

    def _find_corroborating() -> list[str]:
        corroborating: list[str] = []
        for sp in spell_list_passages:
            sp_txt = norm_heading(sp["text"])
            if any(re.search(rf"\b{re.escape(nm)}\b", sp_txt) for nm in src_names):
                hp_upper = " ".join(sp["heading_path"]).upper()
                if tgt == "class_priest" and "WIZARD" in hp_upper:
                    continue
                if tgt == "class_wizard" and "PRIEST" in hp_upper:
                    continue
                if sp["passage_id"] not in corroborating:
                    corroborating.append(sp["passage_id"])
        return corroborating

    # A shared spell may cite its supplement list directly. Require a complete
    # named list item under the matching class, not a substring in any list.
    if (tgt in {"class_witch", "class_seer"} and len(passage["heading_path"]) >= 2
            and passage["heading_path"][-2] == tgt[6:].upper() + " SPELL LIST"
            and any(norm_heading(line[2:]) in src_names
                    for line in passage["text"].splitlines() if line.startswith("- "))):
        return None, []
    if passage["unit_type"] != "spell":
        return "non_spell_passage_type", _find_corroborating()

    m = SPELL_HEADER_RE.search(passage["text"])
    if not m:
        return "unreadable_spell_header", _find_corroborating()

    text_tier = int(m.group(1))
    text_classes = {c.strip().lower() for c in m.group(2).split(",")}

    contradicts = False
    if tgt.startswith("rule_spell_tier_"):
        try:
            claimed_tier = int(tgt.rsplit("_", 1)[-1])
            contradicts = claimed_tier != text_tier
        except ValueError:
            return "unreadable_spell_header", _find_corroborating()
    else:
        contradicts = tgt.removeprefix("class_") not in text_classes

    if not contradicts:
        return None, []

    return "source_text_contradiction", _find_corroborating()


def _resolve_placeholder_spell_p54(
    passages: list[dict[str, Any]],
    src_names: list[str],
) -> dict[str, Any] | None:
    spell_passages = [p for p in passages if p["unit_type"] == "spell"]
    for nm in src_names:
        hits = [p for p in spell_passages if norm_heading(p["section"]) == nm]
        if len(hits) == 1:
            return hits[0]
    return None


def _resolve_placeholder_equipment_p38(
    passages: list[dict[str, Any]],
    src_names: list[str],
    target_node_id: str,
) -> dict[str, Any] | None:
    item_passages = [p for p in passages if p["unit_type"] == "item"]
    for nm in src_names:
        hits = [p for p in item_passages if norm_heading(p["section"]) == nm]
        if len(hits) == 1:
            return hits[0]

    preferred_table_ids = {
        "item_weapon": "shadowdark:SD:characters:gear:weapons-table",
        "item_armor": "shadowdark:SD:characters:gear:armor-table",
        "item_gear": "shadowdark:SD:characters:gear",
    }
    gear_passages = [p for p in passages if SD_GEAR_PAGE_RANGE[0] <= p["page_start"] <= SD_GEAR_PAGE_RANGE[1]]
    pref_id = preferred_table_ids.get(target_node_id)
    if pref_id:
        pref_p = next((p for p in gear_passages if p["passage_id"] == pref_id), None)
        if pref_p:
            ptxt = norm_heading(pref_p["text"])
            for nm in src_names:
                if re.search(rf"\b{re.escape(nm)}\b", ptxt):
                    return pref_p

    for nm in src_names:
        hits = [p for p in gear_passages if re.search(rf"\b{re.escape(nm)}\b", norm_heading(p["text"]))]
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            tbl_hits = [p for p in hits if p["has_table"]]
            if len(tbl_hits) == 1:
                return tbl_hits[0]

    for nm in src_names:
        variants = {nm, f"{nm}s"}
        if " " in nm:
            tail = nm.rsplit(" ", 1)[-1]
            variants.update({tail, f"{tail}s"})
        hits = [p for p in passages if norm_heading(p["section"]) in variants]
        if len(hits) == 1:
            return hits[0]

    for nm in src_names:
        hits = [p for p in passages if re.search(rf"\b{re.escape(nm)}\b", norm_heading(p["text"]))]
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            tbl_hits = [p for p in hits if p["has_table"] and p["unit_type"] != "front_matter"]
            if len(tbl_hits) == 1:
                return tbl_hits[0]

    return None


def _display_path(p: Path) -> str:
    resolved = p.resolve()
    try:
        return str(resolved.relative_to(REPO_ROOT.resolve()))
    except ValueError:
        return str(resolved)


def _atomic_write_text(dest: Path, content: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=dest.parent,
            prefix=f".{dest.name}.",
            suffix=".tmp",
            delete=False,
        ) as tf:
            tmp_path = Path(tf.name)
            tf.write(content)
        os.replace(tmp_path, dest)
        tmp_path = None
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def _validate_passages_input(
    book_id: str,
    passages_jsonl: Path,
    source_dir: Path | None = None,
    registries_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Fail-closed validation of passages.jsonl: schema, sequence, registered book scope, and full source replay."""
    if book_id not in BOOK_IDS:
        raise ValueError(f"No registered linking profile for {book_id}")
    replay_source_dir = source_dir or REPO_ROOT / "books/shadowdark" / book_id / "packets/incoming"
    val_errs = validate_passages.validate_jsonl(
        passages_jsonl,
        source_dir=replay_source_dir,
        registries_dir=registries_dir,
    )
    if val_errs:
        raise ValueError(
            f"Input passages failed schema/replay validation ({len(val_errs)} error(s)): " + "; ".join(val_errs[:5])
        )

    passages = [json.loads(line) for line in passages_jsonl.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not passages:
        raise ValueError(f"No passages found in {passages_jsonl}")

    first = passages[0]
    scope = (first["ruleset_id"], first["book_id"], first["citation_code"], first["source_id"])
    expected = ("shadowdark", book_id, book_id.upper(), f"{book_id}-steward-intake")
    if scope != expected:
        if book_id != "sd":
            raise ValueError(f"Expected {expected}, got {scope}")
        raise ValueError(
            f"Core linker requires registered book scope {EXPECTED_SD_SCOPE}, got {scope}"
        )

    return passages


def link_sd_edges(edges_csv, passages_jsonl, links_output, report_output, source_dir=None, registries_dir=None):
    return link_book_edges("sd", edges_csv, passages_jsonl, links_output, report_output,
                           source_dir, registries_dir)


def _class_evidence(book, row, passages):
    # A list establishes membership. Class text governs access and resolution.
    name = {"cs1": "witch", "cs3": "seer"}.get(book)
    if not name or (row["source_id"], row["edge_type"], row["target_id"]) not in {
        (f"class_{name}", "GATES", f"spell_{name}_spells"),
        (f"spell_{name}_spells", "RESOLVED_BY", "rule_spellcasting_check"),
    }:
        return []
    hits = [p for p in passages if p["unit_type"] == "class"
            and norm_heading(p["section"]).removesuffix(" class") == name
            and "spellcasting check" in p["text"].lower()]
    if len(hits) != 1:
        raise ValueError(f"Missing or ambiguous {name} class evidence")
    return [hits[0]["passage_id"]]


def link_book_edges(
    book_id: str,
    edges_csv: Path,
    passages_jsonl: Path,
    links_output: Path,
    report_output: Path,
    source_dir: Path | None = None,
    registries_dir: Path | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    # Validate inputs (including full source replay!) completely BEFORE touching any output file.
    passages = _validate_passages_input(book_id, passages_jsonl, source_dir=source_dir, registries_dir=registries_dir)
    if not edges_csv.exists():
        raise FileNotFoundError(f"Edges CSV not found: {edges_csv}")

    edges_sha = hashlib.sha256(edges_csv.read_bytes()).hexdigest()
    passages_sha = hashlib.sha256(passages_jsonl.read_bytes()).hexdigest()

    by_id = {p["passage_id"]: p for p in passages}
    order_rank = {p["passage_id"]: idx for idx, p in enumerate(passages)}
    by_page: dict[int, list[dict[str, Any]]] = {}
    for p in passages:
        for pg in range(p["page_start"], p["page_end"] + 1):
            by_page.setdefault(pg, []).append(p)

    spell_list_passages = [
        p
        for p in passages
        if any(h.upper() in ("PRIEST SPELLS LIST", "WIZARD SPELL LIST") for h in p["heading_path"])
    ]

    ruleset_id, citation_code, source_id = "shadowdark", book_id.upper(), f"{book_id}-steward-intake"

    links: list[dict[str, Any]] = []
    status_counts: collections.Counter[str] = collections.Counter()
    defect_counts: collections.Counter[str] = collections.Counter()
    unresolved_rows: list[dict[str, Any]] = []
    source_conflicts: list[dict[str, Any]] = []

    with edges_csv.open(encoding="utf-8", newline="") as f:
        for csv_lineno, row in enumerate(csv.DictReader(f), start=2):
            if row["book"].strip() != citation_code:
                continue

            cited_page = int(row["page"]) if row["page"].strip().isdigit() else None
            cited_section = row["section"].strip()
            src_names = _entity_search_names(row["source_id"], row["source_label"])
            tgt_names = _entity_search_names(row["target_id"], row["target_label"])

            matched_p: dict[str, Any] | None = None
            cand_ids: list[str] = []
            match_status = "unresolved"
            citation_defect = False
            defect_reason: str | None = None

            is_p54_spells_placeholder = book_id == "sd" and (
                cited_page == 54
                and norm_heading(cited_section) == "spells"
                and row["edge_type"] == "CLASSIFIED_AS"
                and row["source_id"].startswith("spell_")
            )
            is_p38_equip_placeholder = book_id == "sd" and (
                cited_page == 38
                and norm_heading(cited_section) == "equipment"
                and row["edge_type"] == "CLASSIFIED_AS"
            )

            # Stage 1: Exact cited page match
            if cited_section == "MONSTER STATISTICS > DROW":
                matched_p = _family_drow(by_page.get(cited_page, []), book_id, cited_page, row)
                cand_ids = [matched_p["passage_id"]]
                match_status = "exact_page_section"
            elif cited_section == "DROW > DROW":
                matched_p = _nested_drow(by_page.get(cited_page, []), book_id, cited_page, row)
                cand_ids = [matched_p["passage_id"]]
                match_status = "exact_page_section"
            elif cited_page is not None and not is_p54_spells_placeholder and not is_p38_equip_placeholder:
                p, cids, how = _match_on_candidates(
                    by_page.get(cited_page, []), cited_section, src_names, tgt_names, order_rank
                )
                if how is not None:
                    matched_p, cand_ids, match_status = p, cids, how

            # DEC-2026-0112 changes the steward heading before the citation migration.
            # Preserve the defect on the old graph and require an exact, unique corrected heading.
            if (book_id == "sd" and cited_page == 57 and cited_section == "CONTROL WEATHER"
                    and row["target_id"] == "spell_control_water" and not matched_p and not cand_ids):
                corrected = [p for p in by_page.get(57, []) if p["unit_type"] == "spell"
                             and p["section"] == "CONTROL WATER"]
                if len(corrected) == 1:
                    matched_p, = corrected
                    cand_ids = [matched_p["passage_id"]]
                    match_status = "citation_heading_corrected"
                    citation_defect = True
                    defect_reason = "stale_source_heading"

            if book_id != "sd" and not matched_p and not cand_ids:
                # Exact-page entity match only. Never accept a lone page without a name match.
                match = _disambiguate_single(by_page.get(cited_page, []), src_names, [])
                if match is not None:
                    matched_p = match
                    cand_ids = [match["passage_id"]]
                    match_status = "exact_page_entity_match"

            # Stage 2: Adjacent page (±1) exact heading match
            if (
                matched_p is None
                and not cand_ids
                and cited_page is not None
                and not is_p54_spells_placeholder
                and not is_p38_equip_placeholder
            ):
                adj_cands = by_page.get(cited_page - 1, []) + by_page.get(cited_page + 1, [])
                p, cids, how = _match_on_candidates(adj_cands, cited_section, src_names, tgt_names, order_rank)
                if p is not None and how in ("exact_page_section", "exact_page_embedded"):
                    matched_p = p
                    cand_ids = cids
                    match_status = "citation_page_off_by_one"
                    citation_defect = True
                    defect_reason = "off_by_one_page"

            # Stage 3: Known batch-migration placeholders resolved to actual defining passage
            if matched_p is None and not cand_ids and is_p54_spells_placeholder:
                p = _resolve_placeholder_spell_p54(passages, src_names)
                if p is not None:
                    matched_p = p
                    cand_ids = [p["passage_id"]]
                    if p["page_start"] == 54:
                        match_status = "exact_page_section"
                        citation_defect = False
                        defect_reason = None
                    else:
                        match_status = "citation_placeholder_resolved"
                        citation_defect = True
                        defect_reason = "placeholder_spells_p54"

            if matched_p is None and not cand_ids and is_p38_equip_placeholder:
                p = _resolve_placeholder_equipment_p38(passages, src_names, row["target_id"])
                if p is not None:
                    matched_p = p
                    cand_ids = [p["passage_id"]]
                    match_status = "citation_placeholder_resolved"
                    citation_defect = True
                    defect_reason = "placeholder_equipment_p38"

            # Stage 4: Verify spell CLASSIFIED_AS tier/class metadata against linked spell description text
            if matched_p is not None:
                spell_defect, corr_list_ids = _check_spell_classification_contradiction(
                    row, matched_p, spell_list_passages, src_names
                )
                if spell_defect is not None:
                    match_status = "citation_source_conflict"
                    citation_defect = True
                    defect_reason = spell_defect
                    for cid in corr_list_ids:
                        if cid not in cand_ids:
                            cand_ids.append(cid)
                    source_conflicts.append(
                        {
                            "edge_csv_line": csv_lineno,
                            "source_node_id": row["source_id"],
                            "target_node_id": row["target_id"],
                            "defect_reason": spell_defect,
                            "passage_id": matched_p["passage_id"],
                            "candidate_passage_ids": list(cand_ids),
                        }
                    )

            if matched_p is None and not cand_ids:
                citation_defect = True
                defect_reason = (
                    "placeholder_equipment_p38"
                    if is_p38_equip_placeholder
                    else ("placeholder_spells_p54" if is_p54_spells_placeholder else "unresolved_citation")
                )
                unresolved_rows.append(
                    {
                        "edge_csv_line": csv_lineno,
                        "source_node_id": row["source_id"],
                        "source_label": row["source_label"],
                        "edge_type": row["edge_type"],
                        "target_node_id": row["target_id"],
                        "cited_page": cited_page,
                        "cited_section": cited_section,
                    }
                )

            if matched_p is not None and matched_p["passage_id"] not in by_id:
                raise RuntimeError(f"Internal error: linked unknown passage_id '{matched_p['passage_id']}'")
            for cid in cand_ids:
                if cid not in by_id:
                    raise RuntimeError(f"Internal error: unknown candidate passage_id '{cid}'")

            status_counts[match_status] += 1
            if defect_reason is not None:
                defect_counts[defect_reason] += 1

            links.append(
                {
                    "schema_version": "1.0",
                    "ruleset_id": ruleset_id,
                    "book_id": book_id,
                    "citation_code": citation_code,
                    "source_id": source_id,
                    "edge_csv_line": csv_lineno,
                    "assertion_id": compute_assertion_id(ruleset_id, row),
                    "source_node_id": row["source_id"],
                    "edge_type": row["edge_type"],
                    "target_node_id": row["target_id"],
                    "aspect": row["aspect"],
                    "condition": row["condition"],
                    "edge_status": row["status"],
                    "cited_page": cited_page,
                    "cited_section": cited_section,
                    "passage_id": matched_p["passage_id"] if matched_p else None,
                    "candidate_passage_ids": cand_ids,
                    **({"supporting_passage_ids": _class_evidence(book_id, row, passages)}
                       if book_id != "sd" else {}),
                    **({"semantic_warning": "Sending is instant on SD p.70. Focus is unsupported."}
                       if book_id == "sd" and row["source_id"] == "rule_focus"
                       and row["target_id"] == "spell_sending" else {}),
                    "match_status": match_status,
                    "citation_defect": citation_defect,
                    "defect_reason": defect_reason,
                    "passage_page_start": matched_p["page_start"] if matched_p else None,
                    "passage_page_end": matched_p["page_end"] if matched_p else None,
                    "passage_section": matched_p["section"] if matched_p else None,
                    "passage_is_optional": matched_p["is_optional"] if matched_p else None,
                }
            )

    if not links:
        raise ValueError(f"No matching '{citation_code}' edges found in {edges_csv}")

    report = {
        "schema_version": "1.0",
        "ruleset_id": ruleset_id,
        "book_id": book_id,
        "citation_code": citation_code,
        "source_id": source_id,
        "inputs": {
            "edges_csv": _display_path(edges_csv),
            "edges_csv_sha256": edges_sha,
            "passages_jsonl": _display_path(passages_jsonl),
            "passages_jsonl_sha256": passages_sha,
        },
        "summary": {
            "total_edges": len(links),
            **({"total_sd_edges": len(links)} if book_id == "sd" else {}),
            "uniquely_linked_edges": sum(1 for r in links if r["passage_id"] is not None),
            "multi_passage_shared_edges": sum(1 for r in links if r["match_status"] == "multi_passage_shared"),
            "unresolved_edges": len(unresolved_rows),
            "clean_citations": sum(1 for r in links if not r["citation_defect"]),
            "citation_defects": sum(1 for r in links if r["citation_defect"]),
            "source_conflicts": len(source_conflicts),
            "semantic_warnings": sum("semantic_warning" in r for r in links),
            "by_match_status": dict(sorted(status_counts.items())),
            "by_defect_reason": dict(sorted(defect_counts.items())),
        },
        "source_conflicts": source_conflicts,
        "unresolved": unresolved_rows,
    }

    _atomic_write_text(
        links_output,
        "\n".join(json.dumps(r, ensure_ascii=False) for r in links) + "\n",
    )
    _atomic_write_text(report_output, json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    return links, report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Link Shadowdark canonical edges to Passage JSONL.")
    parser.add_argument(
        "--edges",
        type=Path,
        default=REPO_ROOT / "rulesets" / "shadowdark" / "canonical" / "edges_master.csv",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--book", choices=BOOK_IDS, default="sd")
    group.add_argument("--all", action="store_true")
    for flag in ("--passages", "--source-dir", "--output", "--report"):
        parser.add_argument(flag, type=Path)
    args = parser.parse_args(argv)
    if args.all and any((args.passages, args.source_dir, args.output, args.report)):
        parser.error("--all requires book-specific default paths")
    for book_id in BOOK_IDS if args.all else [args.book]:
        base = REPO_ROOT / "books/shadowdark" / book_id
        folder = base / "jsonl"
        _, report = link_book_edges(
            book_id, args.edges, args.passages or folder / "passages.jsonl",
            args.output or folder / "edge_passage_links.jsonl", args.report or folder / "edge_link_report.json",
            args.source_dir or base / "packets/incoming")
        print(f"OK   {book_id.upper()} {report['summary']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
