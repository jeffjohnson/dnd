"""Decision-level regression checks for the first Core monster group."""
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src"):
    sys.path.insert(0, str(ROOT / rel))

from adnd1e_builder import shadowdark_0156 as m


class MonsterAbilities(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = yaml.safe_load((ROOT / m.DEC).read_bytes())
        cls.rows = cls.doc["canonical_migration"]["additions"]

    def test_decision(self):
        m.validate_monsters(self.rows)
        self.assertEqual(set(range(1,51)), {k for seq in m.LOCATORS.values() for k in seq})

    def test_activation_lists(self):
        import copy
        from types import SimpleNamespace
        acts = self.doc["canonical_migration"]["registered_activations"]
        registry = SimpleNamespace(rows=[SimpleNamespace(values={k:x[k] for k in
            ("id","label","kind","subtype","degree","roles")}) for x in acts])
        self.assertEqual(10, len(m.activation(self.doc, registry)))
        for i in range(10):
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

    def test_reject_overgeneralization(self):
        import copy
        for i,field,value in [(16,"source_id","monster_bear_brown"),(6,"target_id","monster_bandit"),
                              (9,"target_id","rule_damage")]:
            rows = copy.deepcopy(self.rows)
            rows[i]["row"][field] = value
            with self.assertRaises(ValueError):
                m.validate_monsters(rows)

    def test_conditions(self):
        rows = [x["row"] for x in self.rows]
        self.assertEqual(3, sum(x["aspect"]=="attack replacement" for x in rows))
        self.assertEqual(3, sum("same target" in x["condition"] and x["target_id"]=="cbt_damage_roll"
                                for x in rows))
        self.assertEqual({"curse removal","affliction removal","healing"}, {x["aspect"] for x in rows
                         if x["source_id"]=="monster_couatl" and "Restore" in x["condition"] and
                         x["aspect"]!="attack replacement"})
