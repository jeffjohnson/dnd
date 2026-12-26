"""DEC-2026-0116 supplement Focus migration, shared duration evidence, and scoped traversal tests.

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

from adnd1e_builder import shadowdark_0116 as focus
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from artifact_io import digest
from shadowdark import retrieval
from shadowdark.jsonl.link_edges import link_book_edges


class FocusMigrationProjection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        paths = CanonicalPaths(ROOT, "shadowdark")
        base_hash = json.loads((ROOT / focus.BASE).read_bytes())["release"]["data"][
            str(paths.edges.relative_to(ROOT))
        ]
        if digest(paths.edges.read_bytes()) != base_hash:
            raise unittest.SkipTest("Bounded projection requires INT-20261220-003")
        cls.rows, cls.index, cls.coverage, cls.result = focus.project()
        cls.pins, cls.sources, cls.passages, cls.by_section, cls.supp_focus, cls.missing = focus.inputs()
        cls.graph = CanonicalGraph.load(paths)
        cls.registry = Registry.load(paths.registry)
        cls.projected_edges = cls.graph.edges + cls.rows
        cls.shared_passages = [p for p in cls.passages if p["citation_code"] in retrieval.SHARED_BOOKS]
        cls.evidence_45 = retrieval.build_evidence(
            cls.projected_edges,
            cls.graph.node_labels(),
            cls.shared_passages,
            include_shared_duration=True,
        )
        cls.links = []
        with TemporaryDirectory() as tmp:
            stage = CanonicalPaths(Path(tmp), "shadowdark")
            proj_graph = CanonicalGraph(list(cls.projected_edges), list(cls.graph.nodes))
            proj_graph.save(stage)
            for code in retrieval.BOOKS:
                folder = ROOT / focus.BOOKS / code.lower() / "jsonl"
                linked, _ = link_book_edges(
                    code.lower(),
                    stage.edges,
                    folder / "passages.jsonl",
                    Path(tmp) / f"{code.lower()}.links.jsonl",
                    Path(tmp) / f"{code.lower()}.report.json",
                    source_dir=ROOT / focus.BOOKS / code.lower() / "packets/incoming",
                )
                cls.links.extend(linked)

    def test_counts_degrees_and_preservation(self):
        self.assertEqual(len(self.rows), 25)
        self.assertEqual(sum(r["book"] == "CS1" for r in self.rows), 17)
        self.assertEqual(sum(r["book"] == "CS3" for r in self.rows), 8)
        self.assertTrue(all(r["source_id"] == focus.FOCUS and r["status"] == "optional" for r in self.rows))
        self.assertTrue(all(r["polarity_basis"] == "derived" for r in self.rows))
        self.assertEqual(len(self.index["additions"]), 25)
        self.assertEqual(self.index["pending_additions"], [])
        self.assertEqual(
            [self.result[k] for k in ("preserved_assertions", "projected_assertions", "projected_nodes", "projected_registry")],
            [1825, 1850, 744, 1045],
        )
        touched = self.result["touched_nodes"]
        self.assertEqual(len(touched), 24)
        self.assertEqual(int(touched["rule_focus"]["after"]["degree"]), 56)
        self.assertEqual(int(touched["spell_nightmare"]["after"]["degree"]), 4)
        self.assertEqual(int(touched["spell_pin_doll"]["after"]["degree"]), 4)
        self.assertEqual(int(touched["monster_oracle"]["after"]["degree"]), 3)
        self.assertNotIn("spell_scrying", touched)
        self.assertNotIn("spell_shapechange", touched)
        for nid in set(touched) - {"rule_focus", "spell_nightmare", "spell_pin_doll", "monster_oracle"}:
            self.assertEqual(int(touched[nid]["after"]["degree"]), 3)
        self.assertEqual(self.result["core_spell_duration_assertions"], 24)
        self.assertEqual(self.result["spell_duration_assertions"], 46)
        self.assertEqual(self.result["spell_duration_descriptions"], 48)
        self.assertEqual(len(self.coverage), 29)
        self.assertEqual(sum(c["disposition"] == "proposed" for c in self.coverage), 25)
        self.assertEqual(sum(c["disposition"] == "represented" for c in self.coverage), 4)

    def test_omitting_either_gate_fails_even_when_passages_remain_reachable(self):
        for target_id in ("spell_nightmare", "spell_pin_doll"):
            reduced = [e for e in focus.EFFECTS if not (e[2] == "GATES" and e[3] == target_id)]
            self.assertEqual(len(reduced), 24)
            # Both passages remain present via their FEEDS_INTO duration rows.
            self.assertTrue(any(e[2] == "FEEDS_INTO" and e[3] == target_id for e in reduced))
            with patch.object(focus, "EFFECTS", reduced):
                with self.assertRaisesRegex(ValueError, "Missing required distinct Focus effect"):
                    focus.plan(self.graph, self.registry, self.by_section, self.missing)

    def test_duplicate_shared_spell_row_fails_closed(self):
        dup_shared = focus.EFFECTS + [
            ("CS1", "SCRYING", "FEEDS_INTO", "spell_scrying", "sustained duration", "", "neutral")
        ]
        with patch.object(focus, "EFFECTS", dup_shared):
            with self.assertRaisesRegex(ValueError, "Missing or extra supplement Focus|duplicate CSV row"):
                focus.plan(self.graph, self.registry, self.by_section, self.missing)
        dup_row = focus.EFFECTS + focus.EFFECTS[:1]
        with patch.object(focus, "EFFECTS", dup_row):
            with self.assertRaisesRegex(ValueError, "Expected 25 rows|Duplicate assertion"):
                focus.plan(self.graph, self.registry, self.by_section, self.missing)
        # Also prove build_evidence rejects a duplicate CS1 shared duration edge directly.
        cs1_scrying = dict(
            next(
                e for e in self.projected_edges
                if e["source_id"] == "rule_focus" and e["target_id"] == "spell_scrying"
            ),
            book="CS1",
            page="35",
            status="optional",
        )
        with self.assertRaisesRegex(ValueError, "Expected exactly one shared Focus duration assertion"):
            retrieval.build_evidence(
                self.projected_edges + [cs1_scrying],
                self.graph.node_labels(),
                self.shared_passages,
                include_shared_duration=True,
            )

    def test_evidence_41_historical_and_45_projected_and_tier_isolation(self):
        ev41 = retrieval.build_evidence(
            self.projected_edges, self.graph.node_labels(), self.shared_passages, include_shared_duration=False
        )
        self.assertEqual(len(ev41), 41)
        self.assertFalse(retrieval.has_integrated_shared_duration())
        self.assertEqual(len(self.evidence_45), 45)
        ev45_rev = retrieval.build_evidence(
            reversed(self.projected_edges),
            self.graph.node_labels(),
            reversed(self.shared_passages),
            include_shared_duration=True,
        )
        self.assertEqual(self.evidence_45, ev45_rev)
        tier_ev = [r for r in self.evidence_45 if r["edge_type"] == "CLASSIFIED_AS"]
        dur_ev = [r for r in self.evidence_45 if r["edge_type"] == "FEEDS_INTO"]
        self.assertEqual(len(tier_ev), 41)
        self.assertEqual(len(dur_ev), 4)
        for r in dur_ev:
            self.assertEqual(r["source_node_id"], "rule_focus")
            self.assertEqual(r["role"], "support")
            self.assertIsNone(r["observed_tier"])
            self.assertIsNone(r["list_class_id"])
            self.assertEqual(r["primary"], r["book"] == "SD")
            self.assertEqual(r["is_optional"], r["book"] == "CS1")
        # All 30 existing tier lookups agree when duration records are present.
        for spell in sorted({r["source_node_id"] for r in tier_ev}):
            for scope in ({"SD"}, {"CS1"}, {"SD", "CS1"}):
                ans = retrieval.lookup_tier(self.evidence_45, spell, scope)
                self.assertEqual(ans["conflicts"], [])
                self.assertEqual({s["book"] for s in ans["support"]}, scope)
        for spell in ("spell_scrying", "spell_shapechange"):
            self.assertEqual(len(retrieval.lookup_duration(self.evidence_45, spell, ["SD"])["support"]), 1)
            self.assertEqual(len(retrieval.lookup_duration(self.evidence_45, spell, ["CS1"])["support"]), 1)
            self.assertEqual(len(retrieval.lookup_duration(self.evidence_45, spell, ["SD", "CS1"])["support"]), 2)
            self.assertIsNone(retrieval.lookup_duration(self.evidence_45, spell, ["CS2"]))

    def test_scoped_focus_traversal_without_text_fallback(self):
        def query(books, **kwargs):
            return retrieval.scoped_node_evidence(
                self.projected_edges,
                self.links,
                self.evidence_45,
                self.passages,
                focus.FOCUS,
                books,
                require_shared_duration_evidence=True,
                **kwargs,
            )

        cs1 = query(["CS1"])
        cs2 = query(["CS2"])
        cs3 = query(["CS3"])
        union = query(["CS1", "CS3"])
        sd = query(["SD"])
        sd_cs1 = query(["SD", "CS1"])

        self.assertEqual(set(cs1["passages"]), set(self.supp_focus["CS1"]))
        self.assertEqual(len(cs1["passages"]), 17)
        self.assertTrue(all(x["book"] == "CS1" for x in cs1["items"]))

        self.assertEqual(cs2["passages"], [])
        self.assertEqual(set(cs3["passages"]), set(self.supp_focus["CS3"]))
        self.assertEqual(len(cs3["passages"]), 8)
        self.assertTrue(all(x["book"] == "CS3" for x in cs3["items"]))

        self.assertEqual(set(union["passages"]), set(self.supp_focus["CS1"]) | set(self.supp_focus["CS3"]))
        self.assertEqual(len(union["passages"]), 25)

        for target_id, spec in focus.SHARED_SUPPORT.items():
            shared_aid = spec["assertion_id"]
            self.assertEqual(sd["by_assertion"][shared_aid], [spec["sd_passage_id"]])
            self.assertEqual(cs1["by_assertion"][shared_aid], [spec["cs1_passage_id"]])
            self.assertEqual(
                set(sd_cs1["by_assertion"][shared_aid]),
                {spec["sd_passage_id"], spec["cs1_passage_id"]},
            )

        # Two distinct effects on both Nightmare and Pin Doll.
        nightmare = [x for x in cs1["items"] if x["edge"]["target_id"] == "spell_nightmare"]
        pin_doll = [x for x in cs1["items"] if x["edge"]["target_id"] == "spell_pin_doll"]
        self.assertEqual({(x["edge"]["edge_type"], x["edge"]["aspect"]) for x in nightmare}, {
            ("FEEDS_INTO", "sustained duration"),
            ("GATES", "lethal fright"),
        })
        self.assertEqual({(x["edge"]["edge_type"], x["edge"]["aspect"]) for x in pin_doll}, {
            ("FEEDS_INTO", "sustained duration"),
            ("GATES", "repeatable pin action"),
        })
        oracle = [x for x in cs3["items"] if x["edge"]["target_id"] == "monster_oracle"]
        self.assertEqual(len(oracle), 1)
        self.assertEqual(oracle[0]["edge"]["condition"], "Berserk spell")

    def test_fail_closed_corrupt_hash_swapped_target_and_absent_secondary(self):
        # 1. Corrupt source_sha256 rejected in build_evidence and scoped traversal.
        bad_passages = [dict(p) for p in self.shared_passages]
        for p in bad_passages:
            if p["passage_id"] == "shadowdark:CS1:magic:spells:scrying":
                p["source_sha256"] = "not-a-valid-sha256"
        with self.assertRaisesRegex(ValueError, "Corrupt source_sha256"):
            retrieval.build_evidence(
                self.projected_edges, self.graph.node_labels(), bad_passages, include_shared_duration=True
            )

        bad_ev = [dict(r) for r in self.evidence_45]
        for r in bad_ev:
            if r["edge_type"] == "FEEDS_INTO" and r["book"] == "CS1":
                r["source_sha256"] = "0" * 64
                break
        with self.assertRaisesRegex(ValueError, "Stale or mismatched evidence"):
            retrieval.scoped_node_evidence(
                self.projected_edges, self.links, bad_ev, self.passages, focus.FOCUS, ["CS1"]
            )

        # 2. Swapped spell target rejected in build_evidence and scoped traversal.
        swapped_edges = [dict(e) for e in self.projected_edges]
        for e in swapped_edges:
            if e["source_id"] == "rule_focus" and e["target_id"] == "spell_shapechange":
                e["target_id"] = "spell_augury"
                e["target_label"] = "Augury"
        with self.assertRaisesRegex(ValueError, "Expected exactly one shared Focus|non-Focus shared spell"):
            retrieval.build_evidence(
                swapped_edges, self.graph.node_labels(), self.shared_passages, include_shared_duration=True
            )

        swapped_ev = [dict(r) for r in self.evidence_45]
        for r in swapped_ev:
            if r["edge_type"] == "FEEDS_INTO" and r["target_node_id"] == "spell_scrying" and r["book"] == "CS1":
                r["passage_id"] = "shadowdark:CS1:magic:spells:shapechange"
                r["page_start"] = 36
                r["page_end"] = 36
                r["section"] = "SHAPECHANGE"
        with self.assertRaisesRegex(ValueError, "Swapped spell target"):
            retrieval.scoped_node_evidence(
                self.projected_edges, self.links, swapped_ev, self.passages, focus.FOCUS, ["CS1"]
            )

        # 3. Absent secondary record rejected in lookup_duration and scoped traversal.
        missing_cs1 = [
            r for r in self.evidence_45
            if not (r["edge_type"] == "FEEDS_INTO" and r["target_node_id"] == "spell_scrying" and r["book"] == "CS1")
        ]
        with self.assertRaisesRegex(ValueError, "Incomplete shared duration evidence"):
            retrieval.lookup_duration(missing_cs1, "spell_scrying", ["SD"])
        with self.assertRaisesRegex(ValueError, "Missing primary or secondary shared duration evidence"):
            retrieval.scoped_node_evidence(
                self.projected_edges, self.links, missing_cs1, self.passages, focus.FOCUS, ["CS1"]
            )
        missing_both = [
            r for r in self.evidence_45
            if not (r["edge_type"] == "FEEDS_INTO" and r["target_node_id"] == "spell_scrying")
        ]
        with self.assertRaisesRegex(ValueError, "Absent secondary shared duration evidence"):
            retrieval.scoped_node_evidence(
                self.projected_edges,
                self.links,
                missing_both,
                self.passages,
                focus.FOCUS,
                ["CS1"],
                require_shared_duration_evidence=True,
            )

        # 4. List entry never accepted as duration evidence.
        list_ev = [dict(r) for r in self.evidence_45]
        for r in list_ev:
            if r["edge_type"] == "FEEDS_INTO" and r["target_node_id"] == "spell_scrying" and r["book"] == "CS1":
                r["list_class_id"] = "class_witch"
        with self.assertRaisesRegex(ValueError, "List/tier fields forbidden"):
            retrieval.scoped_node_evidence(
                self.projected_edges, self.links, list_ev, self.passages, focus.FOCUS, ["CS1"]
            )

    def test_sd_013_and_reproducible_evidence_and_links(self):
        with patch.object(sys, "path", [str(ROOT / "tooling/reviewer/tests"), *sys.path]):
            from test_remediation_regressions import TestRulesGraphRemediation

        review = TestRulesGraphRemediation()
        review.graph = dict(json.loads((ROOT / "rulesets/shadowdark/canonical/graph.json").read_text()), edges=self.projected_edges)
        review.test_sd_013_overrides_resolve_targets_and_basis()

        ev_a = retrieval._serialize(self.evidence_45)
        ev_b = retrieval._serialize(
            retrieval.build_evidence(
                self.projected_edges, self.graph.node_labels(), self.shared_passages, include_shared_duration=True
            )
        )
        self.assertEqual(ev_a, ev_b)

        with TemporaryDirectory() as tmp:
            stage = CanonicalPaths(Path(tmp), "shadowdark")
            CanonicalGraph(list(self.projected_edges), list(self.graph.nodes)).save(stage)
            for code in retrieval.BOOKS:
                folder = ROOT / focus.BOOKS / code.lower() / "jsonl"
                for tag in ("a", "b"):
                    link_book_edges(
                        code.lower(),
                        stage.edges,
                        folder / "passages.jsonl",
                        Path(tmp) / f"{code.lower()}.{tag}.links.jsonl",
                        Path(tmp) / f"{code.lower()}.{tag}.report.json",
                        source_dir=ROOT / focus.BOOKS / code.lower() / "packets/incoming",
                    )
                for suffix in ("links.jsonl", "report.json"):
                    self.assertEqual(
                        (Path(tmp) / f"{code.lower()}.a.{suffix}").read_bytes(),
                        (Path(tmp) / f"{code.lower()}.b.{suffix}").read_bytes(),
                    )


class ReleasedFocusCoverage(unittest.TestCase):
    def test_integrated_focus_coverage(self):
        from adnd1e_integrator.release_focus_0116 import check_coverage

        paths = CanonicalPaths(ROOT, "shadowdark")
        graph = CanonicalGraph.load(paths)
        baseline = json.loads((ROOT / focus.BASE).read_bytes())["release"]["data"]
        if digest(paths.edges.read_bytes()) == baseline[str(paths.edges.relative_to(ROOT))]:
            self.assertFalse(retrieval.has_integrated_shared_duration())
            return
        self.assertTrue(retrieval.has_integrated_shared_duration())
        snapshot_edges, evidence = retrieval.verified_snapshot()
        expected = 269 if retrieval.has_integrated_supplement_spell_lists() else 45
        self.assertEqual(len(evidence), expected + (56 if retrieval.has_core_support(snapshot_edges) else 0)
                         + (14 if retrieval.has_supplement_support(snapshot_edges) else 0))
        self.assertGreaterEqual(len(graph.edges), 1850)
        self.assertGreaterEqual(len(graph.nodes), 744)
        self.assertGreaterEqual(len(Registry.load(paths.registry).rows), 1045)
        check_coverage(ROOT, graph, evidence)


if __name__ == "__main__":
    unittest.main()
