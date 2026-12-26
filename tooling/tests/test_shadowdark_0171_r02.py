"""Decision-level regression checks for the residual supplement packet."""
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src"):
    sys.path.insert(0, str(ROOT / rel))

from adnd1e_builder import shadowdark_0171_r02 as m


class SupplementDependencies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = yaml.safe_load((ROOT / m.DEC).read_bytes())
        cls.rows = cls.doc["canonical_migration"]["additions"]

    def test_decision(self):
        m.validate_rows(self.rows)
        self.assertEqual(set(range(1,625)), {k for seq in m.LOCATORS.values() for k in seq if k > 0})

    def test_activation_lists(self):
        import copy
        from types import SimpleNamespace
        acts = self.doc["canonical_migration"]["registered_activations"]
        registry = SimpleNamespace(rows=[SimpleNamespace(values={k:x[k] for k in
            ("id","label","kind","subtype","degree","roles")}) for x in acts])
        self.assertEqual(5, len(m.activation(self.doc, registry)))
        for i in (0, 2, 4):
            modified = copy.deepcopy(self.doc)
            modified["canonical_migration"]["registered_activations"][i]["edges_depending_on_it"].pop()
            with self.assertRaises(ValueError):
                m.activation(modified, registry)
        modified = copy.deepcopy(self.doc)
        modified["canonical_migration"]["registered_activations"].reverse()
        with self.assertRaises(ValueError):
            m.activation(modified, registry)
        registry.rows[0].values["degree"] = "1"
        with self.assertRaises(ValueError):
            m.activation(self.doc, registry)

    def test_reject_incorrect_dependencies(self):
        import copy
        for n,field in [(74,"source_id"),(31,"source_id"),(68,"source_id")]:
            rows = copy.deepcopy(self.rows)
            rows[n-1]["row"][field] = "monster_elf"
            rows[n-1]["assertion_id"] = m.aid(rows[n-1]["row"])
            with self.assertRaises(ValueError):
                m.validate_rows(rows)

    def test_abilities_in_source(self):
        import json
        units = json.loads((ROOT / self.doc["evidence"][2]["path"]).read_bytes())["units"]
        for pid, group in units.items():
            for unit in group:
                for k in m.LOCATORS.get(int(unit["id"][2:]), ()):
                    if k>0:
                        self.assertTrue(pid == self.rows[k-1]["target_passage_id"] or (self.rows[k-1]["assertion_id"], pid) in m.retrieval._SUPPLEMENT_KEYS)
        self.assertEqual(111, len(self.doc["canonical_migration"]["registrations"]))
        self.assertEqual(552, len({r for n in self.doc["canonical_migration"]["registrations"]
                                  for r in n["edges_depending_on_it"]}))

    def test_local_witnesses(self):
        import csv
        import json
        graph = list(csv.DictReader((ROOT / m.EDGE).read_text().splitlines()))[:5168]
        after = graph + [x["row"] for x in self.rows]
        passages = [json.loads(line) for book in ("sd","cs1","cs2","cs3")
                    for line in (ROOT / m.BOOKS / book / "jsonl/passages.jsonl").read_bytes().splitlines()]
        api = m.retrieval
        self.assertFalse(api.has_supplement_support(graph))
        self.assertTrue(api.has_supplement_support(after))
        self.assertIn("CS2", {x["row"]["book"] for x in self.rows})
        for broken in (after[:-1], after[:5168]+after[5168:][::-1]):
            with self.assertRaises(ValueError):
                api.has_supplement_support(broken)
        records = list(api._supplement_support(after, passages))
        self.assertEqual(len(records), 14)
        core = list(api._core_support(after, passages))
        for corrupt in (records[1:], records[1:]+records[-1:], [dict(records[0],book="SD")]+records[1:]):
            with self.assertRaisesRegex(ValueError, "supplement support"):
                api.scoped_node_evidence(after, [], core+corrupt, passages, "rule_hidden_hoard", ["CS3"])
        for p in passages:
            if p["passage_id"] == records[0]["passage_id"]:
                p["text"] += " drift"
        with self.assertRaisesRegex(ValueError, "Changed supplement support"):
            list(api._supplement_support(after, passages))
