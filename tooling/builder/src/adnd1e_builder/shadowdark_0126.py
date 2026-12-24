"""Project DEC-2026-0126 on the sealed INT-20261223-001 baseline."""
from collections import Counter
import itertools
import os
from tempfile import TemporaryDirectory
from unittest.mock import patch
import jsonschema
from adnd1e_integrator import invariants
from shadowdark.jsonl import link_edges
from .rules_retrieval import RulesRetrievalEngine
import json
from pathlib import Path
import re

import yaml
from artifact_io import Output, artifact_schemas, digest, json_bytes, verify_inputs
from ingestion.review import packet
import mechanical_audit as ma
from adnd1e_integrator import vocabulary
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from adnd1e_integrator.derive import rebuild_nodes
from adnd1e_integrator.operations import read_operations
from shadowdark import retrieval
from .compiler import TOOL_NAME, TOOL_VERSION
from .emit import _dump, _rows_csv
from .shadowdark_0122 import (
    ROOT, SD, BOOKS, IDENTITY_REDIRECTS, IDENTITY_REDIRECTS_PIN, aid, require,
    _verify_heading_and_loc, validate_exports, plain_two_hop_table_paths, run_additive,
)
from .shadowdark_0123 import RETAIN, EXCLUDE

KEY = "DEC-2026-0126"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
PIN = "sha256:bc87cc206085f5fcee4a5af89a437225f4d3a4ac38fe138f2b1b265201247af9"
BASE = SD / "manifests/INT-20261223-001.json"
GID = f"GUP-MIG-{KEY}-r01"
GUP = BOOKS / f"sd/artifacts/gup/{GID}.yaml"
REPORT = Path(f"build/reports/{GID}.validation.json")
TEST = "tooling/tests/test_shadowdark_0126.py"
REUSED = dict(RETAIN, a_low_roll=[1633], **{fid: [n] for n, fid in enumerate((
    "a_pf_enduring_wounds_out_of_scope", "a_pf_danger_low_out_of_scope", "a_low_ko",
    "a_pf_danger_mid_out_of_scope", "a_mid_death", "a_pf_danger_high_out_of_scope",
    "a_pf_results_xp_and_relationships_out_of_scope", "a_pf_twist_additional_danger_out_of_scope",
    "a_hazard", "a_foe_twist", "a_armor", "a_weapon", "a_spell",
    "a_pf_twist_donor_stakes_increase_out_of_scope", "a_pf_twist_attendee_boon_out_of_scope",
    "a_item_aid", "a_spell_aid"), 1952)})
EXCLUDED = {k: v for k, v in EXCLUDE.items() if k != "a_gold"}
EXCLUDED.update(a_sr_heading_and_scenery="Area title and description supply no check.",
                a_sr_overturned_state_descriptive="The raft is already overturned. No new capsize or righting procedure.")


def inputs():
    verify_inputs(ROOT, {str(DEC): PIN})
    doc = yaml.safe_load((ROOT / DEC).read_bytes())
    pins = {e["path"]: e["checksum"] for e in doc["evidence"]}
    pins.update({str(DEC): PIN, str(IDENTITY_REDIRECTS): IDENTITY_REDIRECTS_PIN})
    verify_inputs(ROOT, pins)
    rel = json.loads((ROOT / BASE).read_bytes())["release"]
    require(rel["data"] == {e["path"]: e["checksum"] for e in doc["evidence"] if e["role"] == "release_baseline"}
            and len(rel["data"]) == 13 and rel["snapshot_after"] == doc["baseline"]["published_snapshot"], "Baseline")
    pins[rel["validator_release"]["path"]] = rel["validator_release"]["checksum"]
    for path in [str(BOOKS / b.lower() / "jsonl/passages.jsonl") for b in retrieval.BOOKS] + [
        str(Path(__file__).relative_to(ROOT)), TEST, str(SD / "profiles/mechanical_aliases.json")]:
        pins[path] = digest((ROOT / path).read_bytes())
    for c in doc["migration_scope"]["components"]:
        v = c["validation"]
        require(packet(ROOT, ROOT / v["path"], v["checksum"], c["packet_id"], c["passage_ids"], []) == c
                and pins[str(BOOKS / c["book_id"] / "jsonl/passages.jsonl")] == c["passages"]["checksum"], c)
    mc = doc["mechanical_coverage"]
    inv = json.loads((ROOT / mc["analyst_inventory"]["path"]).read_bytes())
    require((ROOT / mc["scope"]["path"]).read_text().splitlines() == mc["primary"] == list(inv["units"]), "Scope")
    audit, _ = ma.scan(ROOT, "shadowdark", only=set(mc["primary"]), blind=False)
    require(inv["role"] == "analyst" and inv["source_snapshot"] == audit["source_snapshot"] == mc["source_snapshot"]
            and audit["snapshot"] == mc["baseline_audit"] and not audit["citation_failures"]
            and audit["nonblank_lines"] == 48, "Audit drift")
    findings = {}
    for pid, fs in inv["units"].items():
        require({n for f in fs for n in f["lines"]} == set(audit["units"][pid]["source_lines"]), pid)
        for f in fs:
            require(f["id"] not in findings, f)
            findings[f["id"]] = (pid, f)
    require(len(findings) == 55, "Inventory")
    verify_inputs(ROOT, pins)
    return doc, pins, findings


def compile_rows(migration, registry, lookup, findings):
    labels = {r.values["id"]: r.values["label"] for r in registry.rows}
    for i, label in migration["nodes"].items():
        norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
        require(i not in labels and norm(label) not in map(norm, labels.values())
                and i not in (ROOT / IDENTITY_REDIRECTS).read_text(), i)
        labels[i] = label
    vocab = vocabulary.load_vocabulary(ROOT, "shadowdark")
    records = []
    for n, d in enumerate(migration["dependencies"], 1):
        pid, f = findings[d["finding_id"]]
        p, line = lookup[pid], d["line"]
        lines = p["text"].splitlines()
        require(line in f["lines"] and lines[line-1].strip(), d)
        section = next(s.lstrip("# ").strip() for s in reversed(lines[:line]) if s.startswith("#"))
        page = str(p["page_end"] if line >= 33 else p["page_start"])
        _verify_heading_and_loc(p, p["citation_code"], page, section, "optional")
        r = {k: d[k] for k in ("source_id", "edge_type", "target_id", "aspect", "condition")}
        derived = vocab.polarity_for(r["edge_type"])
        require(bool(derived) != ("read_polarity" in d), d)
        polarity, basis = derived or (d["read_polarity"], "read")
        r.update(source_label=labels[d["source_id"]], target_label=labels[d["target_id"]],
                 polarity=polarity, polarity_basis=basis, book=p["citation_code"], page=page,
                 section=section, evidence="explicit_rule", status="optional", supersession_basis="",
                 general_rule_id="", review_flag="", **{"pass": "1"})
        records.append(dict(csv_row=n, finding_id=f["id"], source_passage_id=pid, line=line,
                            source_text=lines[line-1], assertion_id=aid(r), row=r))
    return records


def append(graph, registry, rows, new):
    old = {n["id"]: n for n in graph.nodes}
    require((len(old), len(graph.edges), len(registry.ids)) == (762, 1967, 1057), "Baseline counts")
    require(Counter(r["book"] for r in rows) == {"CS2": 21, "CS3": 4}, "Incomplete delta")
    for i, label in new.items():
        require(i not in registry.ids, i)
        registry.add(dict(id=i, label=label, kind="rule", degree="0"))
    meta = {r.values["id"]: r.values for r in registry.rows}
    graph.edges.extend(rows)
    require(len(set(map(aid, graph.edges))) == 1992, "Assertion collision")
    rebuilt = rebuild_nodes(graph.edges, {i: r["label"] for i, r in (meta | old).items()},
                            {i: r["kind"] for i, r in (meta | old).items()}, {}, tier2_enabled=False)
    nodes = {n["id"]: dict(n, subtype=old.get(n["id"], meta[n["id"]])["subtype"]) for n in rebuilt}
    require(nodes.keys() == old.keys() | new.keys() and len(nodes) == 764, "Node drift")
    graph.nodes = [nodes[i] for i in list(old) + sorted(new)]
    changes = {}
    for i, r in meta.items():
        before = old.get(i)
        after = nodes.get(i)
        require(r["degree"] == (before["degree"] if before else "0"), i)
        if after:
            require(after["core_degree"] == (before["core_degree"] if before else "0"), i)
            r["degree"] = after["degree"]
            if before != after:
                changes[i] = dict(before=before, after=after)
    require(set(changes) == {r[k] for r in rows for k in ("source_id", "target_id")}, "Unexpected changes")
    return changes


def validate_projection(graph, registry, scope_ids, live_evidence, all_passages, focus_by_book, luck_by_book, *, cs2_links=212, total=1992):
    vocab = vocabulary.load_vocabulary(ROOT, "shadowdark")
    rules = json.loads((ROOT / SD / "registries/general_rules.json").read_bytes())
    checks = invariants.check(graph.edges, graph.nodes, vocab.prefixes, set(rules), list(graph.edges[0]), vocab)
    invariants.check_derived_state(graph.edges, graph.nodes, {}, checks, tier2_enabled=False)
    require(not checks.findings, checks.findings[:4])
    overrides = [e for e in graph.edges if e["edge_type"] == "OVERRIDES"]
    require(len(overrides) == 7 and all(not e["general_rule_id"] and e["supersession_basis"] for e in overrides), "SD-013 drift")

    export = graph.to_graph_json()
    for key, name in [("nodes", "node-1.3"), ("edges", "edge")]:
        schema = jsonschema.Draft202012Validator(
            json.loads((ROOT / f"schemas/shadowdark/graph/{name}.schema.json").read_bytes())
        )
        for record in export[key]:
            schema.validate(record)

    links_list = []
    links_by_aid = {}
    link_records_by_aid = {}
    stats = {}
    projected_hashes = {}
    with TemporaryDirectory() as tmp, patch.object(link_edges, "REPO_ROOT", Path(tmp)):
        stage_root = Path(tmp)
        stage_paths = CanonicalPaths(stage_root, "shadowdark")
        graph.save(stage_paths)
        stage_paths.registry.parent.mkdir(parents=True, exist_ok=True)
        registry.save(stage_paths.registry)
        require(Registry.load(stage_paths.registry).rows == registry.rows, "Registry parity")
        require(
            CanonicalGraph.load(stage_paths).to_graph_json()
            == export
            == json.loads(stage_paths.graph_json.read_bytes()),
            "Graph parity",
        )
        require(stage_paths.edges.read_bytes().startswith((ROOT / SD / "canonical/edges_master.csv").read_bytes()), "Baseline bytes changed")
        projected_hashes["edges_master.csv"] = digest(stage_paths.edges.read_bytes())
        projected_hashes["nodes_master.csv"] = digest(stage_paths.nodes.read_bytes())
        projected_hashes["graph.json"] = digest(stage_paths.graph_json.read_bytes())
        projected_hashes["registries/nodes.csv"] = digest(stage_paths.registry.read_bytes())

        alias_dest = stage_root / SD / "profiles/mechanical_aliases.json"
        alias_dest.parent.mkdir(parents=True, exist_ok=True)
        alias_dest.write_bytes((ROOT / SD / "profiles/mechanical_aliases.json").read_bytes())
        for code in retrieval.BOOKS:
            src_folder = ROOT / BOOKS / code.lower() / "jsonl"
            dst_folder = stage_root / BOOKS / code.lower() / "jsonl"
            dst_folder.mkdir(parents=True, exist_ok=True)
            (dst_folder / "passages.jsonl").write_bytes((src_folder / "passages.jsonl").read_bytes())
            incoming_link = stage_root / BOOKS / code.lower() / "packets/incoming"
            incoming_link.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(ROOT / BOOKS / code.lower() / "packets/incoming", incoming_link)

            linked, report = link_edges.link_book_edges(
                code.lower(),
                stage_paths.edges,
                dst_folder / "passages.jsonl",
                dst_folder / "edge_passage_links.jsonl",
                dst_folder / "edge_link_report.json",
                source_dir=ROOT / BOOKS / code.lower() / "packets/incoming",
            )
            summary = stats[code] = report["summary"]
            require(
                not any(
                    summary[k]
                    for k in ("citation_defects", "source_conflicts", "unresolved_edges", "semantic_warnings")
                ),
                summary,
            )
            projected_hashes[f"books/shadowdark/{code.lower()}/jsonl/edge_passage_links.jsonl"] = digest(
                (dst_folder / "edge_passage_links.jsonl").read_bytes()
            )
            projected_hashes[str(BOOKS / code.lower() / "jsonl/edge_link_report.json")] = digest(
                (dst_folder / "edge_link_report.json").read_bytes())
            links_list.extend(linked)
            for lnk in linked:
                links_by_aid[lnk["assertion_id"]] = lnk["passage_id"]
                link_records_by_aid[lnk["assertion_id"]] = lnk

        require(stats["CS2"]["total_edges"] == cs2_links, f"Expected {cs2_links} CS2 links, found {stats['CS2']}")
        require(len(links_by_aid) == total, f"Expected {total} total links, found {len(links_by_aid)}")

        ev_path = stage_root / SD / "cross-book/assertion_evidence.jsonl"
        ev_path.parent.mkdir(parents=True, exist_ok=True)
        with (
            patch.object(retrieval, "ROOT", stage_root),
            patch.object(retrieval, "RULESET", stage_root / SD),
            patch.object(retrieval, "EVIDENCE", ev_path),
            patch.object(retrieval, "has_integrated_shared_duration", return_value=True),
            patch.object(retrieval, "has_integrated_table_split", return_value=True),
        ):
            snap_edges, evidence = retrieval._snapshot(include_shared_duration=True, require_post_split=True)
            require(snap_edges == graph.edges, "Staged snapshot edge drift")
            ev_path.write_text(retrieval._serialize(evidence), encoding="utf-8")
            ver_edges, ver_evidence = retrieval.verified_snapshot(
                ev_path, include_shared_duration=True, require_post_split=True
            )
            require(ver_edges == graph.edges and ver_evidence == evidence, "Staged verified_snapshot mismatch")

            engine = RulesRetrievalEngine(str(stage_paths.graph_json))
            expected_pit_triples = {
                (f"tbl_pit_fight_{lvl}_stakes", "MODIFIES", "rule_carousing")
                for lvl in ("low", "mid", "high", "epic")
            } | {
                ("tbl_pit_fight_low_stakes", "FEEDS_INTO", "item_coin"),
                ("tbl_pit_fight_low_stakes", "FEEDS_INTO", "rule_pit_fighting"),
                ("tbl_pit_fight_low_stakes", "RESOLVED_BY", "tbl_treasure_0_3"),
                ("tbl_pit_fight_mid_stakes", "RESOLVED_BY", "tbl_treasure_4_6"),
                ("tbl_pit_fight_high_stakes", "RESOLVED_BY", "tbl_treasure_7_9"),
                ("tbl_pit_fight_epic_stakes", "RESOLVED_BY", "tbl_treasure_10_plus"),
                ("tbl_pit_fight_epic_stakes", "TRIGGERS", "spell_wish"),
            }

            starts = ("rule_wizards_and_thieves", "tbl_pit_fight_stakes", "rule_sea_travel", "rule_travel_in_the_sands")
            combo_count = 0
            for size in range(1, len(retrieval.BOOKS) + 1):
                for combo in itertools.combinations(retrieval.BOOKS, size):
                    combo_count += 1
                    enabled = set(combo)
                    for start in starts:
                        plain_paths = plain_two_hop_table_paths(graph.edges, start, combo)
                        plain_c = Counter((aid(a), aid(b)) for a, b in plain_paths)
                        api_c = Counter(
                            (aid(a), aid(b))
                            for a, b in retrieval.table_paths(graph.edges, start, combo, historical_pre_split=False)
                        )
                        eng_res = engine.query_shadowdark_table_paths(start, list(combo))
                        require(not eng_res["unavailable_evidence"], f"Engine failed on {start}/{combo}: {eng_res}")
                        eng_c = Counter((aid(a), aid(b)) for a, b in eng_res["paths"])
                        require(plain_c == api_c == eng_c, f"Path multiset mismatch for {start} in {combo}")

                    require(
                        plain_two_hop_table_paths(graph.edges, "rule_wizards_and_thieves", combo) == [],
                        f"Gambling leakage in {combo}",
                    )
                    pit_paths = plain_two_hop_table_paths(graph.edges, "tbl_pit_fight_stakes", combo)
                    if "CS2" in enabled:
                        observed = {(a["target_id"], b["edge_type"], b["target_id"]) for a, b in pit_paths}
                        require(len(pit_paths) == 11 and observed == expected_pit_triples, f"Pit-fight paths drift in {combo}")
                    else:
                        require(pit_paths == [], f"Disabled CS2 leaked pit-fight paths in {combo}")
            require(combo_count == 15, f"Expected 15 nonempty combinations, checked {combo_count}")

        strip_snap = lambda recs: [{k: v for k, v in rec.items() if k != "snapshot_sha256"} for rec in recs]
        require(
            strip_snap(evidence) == strip_snap(live_evidence),
            "Projected shared evidence records diverged from the 45 live records",
        )
        projected_hashes["assertion_evidence.jsonl"] = digest(ev_path.read_bytes())
        require(len(projected_hashes) == 13, f"Expected exactly 13 deterministic projected hashes, got {len(projected_hashes)}")

        proj_audit, _ = ma.scan(stage_root, "shadowdark", only=set(scope_ids), blind=False)
        require(not proj_audit["citation_failures"], f"Projected citation failures: {proj_audit['citation_failures']}")
        require(
            proj_audit["source_snapshot"] == ma.scan(ROOT, "shadowdark", only=set(scope_ids), blind=True)[0]["source_snapshot"],
            "Projected source_snapshot drift",
        )

    for target_id, expected_cs2_pid in (
        ("tbl_treasure_0_3", "shadowdark:CS2:gameplay:pit-fighting"),
        ("tbl_treasure_4_6", "shadowdark:CS2:gameplay:pit-fighting:mid-stakes-table"),
        ("tbl_treasure_7_9", "shadowdark:CS2:gameplay:pit-fighting:high-stakes-table"),
        ("tbl_treasure_10_plus", "shadowdark:CS2:gameplay:pit-fighting:epic-stakes-table"),
        ("spell_wish", "shadowdark:CS2:gameplay:pit-fighting:epic-stakes-table"),
    ):
        sd_only = retrieval.scoped_node_evidence(
            graph.edges, links_list, evidence, all_passages, target_id, ["SD"], require_shared_duration_evidence=True
        )
        cs2_only = retrieval.scoped_node_evidence(
            graph.edges, links_list, evidence, all_passages, target_id, ["CS2"], require_shared_duration_evidence=True
        )
        both = retrieval.scoped_node_evidence(
            graph.edges, links_list, evidence, all_passages, target_id, ["SD", "CS2"], require_shared_duration_evidence=True
        )
        require(sd_only["passages"] and all(p.startswith("shadowdark:SD:") for p in sd_only["passages"]), f"SD leak on {target_id}")
        require(cs2_only["passages"] == [expected_cs2_pid], f"CS2 consumer mismatch on {target_id}: {cs2_only['passages']}")
        require(set(both["passages"]) == set(sd_only["passages"]) | {expected_cs2_pid}, f"SD+CS2 union mismatch on {target_id}")

    tier_ev = [r for r in evidence if r["edge_type"] == "CLASSIFIED_AS"]
    dur_ev = [r for r in evidence if r["edge_type"] == "FEEDS_INTO"]
    require(len(evidence) == 45 and len(tier_ev) == 41 and len(dur_ev) == 4, "Evidence count drift")
    for spell in sorted({r["source_node_id"] for r in tier_ev}):
        for scope in ({"SD"}, {"CS1"}, {"SD", "CS1"}):
            ans = retrieval.lookup_tier(evidence, spell, scope)
            require(not ans["conflicts"] and {s["book"] for s in ans["support"]} == scope, spell)
    for spell in ("spell_scrying", "spell_shapechange"):
        for scope in ({"SD"}, {"CS1"}, {"SD", "CS1"}):
            ans = retrieval.lookup_duration(evidence, spell, scope)
            require(ans is not None and {s["book"] for s in ans["support"]} == scope, spell)

    operative_sd_focus = focus_by_book["SD"] - {"shadowdark:SD:magic:spell-attributes:duration"}
    require(len(operative_sd_focus) == 33, "SD Focus passage count drift")
    expected_focus = {
        "SD": operative_sd_focus,
        "CS1": focus_by_book["CS1"],
        "CS2": focus_by_book["CS2"],
        "CS3": focus_by_book["CS3"],
    }
    for size in range(1, len(retrieval.BOOKS) + 1):
        for combo in itertools.combinations(retrieval.BOOKS, size):
            fres = retrieval.scoped_node_evidence(
                graph.edges, links_list, evidence, all_passages, "rule_focus", combo, require_shared_duration_evidence=True
            )
            require(set(fres["passages"]) == set().union(*(expected_focus[b] for b in combo)), f"Focus mismatch for {combo}")
            lres = retrieval.scoped_node_evidence(
                graph.edges, links_list, evidence, all_passages, "rule_luck_token", combo, require_shared_duration_evidence=True
            )
            require(set(lres["passages"]) == set().union(*(luck_by_book[b] for b in combo)), f"Luck mismatch for {combo}")

    return (stats, links_by_aid, link_records_by_aid, projected_hashes, evidence, overrides, proj_audit, links_list)


