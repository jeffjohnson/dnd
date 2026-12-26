"""DEC-2026-0122 Pit Fighting rewards migration, 15-combo path parity, and negative guards.

Never mutates canonical files, registries, or live sidecars.
"""
from collections import Counter
import itertools
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[2]
for name in ("common", "builder/src", "integrator/src"):
    sys.path.insert(0, str(ROOT / "tooling" / name))

from adnd1e_builder import shadowdark_0122 as mig0122
from adnd1e_builder.emit import _rows_csv
from adnd1e_builder.rules_retrieval import RulesRetrievalEngine
from adnd1e_integrator.bundles import Bundle
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from adnd1e_integrator.checksums import checksum_file
from adnd1e_integrator.integrate import verify_bundle
from adnd1e_integrator.operations import read_operations
from artifact_io import digest, validate_outputs
from shadowdark import retrieval
from shadowdark.jsonl.link_edges import link_book_edges


class Dec0122PitFightRewardsProjection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        paths = CanonicalPaths(ROOT, "shadowdark")
        base_hash = json.loads((ROOT / mig0122.BASE).read_bytes())["release"]["data"][
            str(paths.edges.relative_to(ROOT))
        ]
        if digest(paths.edges.read_bytes()) != base_hash:
            raise unittest.SkipTest("Bounded projection requires INT-20261222-001")
        (
            cls.addition_records,
            cls.csv_rows,
            cls.index,
            cls.coverage,
            cls.result,
        ) = mig0122.project()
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
        ) = mig0122.inputs()
        cls.graph = CanonicalGraph.load(paths)
        cls.registry = Registry.load(paths.registry)

        cls.projected_edges = [*[dict(e) for e in cls.graph.edges], *[dict(r) for r in cls.csv_rows]]
        affected_after = {nid: dict(info["after"]) for nid, info in cls.result["affected_endpoints"].items()}
        cls.proj_nodes = [
            dict(affected_after.get(n["id"], n)) for n in cls.graph.nodes
        ]
        cls.proj_registry = Registry.load(paths.registry)
        for r in cls.proj_registry.rows:
            nid = r.values["id"]
            if nid in affected_after:
                r.values["degree"] = affected_after[nid]["degree"]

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
                folder = ROOT / mig0122.BOOKS / code.lower() / "jsonl"
                linked, _ = link_book_edges(
                    code.lower(),
                    stage.edges,
                    folder / "passages.jsonl",
                    Path(tmp) / f"{code.lower()}.links.jsonl",
                    Path(tmp) / f"{code.lower()}.report.json",
                    source_dir=ROOT / mig0122.BOOKS / code.lower() / "packets/incoming",
                )
                cls.links.extend(linked)

    def test_exact_projection_counts_degrees_links_evidence_and_coverage(self):
        self.assertEqual(len(self.addition_records), 5)
        self.assertEqual(len(self.csv_rows), 5)
        self.assertTrue(all(r["book"] == "CS2" and r["page"] == "21" and r["status"] == "optional" for r in self.csv_rows))
        self.assertEqual(
            [(r["source_id"], r["edge_type"], r["target_id"]) for r in self.csv_rows],
            [
                ("tbl_pit_fight_low_stakes", "RESOLVED_BY", "tbl_treasure_0_3"),
                ("tbl_pit_fight_mid_stakes", "RESOLVED_BY", "tbl_treasure_4_6"),
                ("tbl_pit_fight_high_stakes", "RESOLVED_BY", "tbl_treasure_7_9"),
                ("tbl_pit_fight_epic_stakes", "RESOLVED_BY", "tbl_treasure_10_plus"),
                ("tbl_pit_fight_epic_stakes", "TRIGGERS", "spell_wish"),
            ],
        )

        # Operation index: 5 additions, 0 pending_additions, 0 updates.
        self.assertEqual(len(self.index["additions"]), 5)
        self.assertEqual(self.index["pending_additions"], [])
        self.assertEqual(self.index["updates"], [])
        ops = read_operations({"operation_index": self.index}, {}, len(self.csv_rows))
        self.assertEqual(ops.added_rows, [1, 2, 3, 4, 5])
        self.assertEqual(ops.updates, [])

        # Exact projected totals.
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
                    "cs2_links_projected",
                    "shared_evidence",
                    "tier_checks",
                    "duration_checks",
                    "sd_013_overrides",
                )
            ],
            [1945, 0, 5, 1950, 762, 1056, 174, 45, 30, 6, 7],
        )
        self.assertEqual(sum(self.result["scoped_focus_passages"].values()), 58)
        self.assertEqual(sum(self.result["scoped_luck_passages"].values()), 20)
        self.assertEqual(len(self.result["projected_snapshots"]["files"]), 9)
        self.assertFalse(any(k.endswith("edge_link_report.json") for k in self.result["projected_snapshots"]["files"]))

        # Original 1,945 rows byte-for-byte in exact order + 5 appended rows; 0 collisions / self-loops.
        self.assertEqual(self.projected_edges[:1945], self.graph.edges)
        self.assertEqual(len({mig0122.aid(e) for e in self.projected_edges}), 1950)
        self.assertFalse(any(e["source_id"] == e["target_id"] for e in self.projected_edges))

        # Only 9 endpoints changed degrees (+2 epic, +1 each other); Core degrees & monster_djinni unchanged.
        self.assertEqual(set(self.result["affected_endpoints"]), set(mig0122.EXPECTED_ENDPOINT_DEGREES))
        old_nodes = {n["id"]: n for n in self.graph.nodes}
        new_nodes = {n["id"]: n for n in self.proj_nodes}
        for nid, spec in mig0122.EXPECTED_ENDPOINT_DEGREES.items():
            cur = new_nodes[nid]
            self.assertEqual(
                (int(cur["degree"]), int(cur["core_degree"]), int(cur["in_degree"]), int(cur["out_degree"])),
                spec["after"],
                nid,
            )
            self.assertEqual(cur["core_degree"], old_nodes[nid]["core_degree"], nid)
        for nid in old_nodes.keys() - set(mig0122.EXPECTED_ENDPOINT_DEGREES):
            self.assertEqual(new_nodes[nid], old_nodes[nid], nid)
        self.assertEqual(int(new_nodes["monster_djinni"]["degree"]), 1)

        # All 4 link reports: 0 citation defects, 0 semantic warnings, 174 CS2 links, 1,950 total links.
        for code, summary in self.result["links"].items():
            for field in ("citation_defects", "source_conflicts", "unresolved_edges", "semantic_warnings"):
                self.assertEqual(summary[field], 0, f"{code}.{field}")
        self.assertEqual(len(self.links), 1950)

        # Mechanical coverage accounts for all 48 Analyst findings across 4 passages.
        self.assertEqual(len(self.coverage), 48)
        self.assertEqual({c["source_ref"] for c in self.coverage}, set(self.scope_ids))
        self.assertEqual(sum(c["disposition"] == "proposed" for c in self.coverage), 5)
        self.assertEqual(sum(c["disposition"] == "represented" for c in self.coverage), 13)
        self.assertEqual(sum(c["disposition"] == "excluded" for c in self.coverage), 30)
        djinni_cov = [c for c in self.coverage if "djinni" in c["effect"].lower() and c["disposition"] == "excluded"]
        self.assertEqual(len(djinni_cov), 1)
        self.assertTrue(djinni_cov[0]["basis"].startswith("mention_only"))
        self.assertNotIn("references", djinni_cov[0])
        deferred_cov = [
            c for c in self.coverage
            if c["disposition"] == "excluded" and "deferred_to_analyst tracked follow-up" in c["basis"]
        ]
        self.assertEqual(len(deferred_cov), 8)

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

    def test_all_15_book_combinations_path_parity_and_scoped_evidence_isolation(self):
        expected_pit = {
            (f"tbl_pit_fight_{lvl}_stakes", "MODIFIES", "rule_carousing")
            for lvl in ("low", "mid", "high", "epic")
        } | {
            ("tbl_pit_fight_low_stakes", "RESOLVED_BY", "tbl_treasure_0_3"),
            ("tbl_pit_fight_mid_stakes", "RESOLVED_BY", "tbl_treasure_4_6"),
            ("tbl_pit_fight_high_stakes", "RESOLVED_BY", "tbl_treasure_7_9"),
            ("tbl_pit_fight_epic_stakes", "RESOLVED_BY", "tbl_treasure_10_plus"),
            ("tbl_pit_fight_epic_stakes", "TRIGGERS", "spell_wish"),
        }
        starts = ("rule_wizards_and_thieves", "tbl_pit_fight_stakes", "rule_sea_travel", "rule_travel_in_the_sands")

        with TemporaryDirectory() as tmp:
            stage_root = Path(tmp)
            stage_paths = CanonicalPaths(stage_root, "shadowdark")
            CanonicalGraph(list(self.projected_edges), self.proj_nodes).save(stage_paths)
            stage_paths.registry.parent.mkdir(parents=True, exist_ok=True)
            self.proj_registry.save(stage_paths.registry)
            for code in retrieval.BOOKS:
                src_folder = ROOT / mig0122.BOOKS / code.lower() / "jsonl"
                dst_folder = stage_root / mig0122.BOOKS / code.lower() / "jsonl"
                dst_folder.mkdir(parents=True, exist_ok=True)
                (dst_folder / "passages.jsonl").write_bytes((src_folder / "passages.jsonl").read_bytes())
                incoming = stage_root / mig0122.BOOKS / code.lower() / "packets/incoming"
                incoming.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(ROOT / mig0122.BOOKS / code.lower() / "packets/incoming", incoming)

            ev_path = stage_root / mig0122.SD / "cross-book/assertion_evidence.jsonl"
            ev_path.parent.mkdir(parents=True, exist_ok=True)
            with (
                patch.object(retrieval, "ROOT", stage_root),
                patch.object(retrieval, "RULESET", stage_root / mig0122.SD),
                patch.object(retrieval, "EVIDENCE", ev_path),
                patch.object(retrieval, "has_integrated_shared_duration", return_value=True),
                patch.object(retrieval, "has_integrated_table_split", return_value=True),
            ):
                _, snap_records = retrieval._snapshot(include_shared_duration=True, require_post_split=True)
                ev_path.write_text(retrieval._serialize(snap_records), encoding="utf-8")
                engine = RulesRetrievalEngine(str(stage_paths.graph_json))

                combo_count = 0
                cs2_sets = 0
                non_cs2_sets = 0
                for size in range(1, len(retrieval.BOOKS) + 1):
                    for combo in itertools.combinations(retrieval.BOOKS, size):
                        combo_count += 1
                        enabled = set(combo)
                        for start in starts:
                            plain_paths = mig0122.plain_two_hop_table_paths(self.projected_edges, start, combo)
                            plain_c = Counter((mig0122.aid(a), mig0122.aid(b)) for a, b in plain_paths)
                            api_c = Counter(
                                (mig0122.aid(a), mig0122.aid(b))
                                for a, b in retrieval.table_paths(self.projected_edges, start, combo)
                            )
                            eng_res = engine.query_shadowdark_table_paths(start, list(combo))
                            self.assertFalse(eng_res["unavailable_evidence"], f"{start}/{combo}: {eng_res}")
                            eng_c = Counter((mig0122.aid(a), mig0122.aid(b)) for a, b in eng_res["paths"])
                            self.assertEqual(plain_c, api_c, f"{start}/{combo}")
                            self.assertEqual(plain_c, eng_c, f"{start}/{combo}")

                        # Negative isolation: rule_wizards_and_thieves has 0 two-hop table paths in all 15 sets.
                        self.assertEqual(
                            mig0122.plain_two_hop_table_paths(self.projected_edges, "rule_wizards_and_thieves", combo),
                            [],
                        )
                        pit = mig0122.plain_two_hop_table_paths(self.projected_edges, "tbl_pit_fight_stakes", combo)
                        if "CS2" in enabled:
                            cs2_sets += 1
                            observed = {(a["target_id"], b["edge_type"], b["target_id"]) for a, b in pit}
                            self.assertEqual(len(pit), 9, combo)
                            self.assertEqual(observed, expected_pit, combo)
                            self.assertFalse(any(b["target_id"] == "monster_djinni" for _, b in pit))
                        else:
                            non_cs2_sets += 1
                            self.assertEqual(pit, [], combo)

                self.assertEqual((combo_count, cs2_sets, non_cs2_sets), (15, 8, 7))

                # Stale assertion_evidence.jsonl fails closed on engine & verified_snapshot.
                ev_path.write_text(retrieval._serialize(snap_records[:-1]), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "Stale or invalid assertion evidence"):
                    retrieval.verified_snapshot(ev_path, include_shared_duration=True, require_post_split=True)
                self.assertTrue(
                    engine.query_shadowdark_table_paths("tbl_pit_fight_stakes", ["CS2"])["unavailable_evidence"]
                )

        # scoped_node_evidence excludes disabled prose while retaining enabled consumer passages.
        for target_id, cs2_pid in (
            ("tbl_treasure_0_3", "shadowdark:CS2:gameplay:pit-fighting"),
            ("tbl_treasure_4_6", "shadowdark:CS2:gameplay:pit-fighting:mid-stakes-table"),
            ("tbl_treasure_7_9", "shadowdark:CS2:gameplay:pit-fighting:high-stakes-table"),
            ("tbl_treasure_10_plus", "shadowdark:CS2:gameplay:pit-fighting:epic-stakes-table"),
            ("spell_wish", "shadowdark:CS2:gameplay:pit-fighting:epic-stakes-table"),
        ):
            sd_only = retrieval.scoped_node_evidence(
                self.projected_edges, self.links, self.evidence_45, self.passages, target_id, ["SD"],
                require_shared_duration_evidence=True,
            )
            cs2_only = retrieval.scoped_node_evidence(
                self.projected_edges, self.links, self.evidence_45, self.passages, target_id, ["CS2"],
                require_shared_duration_evidence=True,
            )
            both = retrieval.scoped_node_evidence(
                self.projected_edges, self.links, self.evidence_45, self.passages, target_id, ["SD", "CS2"],
                require_shared_duration_evidence=True,
            )
            self.assertTrue(sd_only["passages"])
            self.assertTrue(all(p.startswith("shadowdark:SD:") for p in sd_only["passages"]))
            self.assertNotIn(cs2_pid, sd_only["passages"])
            self.assertEqual(cs2_only["passages"], [cs2_pid])
            self.assertEqual(set(both["passages"]), set(sd_only["passages"]) | {cs2_pid})

    def test_isolated_removal_of_each_addition_and_negative_rejections(self):
        expected_tests = self.result["expected_removal_tests"]
        self.assertEqual(len(expected_tests), 5)
        expected_all = {
            (f"tbl_pit_fight_{lvl}_stakes", "MODIFIES", "rule_carousing")
            for lvl in ("low", "mid", "high", "epic")
        } | {
            ("tbl_pit_fight_low_stakes", "RESOLVED_BY", "tbl_treasure_0_3"),
            ("tbl_pit_fight_mid_stakes", "RESOLVED_BY", "tbl_treasure_4_6"),
            ("tbl_pit_fight_high_stakes", "RESOLVED_BY", "tbl_treasure_7_9"),
            ("tbl_pit_fight_epic_stakes", "RESOLVED_BY", "tbl_treasure_10_plus"),
            ("tbl_pit_fight_epic_stakes", "TRIGGERS", "spell_wish"),
        }

        # 1) Isolated removal of each of the 5 new assertions drops ONLY its precise path; all 8 siblings stay intact.
        for case in expected_tests:
            removed_aid = case["references"][0]
            dropped_triple = (case["via_table"], case["edge_type"], case["target_id"])
            reduced = [e for e in self.projected_edges if mig0122.aid(e) != removed_aid]
            self.assertEqual(len(reduced), 1949)
            plain_red = mig0122.plain_two_hop_table_paths(reduced, "tbl_pit_fight_stakes", retrieval.BOOKS)
            api_red = list(retrieval.table_paths(reduced, "tbl_pit_fight_stakes", retrieval.BOOKS))
            self.assertEqual(plain_red, api_red)
            remaining = {(a["target_id"], b["edge_type"], b["target_id"]) for a, b in plain_red}
            self.assertEqual(len(plain_red), 8)
            self.assertNotIn(dropped_triple, remaining)
            self.assertEqual(remaining, expected_all - {dropped_triple})

        # 2) Reject wrong-tier substitution (e.g., low_stakes -> tbl_treasure_4_6).
        wrong_tier_doc = yaml.safe_load((ROOT / mig0122.DEC).read_bytes())
        wrong_tier_doc["canonical_migration"]["additions"][0]["row"]["target_id"] = "tbl_treasure_4_6"
        wrong_tier_doc["canonical_migration"]["additions"][0]["row"]["target_label"] = "Treasure 4-6 Table"
        with self.assertRaises(ValueError):
            mig0122.plan(wrong_tier_doc, self.esc, self.graph, self.registry, self.by_id, self.analyst_findings)

        # 3) Reject gambling leakage (reward row attached to tbl_gambling_low_stakes in CS2 fails split validator).
        gambling_leak = [dict(e) for e in self.projected_edges]
        gambling_leak[-5]["source_id"] = "tbl_gambling_low_stakes"
        gambling_leak[-5]["source_label"] = "Gambling Low Stakes Table"
        with self.assertRaisesRegex(ValueError, "Wrong book context for split table"):
            retrieval.validate_table_split_state(gambling_leak, require_post_split=True)

        # 4) Reject a monster_djinni creature trigger (Option B forbidden under Option A ruling).
        djinni_doc = yaml.safe_load((ROOT / mig0122.DEC).read_bytes())
        djinni_doc["canonical_migration"]["additions"][4]["row"]["target_id"] = "monster_djinni"
        djinni_doc["canonical_migration"]["additions"][4]["row"]["target_label"] = "Djinni"
        with self.assertRaises(ValueError):
            mig0122.plan(djinni_doc, self.esc, self.graph, self.registry, self.by_id, self.analyst_findings)

        # 5) Reject incomplete delta (fewer than 5 additions).
        incomplete_doc = yaml.safe_load((ROOT / mig0122.DEC).read_bytes())
        incomplete_doc["canonical_migration"]["additions"].pop()
        with self.assertRaisesRegex(ValueError, "Expected exactly 5 Option A additions"):
            mig0122.plan(incomplete_doc, self.esc, self.graph, self.registry, self.by_id, self.analyst_findings)

        # 6) Reject duplicate/already-applied baseline (blocks repeated application).
        already_applied = CanonicalGraph(list(self.projected_edges), list(self.proj_nodes))
        with self.assertRaisesRegex(ValueError, "Expected 1945 baseline edges"):
            mig0122.plan(self.doc, self.esc, already_applied, self.proj_registry, self.by_id, self.analyst_findings)

    def test_carried_forward_focus_luck_l1924_tier_and_duration_lookups(self):
        # Carried-forward L1924 Tempest sinking dependency remains intact.
        self.assertTrue(
            any(
                mig0122.aid(e) == mig0122.L1924_TEMPEST_SINKING_AID
                and e["source_id"] == "tbl_sea_wind"
                and e["target_id"] == "rule_sinking"
                for e in self.projected_edges
            )
        )
        # Removing L1924 drops Tempest sinking path from rule_sea_travel.
        without_l1924 = [e for e in self.projected_edges if mig0122.aid(e) != mig0122.L1924_TEMPEST_SINKING_AID]
        sea_paths = list(retrieval.table_paths(without_l1924, "rule_sea_travel", ["CS3"]))
        self.assertEqual(len(sea_paths), 6)
        self.assertFalse(any(b["target_id"] == "rule_sinking" for _, b in sea_paths))

        # 58 operative Focus passages + 20 Luck Token passages across all 15 book combinations.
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

        # 30 shared tier lookups + 6 shared Focus duration lookups.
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

    def test_integrator_verify_bundle_compatibility(self):
        with TemporaryDirectory() as tmp:
            stage = Path(tmp)
            gup_dir = stage / "books/shadowdark/sd/artifacts/gup"
            rev_dir = stage / "books/shadowdark/sd/artifacts/reviews"
            app_dir = stage / "books/shadowdark/sd/artifacts/approved"
            for d in (gup_dir, rev_dir, app_dir):
                d.mkdir(parents=True, exist_ok=True)

            edges_path = app_dir / f"APPROVED-{mig0122.GID}-r01.edges.csv"
            gup_edges_path = gup_dir / f"{mig0122.GID}.edges.csv"
            gup_yaml_path = gup_dir / f"{mig0122.GID}.yaml"
            rev_path = rev_dir / f"REV-{mig0122.GID}-r01.yaml"
            manifest_path = app_dir / f"APPROVED-{mig0122.GID}-r01.yaml"

            csv_bytes = _rows_csv(self.csv_rows).encode("utf-8")
            edges_path.write_bytes(csv_bytes)
            gup_edges_path.write_bytes(csv_bytes)
            gup_yaml_path.write_text(f"schema_version: '1.0'\nid: {mig0122.GID}\n", encoding="utf-8")

            review_doc = {
                "schema_version": "1.0",
                "id": f"REV-{mig0122.GID}-r01",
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
                    "path": f"books/shadowdark/sd/artifacts/gup/{mig0122.GID}.yaml",
                    "checksum": checksum_file(gup_yaml_path),
                    "edge_csv_path": f"books/shadowdark/sd/artifacts/gup/{mig0122.GID}.edges.csv",
                    "edge_csv_checksum": checksum_file(gup_edges_path),
                },
                "summary": {"approved": 5, "approved_with_revision": 0},
                "node_registry_decisions": [],
            }
            rev_path.write_text(yaml.safe_dump(review_doc, sort_keys=False), encoding="utf-8")

            manifest_doc = {
                "schema_version": "1.0",
                "id": f"APPROVED-{mig0122.GID}-r01",
                "status": "approved",
                "approves": {
                    "review_id": review_doc["id"],
                    "review_checksum": checksum_file(rev_path),
                    "gup_id": mig0122.GID,
                    "gup_checksum": checksum_file(gup_yaml_path),
                },
                "components": [
                    {
                        "kind": "edges",
                        "path": f"books/shadowdark/sd/artifacts/approved/APPROVED-{mig0122.GID}-r01.edges.csv",
                        "checksum": checksum_file(edges_path),
                        "rows": 5,
                    }
                ],
                "operation_index": self.index,
                "node_operations": {"count": 0},
            }
            manifest_path.write_text(yaml.safe_dump(manifest_doc, sort_keys=False), encoding="utf-8")

            bundle = Bundle(
                bundle_id=manifest_doc["id"],
                book_id="sd",
                manifest_path=manifest_path,
                edges_path=edges_path,
                review_id=review_doc["id"],
                review_path=rev_path,
                gup_id=mig0122.GID,
                gur_id=None,
                packet_id="cross-packet",
                constitution_version="1.9",
                manifest=manifest_doc,
                review=review_doc,
            )
            verif = verify_bundle(bundle, stage)
            self.assertEqual(verif.blocking_failures, [], [c.as_dict() for c in verif.blocking_failures])
            self.assertEqual(verif.operations.registrations, [])
            self.assertEqual(verif.operations.updates, [])
            self.assertEqual(verif.operations.added_rows, [1, 2, 3, 4, 5])

    def test_exact_reproduction_of_published_gup_bundle(self):
        if not (ROOT / mig0122.REPORT).exists():
            self.skipTest("GUP-MIG-DEC-2026-0122-r01 not yet published")
        tests = json.loads((ROOT / mig0122.REPORT).read_bytes())["test_result"]
        files = mig0122.outputs(
            (self.addition_records, self.csv_rows, self.index, self.coverage, self.result),
            tests,
        )
        self.assertEqual(validate_outputs(ROOT, files), [])
        for out in files:
            self.assertEqual(out.path.read_bytes(), out.content, f"Byte mismatch on {out.path}")


class ReleasedDec0122Coverage(unittest.TestCase):
    def test_integrated_dec_0122_coverage(self):
        paths = CanonicalPaths(ROOT, "shadowdark")
        graph = CanonicalGraph.load(paths)
        baseline = json.loads((ROOT / mig0122.BASE).read_bytes())["release"]["data"]
        expected_aids = {spec["assertion_id"] for spec in mig0122.ADDITION_SPECS}
        live_aids = {mig0122.aid(e) for e in graph.edges}
        if digest(paths.edges.read_bytes()) == baseline[str(paths.edges.relative_to(ROOT))]:
            self.assertTrue(expected_aids.isdisjoint(live_aids))
            return
        self.assertGreaterEqual(len(graph.edges), 1950)
        self.assertGreaterEqual(len(graph.nodes), 762)
        self.assertTrue(expected_aids <= live_aids)
        snapshot_edges, evidence = retrieval.verified_snapshot()
        expected = 269 if retrieval.has_integrated_supplement_spell_lists() else 45
        self.assertEqual(len(evidence), expected + (56 if retrieval.has_core_support(snapshot_edges) else 0)
                         + (14 if retrieval.has_supplement_support(snapshot_edges) else 0))
        nodes_map = {n["id"]: n for n in graph.nodes}
        for nid, spec in mig0122.EXPECTED_ENDPOINT_DEGREES.items():
            self.assertGreaterEqual(int(nodes_map[nid]["degree"]), spec["after"][0], nid)


if __name__ == "__main__":
    unittest.main()
