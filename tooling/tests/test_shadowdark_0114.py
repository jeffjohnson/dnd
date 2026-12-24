"""Regression and fail-closed tests for DEC-2026-0114 (Focus -> Shapechange line 876)."""
from __future__ import annotations

import copy
import json
import sys
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "tooling/common", ROOT / "tooling/builder/src", ROOT / "tooling/integrator/src"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from adnd1e_builder import shadowdark_0114 as s114
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from shadowdark import retrieval
from artifact_io import digest, load_mapping
from shadowdark.assertions import compute_assertion_id


class Shadowdark0114Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # The proposal must always replay against the approved before-image, even
        # when the release runner tests its projected graph before recording it.
        cls.root = ROOT
        cls.live = CanonicalPaths(ROOT, "shadowdark")
        decision = cls.live.canonical_dir.parent / "escalations/decisions/DEC-2026-0114.yaml"
        if digest(decision.read_bytes()) != "sha256:" + s114.DECISION_PIN:
            raise AssertionError("Unexpected Decision bytes")
        doc = load_mapping(decision)
        baseline = doc["baseline"]["canonical_edges"]["checksum"]
        if digest(cls.live.edges.read_bytes()) != baseline:
            backup = next((p.parent for p in (ROOT / "build/snapshots").glob("*/edges_master.csv")
                           if digest(p.read_bytes()) == baseline), None)
            if backup is None:
                raise AssertionError("No verified DEC-2026-0114 pre-integration snapshot")
            temp = tempfile.TemporaryDirectory()
            cls.addClassCleanup(temp.cleanup)
            cls.root = Path(temp.name)
            for directory in ("schemas", "rulesets/shadowdark", "books/shadowdark"):
                shutil.copytree(ROOT / directory, cls.root / directory)
            for name in ("reports/SHADOWDARK_CLEANUP_HANDOFF_FOR_AGY.md",
                         "build/reports/GUP-MIG-DEC-2026-0114-r01.validation.json"):
                (cls.root / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, cls.root / name)
            for item in [*doc["baseline"].values(), *doc["evidence"]]:
                target = cls.root / item["path"]
                if digest(target.read_bytes()) != item["checksum"]:
                    source = next((p for p in backup.rglob(target.name)
                                   if digest(p.read_bytes()) == item["checksum"]), None)
                    if source is None:
                        raise AssertionError(f"Missing pinned input {item['path']}")
                    shutil.copyfile(source, target)
        cls.doc, cls.pins = s114.load_inputs(cls.root)
        cls.projection = s114.project(cls.doc, cls.root)
        cls.passages = {}
        for code in retrieval.BOOKS:
            path = cls.root / f"books/shadowdark/{code.lower()}/jsonl/passages.jsonl"
            for item in map(json.loads, path.read_text(encoding="utf-8").splitlines()):
                cls.passages[item["passage_id"]] = item

    def test_live_assertion_and_link_agree(self):
        op, = self.doc["canonical_migration"]["assertion_replacements"]
        graph = CanonicalGraph.load(self.live)
        # Original line numbers only address the pinned migration baseline.
        expected = op["before" if self.root == ROOT else "after"]
        ref = compute_assertion_id("shadowdark", expected)
        (line, current), = [(n, row) for n, row in enumerate(graph.edges, 2)
                            if compute_assertion_id("shadowdark", row) == ref]
        self.assertEqual(current, expected)
        links = ROOT / "books/shadowdark/sd/jsonl/edge_passage_links.jsonl"
        link, = [r for r in map(json.loads, links.read_text().splitlines())
                 if r["edge_csv_line"] == line]
        self.assertEqual(link["assertion_id"], compute_assertion_id("shadowdark", current))
        if self.root != ROOT:
            self.assertEqual(link["passage_id"], op["source_passage_id"])
            self.assertNotIn("semantic_warning", link)
            self.assertEqual(graph.to_graph_json(), json.loads(self.live.graph_json.read_bytes()))
            nodes = {n["id"]: n for n in graph.nodes}
            registry = {r.values["id"]: r.values for r in Registry.load(self.live.registry).rows}
            for nid, changes in self.doc["derived_effects"].items():
                for field, (_, expected) in changes.items():
                    value = registry[nid]["degree"] if field == "registry_degree" else nodes[nid][field]
                    self.assertEqual(int(value), expected)

    def test_projection_matches_all_dec_0114_acceptance_checks(self) -> None:
        row_change, mapping, summary = self.projection
        self.assertEqual(row_change.canonical_row, 876)
        self.assertEqual(row_change.kind, "assertion_replacement")
        self.assertTrue(row_change.touches_identity)
        self.assertEqual(sorted(row_change.changes), ["section", "target_id", "target_label"])
        self.assertEqual(
            mapping["retired_assertion_id"],
            "618f8238d8e1feb6b7e7e2265b13926e680f78d51c97a1e06a2013c8fe020fe6",
        )
        self.assertEqual(
            mapping["successor_assertion_id"],
            "2d6a3289d2be8f3bd41a75c77ae895b85c71258da449120727fbbfa74e6d4fce",
        )
        self.assertEqual(summary["graph_schema_version"], "1.3")
        self.assertEqual(summary["assertion_ids_unchanged"], 1808)
        self.assertEqual(summary["assertion_ids_retired"], 1)
        self.assertEqual(summary["assertion_ids_created"], 1)
        self.assertEqual(summary["nodes_total"], 737)
        self.assertEqual(summary["registry_total"], 1040)
        self.assertEqual(summary["focus_audit"]["core_focus_spells"], 24)
        self.assertEqual(summary["focus_audit"]["core_focus_edges"], 24)
        self.assertEqual(summary["links"]["SD"]["semantic_warnings"], 0)
        self.assertEqual(summary["links"]["SD"]["citation_defects"], 0)
        self.assertEqual(summary["links"]["SD"]["unresolved_edges"], 0)
        self.assertEqual(summary["cross_book_evidence"], 41)
        self.assertEqual(summary["shared_tier_queries"], 30)
        self.assertEqual(summary["invariant_findings"], 0)

    def test_rejects_before_image_drift(self) -> None:
        graph = CanonicalGraph.load(CanonicalPaths(self.root, "shadowdark"))
        registry = Registry.load(self.root / "rulesets/shadowdark/registries/nodes.csv")
        bad = copy.deepcopy(self.doc)
        bad["canonical_migration"]["assertion_replacements"][0]["before"]["section"] = "SPELLS"
        with self.assertRaisesRegex(ValueError, "drifted from before-image"):
            s114.validate_replacement_plan(bad, graph, registry, self.passages, self.root)

    def test_rejects_extra_field_change(self) -> None:
        graph = CanonicalGraph.load(CanonicalPaths(self.root, "shadowdark"))
        registry = Registry.load(self.root / "rulesets/shadowdark/registries/nodes.csv")
        bad = copy.deepcopy(self.doc)
        bad["canonical_migration"]["assertion_replacements"][0]["after"]["page"] = "71"
        with self.assertRaisesRegex(ValueError, "Expected exact field delta"):
            s114.validate_replacement_plan(bad, graph, registry, self.passages, self.root)

    def test_rejects_existing_successor_key(self) -> None:
        graph = CanonicalGraph.load(CanonicalPaths(self.root, "shadowdark"))
        registry = Registry.load(self.root / "rulesets/shadowdark/registries/nodes.csv")
        # Inject an existing copy of the successor row to verify collision fail-closed
        after = copy.deepcopy(self.doc["canonical_migration"]["assertion_replacements"][0]["after"])
        graph.edges.append(after)
        with self.assertRaisesRegex(ValueError, "already exists"):
            s114.validate_replacement_plan(self.doc, graph, registry, self.passages, self.root)

    def test_rejects_mismatched_assertion_id_pin(self) -> None:
        graph = CanonicalGraph.load(CanonicalPaths(self.root, "shadowdark"))
        registry = Registry.load(self.root / "rulesets/shadowdark/registries/nodes.csv")
        bad = copy.deepcopy(self.doc)
        bad["canonical_migration"]["assertion_replacements"][0]["successor_assertion_id"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "Successor assertion ID mismatch"):
            s114.validate_replacement_plan(bad, graph, registry, self.passages, self.root)

    def test_published_gup_reproduces_when_present(self) -> None:
        report_path = ROOT / "build/reports/GUP-MIG-DEC-2026-0114-r01.validation.json"
        if not report_path.exists():
            self.skipTest("GUP-MIG-DEC-2026-0114-r01 not yet published")
        s114.check_published(self.doc, self.pins, self.projection, self.root)


if __name__ == "__main__":
    unittest.main()
