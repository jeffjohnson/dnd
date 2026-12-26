"""DEC-2026-0120 G04-G09 & S1-S4 migration, 28 isolated revert/removal checks, and 15-combo tests.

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

from adnd1e_builder import shadowdark_0120 as mig0120
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from adnd1e_integrator.invariants import assertion_key
from adnd1e_integrator.operations import read_operations
from artifact_io import digest, validate_outputs
from shadowdark import retrieval
from shadowdark.jsonl.link_edges import link_book_edges


class Dec0120MigrationProjection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        paths = CanonicalPaths(ROOT, "shadowdark")
        base_hash = json.loads((ROOT / mig0120.BASE).read_bytes())["release"]["data"][
            str(paths.edges.relative_to(ROOT))
        ]
        if digest(paths.edges.read_bytes()) != base_hash:
            raise unittest.SkipTest("Bounded projection requires INT-20261221-001")
        (
            cls.repair_records,
            cls.add_rows,
            cls.csv_rows,
            cls.index,
            cls.coverage,
            cls.result,
        ) = mig0120.project()
        (
            cls.doc,
            cls.pins,
            cls.sources,
            cls.passages,
            cls.by_id,
            cls.focus_by_book,
            cls.luck_by_book,
            cls.scope_ids,
            cls.analyst_findings,
            cls.live_evidence,
        ) = mig0120.inputs()
        cls.graph = CanonicalGraph.load(paths)
        cls.registry = Registry.load(paths.registry)

        cls.projected_edges = [dict(e) for e in cls.graph.edges]
        for rec in cls.repair_records:
            cls.projected_edges[rec["canonical_index"]] = dict(rec["after"])
        cls.projected_edges.extend(cls.add_rows)

        cls.shared_passages = [p for p in cls.passages if p["citation_code"] in retrieval.SHARED_BOOKS]
        labels = {
            **cls.graph.node_labels(),
            **{nid: spec["label"] for nid, spec in mig0120.ACTIVATE.items()},
            **{nid: spec["label"] for nid, spec in mig0120.NEW_NODES.items()},
        }
        cls.evidence_45 = retrieval.build_evidence(
            cls.projected_edges,
            labels,
            cls.shared_passages,
            include_shared_duration=True,
        )
        cls.proj_nodes = [
            dict(cls.result["touched_nodes"][n["id"]]["after"]) if n["id"] in cls.result["touched_nodes"] else dict(n)
            for n in cls.graph.nodes
        ]
        for nid in sorted(set(mig0120.ACTIVATE) | set(mig0120.NEW_NODES)):
            cls.proj_nodes.append(dict(cls.result["touched_nodes"][nid]["after"]))

        cls.links = []
        with TemporaryDirectory() as tmp:
            stage = CanonicalPaths(Path(tmp), "shadowdark")
            CanonicalGraph(list(cls.projected_edges), cls.proj_nodes).save(stage)
            for code in retrieval.BOOKS:
                folder = ROOT / mig0120.BOOKS / code.lower() / "jsonl"
                linked, _ = link_book_edges(
                    code.lower(),
                    stage.edges,
                    folder / "passages.jsonl",
                    Path(tmp) / f"{code.lower()}.links.jsonl",
                    Path(tmp) / f"{code.lower()}.report.json",
                    source_dir=ROOT / mig0120.BOOKS / code.lower() / "packets/incoming",
                )
                cls.links.extend(linked)

    def test_counts_preservation_registrations_activations_and_degrees(self):
        self.assertEqual(len(self.repair_records), 6)
        self.assertEqual(len(self.add_rows), 22)
        self.assertEqual(len(self.csv_rows), 28)
        self.assertEqual(sum(r["book"] == "SD" and r["status"] == "core" for r in self.add_rows), 3)
        self.assertEqual(sum(r["book"] == "CS2" and r["status"] == "optional" for r in self.add_rows), 13)
        self.assertEqual(sum(r["book"] == "CS3" and r["status"] == "optional" for r in self.add_rows), 6)

        self.assertEqual(len(self.index["updates"]), 6)
        self.assertEqual(len(self.index["additions"]), 19)
        self.assertEqual(len(self.index["pending_additions"]), 3)
        ops = read_operations({"operation_index": self.index}, {}, len(self.csv_rows))
        self.assertEqual([u.csv_row for u in ops.updates], [1, 2, 3, 4, 5, 6])
        self.assertEqual(ops.added_rows, list(range(7, 29)))

        self.assertEqual(
            [
                self.result[k]
                for k in (
                    "preserved_assertions",
                    "repaired_assertions",
                    "added_assertions",
                    "projected_assertions",
                    "projected_nodes",
                    "projected_registry",
                    "affected_endpoints",
                )
            ],
            [1917, 6, 22, 1945, 757, 1051, 28],
        )
        self.assertEqual({r["id"] for r in self.result["registered_activations"]}, {"monster_kraken"})
        self.assertEqual(
            {r["id"] for r in self.result["node_registrations"]},
            {"rule_whirlpool", "rule_skorgalds_grave"},
        )
        self.assertEqual(self.result["shared_evidence"], 45)
        self.assertEqual(self.result["tier_checks"], 30)
        self.assertEqual(self.result["duration_checks"], 6)
        self.assertEqual(self.result["sd_013_overrides"], 7)
        self.assertEqual(sum(self.result["scoped_focus_passages"].values()), 58)
        self.assertEqual(sum(self.result["scoped_luck_passages"].values()), 20)

        # Verify all 28 affected endpoints match exact projected degrees.
        touched = self.result["touched_nodes"]
        self.assertEqual(set(touched), set(mig0120.EXPECTED_DEGREES))
        for nid, expected_deg in mig0120.EXPECTED_DEGREES.items():
            self.assertEqual(int(touched[nid]["after"]["degree"]), expected_deg, nid)

        # Verify 1,917 preserved IDs, 6 old IDs absent from active graph and sidecars, 6 corrected + 22 new present.
        prior_ids = {mig0120.aid(e) for e in self.graph.edges}
        proj_ids = {mig0120.aid(e) for e in self.projected_edges}
        link_ids = {lnk["assertion_id"] for lnk in self.links}
        retired_ids = {r["old_assertion_id"] for r in self.repair_records}
        corrected_ids = {r["new_assertion_id"] for r in self.repair_records}
        added_ids = {mig0120.aid(r) for r in self.add_rows}

        self.assertEqual(len(prior_ids), 1923)
        self.assertEqual(len(proj_ids), 1945)
        self.assertEqual(link_ids, proj_ids)
        self.assertEqual(len(prior_ids & proj_ids), 1917)
        self.assertEqual(prior_ids - proj_ids, retired_ids)
        self.assertEqual(proj_ids - prior_ids, corrected_ids | added_ids)
        self.assertTrue(retired_ids.isdisjoint(proj_ids))
        self.assertTrue(retired_ids.isdisjoint(link_ids))

        # Verify all 1,917 untouched rows remain byte-equivalent in exact relative order.
        repaired_indices = {r["canonical_index"] for r in self.repair_records}
        untouched_before = [e for i, e in enumerate(self.graph.edges) if i not in repaired_indices]
        untouched_after = [e for i, e in enumerate(self.projected_edges[:1923]) if i not in repaired_indices]
        self.assertEqual(len(untouched_before), 1917)
        self.assertEqual(untouched_before, untouched_after)

        # Mechanical coverage accounts for all 13 passages and all 101 Analyst findings.
        self.assertEqual(len(self.coverage), 101)
        self.assertEqual({c["source_ref"] for c in self.coverage}, set(self.scope_ids))
        self.assertEqual(sum(c["disposition"] == "proposed" for c in self.coverage), 28)
        self.assertEqual(sum(c["disposition"] == "represented" for c in self.coverage), 31)
        self.assertEqual(sum(c["disposition"] == "excluded" for c in self.coverage), 42)

    def test_isolated_revert_of_each_of_6_repairs_and_removal_of_each_of_22_additions(self):
        expected_tests = self.result["expected_removal_tests"]
        self.assertEqual(len(expected_tests), 28)
        repair_by_new = {r["new_assertion_id"]: r for r in self.repair_records}
        add_by_aid = {mig0120.aid(r): r for r in self.add_rows}
        links_by_aid = {lnk["assertion_id"]: lnk for lnk in self.links}

        def direct_scoped_effects(edges, links_map, remove_node, enabled_books):
            hits = {}
            passages_hit = set()
            for e in edges:
                if remove_node not in (e["source_id"], e["target_id"]):
                    continue
                if e["book"] not in enabled_books or e["edge_type"] == "CROSS_REFERENCES":
                    continue
                e_aid = mig0120.aid(e)
                lnk = links_map.get(e_aid)
                if lnk and lnk["passage_id"] is not None:
                    hits[e_aid] = (lnk["passage_id"], e)
                    passages_hit.add(lnk["passage_id"])
            return hits, passages_hit

        repair_cases = [c for c in expected_tests if c["kind"] == "repair_revert"]
        addition_cases = [c for c in expected_tests if c["kind"] == "addition_removal"]
        self.assertEqual(len(repair_cases), 6)
        self.assertEqual(len(addition_cases), 22)

        # 1. Isolated revert of each of the 6 repairs: reverting ONLY that single row fails its corrected effect test
        # even though the passage remains reachable through the reverted defective row or sibling rows!
        for case in repair_cases:
            new_aid = case["references"][0]
            rec = repair_by_new[new_aid]
            after = rec["after"]
            before = rec["before"]
            pid = case["source_ref"]
            remove_node = case["remove"]
            affected_node = case["affected"]
            book = after["book"]

            # Full projected state satisfies the exact corrected assertion (direction + condition + aspect).
            full_hits, full_passages = direct_scoped_effects(self.projected_edges, links_by_aid, remove_node, {book})
            self.assertIn(new_aid, full_hits)
            hit_pid, hit_edge = full_hits[new_aid]
            self.assertEqual(hit_pid, pid)
            self.assertEqual(hit_edge["source_id"], after["source_id"])
            self.assertEqual(hit_edge["target_id"], after["target_id"])
            self.assertEqual(hit_edge["condition"], after["condition"])
            self.assertIn(pid, full_passages)

            # Revert ONLY this single repair row back to its defective before-image.
            reverted_edges = [dict(e) for e in self.projected_edges]
            reverted_edges[rec["canonical_index"]] = dict(before)
            reverted_links_map = {k: v for k, v in links_by_aid.items() if k != new_aid}
            reverted_links_map[rec["old_assertion_id"]] = dict(links_by_aid[new_aid], assertion_id=rec["old_assertion_id"])

            rev_hits, rev_passages = direct_scoped_effects(reverted_edges, reverted_links_map, remove_node, {book})
            self.assertNotIn(new_aid, rev_hits, f"Corrected effect survived revert on L{rec['canonical_row']}")
            # Passage remains reachable via the reverted row (or siblings), proving shared reachability is NOT enough.
            self.assertIn(pid, rev_passages)
            # Confirm no surviving edge on the passage satisfies the corrected (source, type, target, aspect, condition).
            self.assertFalse(
                any(
                    hp == pid
                    and he["source_id"] == after["source_id"]
                    and he["edge_type"] == after["edge_type"]
                    and he["target_id"] == after["target_id"]
                    and he["aspect"] == after["aspect"]
                    and he["condition"] == after["condition"]
                    for hp, he in rev_hits.values()
                )
            )
            # Confirm defective before-image returned.
            self.assertIn(rec["old_assertion_id"], rev_hits)

        # 2. Isolated removal of each of the 22 additions: removing ONLY that row fails its specific effect test
        # even when the passage stays reachable through sibling assertions.
        for case in addition_cases:
            dropped_aid = case["references"][0]
            dropped = add_by_aid[dropped_aid]
            remove_node = case["remove"]
            affected_node = case["affected"]
            book = dropped["book"]
            pid = case["source_ref"]

            full_hits, full_passages = direct_scoped_effects(self.projected_edges, links_by_aid, remove_node, {book})
            self.assertIn(dropped_aid, full_hits)
            hit_pid, hit_edge = full_hits[dropped_aid]
            self.assertEqual(hit_pid, pid)
            self.assertEqual({hit_edge["source_id"], hit_edge["target_id"]}, {remove_node, affected_node})
            self.assertIn(pid, full_passages)

            reduced_edges = [e for e in self.projected_edges if mig0120.aid(e) != dropped_aid]
            reduced_links_map = {k: v for k, v in links_by_aid.items() if k != dropped_aid}
            red_hits, red_passages = direct_scoped_effects(reduced_edges, reduced_links_map, remove_node, {book})
            self.assertNotIn(dropped_aid, red_hits, f"Addition effect survived removal: {case['analyst_finding']}")
            self.assertFalse(
                any(
                    hp == pid
                    and he["source_id"] == dropped["source_id"]
                    and he["edge_type"] == dropped["edge_type"]
                    and he["target_id"] == dropped["target_id"]
                    and he["aspect"] == dropped["aspect"]
                    and he["condition"] == dropped["condition"]
                    for hp, he in red_hits.values()
                )
            )
            same_node_siblings = [
                c["references"][0]
                for c in expected_tests
                if c["source_ref"] == pid and c["remove"] == remove_node and c["references"][0] != dropped_aid
            ]
            if same_node_siblings:
                self.assertIn(pid, red_passages)
                self.assertIn(same_node_siblings[0], red_hits)

    def test_dec_0120_semantic_rulings_q1_through_q6_and_sd_013(self):
        # G04: HP -> Boats passenger capacity direction (no reversed Boats -> HP capacity edge).
        cap_edges = [e for e in self.projected_edges if e["aspect"] == "passenger capacity"]
        self.assertEqual(len(cap_edges), 1)
        self.assertEqual((cap_edges[0]["source_id"], cap_edges[0]["edge_type"], cap_edges[0]["target_id"]),
                         ("rule_hit_points", "FEEDS_INTO", "rule_boats"))

        # G05 / Q2: First combat wound trigger (not subsequent wounds), susceptible mount gate, table spooks
        # constraint, horse morale advantage + Advantage input, and Desert Rider EXCLUDES (not OVERRIDES).
        l790 = self.projected_edges[790 - 2]
        self.assertEqual(l790["condition"], "on first combat wound to susceptible mount or its rider")
        self.assertEqual(mig0120.aid(l790), "21877cfe53a090a7860e828897efa3a8feaa7c75ef5e34ce37dca0a1a48d4548")
        dr_immunity = [e for e in self.projected_edges if e["source_id"] == "abil_mount" and e["target_id"] == "rule_morale"]
        self.assertEqual(len(dr_immunity), 1)
        self.assertEqual(dr_immunity[0]["edge_type"], "EXCLUDES")
        self.assertEqual((dr_immunity[0]["polarity"], dr_immunity[0]["polarity_basis"]), ("negates", "derived"))
        self.assertEqual(dr_immunity[0]["condition"], "for a desert rider mount")
        horse_adv = [e for e in self.projected_edges if e["source_id"] == "tbl_mounts" and e["target_id"] == "rule_morale" and e["edge_type"] == "MODIFIES"]
        self.assertEqual(len(horse_adv), 1)
        self.assertEqual(horse_adv[0]["condition"], "for a horse")
        self.assertTrue(any(e["source_id"] == "rule_advantage" and e["target_id"] == "tbl_mounts" for e in self.projected_edges))

        # G06 / Q3: Normal vs expanded dying recovery; Last Stand MODIFIES rule_natural_twenty (improves/read,
        # empty supersession_basis), Core rule_dying GATES rule_natural_twenty on subsequent dying turns, L55 repaired.
        l55 = self.projected_edges[55 - 2]
        self.assertEqual(l55["condition"], "on dying recovery roll")
        self.assertEqual(mig0120.aid(l55), "703731e53fa7abdc8b1d5d235a6afeab5272b57988c82f1f0b285809c611de88")
        ls_nat20 = [e for e in self.projected_edges if e["source_id"] == "abil_last_stand" and e["target_id"] == "rule_natural_twenty"]
        self.assertEqual(len(ls_nat20), 1)
        self.assertEqual(ls_nat20[0]["edge_type"], "MODIFIES")
        self.assertEqual((ls_nat20[0]["polarity"], ls_nat20[0]["polarity_basis"]), ("improves", "read"))
        self.assertEqual(ls_nat20[0]["supersession_basis"], "")
        core_dying_nat20 = [e for e in self.projected_edges if e["source_id"] == "rule_dying" and e["target_id"] == "rule_natural_twenty"]
        self.assertEqual(len(core_dying_nat20), 1)
        self.assertEqual((core_dying_nat20[0]["edge_type"], core_dying_nat20[0]["book"], core_dying_nat20[0]["status"]),
                         ("GATES", "SD", "core"))
        self.assertEqual(core_dying_nat20[0]["condition"], "on subsequent dying turns")

        # G07: Shield without stance does not grant AC 20; action cost + shield gate + repaired AC condition.
        l71 = self.projected_edges[71 - 2]
        self.assertEqual(l71["condition"], "when using action to adopt defensive stance with shield")
        self.assertEqual(mig0120.aid(l71), "9bb428c180dd954ed006ff827284047c75e7f3cd7a4ec65f316246901eafe53f")
        self.assertTrue(any(e["source_id"] == "abil_shield_wall" and e["edge_type"] == "CONSUMES" and e["target_id"] == "rule_action" for e in self.projected_edges))
        self.assertTrue(any(e["source_id"] == "item_shield" and e["edge_type"] == "GATES" and e["target_id"] == "abil_shield_wall" for e in self.projected_edges))

        # G08: Successful vs failed Relentless; ZERO numeric 'zero' anywhere in G08 aspects/conditions!
        l70 = self.projected_edges[70 - 2]
        self.assertEqual(l70["condition"], "on successful Constitution check upon hit point depletion")
        self.assertEqual(mig0120.aid(l70), "f8eefa8a5726e953e30406959c3a96278738ee70b5cabd336d5bb0b16e6b78e4")
        g08_rows = [l70] + [r for r in self.add_rows if "abil_relentless" in (r["source_id"], r["target_id"]) or r["target_id"] == "abil_implacable"]
        self.assertEqual(len(g08_rows), 6)
        for r in g08_rows:
            self.assertNotIn("zero", r["aspect"].lower())
            self.assertNotIn("zero", r["condition"].lower())
        # Verify 2-hop Advantage -> Implacable -> Relentless path.
        self.assertTrue(any(e["source_id"] == "rule_advantage" and e["target_id"] == "abil_implacable" for e in self.projected_edges))
        self.assertTrue(any(e["source_id"] == "abil_implacable" and e["target_id"] == "abil_relentless" for e in self.projected_edges))

        # G09 / Q4: Both living target populations (mstat_monster_level and exp_level) constrain rule_poison
        # as alternative level sources for living creatures only; reversed rule_poison -> mstat_monster_level absent.
        self.assertFalse(any(e["source_id"] == "rule_poison" and e["target_id"] == "mstat_monster_level" for e in self.projected_edges))
        poison_level_constraints = [
            e for e in self.projected_edges
            if e["edge_type"] == "CONSTRAINS" and e["target_id"] == "rule_poison" and e["aspect"] == "target level eligibility"
        ]
        self.assertEqual({e["source_id"] for e in poison_level_constraints}, {"mstat_monster_level", "exp_level"})
        self.assertTrue(all(e["condition"] == "for living creatures only" for e in poison_level_constraints))

        # S1 / Q5: Kraken risk in Core (SD only) without CS3 sinking leakage; 2-hop to sinking when CS3 enabled.
        core_only_kraken = retrieval.scoped_node_evidence(
            self.projected_edges, self.links, self.evidence_45, self.passages, "monster_kraken", ("SD",),
            require_shared_duration_evidence=True,
        )
        self.assertEqual(set(core_only_kraken["passages"]), {"shadowdark:SD:monsters:monster-statistics:kraken"})
        self.assertTrue(all(item["book"] == "SD" for item in core_only_kraken["items"]))
        core_boats_to_sinking = [
            e for e in self.projected_edges
            if e["book"] == "SD" and e["target_id"] == "rule_sinking"
        ]
        self.assertEqual(core_boats_to_sinking, [])
        # When CS3 is enabled, rule_boats TRIGGERS rule_sinking provides the 2-hop path.
        self.assertTrue(any(e["source_id"] == "rule_boats" and e["edge_type"] == "TRIGGERS" and e["target_id"] == "rule_sinking" and e["book"] == "CS3" for e in self.projected_edges))

        # S2: Wake only on its encounter (roll 36-37).
        wake_edges = [e for e in self.projected_edges if e["source_id"] == "tbl_arctic_sea_encounters" and e["target_id"] == "rule_boats"]
        self.assertEqual(len(wake_edges), 1)
        self.assertEqual(wake_edges[0]["condition"], "when passing megalodon wake occurs")

        # S3 / Q5: Whirlpool capsizing hazard + conditional safe planar ejection via rule_boats GATES rule_whirlpool
        # with NO direct rule_whirlpool -> rule_sinking cancellation edge!
        self.assertFalse(any(e["source_id"] == "rule_whirlpool" and e["target_id"] == "rule_sinking" for e in self.projected_edges))
        whirlpool_ejection = [
            e for e in self.projected_edges
            if e["source_id"] == "rule_boats" and e["edge_type"] == "GATES" and e["target_id"] == "rule_whirlpool"
        ]
        self.assertEqual(len(whirlpool_ejection), 1)
        self.assertEqual(whirlpool_ejection[0]["aspect"], "safe planar ejection")
        self.assertEqual(whirlpool_ejection[0]["condition"], "when a ship capsizes in the whirlpool")
        self.assertEqual((whirlpool_ejection[0]["polarity"], whirlpool_ejection[0]["polarity_basis"]), ("enables", "derived"))

        # S4 / Q5: Skorgald's Grave holed rowboat triggers sinking ONLY when placed on open water (not dry storage).
        grave_edges = [e for e in self.projected_edges if e["source_id"] == "rule_skorgalds_grave"]
        self.assertEqual(len(grave_edges), 1)
        self.assertEqual((grave_edges[0]["edge_type"], grave_edges[0]["target_id"]), ("TRIGGERS", "rule_sinking"))
        self.assertEqual(grave_edges[0]["condition"], "when the holed rowboat is placed on open water")
        self.assertEqual(grave_edges[0]["section"], "17. SKORGALD\u02bcS GRAVE")

        # S5 / Q6: Stuck Raft has 0 edges and no rule_stuck_raft node.
        self.assertFalse(any(n["id"] == "rule_stuck_raft" for n in self.proj_nodes))
        self.assertEqual(
            [lnk for lnk in self.links if lnk["passage_id"] == "shadowdark:CS3:hoard-of-the-sea-wolf-king:areas-1-29:22-stuck-raft"],
            [],
        )

        # SD-013 stays at 7 OVERRIDES and passes the reviewer regression check.
        self.assertEqual(sum(e["edge_type"] == "OVERRIDES" for e in self.projected_edges), 7)
        with patch.object(sys, "path", [str(ROOT / "tooling/reviewer/tests"), *sys.path]):
            from test_remediation_regressions import TestRulesGraphRemediation

        review = TestRulesGraphRemediation()
        review.graph = dict(
            json.loads((ROOT / "rulesets/shadowdark/canonical/graph.json").read_text()),
            nodes=self.proj_nodes,
            edges=self.projected_edges,
        )
        review.test_sd_013_overrides_resolve_targets_and_basis()

    def test_all_15_nonempty_book_combinations_and_disabled_book_negatives(self):
        probes = [
            ("SD", "monster_kraken", {mig0120.aid(r) for r in self.add_rows if r["book"] == "SD" and "monster_kraken" in (r["source_id"], r["target_id"])}),
            ("CS2", "abil_relentless", {mig0120.aid(r) for r in self.add_rows if r["book"] == "CS2" and "abil_relentless" in (r["source_id"], r["target_id"])}),
            ("CS3", "rule_whirlpool", {mig0120.aid(r) for r in self.add_rows if r["book"] == "CS3" and "rule_whirlpool" in (r["source_id"], r["target_id"])}),
            ("CS3", "rule_skorgalds_grave", {mig0120.aid(r) for r in self.add_rows if r["book"] == "CS3" and "rule_skorgalds_grave" in (r["source_id"], r["target_id"])}),
        ]
        operative_sd_focus = self.focus_by_book["SD"] - {"shadowdark:SD:magic:spell-attributes:duration"}
        expected_focus = {
            "SD": operative_sd_focus,
            "CS1": self.focus_by_book["CS1"],
            "CS2": self.focus_by_book["CS2"],
            "CS3": self.focus_by_book["CS3"],
        }
        combo_count = 0
        for size in range(1, len(retrieval.BOOKS) + 1):
            for combo in itertools.combinations(retrieval.BOOKS, size):
                combo_count += 1
                enabled = set(combo)
                for owner_book, node_id, expected_aids in probes:
                    res = retrieval.scoped_node_evidence(
                        self.projected_edges, self.links, self.evidence_45, self.passages, node_id, combo,
                        require_shared_duration_evidence=True,
                    )
                    if owner_book in enabled:
                        self.assertTrue(expected_aids <= set(res["by_assertion"]), f"{node_id} missing in {combo}")
                    else:
                        self.assertTrue(expected_aids.isdisjoint(res["by_assertion"]), f"Disabled {owner_book} leaked into {combo}")
                        self.assertTrue(all(item["book"] in enabled for item in res["items"]))
                # Verify Focus (58) and Luck Tokens (20) preserved across all 15 combinations.
                fres = retrieval.scoped_node_evidence(
                    self.projected_edges, self.links, self.evidence_45, self.passages, "rule_focus", combo,
                    require_shared_duration_evidence=True,
                )
                self.assertEqual(set(fres["passages"]), set().union(*(expected_focus[b] for b in combo)))
                lres = retrieval.scoped_node_evidence(
                    self.projected_edges, self.links, self.evidence_45, self.passages, "rule_luck_token", combo,
                    require_shared_duration_evidence=True,
                )
                self.assertEqual(set(lres["passages"]), set().union(*(self.luck_by_book[b] for b in combo)))
        self.assertEqual(combo_count, 15)

        # Verify 30 tier lookups + 6 shared duration lookups.
        tier_count = 0
        for spell in sorted({r["source_node_id"] for r in self.evidence_45 if r["edge_type"] == "CLASSIFIED_AS"}):
            for scope in ({"SD"}, {"CS1"}, {"SD", "CS1"}):
                ans = retrieval.lookup_tier(self.evidence_45, spell, scope)
                self.assertFalse(ans["conflicts"])
                self.assertEqual({s["book"] for s in ans["support"]}, scope)
                tier_count += 1
        self.assertEqual(tier_count, 30)
        dur_count = 0
        for spell in ("spell_scrying", "spell_shapechange"):
            for scope in ({"SD"}, {"CS1"}, {"SD", "CS1"}):
                ans = retrieval.lookup_duration(self.evidence_45, spell, scope)
                self.assertIsNotNone(ans)
                self.assertEqual({s["book"] for s in ans["support"]}, scope)
                dur_count += 1
        self.assertEqual(dur_count, 6)

    def test_fail_closed_on_stale_repeated_partial_or_rejected_models(self):
        # Partial additions rejected.
        with patch.object(mig0120, "ADDITIONS", mig0120.ADDITIONS[:-1]):
            with self.assertRaisesRegex(ValueError, "Expected 22 additions"):
                mig0120.plan(self.doc, self.graph, self.registry, self.by_id, self.analyst_findings, self.live_evidence)

        # Stale/drifted baseline before-image rejected (also prevents repeated application!).
        drifted_graph = CanonicalGraph([dict(e) for e in self.graph.edges], [dict(n) for n in self.graph.nodes])
        drifted_graph.edges[733 - 2] = dict(self.repair_records[0]["after"])
        with self.assertRaisesRegex(ValueError, "Baseline L733 drifted"):
            mig0120.plan(self.doc, drifted_graph, self.registry, self.by_id, self.analyst_findings, self.live_evidence)

        # Q3: Reject abil_last_stand OVERRIDES rule_natural_twenty.
        bad_q3 = list(mig0120.ADDITIONS)
        for i, sp in enumerate(bad_q3):
            if sp[13] == "a_pf_last_stand_modifies_nat20":
                mut = list(sp)
                mut[6] = "OVERRIDES"
                mut[10] = "neutral"
                mut[11] = "derived"
                bad_q3[i] = tuple(mut)
        with patch.object(mig0120, "ADDITIONS", bad_q3):
            with self.assertRaisesRegex(ValueError, "Q3 rejects"):
                mig0120.plan(self.doc, self.graph, self.registry, self.by_id, self.analyst_findings, self.live_evidence)

        # Q5: Reject rule_whirlpool directly modifying rule_sinking.
        bad_q5 = list(mig0120.ADDITIONS)
        for i, sp in enumerate(bad_q5):
            if sp[13] == "a_whirlpool_safe_ejection":
                mut = list(sp)
                mut[5] = "rule_whirlpool"
                mut[6] = "MODIFIES"
                mut[7] = "rule_sinking"
                mut[10] = "improves"
                mut[11] = "read"
                bad_q5[i] = tuple(mut)
        with patch.object(mig0120, "ADDITIONS", bad_q5):
            with self.assertRaisesRegex(ValueError, "Q5 rejects"):
                mig0120.plan(self.doc, self.graph, self.registry, self.by_id, self.analyst_findings, self.live_evidence)

        # Q1/G08: Reject numeric 'zero' in aspect or condition.
        bad_zero = list(mig0120.ADDITIONS)
        for i, sp in enumerate(bad_zero):
            if sp[13] == "a_pf_relentless_hp_depletion_gate":
                mut = list(sp)
                mut[9] = "when reduced to zero hit points"
                bad_zero[i] = tuple(mut)
        with patch.object(mig0120, "ADDITIONS", bad_zero):
            with self.assertRaisesRegex(ValueError, "Numeric magnitude forbidden"):
                mig0120.plan(self.doc, self.graph, self.registry, self.by_id, self.analyst_findings, self.live_evidence)

        # Registration collision rejected.
        reg_copy = Registry.load(CanonicalPaths(ROOT, "shadowdark").registry)
        reg_copy.rows[0].values["id"] = "rule_whirlpool"
        with self.assertRaisesRegex(ValueError, "Registration collision"):
            mig0120.plan(self.doc, self.graph, reg_copy, self.by_id, self.analyst_findings, self.live_evidence)

    def test_integrator_compare_and_swap_compatibility(self):
        # Verify Integrator's _apply_update accepts all 6 compare-and-swap rows cleanly!
        from adnd1e_integrator.integrate import Batch, BundleVerification, _apply_update
        from types import SimpleNamespace

        ops = read_operations({"operation_index": self.index}, {}, len(self.csv_rows))
        graph_copy = CanonicalGraph([dict(e) for e in self.graph.edges], [dict(n) for n in self.graph.nodes])
        existing_keys = {assertion_key(e, "shadowdark"): i + 2 for i, e in enumerate(graph_copy.edges)}
        dummy_bundle = SimpleNamespace(bundle_id="TEST-0120", packet_id="cross-packet", gup_id=mig0120.GID, review_id="TEST-REV")
        verif = BundleVerification(bundle=dummy_bundle, rows=self.csv_rows, operations=ops)
        batch = Batch(integration_id="INT-TEST-001", verifications=[verif], pre_counts={})
        for upd in ops.updates:
            _apply_update(graph_copy, verif, upd, existing_keys, batch, "INT-TEST-001", "shadowdark")
        self.assertEqual(len(batch.updated), 6)
        for rec in self.repair_records:
            self.assertEqual(graph_copy.edges[rec["canonical_index"]], rec["after"])

    def test_exact_reproduction_of_published_gup_bundle(self):
        if not (ROOT / mig0120.REPORT).exists():
            self.skipTest("GUP-MIG-DEC-2026-0120-r01 not yet published")
        tests = json.loads((ROOT / mig0120.REPORT).read_bytes())["test_result"]
        files = mig0120.outputs(
            (self.repair_records, self.add_rows, self.csv_rows, self.index, self.coverage, self.result),
            tests,
        )
        self.assertEqual(validate_outputs(ROOT, files), [])
        for out in files:
            self.assertEqual(out.path.read_bytes(), out.content, f"Byte mismatch on {out.path}")


class ReleasedDec0120Coverage(unittest.TestCase):
    def test_integrated_dec_0120_coverage(self):
        paths = CanonicalPaths(ROOT, "shadowdark")
        graph = CanonicalGraph.load(paths)
        baseline = json.loads((ROOT / mig0120.BASE).read_bytes())["release"]["data"]
        if digest(paths.edges.read_bytes()) == baseline[str(paths.edges.relative_to(ROOT))]:
            self.assertTrue(set(mig0120.NEW_NODES).isdisjoint(graph.node_ids))
            self.assertNotIn("monster_kraken", graph.node_ids)
            return
        self.assertGreaterEqual(len(graph.edges), 1945)
        self.assertGreaterEqual(len(graph.nodes), 757)
        self.assertGreaterEqual(len(Registry.load(paths.registry).rows), 1051)
        self.assertTrue((set(mig0120.NEW_NODES) | set(mig0120.ACTIVATE)) <= graph.node_ids)
        snapshot_edges, evidence = retrieval.verified_snapshot()
        expected = 269 if retrieval.has_integrated_supplement_spell_lists() else 45
        self.assertEqual(len(evidence), expected + (56 if retrieval.has_core_support(snapshot_edges) else 0)
                         + (14 if retrieval.has_supplement_support(snapshot_edges) else 0))
        nodes_map = {n["id"]: n for n in graph.nodes}
        for nid, deg in mig0120.EXPECTED_DEGREES.items():
            self.assertGreaterEqual(int(nodes_map[nid]["degree"]), deg, nid)


if __name__ == "__main__":
    unittest.main()
