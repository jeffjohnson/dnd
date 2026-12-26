"""DEC-2026-0119 M01-M06 & M08-M15 migration, per-effect removal checks, and 15-combo tests.

Never mutates canonical files, registries, or live sidecars.
"""
import itertools
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
for name in ("common", "builder/src", "integrator/src"):
    sys.path.insert(0, str(ROOT / "tooling" / name))

from adnd1e_builder import shadowdark_0119 as mig0119
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from artifact_io import digest, validate_outputs
from shadowdark import retrieval
from shadowdark.jsonl.link_edges import link_book_edges


class M01M15MigrationProjection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        paths = CanonicalPaths(ROOT, "shadowdark")
        base_hash = json.loads((ROOT / mig0119.BASE).read_bytes())["release"]["data"][
            str(paths.edges.relative_to(ROOT))
        ]
        if digest(paths.edges.read_bytes()) != base_hash:
            raise unittest.SkipTest("Bounded projection requires INT-20261220-005")
        cls.rows, cls.index, cls.coverage, cls.result = mig0119.project()
        (
            cls.pins,
            cls.sources,
            cls.passages,
            cls.by_id,
            cls.focus_by_book,
            cls.luck_by_book,
            cls.scope_ids,
            cls.analyst_findings,
        ) = mig0119.inputs()
        cls.graph = CanonicalGraph.load(paths)
        cls.registry = Registry.load(paths.registry)
        cls.projected_edges = cls.graph.edges + cls.rows
        cls.shared_passages = [p for p in cls.passages if p["citation_code"] in retrieval.SHARED_BOOKS]
        labels = {
            **cls.graph.node_labels(),
            **{nid: spec["label"] for nid, spec in mig0119.NEW_NODES.items()},
        }
        cls.evidence_45 = retrieval.build_evidence(
            cls.projected_edges,
            labels,
            cls.shared_passages,
            include_shared_duration=True,
        )
        cls.links = []
        with TemporaryDirectory() as tmp:
            stage = CanonicalPaths(Path(tmp), "shadowdark")
            proj_nodes = [dict(n) for n in cls.graph.nodes]
            for nid in sorted(mig0119.NEW_NODES):
                proj_nodes.append(dict(cls.result["touched_nodes"][nid]["after"]))
            CanonicalGraph(list(cls.projected_edges), proj_nodes).save(stage)
            for code in retrieval.BOOKS:
                folder = ROOT / mig0119.BOOKS / code.lower() / "jsonl"
                linked, _ = link_book_edges(
                    code.lower(),
                    stage.edges,
                    folder / "passages.jsonl",
                    Path(tmp) / f"{code.lower()}.links.jsonl",
                    Path(tmp) / f"{code.lower()}.report.json",
                    source_dir=ROOT / mig0119.BOOKS / code.lower() / "packets/incoming",
                )
                cls.links.extend(linked)

    def test_counts_registrations_degrees_and_preservation(self):
        self.assertEqual(len(self.rows), 56)
        self.assertEqual(sum(r["book"] == "SD" and r["status"] == "core" for r in self.rows), 3)
        self.assertEqual(sum(r["book"] == "CS1" and r["status"] == "optional" for r in self.rows), 22)
        self.assertEqual(sum(r["book"] == "CS2" and r["status"] == "optional" for r in self.rows), 7)
        self.assertEqual(sum(r["book"] == "CS3" and r["status"] == "optional" for r in self.rows), 24)
        self.assertEqual(len(self.index["additions"]), 41)
        self.assertEqual(len(self.index["pending_additions"]), 15)
        self.assertEqual(self.index["updates"], [])
        self.assertEqual(
            [
                self.result[k]
                for k in (
                    "preserved_assertions",
                    "projected_assertions",
                    "projected_nodes",
                    "projected_registry",
                    "affected_endpoints",
                )
            ],
            [1867, 1923, 754, 1049, 49],
        )
        self.assertEqual(self.result["registered_activations"], [])
        self.assertEqual({r["id"] for r in self.result["node_registrations"]}, set(mig0119.NEW_NODES))
        self.assertEqual(self.result["shared_evidence"], 45)
        self.assertEqual(self.result["tier_checks"], 30)
        self.assertEqual(self.result["duration_checks"], 6)
        self.assertEqual(sum(self.result["scoped_focus_passages"].values()), 58)
        self.assertEqual(sum(self.result["scoped_luck_passages"].values()), 20)

        touched = self.result["touched_nodes"]
        self.assertEqual(set(touched), set(mig0119.EXPECTED_DEGREES))
        for nid, expected_deg in mig0119.EXPECTED_DEGREES.items():
            self.assertEqual(int(touched[nid]["after"]["degree"]), expected_deg, nid)

        # Preserve all 1,867 prior assertion IDs intact.
        prior_ids = {mig0119.aid(e) for e in self.graph.edges}
        proj_ids = {mig0119.aid(e) for e in self.projected_edges}
        self.assertEqual(len(prior_ids), 1867)
        self.assertEqual(len(proj_ids), 1923)
        self.assertTrue(prior_ids < proj_ids)

        # Mechanical coverage accounts for all 17 passages and 135 Analyst findings.
        self.assertEqual(len(self.coverage), 135)
        self.assertEqual({c["source_ref"] for c in self.coverage}, set(self.scope_ids))
        self.assertEqual(sum(c["disposition"] == "proposed" for c in self.coverage), 56)
        self.assertEqual(sum(c["disposition"] == "represented" for c in self.coverage), 36)
        self.assertEqual(sum(c["disposition"] == "excluded" for c in self.coverage), 43)

    def test_isolated_removal_of_each_of_56_additions_fails_its_effect(self):
        expected_tests = self.result["expected_removal_tests"]
        self.assertEqual(len(expected_tests), 56)
        row_by_aid = {mig0119.aid(r): r for r in self.rows}
        links_by_aid = {lnk["assertion_id"]: lnk for lnk in self.links}

        def direct_scoped_effects(edges, links_map, remove_node, enabled_books):
            hits = {}
            passages_hit = set()
            for e in edges:
                if remove_node not in (e["source_id"], e["target_id"]):
                    continue
                if e["book"] not in enabled_books or e["edge_type"] == "CROSS_REFERENCES":
                    continue
                e_aid = mig0119.aid(e)
                lnk = links_map[e_aid]
                if lnk["passage_id"] is not None:
                    hits[e_aid] = (lnk["passage_id"], e)
                    passages_hit.add(lnk["passage_id"])
            return hits, passages_hit

        for case in expected_tests:
            dropped_aid = case["references"][0]
            dropped = row_by_aid[dropped_aid]
            remove_node = case["remove"]
            affected_node = case["affected"]
            book = dropped["book"]
            pid = case["source_ref"]

            # Baseline projected state satisfies the direct effect test.
            full_hits, full_passages = direct_scoped_effects(self.projected_edges, links_by_aid, remove_node, {book})
            self.assertIn(dropped_aid, full_hits)
            hit_pid, hit_edge = full_hits[dropped_aid]
            self.assertEqual(hit_pid, pid)
            self.assertEqual({hit_edge["source_id"], hit_edge["target_id"]}, {remove_node, affected_node})
            self.assertIn(pid, full_passages)

            # Removing ONLY this assertion makes its specific effect test fail even when the passage stays reachable.
            reduced_edges = [e for e in self.projected_edges if mig0119.aid(e) != dropped_aid]
            reduced_links_map = {k: v for k, v in links_by_aid.items() if k != dropped_aid}
            red_hits, red_passages = direct_scoped_effects(reduced_edges, reduced_links_map, remove_node, {book})
            self.assertNotIn(dropped_aid, red_hits, f"Effect survived removal: {case['analyst_finding']}")
            # Confirm no duplicate edge on the same passage satisfies the same (endpoints, type, aspect, condition).
            self.assertFalse(
                any(
                    hp == pid
                    and {he["source_id"], he["target_id"]} == {remove_node, affected_node}
                    and he["edge_type"] == dropped["edge_type"]
                    and he["aspect"] == dropped["aspect"]
                    and he["condition"] == dropped["condition"]
                    for hp, he in red_hits.values()
                )
            )
            # For multi-effect passages sharing the same remove_node, verify passage remains reachable via siblings
            # while the specific removed effect fails.
            same_node_siblings = [
                c["references"][0]
                for c in expected_tests
                if c["source_ref"] == pid and c["remove"] == remove_node and c["references"][0] != dropped_aid
            ]
            if same_node_siblings:
                self.assertIn(pid, red_passages)
                self.assertIn(same_node_siblings[0], red_hits)

    def test_dec_0119_specific_semantic_requirements_and_sd_013(self):
        # M10: Tinkering and Thief independently gate rule_traps; neither speculative Background nor Learning route exists.
        trap_gates = [
            e for e in self.projected_edges if e["edge_type"] == "GATES" and e["target_id"] == "rule_traps"
        ]
        self.assertEqual({e["source_id"] for e in trap_gates}, {"class_thief", "rule_tinkering"})
        self.assertNotIn("rule_background", {e["source_id"] for e in trap_gates})
        self.assertNotIn("rule_learning", {e["source_id"] for e in trap_gates})

        # M12: Both boat triggers (HP depletion and capsizing) are independent of Tempest wind; wind trigger is conditional;
        # righting checks require an attempt.
        sinking_triggers = [
            e for e in self.projected_edges if e["edge_type"] == "TRIGGERS" and e["target_id"] == "rule_sinking"
        ]
        self.assertEqual({e["source_id"] for e in sinking_triggers}, {"rule_hit_points", "rule_boats", "tbl_wind"})
        wind_sink = next(e for e in sinking_triggers if e["source_id"] == "tbl_wind")
        self.assertIn("hazard occurs", wind_sink["condition"])
        righting_edges = [e for e in self.rows if e["aspect"] == "righting check"]
        self.assertEqual(len(righting_edges), 2)
        self.assertTrue(all("attempting to right" in e["condition"] for e in righting_edges))

        # M02-M04: Independent progression tables for Knight, Witch, and Seer; Witch talent modifies ONLY Witch table;
        # literal source headings preserved.
        knight_edges = [e for e in self.rows if "tbl_knight_of_st_ydris_spells_known" in (e["source_id"], e["target_id"])]
        witch_edges = [e for e in self.rows if "tbl_witch_spells_known" in (e["source_id"], e["target_id"])]
        seer_edges = [e for e in self.rows if "tbl_seer_spells_known" in (e["source_id"], e["target_id"])]
        self.assertEqual(len(knight_edges), 4)
        self.assertEqual(len(witch_edges), 5)
        self.assertEqual(len(seer_edges), 3)
        self.assertFalse(any(e["source_id"] == "tbl_witch_talents" for e in knight_edges))
        self.assertTrue(any(e["source_id"] == "tbl_witch_talents" and e["edge_type"] == "MODIFIES" for e in witch_edges))
        self.assertTrue(any(e["source_id"] == "tbl_seer_talents" and e["edge_type"] == "MODIFIES" for e in seer_edges))
        self.assertIn(
            "KNIGHT OF ST. YDRIS SPELLCASTING TABLE (WITCH SPELLS KNOWN BY SPELL TIER)",
            {e["section"] for e in knight_edges},
        )
        self.assertIn(
            "WITCH SPELLCASTING TABLE (WITCH SPELLS KNOWN BY SPELL TIER)",
            {e["section"] for e in witch_edges},
        )

        # M08-M09: Both Advantage inputs are neutral/derived, scoped strictly to Seafarer boats and Loki checks;
        # Freya links preserved.
        adv_adds = [e for e in self.rows if e["source_id"] == "rule_advantage"]
        self.assertEqual(len(adv_adds), 2)
        self.assertEqual({e["target_id"] for e in adv_adds}, {"abil_seafarer", "abil_old_gods"})
        self.assertTrue(all(e["edge_type"] == "FEEDS_INTO" and e["polarity"] == "neutral" and e["polarity_basis"] == "derived" for e in adv_adds))
        loki_adv = next(e for e in adv_adds if e["target_id"] == "abil_old_gods")
        self.assertIn("loki", loki_adv["condition"].lower())
        self.assertNotIn("freya", loki_adv["condition"].lower())
        self.assertNotIn("odin", loki_adv["condition"].lower())
        freya_edges = [
            e for e in self.projected_edges
            if e["source_id"] == "abil_old_gods" and e["target_id"] == "rule_luck_token"
        ]
        self.assertEqual(len(freya_edges), 2)

        # M15: Both World Serpent outcomes are distinct, do not restrict to weapons, and do not touch casting checks.
        ws_adds = [e for e in self.rows if e["source_id"] == "spell_world_serpent"]
        self.assertEqual(len(ws_adds), 2)
        self.assertEqual({e["target_id"] for e in ws_adds}, {"cbt_damage_roll", "rule_critical_success"})
        self.assertTrue(all("weapon" not in e["aspect"].lower() and "weapon" not in e["condition"].lower() for e in ws_adds))

        # M05: All 7 Warlock effects present, discretionary withholding, no numeric quantities.
        warlock_adds = [e for e in self.rows if e["section"] in ("WARLOCK CLASS", "WARLOCK TALENTS TABLE")]
        self.assertEqual(len(warlock_adds), 7)
        withhold = next(e for e in warlock_adds if e["aspect"] == "boon withholding")
        self.assertIn("withholds", withhold["condition"])

        # M06: Flourish healing and melee hit gate both require hitting an enemy.
        flourish_adds = [e for e in self.rows if e["section"] == "PIT FIGHTER CLASS"]
        self.assertEqual(len(flourish_adds), 2)
        self.assertTrue(all("enemy" in e["condition"].lower() for e in flourish_adds))

        # M14: Exact typographic apostrophe on THORʼS THUNDER.
        thor = next(e for e in self.rows if e["source_id"] == "spell_thors_thunder")
        self.assertEqual(thor["section"], "THOR\u02bcS THUNDER")

        # Zero self-loops and zero new OVERRIDES; SD-013 passes on projected graph.
        self.assertTrue(all(e["source_id"] != e["target_id"] for e in self.rows))
        self.assertEqual([e for e in self.rows if e["edge_type"] == "OVERRIDES"], [])
        with patch.object(sys, "path", [str(ROOT / "tooling/reviewer/tests"), *sys.path]):
            from test_remediation_regressions import TestRulesGraphRemediation

        proj_nodes = [dict(n) for n in self.graph.nodes]
        for nid in sorted(mig0119.NEW_NODES):
            proj_nodes.append(dict(self.result["touched_nodes"][nid]["after"]))
        review = TestRulesGraphRemediation()
        review.graph = dict(
            json.loads((ROOT / "rulesets/shadowdark/canonical/graph.json").read_text()),
            nodes=proj_nodes,
            edges=self.projected_edges,
        )
        review.test_sd_013_overrides_resolve_targets_and_basis()

    def test_all_15_nonempty_book_combinations_and_disabled_book_negatives(self):
        # Probe one representative endpoint per book across all 15 nonempty book scopes.
        probes = [
            ("SD", "rule_tinkering", {mig0119.aid(r) for r in self.rows if r["book"] == "SD" and "rule_tinkering" in (r["source_id"], r["target_id"])}),
            ("CS1", "tbl_witch_spells_known", {mig0119.aid(r) for r in self.rows if r["book"] == "CS1" and "tbl_witch_spells_known" in (r["source_id"], r["target_id"])}),
            ("CS2", "abil_flourish", {mig0119.aid(r) for r in self.rows if r["book"] == "CS2" and "abil_flourish" in (r["source_id"], r["target_id"])}),
            ("CS3", "rule_sinking", {mig0119.aid(r) for r in self.rows if r["book"] == "CS3" and "rule_sinking" in (r["source_id"], r["target_id"])}),
        ]
        combo_count = 0
        for size in range(1, len(retrieval.BOOKS) + 1):
            for combo in itertools.combinations(retrieval.BOOKS, size):
                combo_count += 1
                enabled = set(combo)
                for owner_book, node_id, expected_aids in probes:
                    res = retrieval.scoped_node_evidence(
                        self.projected_edges,
                        self.links,
                        self.evidence_45,
                        self.passages,
                        node_id,
                        combo,
                        require_shared_duration_evidence=True,
                    )
                    if owner_book in enabled:
                        self.assertTrue(expected_aids <= set(res["by_assertion"]), f"{node_id} missing in {combo}")
                    else:
                        self.assertTrue(expected_aids.isdisjoint(res["by_assertion"]), f"Disabled book {owner_book} leaked into {combo}")
                        self.assertTrue(all(item["book"] in enabled for item in res["items"]))
        self.assertEqual(combo_count, 15)

    def test_fail_closed_on_missing_duplicate_collision_or_speculative_route(self):
        with patch.object(mig0119, "EFFECTS", mig0119.EFFECTS[:-1]):
            with self.assertRaisesRegex(ValueError, "Expected 56 additions"):
                mig0119.plan(self.graph, self.registry, self.by_id, self.analyst_findings)
        with patch.object(mig0119, "EFFECTS", mig0119.EFFECTS + mig0119.EFFECTS[:1]):
            with self.assertRaisesRegex(ValueError, "Duplicate effect spec"):
                mig0119.plan(self.graph, self.registry, self.by_id, self.analyst_findings)
        reg_copy = Registry.load(CanonicalPaths(ROOT, "shadowdark").registry)
        reg_copy.rows[0].values["id"] = "rule_sinking"
        with self.assertRaisesRegex(ValueError, "Registration collision"):
            mig0119.plan(self.graph, reg_copy, self.by_id, self.analyst_findings)
        bad_spec = list(mig0119.EFFECTS)
        tink = list(next(e for e in bad_spec if e[13] == "a_traps_tinkering_disabling_access"))
        tink[5] = "rule_background"
        tink[14] = "rule_background"
        bad_spec = [tuple(tink) if e[13] == "a_traps_tinkering_disabling_access" else e for e in bad_spec]
        with patch.object(mig0119, "EFFECTS", bad_spec):
            with self.assertRaisesRegex(ValueError, "Rejected speculative M10 route"):
                mig0119.plan(self.graph, self.registry, self.by_id, self.analyst_findings)

    def test_exact_reproduction_of_published_gup_bundle(self):
        if not (ROOT / mig0119.REPORT).exists():
            self.skipTest("GUP-MIG-DEC-2026-0119-r01 not yet published")
        tests = json.loads((ROOT / mig0119.REPORT).read_bytes())["test_result"]
        files = mig0119.outputs((self.rows, self.index, self.coverage, self.result), tests)
        self.assertEqual(validate_outputs(ROOT, files), [])
        for out in files:
            self.assertEqual(out.path.read_bytes(), out.content, f"Byte mismatch on {out.path}")


class ReleasedM01M15Coverage(unittest.TestCase):
    def test_integrated_m01_m15_coverage(self):
        paths = CanonicalPaths(ROOT, "shadowdark")
        graph = CanonicalGraph.load(paths)
        baseline = json.loads((ROOT / mig0119.BASE).read_bytes())["release"]["data"]
        if digest(paths.edges.read_bytes()) == baseline[str(paths.edges.relative_to(ROOT))]:
            self.assertTrue(set(mig0119.NEW_NODES).isdisjoint(graph.node_ids))
            return
        self.assertGreaterEqual(len(graph.edges), 1923)
        self.assertGreaterEqual(len(graph.nodes), 754)
        self.assertGreaterEqual(len(Registry.load(paths.registry).rows), 1049)
        self.assertTrue(set(mig0119.NEW_NODES) <= graph.node_ids)
        snapshot_edges, evidence = retrieval.verified_snapshot()
        expected = 269 if retrieval.has_integrated_supplement_spell_lists() else 45
        self.assertEqual(len(evidence), expected + (56 if retrieval.has_core_support(snapshot_edges) else 0)
                         + (14 if retrieval.has_supplement_support(snapshot_edges) else 0))
        nodes_map = {n["id"]: n for n in graph.nodes}
        for nid, deg in mig0119.EXPECTED_DEGREES.items():
            if (
                nid == "tbl_wind"
                and "tbl_wind" not in nodes_map
                and {"tbl_desert_wind", "tbl_sea_wind"} <= nodes_map.keys()
            ):
                self.assertGreaterEqual(
                    int(nodes_map["tbl_desert_wind"]["degree"]) + int(nodes_map["tbl_sea_wind"]["degree"]),
                    deg,
                    "tbl_wind split (tbl_desert_wind + tbl_sea_wind)",
                )
                continue
            self.assertGreaterEqual(int(nodes_map[nid]["degree"]), deg, nid)


if __name__ == "__main__":
    unittest.main()
