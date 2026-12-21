"""Bidirectional Shadowdark screening. Candidate matches never count as approval."""
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from shadowdark import retrieval
from shadowdark.assertions import compute_assertion_id, norm_assertion_field

ROOT = Path(__file__).resolve().parents[3]
CUES = re.compile(r"\b(?:gains?|loses?|regains?|deals?|heals?|rerolls?|spends?|requires?|"
                  r"instead|must|cannot|advantage|disadvantage|immune|triggers?|bonus|"
                  r"restores?|grants?|if|unless|ends?|casts?|takes?|adds?|removes?)\b", re.I)
EFFECTS = {
    "rule_luck_token": r"\bluck tokens?\b",
    "rule_focus": r"\bduration:\s*focus\b",
    "rule_advantage": r"\b(?:advantage|adv) (?:on|to)\b",
    "rule_disadvantage": r"\b(?:disadvantage|disadv) (?:on|to)\b",
    "rule_hit_points": r"\b(?:heal\w*|regain\w*|restor\w*|recover\w*)\b[^.]{0,65}\b(?:hp|hit points?)\b",
    "rule_damage": r"\b(?:deal\w*|takes?|suffers?)\b[^.]{0,60}\bdamage\b",
    "rule_death": r"\b(?:dies instantly|instantly dies|killed instantly|instantly kills?)\b",
    "rule_resting": r"\b(?:complete|finish|after|until) (?:a |your |the )?(?:next )?rest\b",
}


def read_lines(path):
    return [json.loads(s) for s in path.read_text().splitlines()]


def scan():
    edges, evidence = retrieval.verified_snapshot()
    with (retrieval.RULESET / "canonical/nodes_master.csv").open() as f:
        nodes = list(csv.DictReader(f))
    terms = defaultdict(list)
    for n in nodes:
        label = norm_assertion_field(n["label"])
        terms[label].append(n["id"])
        if label.endswith((" token"," roll"," check"," spell"," attack"," weapon")):
            terms[label+"s"].append(n["id"])
    # Lookahead retains overlapping names. Separately check contained labels.
    matcher = re.compile(r"(?=(?<!\w)(" + "|".join(map(re.escape, sorted(terms, key=len, reverse=True))) + r")(?!\w))")
    contained = {term: [t for t in terms if term.startswith(t+" ")] for term in terms}
    links = defaultdict(set)
    inputs = []
    for code in retrieval.BOOKS:
        folder = ROOT / "books/shadowdark" / code.lower() / "jsonl"
        inputs.extend(read_lines(folder/"passages.jsonl"))
        for link in read_lines(folder/"edge_passage_links.jsonl"):
            row = edges[link["edge_csv_line"]-2]
            if link["assertion_id"] != compute_assertion_id("shadowdark", row) or row["book"] != code:
                raise ValueError(f"Stale link in {code}")
            for pid in link["candidate_passage_ids"] + link.get("supporting_passage_ids", []):
                links[pid].add(link["edge_csv_line"])
    indexes = {compute_assertion_id("shadowdark", edge): i for i, edge in enumerate(edges,2)}
    for e in evidence:
        if e["role"] == "support":
            links[e["passage_id"]].add(indexes[e["assertion_id"]])
    result, mentioned = [], Counter()
    for p in inputs:
        pid = p["passage_id"]
        rows = sorted(links[pid])
        ends = {edges[i-2][k] for i in rows for k in ("source_id","target_id")
                if edges[i-2]["edge_type"] != "CROSS_REFERENCES"}
        raw = p["text"]
        text = norm_assertion_field(raw.replace("*",""))
        hits = {m[1] for m in matcher.finditer(text)}
        hits.update(t for h in list(hits) for t in contained[h])
        ids = {nid for h in hits for nid in terms[h]}
        mentioned.update(ids)
        cue_lines = [i for i, line in enumerate(raw.splitlines(),1) if CUES.search(line)]
        candidates = [node for node, pattern in EFFECTS.items()
                      if node not in ends and p["unit_type"] != "front_matter" and re.search(pattern, text)]
        result.append(dict(passage_id=pid, book=p["citation_code"], section=p["section"],
                           page=p["page_start"], unit_type=p["unit_type"], linked_csv_rows=rows,
                           cue_lines=cue_lines, matched_nodes=sorted(ids),
                           effect_candidates=candidates,
                           names_without_local_edge=sorted(ids-ends),
                           needs_semantic_review=True))
    print(json.dumps(dict(edges_sha256=hashlib.sha256((retrieval.RULESET/"canonical/edges_master.csv").read_bytes()).hexdigest(), nodes=len(nodes), edges=len(edges),
          scope="Lexical candidates only. No record certifies semantic completeness.",
          nodes_without_literal_hit=sorted({n["id"] for n in nodes}-set(mentioned)),
          passages=result),ensure_ascii=False,indent=2))


if __name__ == "__main__":
    scan()
