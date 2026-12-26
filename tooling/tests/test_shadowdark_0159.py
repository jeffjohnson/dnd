"""Decision-level regression checks for the fourth Core monster group."""
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src"):
    sys.path.insert(0, str(ROOT / rel))

from adnd1e_builder import shadowdark_0159 as m


class MonsterAbilities(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = yaml.safe_load((ROOT / m.DEC).read_bytes())
        cls.rows = cls.doc["canonical_migration"]["additions"]

    def test_decision(self):
        m.validate_monsters(self.rows)
        self.assertEqual(set(range(1,192)) | {-1846}, {k for seq in m.LOCATORS.values() for k in seq})

    def test_activation_lists(self):
        import copy
        from types import SimpleNamespace
        acts = self.doc["canonical_migration"]["registered_activations"]
        registry = SimpleNamespace(rows=[SimpleNamespace(values={k:x[k] for k in
            ("id","label","kind","subtype","degree","roles")}) for x in acts])
        self.assertEqual(12, len(m.activation(self.doc, registry)))
        for i in range(12):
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

    def test_reject_incorrect_creatures(self):
        import copy
        for n,field in [(74,"source_id"),(112,"source_id"),(118,"source_id")]:
            rows = copy.deepcopy(self.rows)
            rows[n-1]["row"][field] = "monster_elf"
            with self.assertRaises(ValueError):
                m.validate_monsters(rows)

    def test_abilities_in_source(self):
        import json
        units = json.loads((ROOT / self.doc["evidence"][2]["path"]).read_bytes())["units"]
        for pid, group in units.items():
            for unit in group:
                for k in m.LOCATORS.get(int(unit["id"][2:]), ()):
                    if k>0:
                        x = self.rows[k-1]
                        self.assertEqual((pid, unit["lines"]), (x["target_passage_id"], [x["source_line"]]))
        self.assertIn("fire or acid",self.rows[110]["row"]["condition"])
        self.assertNotIn("fire",self.rows[116]["row"]["condition"])
        self.assertIn("zero hit points",self.rows[75]["row"]["condition"])
