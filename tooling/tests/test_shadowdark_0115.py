"""Constitution 1.9 gates and DEC-2026-0115 bounded projection. No live writes."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import jsonschema

ROOT = Path(__file__).resolve().parents[2]
for name in ("common", "builder/src", "integrator/src"):
    sys.path.insert(0, str(ROOT/"tooling"/name))

from adnd1e_builder import shadowdark_0115 as luck
from adnd1e_integrator.canonical import CanonicalPaths, CanonicalGraph, Registry
from artifact_io import digest


class Contract(unittest.TestCase):
    def test_coverage_gate(self):
        for kind in ("gur","gup"):
            schema = json.loads((ROOT/f"schemas/shadowdark/graph/{kind}.schema.json").read_bytes())
            check = jsonschema.Draft202012Validator(schema).is_valid
            doc = dict(schema_version="1.0", ruleset_id="shadowdark", id="fixture", status="proposed",
                       book_id="sd",source_id="sd-steward-intake",packet_id="fixture",
                       constitution_version="1.8",handoff={"readiness":"ready"})
            self.assertTrue(check(doc))
            doc["constitution_version"] = "1.9"
            self.assertFalse(check(doc))
            entry = dict(source_ref="SD p. 55",effect="grant",disposition="blocked",basis="Unresolved")
            doc["mechanical_coverage"] = [entry]
            self.assertFalse(check(doc))
            doc["handoff"]["readiness"] = "blocked"
            self.assertTrue(check(doc))
            doc["handoff"]["readiness"] = "ready"
            entry.update(disposition="proposed", basis="Spell grants a token")
            self.assertFalse(check(doc))
            entry.update(references=["grant"])
            self.assertTrue(check(doc))
            entry.update(basis=" ")
            self.assertFalse(check(doc))


class Migration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        paths = CanonicalPaths(ROOT,"shadowdark")
        old_hash = json.loads((ROOT/luck.BASE).read_bytes())["release"]["data"][str(paths.edges.relative_to(ROOT))]
        if digest(paths.edges.read_bytes()) != old_hash:
            raise unittest.SkipTest("Bounded projection requires INT-20261220-002")
        cls.rows, cls.index, cls.coverage, cls.result = luck.project()

    def test_all_scoped_effects(self):
        self.assertEqual(len(self.rows), 16)
        self.assertEqual(len({c["source_ref"] for c in self.coverage}), 20)
        self.assertEqual(len(self.coverage),29)
        self.assertEqual({c["references"][0] for c in self.coverage if c["disposition"]=="proposed"},
                         {luck.aid(r) for r in self.rows})
        self.assertEqual({r["section"] for r in self.rows if r["book"]=="SD"},
                         {"LUCK TOKENS","PULP MODE","ANGEL, SERAPH","BLESS"})
        self.assertEqual({r["aspect"] for r in self.rows if r["target_id"]==luck.ROLL},
                         {"personal reroll","forced GM reroll"})
        self.assertEqual([r["source_id"] for r in self.rows if r["target_id"]==luck.TRANSFER],[luck.TOKEN])
        self.assertEqual(sum(r["status"]=="core" for r in self.rows),4)
        self.assertEqual(sum(r["book"]=="CS1" for r in self.rows),3)
        self.assertEqual(sum(r["book"]=="CS3" for r in self.rows),8)
        self.assertEqual(len(self.index["pending_additions"]),6)
        self.assertEqual([self.result[k] for k in ("projected_assertions","projected_nodes","projected_registry")],
                         [1825,744,1045])

    def test_collision_and_duplicate_fail_closed(self):
        paths = CanonicalPaths(ROOT,"shadowdark")
        graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
        _,_,passages = luck.inputs()
        with patch.object(luck, "EFFECTS", luck.EFFECTS + luck.EFFECTS[:1]):
            with self.assertRaisesRegex(ValueError,"Duplicate assertion"):
                luck.plan(graph, registry, passages)
        registry.add(dict(id=luck.TRANSFER))
        with self.assertRaisesRegex(ValueError,"Registration collision"):
            luck.plan(graph, registry, passages)


class ReleasedCoverage(unittest.TestCase):
    def test_integrated_coverage(self):
        from adnd1e_integrator.release_luck import check_coverage
        paths = CanonicalPaths(ROOT, "shadowdark")
        graph = CanonicalGraph.load(paths)
        baseline = json.loads((ROOT/luck.BASE).read_bytes())["release"]["data"]
        if digest(paths.edges.read_bytes()) == baseline[str(paths.edges.relative_to(ROOT))]:
            self.assertNotIn(luck.TRANSFER, graph.node_ids)
            return
        report = json.loads((ROOT/luck.REPORT).read_bytes())
        citations = {item["references"][0]:item["source_ref"] for item in report["coverage"]}
        ids = {luck.aid(r) for r in graph.edges if luck.TOKEN in (r["source_id"], r["target_id"])}
        self.assertEqual(ids, set(citations))
        self.assertEqual(len(ids), 29)
        check_coverage(ROOT, citations)
        self.assertGreaterEqual(len(graph.edges), 1825)
        self.assertGreaterEqual(len(graph.nodes), 744)
        self.assertTrue(luck.ACTIVATE | set(luck.NEW) <= graph.node_ids)
        self.assertGreaterEqual(len(Registry.load(paths.registry).rows), 1045)
