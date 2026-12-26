"""Decision-level regression checks for the Core tables."""
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src"):
    sys.path.insert(0, str(ROOT / rel))

from adnd1e_builder import shadowdark_0154 as m


class CoreTables(unittest.TestCase):
    def setUp(self):
        self.doc = yaml.safe_load((ROOT / m.DEC).read_bytes())
        self.rows = self.doc["canonical_migration"]["additions"]
        import json
        with (ROOT / "books/shadowdark/sd/jsonl/passages.jsonl").open() as f:
            self.lookup = {r["passage_id"]:r for r in map(json.loads,f) if r["passage_id"] in self.doc["mechanical_coverage"]["primary_passages"]}

    def test_registrations(self):
        ops=m.plan(self.doc,[],self.lookup)
        self.assertEqual([r["csv_row"] for r in ops["pending_additions"]],list(range(178,184)))
        self.assertEqual([len(r["edges_depending_on_it"]) for r in ops["node_proposals"]],[3,3])
        self.assertEqual([r["csv_row"] for r in self.rows if r["row"]["status"]=="optional"],[])

    def test_missing_dependency(self):
        for r in self.doc["canonical_migration"]["registrations"]:
            prior=r["edges_depending_on_it"].pop()
            with self.assertRaises(ValueError):
                m.plan(self.doc,[],self.lookup)
            r["edges_depending_on_it"].append(prior)

    def test_swapped_identity(self):
        self.doc["canonical_migration"]["registrations"].reverse()
        with self.assertRaises(ValueError):
            m.plan(self.doc,[],self.lookup)

    def test_findings_match_sources(self):
        import json
        units = json.loads((ROOT / self.doc["evidence"][2]["path"]).read_bytes())["units"]
        seen = set()
        for pid, group in units.items():
            for unit in group:
                n = int(unit["id"][2:])
                loc = m.REFS.get(n,0)
                if 101 <= n <= 140:
                    loc = tuple(j for j,line in enumerate([5,8,11,12,21,26,30,32,34,35,42,42,44],14)
                                if line in unit["lines"])
                for k in loc if isinstance(loc,tuple) else [loc]:
                    if k > 0:
                        r = self.rows[k-1]
                        self.assertEqual((pid, unit["lines"]), (r["target_passage_id"], [r["source_line"]]))
                        seen.add(k)
        self.assertEqual(seen,set(range(1,184)))

    def test_healing_clause_distinct_from_item(self):
        named, recovery = self.rows[28]["row"], self.rows[39]["row"]
        self.assertEqual(named["source_id"],"item_potion_of_healing")
        self.assertEqual(named["target_id"],recovery["source_id"])
        self.assertEqual((recovery["target_id"], recovery["edge_type"], recovery["page"]),
                         ("rule_hit_points","MODIFIES","273"))
