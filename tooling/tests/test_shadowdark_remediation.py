"""Regression tests for the December Shadowdark remediation. No canonical writes."""
import csv
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
for path in ("common", "builder/src", "integrator/src"):
    sys.path.insert(0, str(ROOT / "tooling" / path))

from adnd1e_builder import duplicates, migration
from adnd1e_builder.rules_retrieval import RulesRetrievalEngine
from adnd1e_integrator import invariants, vocabulary
from adnd1e_integrator.canonical import CanonicalGraph
from adnd1e_integrator.integrate import Batch, _apply_update
from adnd1e_integrator.operations import EdgeUpdate
from shadowdark import preview_remediation, retrieval
from shadowdark.jsonl import link_edges

CANONICAL = ROOT / "rulesets/shadowdark/canonical"
SHARED = {
    "alter_self": 2, "augury": 2, "charm_person": 1, "dimension_door": 4,
    "divination": 4, "invisibility": 2, "polymorph": 4, "scrying": 5,
    "shapechange": 5, "speak_with_dead": 3,
}


class TestAssertionIdentity(unittest.TestCase):
    def test_standalone_retrieval_import(self):
        # A fresh isolated interpreter has no Builder or test bootstrap on sys.path.
        code = """
import importlib.util, sys
from pathlib import Path
root = Path.cwd() / 'tooling'
path = root / 'builder/src/adnd1e_builder/rules_retrieval.py'
spec = importlib.util.spec_from_file_location('standalone', path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
assert not module.RulesRetrievalEngine().loaded
assert sys.path.count(str(root / 'common')) == 1
"""
        subprocess.run([sys.executable, "-I", "-B", "-c", code], cwd=ROOT, check=True)

    @classmethod
    def setUpClass(cls):
        cls.store = duplicates.CanonicalEdges.load(CANONICAL / "edges_master.csv", "shadowdark")

    def test_all_keys_and_released_ids(self):
        keys = set()
        ids = {}
        for i, row in enumerate(self.store.rows, 2):
            key = link_edges.assertion_key(row)
            for fn in (duplicates.assertion_key, invariants.assertion_key):
                self.assertEqual(fn(row, "shadowdark"), key, i)
                self.assertEqual(fn(row), key, i)
            self.assertEqual(self.store.by_assertion[key], [i - 2])
            keys.add(key)
            ids[i] = link_edges.compute_assertion_id("shadowdark", row)
        self.assertEqual(len(keys), len(self.store.rows))
        self.assertEqual(len(set(ids.values())), len(keys))
        links = ROOT / "books/shadowdark/sd/jsonl/edge_passage_links.jsonl"
        published = {r["edge_csv_line"]: r["assertion_id"] for r in map(json.loads, links.read_text().splitlines())}
        self.assertEqual(published, {i: ids[i] for i, e in enumerate(self.store.rows, 2) if e["book"] == "SD"})

    def test_equivalence_direction_and_scope(self):
        row = dict(self.store.rows[0], condition=" Hero’s   turn (day) ", aspect="Start-time")
        rev = dict(row, source_id=row["target_id"], target_id=row["source_id"])
        same = dict(row, condition="hero's turn (day)", book="CS1", page="123", section="OTHER")
        for fn in (duplicates.assertion_key, invariants.assertion_key):
            key = fn(row, "shadowdark")
            self.assertEqual(key, fn(same, "shadowdark"))
            for other in (rev, dict(row, aspect="start time"), dict(row, condition="hero's turn (night)")):
                self.assertNotEqual(key, fn(other, "shadowdark"))
            self.assertEqual(fn(dict(row, edge_type="ALTERNATIVE_TO"), "shadowdark"),
                             fn(dict(rev, edge_type="ALTERNATIVE_TO"), "shadowdark"))
        self.assertEqual(link_edges.compute_assertion_id("shadowdark", row),
                         link_edges.compute_assertion_id("shadowdark", same))
        self.assertEqual(duplicates.assertion_key(row, "adnd1e")[3], "start time")
        self.assertEqual(invariants.assertion_key(row, "adnd1e")[3], "Start-time")

    def test_compiler_and_invariant_check_use_same_policy(self):
        a = dict(self.store.rows[0], aspect="test-case")
        b = dict(a, aspect="Test Case")
        vocab = vocabulary.load_vocabulary(ROOT, "shadowdark")
        with (CANONICAL / "nodes_master.csv").open() as f:
            nodes = list(csv.DictReader(f))
        for second, expected in ((b, False), (dict(a, aspect=" TEST-case "), True)):
            batch = duplicates.intra_patch_duplicates([dict(a, ref="a"), dict(second, ref="b")], "shadowdark")
            self.assertEqual(any(x["grade"] == "exact" for x in batch), expected)
            check = invariants.check([a, second], nodes, vocab.prefixes, set(), list(a), vocab)
            self.assertEqual(12 in check.by_invariant(), expected)

    def test_symmetric_migration_detects_reversed_collision(self):
        a = dict(self.store.rows[0], source_id="rule_old", edge_type="ALTERNATIVE_TO", target_id="rule_peer")
        b = dict(a, source_id="rule_peer", target_id="rule_new")
        store = duplicates.CanonicalEdges(path=self.store.path, rows=[a, b], ruleset_id="shadowdark")
        plan = migration.plan(store, [{"retired_id": "rule_old", "survivor_id": "rule_new"}])
        self.assertEqual([c.grade for c in plan.collisions], ["exact_duplicate"])


class TestSharedEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.edges, cls.records = retrieval.verified_snapshot()
        with (CANONICAL / "nodes_master.csv").open() as f:
            cls.labels = {n["id"]: n["label"] for n in csv.DictReader(f)}
        cls.passages = []
        for book in ("sd", "cs1"):
            path = ROOT / "books/shadowdark" / book / "jsonl/passages.jsonl"
            cls.passages.extend(map(json.loads, path.read_text().splitlines()))

    def test_disagreeing_support_is_rejected_in_either_order(self):
        rows = [r.copy() for r in self.records if r["source_node_id"] == "spell_augury"]
        next(r for r in rows if r["book"] == "CS1")["observed_tier"] = 3
        for records in (rows, rows[::-1]):
            with self.assertRaisesRegex(ValueError, "Conflicting supporting tiers"):
                retrieval.lookup_tier(records, "spell_augury", ["SD", "CS1"])
            self.assertEqual(retrieval.lookup_tier(records, "spell_augury", ["SD"])["tier"], 2)

    def test_published_core_evidence_matches_this_release(self):
        published = ROOT / "books/shadowdark/sd/jsonl"
        with tempfile.TemporaryDirectory() as tmp:
            links = Path(tmp) / "edge_passage_links.jsonl"
            report = Path(tmp) / "edge_link_report.json"
            link_edges.link_sd_edges(CANONICAL / "edges_master.csv", published / "passages.jsonl", links, report)
            for generated in (links, report):
                self.assertEqual(generated.read_bytes(), (published / generated.name).read_bytes())

    def test_thirty_tier_lookups_and_conflict_isolation(self):
        tier_records = [r for r in self.records if r["edge_type"] == "CLASSIFIED_AS"]
        self.assertEqual({r["source_node_id"] for r in tier_records}, {"spell_" + name for name in SHARED})
        for name, expected in SHARED.items():
            node = "spell_" + name
            ids = set()
            for books in ({"SD"}, {"CS1"}, {"SD", "CS1"}):
                with self.subTest(spell=name, books=books):
                    answer = retrieval.lookup_tier(self.records, node, books)
                    self.assertEqual(answer["tier"], expected)
                    ids.add(answer["assertion_id"])
                    self.assertEqual({p["book"] for p in answer["support"]}, books)
                    classes = {p["list_class_id"] for p in answer["support"] if p["list_class_id"]}
                    self.assertEqual("class_witch" in classes, "CS1" in books)
                    if books == {"CS1"}:
                        self.assertEqual(classes, {"class_witch"})
                    if name == "speak_with_dead" and "SD" in books:
                        self.assertTrue({"class_priest", "class_wizard"} <= classes)
                    self.assertEqual(answer["conflicts"], [])
                    for p in answer["support"] + answer["conflicts"]:
                        self.assertIn(p["book"], books)
                        self.assertEqual(p["is_optional"], p["book"] == "CS1")
            self.assertEqual(len(ids), 1)
            self.assertEqual(sum(r["primary"] for r in tier_records if r["source_node_id"] == node), 1)
        self.assertIsNone(retrieval.lookup_tier(self.records, "spell_scrying", ["CS2"]))
        with self.assertRaises(ValueError):
            retrieval.lookup_tier(self.records, "spell_scrying", ["RC"])

    def test_evidence_is_order_independent_and_rejects_missing_support(self):
        include_dur = retrieval.has_integrated_shared_duration()
        projected = retrieval.build_evidence(
            reversed(self.edges), self.labels, reversed(self.passages),
            include_shared_duration=include_dur,
        )
        self.assertEqual(projected, [{k: v for k, v in r.items() if k not in {"snapshot_sha256", "schema_version"}}
                                     for r in self.records])
        incomplete = [p for p in self.passages if p["passage_id"] != "shadowdark:CS1:magic:witch-spell-list:tier-1"]
        with self.assertRaisesRegex(ValueError, "identities disagree"):
            retrieval.build_evidence(self.edges, self.labels, incomplete)
        row = next(e for e in self.edges if e["source_id"] == "spell_augury" and e["aspect"] == "spell tier")
        with self.assertRaisesRegex(ValueError, "exactly one tier"):
            retrieval.build_evidence([*self.edges, row], self.labels, self.passages)
        wrong = dict(row, target_id="class_witch", aspect="casting class", book="SD")
        with self.assertRaisesRegex(ValueError, "Class membership"):
            retrieval.build_evidence([*self.edges, wrong], self.labels, self.passages)

    def test_review_candidates_preserve_identity_and_secondary_support(self):
        path = CANONICAL / "edges_master.csv"
        before = path.read_bytes()
        if hashlib.sha256(before).hexdigest() != preview_remediation.BASELINE:
            self.skipTest("Review snapshot superseded")
        result = preview_remediation.preview()
        self.assertEqual(path.read_bytes(), before)
        saved = ROOT / "reports/SHADOWDARK_REMEDIATION_PREVIEW.json"
        self.assertEqual(saved.read_text(), json.dumps(result, indent=2, ensure_ascii=False) + "\n")
        split = result["table_split_proposal"]
        self.assertEqual(len(split["tables"]), 10)
        self.assertEqual(len(split["assertion_redirects"]), 24)
        for redirect in split["assertion_redirects"]:
            self.assertNotEqual(redirect["old_assertion_id"], redirect["new_assertion_id"])
        self.assertEqual(result["invariants_before"], {19: 5})
        self.assertFalse(result["invariants_projected"])
        self.assertEqual(len(result["changes"]), 11)
        # Exercise the Integrator's compare-and-swap on a disposable in-memory graph.
        graph = CanonicalGraph([dict(row) for row in self.edges], [])
        rows = graph.edges
        keys = {invariants.assertion_key(row, "shadowdark"): i for i, row in enumerate(rows, 2)}
        initial = keys.copy()
        batch = Batch("test", [], {})
        fixture = SimpleNamespace(
            bundle=SimpleNamespace(bundle_id="test", packet_id=None, gup_id=None, review_id=None),
            rows=[c["after"] for c in result["changes"]],
        )
        for csv_row, change in enumerate(result["changes"], 1):
            i = change["line"] - 2
            self.assertEqual(rows[i], change["before"])
            self.assertEqual(link_edges.assertion_key(rows[i]), link_edges.assertion_key(change["after"]))
            fields = {k: {"canonical": rows[i][k], "patch": v}
                      for k, v in change["after"].items() if rows[i][k] != v}
            update = EdgeUpdate(csv_row, change["finding"], change["line"], fields)
            _apply_update(graph, fixture, update, keys, batch, "test", "shadowdark")
            self.assertEqual(rows[i], change["after"])
        self.assertEqual(len(batch.updated), 11)
        self.assertEqual(keys, initial)
        # Run the same Reviewer check on the Integrator's projected rows.
        with patch.object(sys, "path", [str(ROOT / "tooling/reviewer/tests"), *sys.path]):
            from test_remediation_regressions import TestRulesGraphRemediation
        review = TestRulesGraphRemediation()
        review.graph = dict(json.loads((CANONICAL / "graph.json").read_text()), edges=rows)
        review.test_sd_013_overrides_resolve_targets_and_basis()
        for change in result["changes"]:
            if change["finding"] == "D01":
                self.assertEqual(change["after"], dict(change["before"], general_rule_id=""))
        records = retrieval.build_evidence(rows, self.labels, self.passages)
        self.assertEqual([r["book"] for r in records if r["primary"]], ["SD"] * 10)
        for name, expected in SHARED.items():
            for scope in (["SD"], ["CS1"], ["SD", "CS1"]):
                answer = retrieval.lookup_tier(records, "spell_" + name, scope)
                self.assertEqual(answer["tier"], expected)
                self.assertEqual({r["book"] for r in answer["support"]}, set(scope))

    def test_invalid_evidence_and_failed_rebuild(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "out.jsonl"
            path.write_text(retrieval._serialize(self.records[:-1]))
            with self.assertRaisesRegex(ValueError, "invalid assertion evidence"):
                retrieval.verified_snapshot(path)
            path.write_text("previous output")
            with patch.object(retrieval, "EVIDENCE", path), patch.object(
                retrieval.validate_passages, "validate_jsonl", return_value=["bad source"]
            ), self.assertRaises(SystemExit), patch("sys.stderr"):
                retrieval.main(["build"])
            self.assertEqual(path.read_text(), "previous output")

    def test_engine_refuses_foreign_or_stale_graph_and_missing_evidence(self):
        engine = RulesRetrievalEngine()
        tier = engine.query_shadowdark_shared_tier
        paths = engine.query_shadowdark_table_paths
        self.assertTrue(tier("spell_shapechange", ["SD"])["unavailable_evidence"])
        with tempfile.TemporaryDirectory() as tmp:
            foreign = Path(tmp) / "graph.json"
            foreign.write_bytes((CANONICAL / "graph.json").read_bytes())
            engine.load_graph(str(foreign))
            self.assertTrue(paths("rule_sea_travel", ["CS3"])["unavailable_evidence"])
        engine.load_graph(str(CANONICAL / "graph.json"))
        answer = tier("spell_shapechange", ["CS1"])
        self.assertFalse(answer["unavailable_evidence"])
        self.assertEqual(answer["tier"], 5)
        self.assertEqual(answer["conflicts"], [])
        self.assertEqual({c["book"] for c in answer["citations"]}, {"CS1"})
        expected_sea_wind = 7 if any(e["source_id"] == "tbl_wind" and e["target_id"] == "rule_sinking" for e in self.edges) else 6
        self.assertEqual(len(paths("rule_sea_travel", ["CS2", "CS3"])["paths"]), expected_sea_wind)
        with patch.object(retrieval, "verified_snapshot", side_effect=ValueError("stale evidence")):
            self.assertTrue(tier("spell_augury", ["SD"])["unavailable_evidence"])
        engine.edges.pop()
        self.assertTrue(paths("rule_sea_travel", ["CS3"])["unavailable_evidence"])

    def test_sea_and_desert_do_not_share_wind_outcomes(self):
        sea_expected = 7 if any(e["source_id"] == "tbl_wind" and e["target_id"] == "rule_sinking" for e in self.edges) else 6
        for start, book, expected in (("rule_sea_travel", "CS3", sea_expected), ("rule_travel_in_the_sands", "CS2", 4)):
            paths = [(a, b) for a, b in retrieval.table_paths(self.edges, start, retrieval.BOOKS)
                     if a["target_id"] == "tbl_wind"]
            self.assertEqual(len(paths), expected)
            self.assertTrue(all(a["book"] == b["book"] == book for a, b in paths))
            self.assertFalse(list(retrieval.table_paths(self.edges, start, ["SD"])))

    def test_gambling_cannot_award_pit_fight_bonuses(self):
        def carousing(start, scope):
            return {a["target_id"] for a, b in retrieval.table_paths(self.edges, start, scope)
                    if b["target_id"] == "rule_carousing"}
        # Prove the negative case has real input edges for all four tables.
        stakes = {"tbl_" + level + "_stakes" for level in ("low", "mid", "high", "epic")}
        self.assertEqual({e["target_id"] for e in self.edges if e["source_id"] == "rule_wizards_and_thieves"
                          and e["target_id"] in stakes}, stakes)
        self.assertFalse(carousing("rule_wizards_and_thieves", retrieval.BOOKS))
        self.assertEqual(carousing("tbl_pit_fight_stakes", retrieval.BOOKS), stakes)
        self.assertFalse(carousing("tbl_pit_fight_stakes", ["SD"]))
