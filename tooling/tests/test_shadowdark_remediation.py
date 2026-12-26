"""Regression tests for the December Shadowdark remediation. No canonical writes."""
import csv
import hashlib
import itertools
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
    def test_bout_registry_deltas_preserve_historical_offsets(self):
        from adnd1e_builder import shadowdark_0123 as bouts
        paths = bouts.CanonicalPaths(ROOT, "shadowdark")
        graph = CanonicalGraph.load(paths)
        if len(graph.edges) != 1950:
            self.skipTest("Bounded projection requires INT-20261222-002")
        registry = bouts.Registry.load(paths.registry)
        rows = [e["row"] for e in bouts.decision()["canonical_migration"]["additions"]]
        original = [r.values.copy() for r in registry.rows]
        changes = bouts.append(graph, registry, rows)
        for before, rec in zip(original, registry.rows, strict=True):
            delta = sum(e[k] == before["id"] for e in rows for k in ("source_id", "target_id"))
            if delta:
                before["degree"] = str(int(before["degree"]) + delta)
            self.assertEqual(before, rec.values)
        armor = changes["item_armor"]
        self.assertEqual((armor["registry_before"], armor["registry_after"]), (14, 15))
        self.assertEqual((armor["before"]["degree"], armor["after"]["degree"]), ("29", "30"))

    def test_bout_alternatives_and_isolation(self):
        from adnd1e_builder import shadowdark_0123 as bouts
        records = bouts.decision()["canonical_migration"]["additions"]
        expected = {e["assertion_id"]: e["row"] for e in records}
        live = {bouts.aid(e): e for e in self.edges}
        xp_award, = [e for e in self.edges if e["source_id"] == "rule_awarding_xp"
                     and e["target_id"] == "exp_xp" and e["aspect"] == "treasure award"]
        self.assertIn(len(expected.keys() & live.keys()), (0, 17))
        if not expected.keys() & live.keys():
            # Project with regenerated citations and all 15 scoped retrieval checks.
            projection = bouts.project()
            self.assertEqual(len(projection[-1]["expected_removal_tests"]), 17)
            edges = [*self.edges, *projection[1]]
        else:
            edges = self.edges
            links, passages = [], []
            for code in retrieval.BOOKS:
                folder = ROOT / "books/shadowdark" / code.lower() / "jsonl"
                links.extend(map(json.loads, (folder / "edge_passage_links.jsonl").read_text().splitlines()))
                passages.extend(map(json.loads, (folder / "passages.jsonl").read_text().splitlines()))
            # Check retrieval directly so row deletions cannot shift the historical XP locator.
            for size in range(1, 5):
                for combo in itertools.combinations(retrieval.BOOKS, size):
                    seen = set()
                    for node in ("rule_pit_fighting", "tbl_pit_fight_twist", "rule_awarding_xp"):
                        result = retrieval.scoped_node_evidence(
                            edges, links, self.records, passages, node, combo, require_shared_duration_evidence=True)
                        self.assertTrue(all(item["book"] in combo for item in result["items"]))
                        seen.update(result["assertions"])
                    self.assertEqual(seen & expected.keys(), set(expected) if "CS2" in combo else set())
                    self.assertEqual(bouts.aid(xp_award) in seen, "SD" in combo)
        actual = {bouts.aid(e): e for e in edges}
        self.assertEqual({k: actual[k] for k in expected}, expected)
        twist = "tbl_pit_fight_twist"
        self.assertEqual([e["aspect"] for e in edges if e["source_id"] == twist
                          and e["target_id"] == "rule_pit_fighting"],
                         ["spell use", "attendee boon", "attendee item", "attendee spell"]
                         + (["surprise revelation"] if "rule_setting_up_a_bout" in self.labels else []))
        self.assertFalse(any(e["target_id"] == "spell_spell" for e in edges))
        self.assertIn("one level", records[13]["source_text"])
        for size in range(1, 5):
            for combo in itertools.combinations(retrieval.BOOKS, size):
                def dependencies(rows):
                    return {(r["source_id"], r["edge_type"], r["target_id"], r["aspect"], r["condition"])
                            for r in rows if r["book"] in combo}
                active = dependencies(edges)
                alternatives = dependencies(expected.values())
                self.assertEqual(len(alternatives), 17 if "CS2" in combo else 0)
                for row in expected.values():
                    remaining = dependencies(e for e in edges if e != row)
                    self.assertEqual(active - remaining, dependencies([row]))
                    self.assertEqual(remaining & alternatives, alternatives - dependencies([row]))
                xp = dependencies([records[6]["row"], xp_award])
                self.assertEqual(len(active & xp) == 2, {"CS2", "SD"} <= set(combo))

    @classmethod
    def setUpClass(cls):
        cls.edges, cls.records = retrieval.verified_snapshot()
        with (CANONICAL / "nodes_master.csv").open() as f:
            cls.labels = {n["id"]: n["label"] for n in csv.DictReader(f)}
        cls.passages = []
        books = ("sd", "cs1", "cs3") if retrieval.has_integrated_supplement_spell_lists() else ("sd", "cs1")
        if retrieval.has_supplement_support(cls.edges):
            books = ("sd", "cs1", "cs2", "cs3")
        for book in books:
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
        tier_records = [
            r for r in self.records
            if r["edge_type"] == "CLASSIFIED_AS" and r["target_node_id"].startswith("rule_spell_tier_")
        ]
        if retrieval.has_integrated_supplement_spell_lists():
            self.assertTrue({"spell_" + name for name in SHARED} <= {r["source_node_id"] for r in tier_records})
        else:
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

    def test_supplement_witness_integrity(self):
        from adnd1e_integrator.release_0111 import IntegrationError
        from adnd1e_integrator.release_focus_0116 import check_coverage
        if not retrieval.has_supplement_support(self.edges):
            self.skipTest("Before DEC-2026-0173")
        graph = SimpleNamespace(edges=self.edges)
        positions = [i for i, row in enumerate(self.records) if retrieval._is_supplement_support(row)]
        self.assertEqual(len(positions), 14)
        self.assertEqual({self.records[i]["book"] for i in positions}, {"CS2", "CS3"})
        i, j = positions[0], positions[-1]
        for bad in (self.records[:i] + self.records[i+1:],
                    self.records[:i] + [self.records[j]] + self.records[i+1:]):
            with self.assertRaisesRegex(IntegrationError, "Changed supplement support evidence"):
                check_coverage(ROOT, graph, bad)

    def _oar_path_count(self):
        active = retrieval.has_supplement_support(self.edges)
        actual = [(a["source_id"], b["source_id"], b["edge_type"], b["target_id"],
                   b["condition"], a["book"], b["book"], b["page"], b["section"])
                  for a, b in self._plain_two_hop_table_paths(self.edges, "rule_sea_travel", retrieval.BOOKS)
                  if b["aspect"] == "weather option"]
        expected = [("rule_sea_travel", "tbl_sea_wind", "FEEDS_INTO", "rule_boats",
                     "oars in any weather", "CS3", "CS3", "21", "PROPERTIES")]
        self.assertEqual(actual, expected if active else [])
        return int(active)

    def test_focus_rejects_missing_or_substituted_core_support(self):
        from adnd1e_integrator.release_0111 import IntegrationError
        from adnd1e_integrator.release_focus_0116 import check_coverage
        if not retrieval.has_core_support(self.edges):
            self.skipTest("Before DEC-2026-0169")
        graph = SimpleNamespace(edges=self.edges)
        i = next(i for i, row in enumerate(self.records) if retrieval._is_core_support(row))
        for bad in (self.records[:i] + self.records[i+1:],
                    self.records[:i] + [self.records[i+1]] + self.records[i+1:]):
            with self.assertRaisesRegex(IntegrationError, "Changed Core support evidence"):
                check_coverage(ROOT, graph, bad)

    def test_evidence_is_order_independent_and_rejects_missing_support(self):
        include_dur = retrieval.has_integrated_shared_duration()
        include_supp = retrieval.has_integrated_supplement_spell_lists()
        projected = retrieval.build_evidence(
            reversed(self.edges), self.labels, reversed(self.passages),
            include_shared_duration=include_dur,
            include_supplement_spell_lists=include_supp,
        )
        if retrieval.has_core_support(self.edges):
            # The additional witnesses use pinned CSV lines, so preserve edge order here.
            core = list(retrieval._core_support(self.edges, reversed(self.passages)))
            self.assertEqual(len(core), 56)
            projected.extend(core)
        if retrieval.has_supplement_support(self.edges):
            supplement = list(retrieval._supplement_support(self.edges, reversed(self.passages)))
            self.assertEqual(len(supplement), 14)
            projected.extend(supplement)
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
        expected_sea_wind = (
            7
            if any(
                e["source_id"] in {"tbl_wind", "tbl_sea_wind"} and e["target_id"] == "rule_sinking"
                for e in self.edges
            )
            else 6
        )
        self.assertEqual(len(paths("rule_sea_travel", ["CS2", "CS3"])["paths"]), expected_sea_wind + self._oar_path_count())
        with patch.object(retrieval, "verified_snapshot", side_effect=ValueError("stale evidence")):
            self.assertTrue(tier("spell_augury", ["SD"])["unavailable_evidence"])
        engine.edges.pop()
        self.assertTrue(paths("rule_sea_travel", ["CS3"])["unavailable_evidence"])

    @staticmethod
    def _plain_two_hop_table_paths(edges, start, books):
        enabled = set(books)
        scoped = [e for e in edges if e["book"] in enabled]
        return [
            (a, b)
            for a in scoped
            if a["source_id"] == start and a["target_id"].startswith("tbl_")
            for b in scoped
            if b["source_id"] == a["target_id"]
        ]

    @staticmethod
    def _project_split_edges(edges):
        mapping = {
            ("tbl_wind", "CS2"): ("tbl_desert_wind", "Desert Wind Table"),
            ("tbl_wind", "CS3"): ("tbl_sea_wind", "Sea Wind Table"),
            ("tbl_low_stakes", "SD"): ("tbl_gambling_low_stakes", "Gambling Low Stakes Table"),
            ("tbl_mid_stakes", "SD"): ("tbl_gambling_mid_stakes", "Gambling Mid Stakes Table"),
            ("tbl_high_stakes", "SD"): ("tbl_gambling_high_stakes", "Gambling High Stakes Table"),
            ("tbl_epic_stakes", "SD"): ("tbl_gambling_epic_stakes", "Gambling Epic Stakes Table"),
            ("tbl_low_stakes", "CS2"): ("tbl_pit_fight_low_stakes", "Pit Fight Low Stakes Table"),
            ("tbl_mid_stakes", "CS2"): ("tbl_pit_fight_mid_stakes", "Pit Fight Mid Stakes Table"),
            ("tbl_high_stakes", "CS2"): ("tbl_pit_fight_high_stakes", "Pit Fight High Stakes Table"),
            ("tbl_epic_stakes", "CS2"): ("tbl_pit_fight_epic_stakes", "Pit Fight Epic Stakes Table"),
        }
        projected = []
        for edge in edges:
            row = dict(edge)
            for id_col, lbl_col in (("source_id", "source_label"), ("target_id", "target_label")):
                key = (row[id_col], row["book"])
                if key in mapping:
                    row[id_col], row[lbl_col] = mapping[key]
            projected.append(row)
        return projected

    def test_sea_and_desert_do_not_share_wind_outcomes(self):
        post_split = "tbl_sea_wind" in self.labels
        sea_expected = (
            7
            if any(
                e["source_id"] in {"tbl_wind", "tbl_sea_wind"} and e["target_id"] == "rule_sinking"
                for e in self.edges
            )
            else 6
        )
        sea_expected += self._oar_path_count()
        if post_split:
            self.assertTrue(retrieval.RETIRED_TABLE_IDS.isdisjoint(self.labels))
            self.assertTrue(retrieval.SPLIT_TABLE_IDS <= set(self.labels))
            with (ROOT / "rulesets/shadowdark/registries/nodes.csv").open() as f:
                reg_ids = {r["id"] for r in csv.DictReader(f)}
            self.assertTrue(retrieval.RETIRED_TABLE_IDS.isdisjoint(reg_ids))
            self.assertTrue(retrieval.SPLIT_TABLE_IDS <= reg_ids)
            for start, via_id, book, expected in (
                ("rule_sea_travel", "tbl_sea_wind", "CS3", sea_expected),
                ("rule_travel_in_the_sands", "tbl_desert_wind", "CS2", 4),
            ):
                plain = [(a, b) for a, b in self._plain_two_hop_table_paths(self.edges, start, retrieval.BOOKS)
                         if a["target_id"] == via_id]
                api = [(a, b) for a, b in retrieval.table_paths(self.edges, start, retrieval.BOOKS)
                       if a["target_id"] == via_id]
                self.assertEqual(plain, api)
                self.assertEqual(len(plain), expected)
                self.assertTrue(all(a["book"] == b["book"] == book for a, b in plain))
                self.assertFalse(list(retrieval.table_paths(self.edges, start, ["SD"])))
            temp = [(a, b) for a, b in self._plain_two_hop_table_paths(self.edges, "rule_travel_in_the_sands", retrieval.BOOKS)
                    if a["target_id"] == "tbl_temperature"]
            self.assertEqual(len(temp), 3)
            self.assertTrue(all(a["book"] == b["book"] == "CS2" for a, b in temp))
        else:
            for start, book, expected in (("rule_sea_travel", "CS3", sea_expected), ("rule_travel_in_the_sands", "CS2", 4)):
                paths = [(a, b) for a, b in retrieval.table_paths(self.edges, start, retrieval.BOOKS)
                         if a["target_id"] == "tbl_wind"]
                self.assertEqual(len(paths), expected)
                self.assertTrue(all(a["book"] == b["book"] == book for a, b in paths))
                self.assertFalse(list(retrieval.table_paths(self.edges, start, ["SD"])))

    def test_gambling_cannot_award_pit_fight_bonuses(self):
        post_split = "tbl_gambling_low_stakes" in self.labels
        def carousing(start, scope):
            return {a["target_id"] for a, b in retrieval.table_paths(self.edges, start, scope)
                    if b["target_id"] == "rule_carousing"}
        if post_split:
            gambling = {f"tbl_gambling_{level}_stakes" for level in ("low", "mid", "high", "epic")}
            pit_fight = {f"tbl_pit_fight_{level}_stakes" for level in ("low", "mid", "high", "epic")}
            self.assertEqual(
                {e["target_id"] for e in self.edges if e["source_id"] == "rule_wizards_and_thieves"
                 and e["target_id"] in gambling},
                gambling,
            )
            self.assertFalse(carousing("rule_wizards_and_thieves", retrieval.BOOKS))
            self.assertFalse(self._plain_two_hop_table_paths(self.edges, "rule_wizards_and_thieves", retrieval.BOOKS))
            self.assertEqual(carousing("tbl_pit_fight_stakes", retrieval.BOOKS), pit_fight)
            self.assertEqual(
                {a["target_id"] for a, b in self._plain_two_hop_table_paths(self.edges, "tbl_pit_fight_stakes", retrieval.BOOKS)
                 if b["target_id"] == "rule_carousing"},
                pit_fight,
            )
            self.assertFalse(carousing("tbl_pit_fight_stakes", ["SD"]))
        else:
            # Prove the negative case has real input edges for all four tables.
            stakes = {"tbl_" + level + "_stakes" for level in ("low", "mid", "high", "epic")}
            self.assertEqual({e["target_id"] for e in self.edges if e["source_id"] == "rule_wizards_and_thieves"
                              and e["target_id"] in stakes}, stakes)
            self.assertFalse(carousing("rule_wizards_and_thieves", retrieval.BOOKS))
            self.assertEqual(carousing("tbl_pit_fight_stakes", retrieval.BOOKS), stakes)
            self.assertFalse(carousing("tbl_pit_fight_stakes", ["SD"]))

    def test_post_split_table_isolation_and_fail_closed_guards(self):
        post_edges = self.edges if "tbl_sea_wind" in self.labels else self._project_split_edges(self.edges)
        post_endpoints = {e[k] for e in post_edges for k in ("source_id", "target_id")}
        self.assertTrue(retrieval.RETIRED_TABLE_IDS.isdisjoint(post_endpoints))
        self.assertTrue(retrieval.SPLIT_TABLE_IDS <= post_endpoints)
        self.assertEqual(retrieval.validate_table_split_state(post_edges, require_post_split=True), "post_split")

        # Direct unweighted 2-hop joins match retrieval.table_paths() without any homonym filter.
        sea_plain = self._plain_two_hop_table_paths(post_edges, "rule_sea_travel", retrieval.BOOKS)
        sea_api = list(retrieval.table_paths(post_edges, "rule_sea_travel", retrieval.BOOKS))
        self.assertEqual(sea_plain, sea_api)
        self.assertEqual(len([p for p in sea_plain if p[0]["target_id"] == "tbl_sea_wind"]), 7 + self._oar_path_count())
        self.assertTrue(all(a["book"] == b["book"] == "CS3" for a, b in sea_plain))
        self.assertFalse(any("sandstorm" in b["condition"].lower() for _, b in sea_plain))

        desert_plain = self._plain_two_hop_table_paths(post_edges, "rule_travel_in_the_sands", retrieval.BOOKS)
        desert_api = list(retrieval.table_paths(post_edges, "rule_travel_in_the_sands", retrieval.BOOKS))
        self.assertEqual(desert_plain, desert_api)
        self.assertEqual(len([p for p in desert_plain if p[0]["target_id"] == "tbl_desert_wind"]), 4)
        self.assertEqual(len([p for p in desert_plain if p[0]["target_id"] == "tbl_temperature"]), 3)
        self.assertTrue(all(a["book"] == b["book"] == "CS2" for a, b in desert_plain))
        self.assertFalse(any("tempest" in b["condition"].lower() for _, b in desert_plain))

        self.assertEqual(self._plain_two_hop_table_paths(post_edges, "rule_wizards_and_thieves", retrieval.BOOKS), [])
        self.assertEqual(list(retrieval.table_paths(post_edges, "rule_wizards_and_thieves", retrieval.BOOKS)), [])

        pit_plain = self._plain_two_hop_table_paths(post_edges, "tbl_pit_fight_stakes", retrieval.BOOKS)
        pit_api = list(retrieval.table_paths(post_edges, "tbl_pit_fight_stakes", retrieval.BOOKS))
        self.assertEqual(pit_plain, pit_api)
        self.assertEqual(
            {a["target_id"] for a, b in pit_plain if b["target_id"] == "rule_carousing"},
            {f"tbl_pit_fight_{level}_stakes" for level in ("low", "mid", "high", "epic")},
        )

        # Reject unqualified retired table lookups on a post-split graph (never guess a successor).
        for retired_id in sorted(retrieval.RETIRED_TABLE_IDS):
            with self.assertRaisesRegex(ValueError, "Retired ambiguous table ID"):
                retrieval.table_paths(post_edges, retired_id, retrieval.BOOKS)

        # Reject isolated retired table ID even when absent from edges.
        with self.assertRaisesRegex(ValueError, "Mixed pre-split and post-split"):
            retrieval.validate_table_split_state(post_edges, post_endpoints | {"tbl_wind"}, require_post_split=True)

        # Reject mixed state (single restored old row alongside split IDs).
        mixed = [dict(e) for e in post_edges]
        for row in mixed:
            if row["source_id"] == "tbl_sea_wind" and row["target_id"] == "rule_sinking":
                row["source_id"] = "tbl_wind"
                row["source_label"] = "Wind Table"
                break
        with self.assertRaisesRegex(ValueError, "Mixed pre-split and post-split"):
            retrieval.table_paths(mixed, "rule_sea_travel", retrieval.BOOKS)

        # Reject partial split (missing one of the 10 split IDs).
        partial = [e for e in post_edges if "tbl_desert_wind" not in (e["source_id"], e["target_id"])]
        with self.assertRaisesRegex(ValueError, "Incomplete post-split table set"):
            retrieval.table_paths(partial, "rule_sea_travel", retrieval.BOOKS)

        # Reject wrong-book endpoint on a split table (desert wind edge in CS3, or gambling stakes edge in CS2).
        wrong_book = [dict(e) for e in post_edges]
        for row in wrong_book:
            if row["target_id"] == "tbl_desert_wind":
                row["book"] = "CS3"
                break
        with self.assertRaisesRegex(ValueError, "Wrong book context for split table"):
            retrieval.table_paths(wrong_book, "rule_travel_in_the_sands", retrieval.BOOKS)

        cross_activity = [dict(e) for e in post_edges]
        for row in cross_activity:
            if row["target_id"] == "tbl_gambling_low_stakes":
                row["book"] = "CS2"
                break
        with self.assertRaisesRegex(ValueError, "Wrong book context for split table"):
            retrieval.table_paths(cross_activity, "rule_wizards_and_thieves", retrieval.BOOKS)

    @staticmethod
    def _dec_0122_reward_rows():
        return [
            {
                "source_id": "tbl_pit_fight_low_stakes",
                "source_label": "Pit Fight Low Stakes Table",
                "edge_type": "RESOLVED_BY",
                "target_id": "tbl_treasure_0_3",
                "target_label": "Treasure 0-3 Table",
                "aspect": "treasure reward",
                "condition": "when won",
                "polarity": "governs",
                "polarity_basis": "derived",
                "book": "CS2",
                "page": "21",
                "section": "LOW STAKES TABLE",
                "evidence": "explicit_rule",
                "pass": "1",
                "status": "optional",
                "supersession_basis": "",
                "general_rule_id": "",
                "review_flag": "",
            },
            {
                "source_id": "tbl_pit_fight_mid_stakes",
                "source_label": "Pit Fight Mid Stakes Table",
                "edge_type": "RESOLVED_BY",
                "target_id": "tbl_treasure_4_6",
                "target_label": "Treasure 4-6 Table",
                "aspect": "treasure reward",
                "condition": "when won",
                "polarity": "governs",
                "polarity_basis": "derived",
                "book": "CS2",
                "page": "21",
                "section": "MID STAKES TABLE",
                "evidence": "explicit_rule",
                "pass": "1",
                "status": "optional",
                "supersession_basis": "",
                "general_rule_id": "",
                "review_flag": "",
            },
            {
                "source_id": "tbl_pit_fight_high_stakes",
                "source_label": "Pit Fight High Stakes Table",
                "edge_type": "RESOLVED_BY",
                "target_id": "tbl_treasure_7_9",
                "target_label": "Treasure 7-9 Table",
                "aspect": "treasure reward",
                "condition": "when won",
                "polarity": "governs",
                "polarity_basis": "derived",
                "book": "CS2",
                "page": "21",
                "section": "HIGH STAKES TABLE",
                "evidence": "explicit_rule",
                "pass": "1",
                "status": "optional",
                "supersession_basis": "",
                "general_rule_id": "",
                "review_flag": "",
            },
            {
                "source_id": "tbl_pit_fight_epic_stakes",
                "source_label": "Pit Fight Epic Stakes Table",
                "edge_type": "RESOLVED_BY",
                "target_id": "tbl_treasure_10_plus",
                "target_label": "Treasure 10+ Table",
                "aspect": "treasure reward",
                "condition": "when won",
                "polarity": "governs",
                "polarity_basis": "derived",
                "book": "CS2",
                "page": "21",
                "section": "EPIC STAKES TABLE",
                "evidence": "explicit_rule",
                "pass": "1",
                "status": "optional",
                "supersession_basis": "",
                "general_rule_id": "",
                "review_flag": "",
            },
            {
                "source_id": "tbl_pit_fight_epic_stakes",
                "source_label": "Pit Fight Epic Stakes Table",
                "edge_type": "TRIGGERS",
                "target_id": "spell_wish",
                "target_label": "Wish",
                "aspect": "wish reward",
                "condition": "when won",
                "polarity": "enables",
                "polarity_basis": "read",
                "book": "CS2",
                "page": "21",
                "section": "EPIC STAKES TABLE",
                "evidence": "explicit_rule",
                "pass": "1",
                "status": "optional",
                "supersession_basis": "",
                "general_rule_id": "",
                "review_flag": "",
            },
        ]

    def test_pit_fight_reward_paths_book_isolation_and_individual_removals(self):
        post_split_edges = self.edges if "tbl_sea_wind" in self.labels else self._project_split_edges(self.edges)
        reward_rows = self._dec_0122_reward_rows()
        reward_ids = {link_edges.compute_assertion_id("shadowdark", r) for r in reward_rows}
        live_ids = {link_edges.compute_assertion_id("shadowdark", e) for e in post_split_edges}
        has_0122 = reward_ids <= live_ids
        if not has_0122:
            # On live INT-20261222-001 (pre-DEC-2026-0122), none of the 5 reward additions are live yet.
            self.assertTrue(reward_ids.isdisjoint(live_ids))
            self.assertEqual(len(self._plain_two_hop_table_paths(post_split_edges, "tbl_pit_fight_stakes", retrieval.BOOKS)), 4)
            post_0122_edges = [*post_split_edges, *reward_rows]
        else:
            post_0122_edges = list(post_split_edges)

        self.assertEqual(retrieval.validate_table_split_state(post_0122_edges, require_post_split=True), "post_split")

        expected_carouse = {
            (f"tbl_pit_fight_{lvl}_stakes", "MODIFIES", "rule_carousing")
            for lvl in ("low", "mid", "high", "epic")
        }
        expected_rewards = {
            ("tbl_pit_fight_low_stakes", "RESOLVED_BY", "tbl_treasure_0_3"),
            ("tbl_pit_fight_mid_stakes", "RESOLVED_BY", "tbl_treasure_4_6"),
            ("tbl_pit_fight_high_stakes", "RESOLVED_BY", "tbl_treasure_7_9"),
            ("tbl_pit_fight_epic_stakes", "RESOLVED_BY", "tbl_treasure_10_plus"),
            ("tbl_pit_fight_epic_stakes", "TRIGGERS", "spell_wish"),
        }
        expected_all = expected_carouse | expected_rewards

        if "rule_setting_up_a_bout" in self.labels:
            expected_all |= {("tbl_pit_fight_low_stakes", "FEEDS_INTO", target)
                             for target in ("item_coin", "rule_pit_fighting")}

        # All expected pit-fight paths when CS2 enabled, 0 when CS2 disabled,
        # and 0 gambling paths from rule_wizards_and_thieves across all 15 sets.
        combo_count = 0
        cs2_enabled_count = 0
        cs2_disabled_count = 0
        for size in range(1, len(retrieval.BOOKS) + 1):
            for combo in itertools.combinations(retrieval.BOOKS, size):
                combo_count += 1
                self.assertEqual(
                    self._plain_two_hop_table_paths(post_0122_edges, "rule_wizards_and_thieves", combo),
                    [],
                )
                self.assertEqual(
                    list(retrieval.table_paths(post_0122_edges, "rule_wizards_and_thieves", combo)),
                    [],
                )
                plain = self._plain_two_hop_table_paths(post_0122_edges, "tbl_pit_fight_stakes", combo)
                api = list(retrieval.table_paths(post_0122_edges, "tbl_pit_fight_stakes", combo))
                self.assertEqual(plain, api)
                observed = {(a["target_id"], b["edge_type"], b["target_id"]) for a, b in plain}
                if "CS2" in combo:
                    cs2_enabled_count += 1
                    self.assertEqual(len(plain), len(expected_all), combo)
                    self.assertEqual(observed, expected_all, combo)
                    self.assertTrue(all(a["book"] == b["book"] == "CS2" for a, b in plain))
                    self.assertTrue(all(a["status"] == b["status"] == "optional" for a, b in plain))
                    self.assertFalse(any(b["target_id"] == "monster_djinni" for _, b in plain))
                else:
                    cs2_disabled_count += 1
                    self.assertEqual(plain, [], combo)
        self.assertEqual((combo_count, cs2_enabled_count, cs2_disabled_count), (15, 8, 7))

        # Isolated removal of each of the 5 reward assertions drops ONLY its exact path while keeping all siblings.
        for row in reward_rows:
            removed_id = link_edges.compute_assertion_id("shadowdark", row)
            target_triple = (row["source_id"], row["edge_type"], row["target_id"])
            reduced = [
                e for e in post_0122_edges
                if link_edges.compute_assertion_id("shadowdark", e) != removed_id
            ]
            self.assertEqual(len(reduced), len(post_0122_edges) - 1)
            plain_reduced = self._plain_two_hop_table_paths(reduced, "tbl_pit_fight_stakes", retrieval.BOOKS)
            api_reduced = list(retrieval.table_paths(reduced, "tbl_pit_fight_stakes", retrieval.BOOKS))
            self.assertEqual(plain_reduced, api_reduced)
            remaining = {(a["target_id"], b["edge_type"], b["target_id"]) for a, b in plain_reduced}
            self.assertEqual(len(plain_reduced), len(expected_all) - 1)
            self.assertNotIn(target_triple, remaining)
            self.assertEqual(remaining, expected_all - {target_triple})

        # Preserve explicit historical pre-split snapshot support while rejecting unmarked pre-split after cutover.
        if "tbl_wind" in self.labels:
            with patch.object(retrieval, "has_integrated_table_split", return_value=True):
                with self.assertRaisesRegex(ValueError, "Retired ambiguous table IDs forbidden"):
                    retrieval.table_paths(self.edges, "rule_sea_travel", retrieval.BOOKS)
                hist_paths = list(
                    retrieval.table_paths(self.edges, "rule_sea_travel", retrieval.BOOKS, historical_pre_split=True)
                )
                self.assertEqual(len([p for p in hist_paths if p[0]["target_id"] == "tbl_wind"]), 7)
                self.assertTrue(all(a["book"] == b["book"] == "CS3" for a, b in hist_paths))
