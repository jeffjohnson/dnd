"""Decision-level regression checks for the residual Core packet."""
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src"):
    sys.path.insert(0, str(ROOT / rel))

from adnd1e_builder import shadowdark_0168_r02 as m


class SupplementDependencies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = yaml.safe_load((ROOT / m.DEC).read_bytes())
        cls.rows = cls.doc["canonical_migration"]["additions"]

    def test_decision(self):
        m.validate_rows(self.rows)
        self.assertEqual(set(range(1,83)), {k for seq in m.LOCATORS.values() for k in seq if k > 0})

    def test_activation_lists(self):
        import copy
        from types import SimpleNamespace
        acts = self.doc["canonical_migration"]["registered_activations"]
        registry = SimpleNamespace(rows=[SimpleNamespace(values={k:x[k] for k in
            ("id","label","kind","subtype","degree","roles")}) for x in acts])
        self.assertEqual(21, len(m.activation(self.doc, registry)))
        for i in (0, 10, 20):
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
                        self.assertEqual(pid, self.rows[k-1]["target_passage_id"])
        self.assertEqual(16, len(self.doc["canonical_migration"]["registrations"]))
        self.assertEqual(28, len({r for n in self.doc["canonical_migration"]["registrations"]
                                  for r in n["edges_depending_on_it"]}))

    def test_family_drow(self):
        from shadowdark.jsonl.link_edges import _family_drow
        hits = [dict(heading_path=["MONSTERS", "MONSTER STATISTICS", "DROW"],
                     unit_type="rule", section="DROW",
                     passage_id="shadowdark:SD:monsters:monster-statistics:drow")]
        row = dict(source_id="monster_drow", target_id="rule_check")
        self.assertEqual(_family_drow(hits,"sd",212,row),hits[0])
        for bad in ([], hits*2, [dict(hits[0],unit_type="monster")],
                    [dict(hits[0],heading_path=hits[0]["heading_path"][:-1])]):
            with self.assertRaises(ValueError):
                _family_drow(bad,"sd",212,row)
        for code,page,r in (("cs1",212,row), ("sd",211,row), ("sd",212,dict(row,source_id="monster_drow_drider"))):
            with self.assertRaises(ValueError):
                _family_drow(hits,code,page,r)

    def test_page_optional_and_trap(self):
        import copy
        for i, key, value in [(45, "page", "118"), (41, "status", "core"), (37, "source_id", "class_thief")]:
            rows = copy.deepcopy(self.rows)
            r = rows[i-1]
            r["row"][key] = value
            r["assertion_id"] = m.aid(r["row"])
            with self.assertRaises(ValueError):
                m.validate_rows(rows)

    def test_local_evidence(self):
        import json
        import csv
        graph = list(csv.DictReader((ROOT / m.EDGE).read_text().splitlines()))[:5086]
        after = graph + [x["row"] for x in self.rows]
        passages = list(map(json.loads, (ROOT / m.BOOKS / "sd/jsonl/passages.jsonl").read_text().splitlines()))
        self.assertFalse(m.retrieval.has_core_support(graph))
        self.assertTrue(m.retrieval.has_core_support(after))
        with self.assertRaises(ValueError):
            m.retrieval.has_core_support(after[:-1])
        records = list(m.retrieval._core_support(after, passages))
        self.assertEqual(len(records), 56)
        self.assertTrue(all(not r["primary"] and r["book"] == "SD" for r in records))
        with self.assertRaises(ValueError):
            m.retrieval.scoped_node_evidence(after, [], records[:-1], passages, "rule_traps", ["SD"])
        for p in passages:
            if p["passage_id"] == records[0]["passage_id"]:
                p["text"] += " drift"
        with self.assertRaises(ValueError):
            list(m.retrieval._core_support(after, passages))
