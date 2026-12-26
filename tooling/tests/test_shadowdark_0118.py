"""DEC-2026-0118 Core (SD) Focus migration, per-effect removal checks, and SD-013 tests.

Never mutates canonical files or live sidecars.
"""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
for name in ("common", "builder/src", "integrator/src"):
    sys.path.insert(0, str(ROOT / "tooling" / name))

from adnd1e_builder import shadowdark_0118 as core_focus
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from artifact_io import digest
from shadowdark import retrieval
from shadowdark.jsonl.link_edges import link_book_edges


class CoreFocusMigrationProjection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        paths = CanonicalPaths(ROOT, "shadowdark")
        base_hash = json.loads((ROOT / core_focus.BASE).read_bytes())["release"]["data"][
            str(paths.edges.relative_to(ROOT))
        ]
        if digest(paths.edges.read_bytes()) != base_hash:
            raise unittest.SkipTest("Bounded projection requires INT-20261220-004")
        cls.rows, cls.index, cls.coverage, cls.result = core_focus.project()
        cls.pins, cls.sources, cls.passages, cls.by_id, cls.focus_by_book, cls.scope_ids, cls.analyst_ids = core_focus.inputs()
        cls.graph = CanonicalGraph.load(paths)
        cls.registry = Registry.load(paths.registry)
        cls.projected_edges = cls.graph.edges + cls.rows
        cls.shared_passages = [p for p in cls.passages if p["citation_code"] in retrieval.SHARED_BOOKS]
        cls.evidence_45 = retrieval.build_evidence(
            cls.projected_edges,
            {**cls.graph.node_labels(), **{k: cls.result["touched_nodes"][k]["after"]["label"] for k in core_focus.ACTIVATE}},
            cls.shared_passages,
            include_shared_duration=True,
        )
        cls.links = []
        with TemporaryDirectory() as tmp:
            stage = CanonicalPaths(Path(tmp), "shadowdark")
            proj_nodes = [dict(n) for n in cls.graph.nodes]
            for nid in sorted(core_focus.ACTIVATE):
                proj_nodes.append(dict(cls.result["touched_nodes"][nid]["after"]))
            CanonicalGraph(list(cls.projected_edges), proj_nodes).save(stage)
            for code in retrieval.BOOKS:
                folder = ROOT / core_focus.BOOKS / code.lower() / "jsonl"
                linked, _ = link_book_edges(
                    code.lower(),
                    stage.edges,
                    folder / "passages.jsonl",
                    Path(tmp) / f"{code.lower()}.links.jsonl",
                    Path(tmp) / f"{code.lower()}.report.json",
                    source_dir=ROOT / core_focus.BOOKS / code.lower() / "packets/incoming",
                )
                cls.links.extend(linked)

    def test_counts_activations_degrees_and_preservation(self):
        self.assertEqual(len(self.rows), 17)
        self.assertTrue(all(r["book"] == "SD" and r["status"] == "core" for r in self.rows))
        self.assertTrue(all(core_focus.FOCUS in (r["source_id"], r["target_id"]) for r in self.rows))
        self.assertEqual(len(self.index["additions"]), 17)
        self.assertEqual(self.index["pending_additions"], [])
        self.assertEqual(
            [self.result[k] for k in ("preserved_assertions", "projected_assertions", "projected_nodes", "projected_registry")],
            [1850, 1867, 750, 1045],
        )
        touched = self.result["touched_nodes"]
        self.assertEqual(set(touched), set(core_focus.EXPECTED_DEGREES))
        for nid, expected_deg in core_focus.EXPECTED_DEGREES.items():
            self.assertEqual(int(touched[nid]["after"]["degree"]), expected_deg, nid)
        self.assertEqual({a["id"] for a in self.result["registered_activations"]}, core_focus.ACTIVATE)
        self.assertEqual(len(self.coverage), 24)
        self.assertEqual(sum(c["disposition"] == "proposed" for c in self.coverage), 17)
        self.assertEqual(sum(c["disposition"] == "represented" for c in self.coverage), 6)
        self.assertEqual(sum(c["disposition"] == "excluded" for c in self.coverage), 1)

    def test_removing_each_proposed_assertion_fails_its_effect_even_if_passage_reachable(self):
        # Every single one of the 17 proposed assertions is uniquely keyed by (source, type, target, aspect, condition)
        # and removing any single one breaks its specific effect test even when other edges reach the same passage.
        for i, dropped in enumerate(self.rows):
            dropped_aid = core_focus.aid(dropped)
            reduced_edges = [e for e in self.projected_edges if core_focus.aid(e) != dropped_aid]
            reduced_links = [lnk for lnk in self.links if lnk["assertion_id"] != dropped_aid]
            res = retrieval.scoped_node_evidence(
                reduced_edges,
                reduced_links,
                self.evidence_45,
                self.passages,
                core_focus.FOCUS,
                ["SD"],
                require_shared_duration_evidence=True,
            )
            self.assertNotIn(dropped_aid, res["by_assertion"], f"Effect {i + 1} still present after removal")
            # Confirm same-passage siblings remain reachable while the specific effect fails.
            if dropped["target_id"] == "monster_mage":
                sibling = next(r for r in self.rows if r["target_id"] == "monster_mage" and core_focus.aid(r) != dropped_aid)
                self.assertIn(core_focus.aid(sibling), res["by_assertion"])
                self.assertIn("shadowdark:SD:monsters:monster-statistics:mage", res["passages"])
            elif dropped["section"] == "FOCUS":
                self.assertIn("shadowdark:SD:magic:spell-attributes:focus", res["passages"])
            elif dropped["target_id"] == "spell_detect_magic":
                self.assertIn("shadowdark:SD:magic:spells:detect-magic", res["passages"])
            elif dropped["section"] == "CRITICAL FAILURE":
                self.assertIn("shadowdark:SD:magic:casting-spells", res["passages"])

    def test_semantics_distinct_effects_and_sd_013_overrides(self):
        # Verify both Mage spells independently, both explicit_replacement overrides, and distinct p. 50 rules.
        mage_conditions = {r["condition"] for r in self.rows if r["target_id"] == "monster_mage"}
        self.assertEqual(mage_conditions, {"Levitate spell", "Snare spell"})

        overrides = [r for r in self.rows if r["edge_type"] == "OVERRIDES"]
        self.assertEqual(len(overrides), 2)
        self.assertTrue(all(r["supersession_basis"] == "explicit_replacement" for r in overrides))
        self.assertEqual(
            {(r["source_id"], r["target_id"]) for r in overrides},
            {("item_robe_of_the_druid", "rule_focus"), ("rule_focus", "rule_spellcasting_check")},
        )

        # Verify concurrent casting restriction scopes strictly to another Focus spell (no self-edge).
        concurrent = [r for r in self.rows if r["aspect"] == "concurrent focus casting"]
        self.assertEqual(len(concurrent), 1)
        self.assertEqual((concurrent[0]["source_id"], concurrent[0]["edge_type"], concurrent[0]["target_id"]),
                         ("rule_focus", "CONSTRAINS", "rule_spellcasting_check"))
        self.assertIn("another focus spell", concurrent[0]["condition"])
        self.assertTrue(all(r["source_id"] != r["target_id"] for r in self.rows))

        # Verify distraction trigger is distinct from damage (L788) and does not require damage.
        distraction = [r for r in self.rows if r["aspect"] == "immediate maintenance check"]
        self.assertEqual(len(distraction), 1)
        self.assertEqual((distraction[0]["source_id"], distraction[0]["edge_type"], distraction[0]["target_id"]),
                         ("rule_focus", "TRIGGERS", "rule_spellcasting_check"))
        self.assertNotIn("damage", distraction[0]["condition"].lower())

        # Verify SD-013 accepts all 7 OVERRIDES (5 existing + 2 new explicit_replacement).
        with patch.object(sys, "path", [str(ROOT / "tooling/reviewer/tests"), *sys.path]):
            from test_remediation_regressions import TestRulesGraphRemediation

        proj_nodes = [dict(n) for n in self.graph.nodes]
        for nid in sorted(core_focus.ACTIVATE):
            proj_nodes.append(dict(self.result["touched_nodes"][nid]["after"]))
        review = TestRulesGraphRemediation()
        review.graph = dict(json.loads((ROOT / "rulesets/shadowdark/canonical/graph.json").read_text()),
                            nodes=proj_nodes, edges=self.projected_edges)
        review.test_sd_013_overrides_resolve_targets_and_basis()

    def test_omitting_any_effect_or_duplicate_fails_closed(self):
        reduced = core_focus.EFFECTS[:-1]
        with patch.object(core_focus, "EFFECTS", reduced):
            with self.assertRaisesRegex(ValueError, "Expected 17 distinct Core Focus rows"):
                core_focus.plan(self.graph, self.registry, self.by_id, self.analyst_ids)
        dup = core_focus.EFFECTS + core_focus.EFFECTS[:1]
        with patch.object(core_focus, "EFFECTS", dup):
            with self.assertRaisesRegex(ValueError, "Expected 17 distinct Core Focus rows|Duplicate assertion"):
                core_focus.plan(self.graph, self.registry, self.by_id, self.analyst_ids)


class ReleasedCoreFocusCoverage(unittest.TestCase):
    def test_integrated_core_focus_coverage(self):
        paths = CanonicalPaths(ROOT, "shadowdark")
        graph = CanonicalGraph.load(paths)
        baseline = json.loads((ROOT / core_focus.BASE).read_bytes())["release"]["data"]
        if digest(paths.edges.read_bytes()) == baseline[str(paths.edges.relative_to(ROOT))]:
            self.assertFalse(core_focus.ACTIVATE <= graph.node_ids)
            return
        self.assertGreaterEqual(len(graph.edges), 1867)
        self.assertGreaterEqual(len(graph.nodes), 750)
        self.assertGreaterEqual(len(Registry.load(paths.registry).rows), 1045)
        self.assertTrue(core_focus.ACTIVATE <= graph.node_ids)
        snapshot_edges, evidence = retrieval.verified_snapshot()
        expected = 269 if retrieval.has_integrated_supplement_spell_lists() else 45
        self.assertEqual(len(evidence), expected + (56 if retrieval.has_core_support(snapshot_edges) else 0)
                         + (14 if retrieval.has_supplement_support(snapshot_edges) else 0))
        nodes_map = {n["id"]: n for n in graph.nodes}
        for nid, deg in core_focus.EXPECTED_DEGREES.items():
            self.assertGreaterEqual(int(nodes_map[nid]["degree"]), deg, nid)


if __name__ == "__main__":
    unittest.main()
