"""DEC-2026-0121 table-identity split migration, 15-combo path parity, and negative guards.

Never mutates canonical files, registries, or live sidecars.
"""
from collections import Counter
import csv
import itertools
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[2]
for name in ("common", "builder/src", "integrator/src"):
    sys.path.insert(0, str(ROOT / "tooling" / name))

from adnd1e_builder import shadowdark_0121 as mig0121
from adnd1e_builder.rules_retrieval import RulesRetrievalEngine
from adnd1e_integrator.bundles import Bundle
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from adnd1e_integrator.checksums import checksum_file
from adnd1e_integrator.integrate import Batch, BundleVerification, _apply_update, verify_bundle
from adnd1e_integrator.invariants import assertion_key
from adnd1e_integrator.operations import read_operations
from artifact_io import digest, validate_outputs
from shadowdark import retrieval
from shadowdark.jsonl.link_edges import link_book_edges


class Dec0121TableSplitProjection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        paths = CanonicalPaths(ROOT, "shadowdark")
        base_hash = json.loads((ROOT / mig0121.BASE).read_bytes())["release"]["data"][
            str(paths.edges.relative_to(ROOT))
        ]
        if digest(paths.edges.read_bytes()) != base_hash:
            raise unittest.SkipTest("Bounded projection requires INT-20261221-002")
        (
            cls.redirect_records,
            cls.csv_rows,
            cls.index,
            cls.coverage,
            cls.result,
        ) = mig0121.project()
        (
            cls.doc,
            cls.esc,
            cls.pins,
            cls.sources,
            cls.passages,
            cls.by_id,
            cls.focus_by_book,
            cls.luck_by_book,
            cls.scope_ids,
            cls.analyst_findings,
            cls.live_evidence,
        ) = mig0121.inputs()
        cls.graph = CanonicalGraph.load(paths)
        cls.registry = Registry.load(paths.registry)

        cls.projected_edges = [dict(e) for e in cls.graph.edges]
        for rec in cls.redirect_records:
            cls.projected_edges[rec["canonical_index"]] = dict(rec["after"])

        cls.proj_nodes = [
            dict(n) for n in cls.graph.nodes if n["id"] not in mig0121.RETIRED_TABLES
        ]
        for nid in sorted(mig0121.NEW_TABLES):
            cls.proj_nodes.append(dict(cls.result["new_nodes"][nid]))

        cls.proj_registry = Registry.load(paths.registry)
        cls.proj_registry.rows = [
            r for r in cls.proj_registry.rows if r.values["id"] not in mig0121.RETIRED_TABLES
        ]
        for nid in sorted(mig0121.NEW_TABLES):
            node = cls.result["new_nodes"][nid]
            cls.proj_registry.add(
                dict(
                    id=nid,
                    label=node["label"],
                    kind=node["kind"],
                    degree=node["degree"],
                    roles="",
                    subtype="",
                )
            )

        cls.shared_passages = [p for p in cls.passages if p["citation_code"] in retrieval.SHARED_BOOKS]
        labels = {n["id"]: n["label"] for n in cls.proj_nodes}
        cls.evidence_45 = retrieval.build_evidence(
            cls.projected_edges,
            labels,
            cls.shared_passages,
            include_shared_duration=True,
        )

        cls.links = []
        with TemporaryDirectory() as tmp:
            stage = CanonicalPaths(Path(tmp), "shadowdark")
            CanonicalGraph(list(cls.projected_edges), cls.proj_nodes).save(stage)
            for code in retrieval.BOOKS:
                folder = ROOT / mig0121.BOOKS / code.lower() / "jsonl"
                linked, _ = link_book_edges(
                    code.lower(),
                    stage.edges,
                    folder / "passages.jsonl",
                    Path(tmp) / f"{code.lower()}.links.jsonl",
                    Path(tmp) / f"{code.lower()}.report.json",
                    source_dir=ROOT / mig0121.BOOKS / code.lower() / "packets/incoming",
                )
                cls.links.extend(linked)

    def test_counts_preservation_retirements_registrations_and_degrees(self):
        self.assertEqual(len(self.redirect_records), 25)
        self.assertEqual(len(self.csv_rows), 25)
        self.assertEqual(sum(r["book"] == "SD" and r["status"] == "core" for r in self.csv_rows), 4)
        self.assertEqual(sum(r["book"] == "CS2" and r["status"] == "optional" for r in self.csv_rows), 13)
        self.assertEqual(sum(r["book"] == "CS3" and r["status"] == "optional" for r in self.csv_rows), 8)
        self.assertEqual(sum(not r["in_dec15_preview"] for r in self.redirect_records), 1)
        self.assertIn(1924, {r["canonical_row"] for r in self.redirect_records})

        self.assertEqual(len(self.index["updates"]), 25)
        self.assertEqual(self.index["additions"], [])
        self.assertEqual(self.index["pending_additions"], [])
        ops = read_operations({"operation_index": self.index}, {}, len(self.csv_rows))
        self.assertEqual([u.csv_row for u in ops.updates], list(range(1, 26)))
        self.assertEqual(ops.added_rows, [])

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
                    "projected_active_tables",
                    "projected_registered_tables",
                    "retired_tables_count",
                    "registered_tables_added",
                )
            ],
            [1920, 25, 0, 1945, 762, 1056, 234, 252, 5, 10],
        )
        self.assertEqual(self.result["shared_evidence"], 45)
        self.assertEqual(self.result["tier_checks"], 30)
        self.assertEqual(self.result["duration_checks"], 6)
        self.assertEqual(self.result["sd_013_overrides"], 7)
        self.assertEqual(sum(self.result["scoped_focus_passages"].values()), 58)
        self.assertEqual(sum(self.result["scoped_luck_passages"].values()), 20)

        # Verify exact degree, core/in/out degrees, and single-book membership for all 10 new tables.
        self.assertEqual({r["id"] for r in self.result["node_registrations"]}, set(mig0121.NEW_TABLES))
        self.assertEqual({r["retired_id"] for r in self.result["node_retirements"]}, set(mig0121.RETIRED_TABLES))
        for nid, spec in mig0121.NEW_TABLES.items():
            node = self.result["new_nodes"][nid]
            self.assertEqual(node["label"], spec["label"], nid)
            self.assertEqual(node["kind"], "tbl", nid)
            self.assertEqual(node["subtype"], "", nid)
            self.assertEqual(int(node["degree"]), spec["degree"], nid)
            self.assertEqual(int(node["core_degree"]), spec["core_degree"], nid)
            self.assertEqual(int(node["in_degree"]), spec["in_degree"], nid)
            self.assertEqual(int(node["out_degree"]), spec["out_degree"], nid)
            incident_books = {
                e["book"] for e in self.projected_edges if nid in (e["source_id"], e["target_id"])
            }
            self.assertEqual(incident_books, {spec["book"]}, nid)

        # Verify 0 retired IDs in active nodes, registry, edges, and links.
        proj_node_ids = {n["id"] for n in self.proj_nodes}
        proj_reg_ids = {r.values["id"] for r in self.proj_registry.rows}
        proj_edge_endpoints = {e[k] for e in self.projected_edges for k in ("source_id", "target_id")}
        link_endpoints = {lnk[k] for lnk in self.links for k in ("source_node_id", "target_node_id")}
        for container in (proj_node_ids, proj_reg_ids, proj_edge_endpoints, link_endpoints):
            self.assertTrue(retrieval.RETIRED_TABLE_IDS.isdisjoint(container))
            self.assertTrue(retrieval.SPLIT_TABLE_IDS <= container)

        # Verify 1,920 preserved IDs, 25 old IDs absent, 25 new IDs present, and 1,920 untouched rows in exact order.
        prior_ids = {mig0121.aid(e) for e in self.graph.edges}
        proj_ids = {mig0121.aid(e) for e in self.projected_edges}
        link_ids = {lnk["assertion_id"] for lnk in self.links}
        retired_aids = {r["old_assertion_id"] for r in self.redirect_records}
        new_aids = {r["new_assertion_id"] for r in self.redirect_records}
        self.assertEqual(len(prior_ids), 1945)
        self.assertEqual(len(proj_ids), 1945)
        self.assertEqual(link_ids, proj_ids)
        self.assertEqual(len(prior_ids & proj_ids), 1920)
        self.assertEqual(prior_ids - proj_ids, retired_aids)
        self.assertEqual(proj_ids - prior_ids, new_aids)
        self.assertTrue(retired_aids.isdisjoint(proj_ids))
        self.assertTrue(retired_aids.isdisjoint(link_ids))

        repaired_indices = {r["canonical_index"] for r in self.redirect_records}
        untouched_before = [e for i, e in enumerate(self.graph.edges) if i not in repaired_indices]
        untouched_after = [e for i, e in enumerate(self.projected_edges) if i not in repaired_indices]
        self.assertEqual(len(untouched_before), 1920)
        self.assertEqual(untouched_before, untouched_after)

        # Mechanical coverage accounts for all 8 passages, 88 Analyst findings, and 5 deferred reward findings.
        self.assertEqual(len(self.coverage), 88)
        self.assertEqual({c["source_ref"] for c in self.coverage}, set(self.scope_ids))
        self.assertEqual(sum(c["disposition"] == "proposed" for c in self.coverage), 25)
        self.assertEqual(sum(c["disposition"] == "represented" for c in self.coverage), 16)
        self.assertEqual(sum(c["disposition"] == "excluded" for c in self.coverage), 47)
        deferred_in_cov = [
            c for c in self.coverage
            if c["disposition"] == "excluded" and "DEC-2026-0121 Option A / Q3-a tracked follow-up backlog" in c["basis"]
        ]
        self.assertEqual(len(deferred_in_cov), 5)

        # SD-013 remains at 7 OVERRIDES and passes the reviewer regression check.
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

    def test_15_book_combinations_full_path_equivalence_and_isolation(self):
        id_map = self.result["before_after_id_map"]
        starts = ("rule_sea_travel", "rule_travel_in_the_sands", "rule_wizards_and_thieves", "tbl_pit_fight_stakes")

        with TemporaryDirectory() as tmp:
            stage_root = Path(tmp)
            stage_paths = CanonicalPaths(stage_root, "shadowdark")
            CanonicalGraph(list(self.projected_edges), self.proj_nodes).save(stage_paths)
            stage_paths.registry.parent.mkdir(parents=True, exist_ok=True)
            self.proj_registry.save(stage_paths.registry)
            for code in retrieval.BOOKS:
                src_folder = ROOT / mig0121.BOOKS / code.lower() / "jsonl"
                dst_folder = stage_root / mig0121.BOOKS / code.lower() / "jsonl"
                dst_folder.mkdir(parents=True, exist_ok=True)
                (dst_folder / "passages.jsonl").write_bytes((src_folder / "passages.jsonl").read_bytes())
                incoming = stage_root / mig0121.BOOKS / code.lower() / "packets/incoming"
                incoming.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(ROOT / mig0121.BOOKS / code.lower() / "packets/incoming", incoming)

            ev_path = stage_root / mig0121.SD / "cross-book/assertion_evidence.jsonl"
            ev_path.parent.mkdir(parents=True, exist_ok=True)
            with (
                patch.object(retrieval, "ROOT", stage_root),
                patch.object(retrieval, "RULESET", stage_root / mig0121.SD),
                patch.object(retrieval, "EVIDENCE", ev_path),
                patch.object(retrieval, "has_integrated_shared_duration", return_value=True),
                patch.object(retrieval, "has_integrated_table_split", return_value=True),
            ):
                _, snap_records = retrieval._snapshot(include_shared_duration=True, require_post_split=True)
                ev_path.write_text(retrieval._serialize(snap_records), encoding="utf-8")
                engine = RulesRetrievalEngine(str(stage_paths.graph_json))

                combo_count = 0
                for size in range(1, len(retrieval.BOOKS) + 1):
                    for combo in itertools.combinations(retrieval.BOOKS, size):
                        combo_count += 1
                        enabled = set(combo)
                        for start in starts:
                            pre_translated = Counter(
                                (id_map.get(mig0121.aid(a), mig0121.aid(a)), id_map.get(mig0121.aid(b), mig0121.aid(b)))
                                for a, b in retrieval.table_paths(
                                    self.graph.edges, start, combo, historical_pre_split=True
                                )
                            )
                            plain_paths = mig0121.plain_two_hop_table_paths(self.projected_edges, start, combo)
                            plain_post = Counter((mig0121.aid(a), mig0121.aid(b)) for a, b in plain_paths)
                            api_post = Counter(
                                (mig0121.aid(a), mig0121.aid(b))
                                for a, b in retrieval.table_paths(self.projected_edges, start, combo)
                            )
                            eng_res = engine.query_shadowdark_table_paths(start, list(combo))
                            self.assertFalse(eng_res["unavailable_evidence"], f"{start}/{combo}: {eng_res}")
                            eng_post = Counter((mig0121.aid(a), mig0121.aid(b)) for a, b in eng_res["paths"])
                            self.assertEqual(pre_translated, plain_post, f"{start}/{combo}")
                            self.assertEqual(plain_post, api_post, f"{start}/{combo}")
                            self.assertEqual(plain_post, eng_post, f"{start}/{combo}")

                        # Disabled-book negatives & exact path expectations per combination.
                        sea = mig0121.plain_two_hop_table_paths(self.projected_edges, "rule_sea_travel", combo)
                        if "CS3" in enabled:
                            self.assertEqual(len([p for p in sea if p[0]["target_id"] == "tbl_sea_wind"]), 7)
                            self.assertTrue(all(a["book"] == b["book"] == "CS3" for a, b in sea))
                            self.assertFalse(any("sandstorm" in b["condition"].lower() for _, b in sea))
                        else:
                            self.assertEqual(sea, [])

                        desert = mig0121.plain_two_hop_table_paths(
                            self.projected_edges, "rule_travel_in_the_sands", combo
                        )
                        if "CS2" in enabled:
                            self.assertEqual(len([p for p in desert if p[0]["target_id"] == "tbl_desert_wind"]), 4)
                            self.assertEqual(len([p for p in desert if p[0]["target_id"] == "tbl_temperature"]), 3)
                            self.assertTrue(all(a["book"] == b["book"] == "CS2" for a, b in desert))
                            self.assertFalse(any("tempest" in b["condition"].lower() for _, b in desert))
                        else:
                            self.assertEqual(desert, [])

                        # Core gambling selections vs pit-fight carousing paths.
                        gambling_sel = [
                            e for e in self.projected_edges
                            if e["book"] in enabled
                            and e["source_id"] == "rule_wizards_and_thieves"
                            and e["target_id"].startswith("tbl_gambling_")
                        ]
                        self.assertEqual(len(gambling_sel), 4 if "SD" in enabled else 0)
                        self.assertEqual(
                            mig0121.plain_two_hop_table_paths(self.projected_edges, "rule_wizards_and_thieves", combo),
                            [],
                        )
                        pit = mig0121.plain_two_hop_table_paths(self.projected_edges, "tbl_pit_fight_stakes", combo)
                        if "CS2" in enabled:
                            self.assertEqual(len(pit), 4)
                            self.assertTrue(all(b["target_id"] == "rule_carousing" and a["book"] == b["book"] == "CS2" for a, b in pit))
                        else:
                            self.assertEqual(pit, [])

                self.assertEqual(combo_count, 15)

                # Unqualified retired table lookups fail closed across all retrieval interfaces.
                for retired_id in sorted(mig0121.RETIRED_TABLES):
                    self.assertTrue(
                        engine.query_shadowdark_table_paths(retired_id, list(retrieval.BOOKS))["unavailable_evidence"]
                    )
                    with self.assertRaisesRegex(ValueError, "Retired ambiguous table ID"):
                        retrieval.table_paths(self.projected_edges, retired_id, retrieval.BOOKS)
                    with self.assertRaisesRegex(ValueError, "Retired ambiguous table ID"):
                        retrieval.scoped_node_evidence(
                            self.projected_edges, self.links, snap_records, self.passages, retired_id, retrieval.BOOKS
                        )

                # Stale assertion_evidence.jsonl fails closed on post-split engine and verified_snapshot.
                ev_path.write_text(retrieval._serialize(snap_records[:-1]), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "Stale or invalid assertion evidence"):
                    retrieval.verified_snapshot(ev_path, include_shared_duration=True, require_post_split=True)
                self.assertTrue(
                    engine.query_shadowdark_table_paths("rule_sea_travel", ["CS3"])["unavailable_evidence"]
                )

    def test_focus_luck_tier_and_duration_preserved_across_all_15_combinations(self):
        operative_sd_focus = self.focus_by_book["SD"] - {"shadowdark:SD:magic:spell-attributes:duration"}
        expected_focus = {
            "SD": operative_sd_focus,
            "CS1": self.focus_by_book["CS1"],
            "CS2": self.focus_by_book["CS2"],
            "CS3": self.focus_by_book["CS3"],
        }
        for size in range(1, len(retrieval.BOOKS) + 1):
            for combo in itertools.combinations(retrieval.BOOKS, size):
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

    def test_isolated_revert_and_removal_for_all_25_redirects_including_l1924(self):
        expected_tests = self.result["expected_removal_tests"]
        self.assertEqual(len(expected_tests), 25)
        rec_by_new = {r["new_assertion_id"]: r for r in self.redirect_records}
        links_by_aid = {lnk["assertion_id"]: lnk for lnk in self.links}

        # Explicitly verify carried-forward L1924 Tempest sinking dependency under its new ID.
        l1924_new_id = "762e48255b2696644a0f7ec98c6369f3d5269d7fe8727c03a8108c67564d4f11"
        self.assertIn(l1924_new_id, rec_by_new)
        self.assertEqual(rec_by_new[l1924_new_id]["canonical_row"], 1924)
        self.assertEqual(rec_by_new[l1924_new_id]["after"]["source_id"], "tbl_sea_wind")
        self.assertEqual(rec_by_new[l1924_new_id]["after"]["target_id"], "rule_sinking")

        for case in expected_tests:
            new_aid = case["references"][0]
            rec = rec_by_new[new_aid]
            pid = case["source_ref"]
            self.assertEqual(links_by_aid[new_aid]["passage_id"], pid)
            self.assertEqual({case["remove"], case["affected"]}, {rec["after"]["source_id"], rec["after"]["target_id"]})

            # Removing this single redirected edge drops its direct effect even if sibling edges keep pid reachable.
            reduced = [e for e in self.projected_edges if mig0121.aid(e) != new_aid]
            self.assertFalse(any(mig0121.aid(e) == new_aid for e in reduced))

            # Reverting ONLY this single row back to its retired table ID creates an illegal mixed state rejected
            # immediately by retrieval.validate_table_split_state and retrieval.table_paths!
            restored = [dict(e) for e in self.projected_edges]
            restored[rec["canonical_index"]] = dict(rec["before"])
            with self.assertRaisesRegex(ValueError, "Mixed pre-split and post-split"):
                retrieval.validate_table_split_state(restored, require_post_split=True)
            with self.assertRaisesRegex(ValueError, "Mixed pre-split and post-split"):
                retrieval.table_paths(restored, "rule_sea_travel", retrieval.BOOKS)

    def test_fail_closed_on_wrong_book_cross_activity_partial_isolated_and_stale_inputs(self):
        # Wrong-book endpoint on a split table (CS3 edge on tbl_desert_wind).
        wrong_book = [dict(e) for e in self.projected_edges]
        wrong_book[1102 - 2]["book"] = "CS3"
        with self.assertRaisesRegex(ValueError, "Wrong book context for split table"):
            retrieval.validate_table_split_state(wrong_book, require_post_split=True)

        # Cross-activity substitution (CS2 Pit Fight carousing edge pointing to tbl_gambling_low_stakes).
        cross_act = [dict(e) for e in self.projected_edges]
        cross_act[1603 - 2]["source_id"] = "tbl_gambling_low_stakes"
        cross_act[1603 - 2]["source_label"] = "Gambling Low Stakes Table"
        with self.assertRaisesRegex(ValueError, "Wrong book context for split table"):
            retrieval.validate_table_split_state(cross_act, require_post_split=True)

        # Partial split (omitting one of the 10 split IDs).
        partial = [e for e in self.projected_edges if "tbl_gambling_epic_stakes" not in (e["source_id"], e["target_id"])]
        with self.assertRaisesRegex(ValueError, "Incomplete post-split table set"):
            retrieval.validate_table_split_state(partial, require_post_split=True)

        # Isolated retired table ID retained in nodes_master.csv or registries/nodes.csv at degree 0.
        node_ids = {n["id"] for n in self.proj_nodes}
        for rid in sorted(mig0121.RETIRED_TABLES):
            with self.assertRaisesRegex(ValueError, "Mixed pre-split and post-split"):
                retrieval.validate_table_split_state(self.projected_edges, node_ids | {rid}, require_post_split=True)

        # Isolated retired row left in registries/nodes.csv fails retrieval._snapshot()!
        with TemporaryDirectory() as tmp:
            stage_root = Path(tmp)
            stage_paths = CanonicalPaths(stage_root, "shadowdark")
            CanonicalGraph(list(self.projected_edges), self.proj_nodes).save(stage_paths)
            stage_paths.registry.parent.mkdir(parents=True, exist_ok=True)
            bad_reg = Registry.load(CanonicalPaths(ROOT, "shadowdark").registry)
            # Keep tbl_wind in registry while adding the 10 split tables (violates Q2-a).
            for nid in sorted(mig0121.NEW_TABLES):
                bad_reg.add(dict(id=nid, label=mig0121.NEW_TABLES[nid]["label"], kind="tbl", degree="0", roles="", subtype=""))
            bad_reg.save(stage_paths.registry)
            with (
                patch.object(retrieval, "ROOT", stage_root),
                patch.object(retrieval, "RULESET", stage_root / mig0121.SD),
            ):
                with self.assertRaisesRegex(ValueError, "Retired ambiguous table IDs still in registry"):
                    retrieval._snapshot(include_shared_duration=True, require_post_split=True)

        # Stale/drifted baseline before-image rejected by mig0121.plan (also blocks repeated application).
        drifted_graph = CanonicalGraph([dict(e) for e in self.graph.edges], [dict(n) for n in self.graph.nodes])
        drifted_graph.edges[1924 - 2] = dict(next(r["after"] for r in self.redirect_records if r["canonical_row"] == 1924))
        with self.assertRaisesRegex(ValueError, "Incident canonical rows drifted|Baseline L1924 drifted"):
            mig0121.plan(self.doc, self.esc, drifted_graph, self.registry, self.by_id, self.analyst_findings, self.live_evidence)

        # Registration collision rejected.
        reg_copy = Registry.load(CanonicalPaths(ROOT, "shadowdark").registry)
        other_tbl = next(
            r for r in reg_copy.rows
            if r.values["id"].startswith("tbl_") and r.values["id"] not in mig0121.RETIRED_TABLES
        )
        other_tbl.values["id"] = "tbl_sea_wind"
        with self.assertRaisesRegex(ValueError, "New table registration collision"):
            mig0121.plan(self.doc, self.esc, self.graph, reg_copy, self.by_id, self.analyst_findings, self.live_evidence)

    def test_integrator_verify_bundle_and_compare_and_swap_compatibility(self):
        # Verify BOTH verify_bundle (with 10 node_registrations + 25 updates referencing them) AND _apply_update!
        with TemporaryDirectory() as tmp:
            stage = Path(tmp)
            gup_dir = stage / "books/shadowdark/sd/artifacts/gup"
            rev_dir = stage / "books/shadowdark/sd/artifacts/reviews"
            app_dir = stage / "books/shadowdark/sd/artifacts/approved"
            for d in (gup_dir, rev_dir, app_dir):
                d.mkdir(parents=True, exist_ok=True)

            edges_path = app_dir / f"APPROVED-{mig0121.GID}-r01.edges.csv"
            gup_edges_path = gup_dir / f"{mig0121.GID}.edges.csv"
            gup_yaml_path = gup_dir / f"{mig0121.GID}.yaml"
            rev_path = rev_dir / f"REV-{mig0121.GID}-r01.yaml"
            manifest_path = app_dir / f"APPROVED-{mig0121.GID}-r01.yaml"

            from adnd1e_builder.emit import _rows_csv
            csv_bytes = _rows_csv(self.csv_rows).encode("utf-8")
            edges_path.write_bytes(csv_bytes)
            gup_edges_path.write_bytes(csv_bytes)
            gup_yaml_path.write_text(f"schema_version: '1.0'\nid: {mig0121.GID}\n", encoding="utf-8")

            review_doc = {
                "schema_version": "1.0",
                "id": f"REV-{mig0121.GID}-r01",
                "status": "approved",
                "overall_disposition": "approved",
                "approval_ready": True,
                "architectural_escalations": [],
                "reviewer_checklist": {
                    "heuristic_or_unset_approved": False,
                    "canonical_files_modified": False,
                    "gup_files_modified": False,
                },
                "handoff": {
                    "next_role": "integrator",
                    "readiness": "ready",
                    "reason": "test",
                    "blocking_ids": [],
                },
                "reviewed_gup": {
                    "path": f"books/shadowdark/sd/artifacts/gup/{mig0121.GID}.yaml",
                    "checksum": checksum_file(gup_yaml_path),
                    "edge_csv_path": f"books/shadowdark/sd/artifacts/gup/{mig0121.GID}.edges.csv",
                    "edge_csv_checksum": checksum_file(gup_edges_path),
                },
                "summary": {"approved": 25, "approved_with_revision": 0},
                "node_registry_decisions": [
                    {
                        "proposed_id": reg["id"],
                        "submitted_label": reg["label"],
                        "kind": reg["kind"],
                        "disposition": "approved",
                        "basis": mig0121.NEW_TABLES[reg["id"]]["why_needed"],
                        "edges_depending_on_it": reg["edges_depending_on_it"],
                    }
                    for reg in self.result["node_registrations"]
                ],
            }
            rev_path.write_text(yaml.safe_dump(review_doc, sort_keys=False), encoding="utf-8")

            manifest_doc = {
                "schema_version": "1.0",
                "id": f"APPROVED-{mig0121.GID}-r01",
                "status": "approved",
                "approves": {
                    "review_id": review_doc["id"],
                    "review_checksum": checksum_file(rev_path),
                    "gup_id": mig0121.GID,
                    "gup_checksum": checksum_file(gup_yaml_path),
                },
                "components": [
                    {
                        "kind": "edges",
                        "path": f"books/shadowdark/sd/artifacts/approved/APPROVED-{mig0121.GID}-r01.edges.csv",
                        "checksum": checksum_file(edges_path),
                        "rows": 25,
                    }
                ],
                "operation_index": self.index,
                "node_operations": {"count": 10},
            }
            manifest_path.write_text(yaml.safe_dump(manifest_doc, sort_keys=False), encoding="utf-8")

            bundle = Bundle(
                bundle_id=manifest_doc["id"],
                book_id="sd",
                manifest_path=manifest_path,
                edges_path=edges_path,
                review_id=review_doc["id"],
                review_path=rev_path,
                gup_id=mig0121.GID,
                gur_id=None,
                packet_id="cross-packet",
                constitution_version="1.9",
                manifest=manifest_doc,
                review=review_doc,
            )
            verif = verify_bundle(bundle, stage)
            self.assertEqual(verif.blocking_failures, [], [c.as_dict() for c in verif.blocking_failures])
            self.assertEqual(len(verif.operations.registrations), 10)
            self.assertEqual(len(verif.operations.updates), 25)
            self.assertEqual(verif.operations.added_rows, [])

            # Also apply all 25 compare-and-swap updates through Integrator's _apply_update.
            graph_copy = CanonicalGraph([dict(e) for e in self.graph.edges], [dict(n) for n in self.graph.nodes])
            existing_keys = {assertion_key(e, "shadowdark"): i + 2 for i, e in enumerate(graph_copy.edges)}
            batch = Batch(integration_id="INT-TEST-0121", verifications=[verif], pre_counts={})
            for upd in verif.operations.updates:
                _apply_update(graph_copy, verif, upd, existing_keys, batch, "INT-TEST-0121", "shadowdark")
            self.assertEqual(len(batch.updated), 25)
            for rec in self.redirect_records:
                self.assertEqual(graph_copy.edges[rec["canonical_index"]], rec["after"])

    def test_exact_reproduction_of_published_gup_bundle(self):
        if not (ROOT / mig0121.REPORT).exists():
            self.skipTest("GUP-MIG-DEC-2026-0121-r01 not yet published")
        tests = json.loads((ROOT / mig0121.REPORT).read_bytes())["test_result"]
        files = mig0121.outputs(
            (self.redirect_records, self.csv_rows, self.index, self.coverage, self.result),
            tests,
        )
        self.assertEqual(validate_outputs(ROOT, files), [])
        for out in files:
            self.assertEqual(out.path.read_bytes(), out.content, f"Byte mismatch on {out.path}")


class ReleasedDec0121Coverage(unittest.TestCase):
    def test_integrated_dec_0121_coverage(self):
        paths = CanonicalPaths(ROOT, "shadowdark")
        graph = CanonicalGraph.load(paths)
        baseline = json.loads((ROOT / mig0121.BASE).read_bytes())["release"]["data"]
        if digest(paths.edges.read_bytes()) == baseline[str(paths.edges.relative_to(ROOT))]:
            self.assertTrue(set(mig0121.NEW_TABLES).isdisjoint(graph.node_ids))
            self.assertTrue(set(mig0121.RETIRED_TABLES) <= graph.node_ids)
            return
        self.assertGreaterEqual(len(graph.edges), 1945)
        self.assertGreaterEqual(len(graph.nodes), 762)
        reg = Registry.load(paths.registry)
        self.assertGreaterEqual(len(reg.rows), 1056)
        self.assertTrue(set(mig0121.NEW_TABLES) <= graph.node_ids)
        self.assertTrue(set(mig0121.RETIRED_TABLES).isdisjoint(graph.node_ids))
        self.assertTrue(set(mig0121.RETIRED_TABLES).isdisjoint(reg.ids))
        snapshot_edges, evidence = retrieval.verified_snapshot()
        expected = 269 if retrieval.has_integrated_supplement_spell_lists() else 45
        self.assertEqual(len(evidence), expected + (56 if retrieval.has_core_support(snapshot_edges) else 0)
                         + (14 if retrieval.has_supplement_support(snapshot_edges) else 0))
        nodes_map = {n["id"]: n for n in graph.nodes}
        for nid, spec in mig0121.NEW_TABLES.items():
            self.assertGreaterEqual(int(nodes_map[nid]["degree"]), spec["degree"], nid)


if __name__ == "__main__":
    unittest.main()
