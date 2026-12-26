"""Decision-level regression checks for the Wizard Mishap tables."""
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src"):
    sys.path.insert(0, str(ROOT / rel))

from adnd1e_builder import shadowdark_0152 as m


class WizardMishaps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = yaml.safe_load((ROOT / m.DEC).read_bytes())
        cls.rows = cls.doc["canonical_migration"]["additions"]

    def test_decision(self):
        m.validate_mishaps(self.rows)
        self.assertEqual(113, len(m.LOCATORS))
        self.assertEqual(set(range(91)), {k for x in m.LOCATORS for k in (x if isinstance(x,tuple) else [x])})

    def test_missing_operations(self):
        for k in range(90):
            with self.subTest(row=k+1), self.assertRaises(ValueError):
                m.validate_mishaps(self.rows[:k]+self.rows[k+1:])

    def test_wrong_effect_even_with_new_identity(self):
        for i, field, wrong in [(8, "source_id", "rule_turn"), (37, "edge_type", "MODIFIES"),
                                (60, "source_id", "rule_resting"), (61, "target_id", "monster_pegasus")]:
            with self.subTest(row=i+1), self.assertRaises(ValueError):
                changes = list(self.rows)
                row = dict(changes[i]["row"], **{field: wrong})
                changes[i] = dict(changes[i], row=row, assertion_id=m.aid(row))
                m.validate_mishaps(changes)

    def test_activation(self):
        from types import SimpleNamespace
        reg = SimpleNamespace(rows=[SimpleNamespace(values=dict(
            id="monster_grimlow", label="Grimlow", kind="monster", degree="0", roles="", subtype=""))])
        act, = m.activation(self.doc,reg)
        self.assertEqual([self.rows[61]["assertion_id"]],act["edges_depending_on_it"])
        for key,val in [("degree","1"),("label","Grimlow II"),("kind","item")]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                m.activation(self.doc,SimpleNamespace(rows=[SimpleNamespace(values=dict(reg.rows[0].values,**{key:val}))]))
