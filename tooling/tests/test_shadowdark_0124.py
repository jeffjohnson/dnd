"""Bounded registry reconciliation controls on the exact DEC-2026-0124 baseline."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[2]
for path in ("common", "builder/src", "integrator/src"):
    sys.path.insert(0, str(ROOT / "tooling" / path))

from adnd1e_builder import shadowdark_0124 as m


class RegistryProjection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        doc = yaml.safe_load((ROOT / m.DEC).read_bytes())
        if m.digest((ROOT / m.REG).read_bytes()) != doc["baseline"][m.REG]:
            raise unittest.SkipTest("Requires INT-20261222-003 registry")
        cls.projection = m.project()
        cls.files = m.outputs(cls.projection, dict(ran=True, passed=True))
        cls.gup = yaml.safe_load(cls.files[-1].content)

    def test_positive(self):
        self.assertEqual([], m.validate_outputs(ROOT, self.files))
        m.validate_plan(self.gup, self.projection)
        self.assertEqual(self.gup["degree_projection"]["item_armor"]["before"], 15)
        self.assertEqual(self.gup["degree_projection"]["item_armor"]["after"], 30)
        self.assertEqual(self.projection[2]["registry_after"][-1]["id"], m.WEAPON)

    def test_empty_incidents_are_plan_specific(self):
        for version in (1, 3):
            bad = deepcopy(self.gup)
            bad["operation_model"] = f"decision_migration_v{version}"
            if version == 1:
                bad["lineage_id"] = "MIG-OTHER"
            self.assertTrue(m.validate_outputs(ROOT, [m.Output(m.GUP, m._dump(bad).encode(), self.files[-1].schemas)]))

    def test_reject_extra_work_and_stale_pins(self):
        for mutate in (
            lambda g: g["node_changes"]["replacements"][0]["incident_canonical_rows"].append(1),
            lambda g: g["canonical_changes"].append({}),
            lambda g: g["provenance"].update(registry_checksum=m.PIN),
            lambda g: g["provenance"].update(identity_redirects_checksum=m.PIN),
        ):
            bad = deepcopy(self.gup)
            mutate(bad)
            with self.assertRaises(ValueError):
                m.validate_plan(bad, self.projection)

    def test_retired_and_destination_guards(self):
        paths = m.CanonicalPaths(ROOT, "shadowdark")
        for collision in (m.WATER, m.WEAPON, None):
            graph, registry = m.CanonicalGraph.load(paths), m.Registry.load(paths.registry)
            if collision:
                registry.rows[0].values["id"] = collision
            else:
                graph.edges[0]["target_id"] = m.OLD
            with self.assertRaises(ValueError):
                m.reconcile(graph, registry, self.projection[0]["display_rebuild"])
