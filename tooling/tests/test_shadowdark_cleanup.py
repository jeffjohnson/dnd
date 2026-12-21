"""Shadowdark 1.3 projection, identity preservation and release boundaries."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for folder in ("common", "builder/src", "integrator/src"):
    sys.path.insert(0, str(ROOT / "tooling" / folder))

from adnd1e_builder import shadowdark_cleanup as cleanup
from adnd1e_builder.duplicates import CanonicalEdges
from adnd1e_builder.registry import NodeRegistry
from adnd1e_builder.rules_retrieval import RulesRetrievalEngine
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from adnd1e_integrator.migration import MigrationError, read_plan
from shadowdark import taxonomy


class TaxonomyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = taxonomy.decision()
        cls.ops = cls.doc["canonical_migration"]["node_reclassifications"]
        cls.graph = CanonicalGraph.load(CanonicalPaths(ROOT, "shadowdark"))
        cls.registry = Registry.load(cleanup.BASE / "registries/nodes.csv")
        cls.old_ids = cls.graph.node_ids
        if "subtype" not in cls.graph.nodes[0]:
            taxonomy.apply(cls.graph.nodes, cls.registry, cls.ops)
        cls.nodes = {n["id"]: n for n in cls.graph.nodes}
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.paths = CanonicalPaths(Path(tmp.name), "shadowdark")
        cls.graph.save(cls.paths)
        path = cls.paths.canonical_dir.parent / "registries/nodes.csv"
        path.parent.mkdir()
        cls.registry.save(path)
        cls.registered = NodeRegistry.load(path)
        cls.engine = RulesRetrievalEngine(str(cls.paths.graph_json))

    def test_tax01_stats(self):
        stats = {nid for nid, n in self.nodes.items() if n["kind"] == "stat"}
        self.assertEqual(stats, {"abil_"+k for k in
            "strength dexterity constitution intelligence wisdom charisma".split()})
        self.assertTrue(all(self.nodes[k]["subtype"] == "primary_attribute" for k in stats))

    def test_tax02_features(self):
        self.assertEqual(self.nodes["abil_backstab"]["subtype"], "class_feature")
        self.assertEqual(self.nodes["abil_dark_adapted"]["subtype"], "monster_trait")
        self.assertNotEqual(self.nodes["abil_strength"]["kind"], "feature")

    def test_tax03_modifier(self):
        node = self.nodes["abil_stat_modifier"]
        self.assertEqual((node["kind"], node["subtype"]), ("derived_stat", "modifier"))

    def test_tax04_no_identity_drift(self):
        self.assertEqual(self.graph.node_ids, self.old_ids)
        for e in self.graph.edges:
            self.assertTrue({e["source_id"], e["target_id"]} <= self.old_ids)

    def test_tax05_gated_traversal(self):
        for stat in ("abil_strength", "abil_dexterity"):
            self.assertTrue(self.engine.visible_mechanics(stat))
        self.assertFalse(self.engine.visible_mechanics("abil_backstab"))
        self.assertTrue(self.engine.visible_mechanics("abil_backstab", {"abil_backstab"}))

    def test_tax06_legacy_replay(self):
        canonical = CanonicalEdges.load(self.paths.edges, ruleset_id="shadowdark")
        for op in self.ops:
            nid = self.registered.resolve(op["id"], op["before"]["label"]).resolved_id
            self.assertEqual(nid, op["id"])
            node = self.registered.get(nid)
            self.assertEqual((node.kind, node.subtype), (op["kind"], op["subtype"]))
        for e in self.graph.edges:
            self.assertEqual(len(canonical.exact_matches(e)), 1)
        with self.assertRaises(ValueError):
            taxonomy.validate_nodes([dict(self.nodes["abil_strength"], kind="abil")])

    def test_tax07_synthetic_5e_profile(self):
        # Round-trip a separate profile. No Shadowdark mappings apply to these IDs.
        kinds = ["stat", "derived_stat", "skill", "saving_throw", "proficiency", "feature"]
        ids = ["strength", "str_modifier", "athletics", "str_save", "armor", "action_surge"]
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "5e/nodes.csv"
            path.parent.mkdir()
            path.write_text("id,label,kind,degree,roles,subtype\n" + "".join(
                f"{nid},{nid},{kind},1,,{sub}\n" for nid, kind, sub in zip(ids, kinds,
                ["primary_attribute", "modifier", "", "", "", "class_feature"])))
            reg = NodeRegistry.load(path)
            self.assertEqual([reg.get(nid).kind for nid in ids], kinds)
            self.assertEqual(reg.get("action_surge").subtype, "class_feature")

    def test_tax08_export(self):
        export = json.loads(self.paths.graph_json.read_bytes())
        self.assertEqual(export["meta"]["schema_version"], "1.3")
        self.assertEqual(export["edges"], self.graph.edges)
        self.assertEqual(CanonicalGraph.load(self.paths).nodes, self.graph.nodes)
        self.assertEqual(export["nodes"], self.graph.to_graph_json()["nodes"])
        self.assertEqual(self.paths.nodes.read_text().splitlines()[0],
                         "id,label,kind,degree,core_degree,in_degree,out_degree,subtype")

    def test_tax09_authority(self):
        passages = {p["passage_id"]: p for path in cleanup.BOOKS.glob("*/jsonl/passages.jsonl")
                    for p in map(json.loads, path.read_text().splitlines())}
        for op in self.ops:
            p = passages[op["passage_id"]]
            self.assertEqual((op["source_sha256"], op["page"]), (p["source_sha256"], p["page_start"]))
            if op["subtype"] not in ("modifier", "monster_trait"):
                self.assertIn(op["before"]["label"], p["bold_terms"])

    def test_fail_closed_direct_plan(self):
        prov = {"decision_inputs": [dict(id=taxonomy.DECISION, checksum="sha256:" + taxonomy.PIN,
            path=f"rulesets/shadowdark/escalations/decisions/{taxonomy.DECISION}.yaml")]}
        for prefix, name in (("canonical", "canonical_edges"), ("registry", "nodes_registry")):
            base = self.doc["baseline"][name]
            for suffix, key in (("source", "path"), ("checksum", "checksum"), ("rows_read", "rows")):
                prov[prefix + "_" + suffix] = base[key]
        gup = dict(operation_model="decision_migration_v4", ruleset_id="shadowdark", book_id="sd",
                   authority=[taxonomy.DECISION], artifact_kind="decision_migration", provenance=prov,
                   node_changes=dict(reclassifications=self.ops), canonical_changes=[], canonical_removals=[])
        self.assertEqual(read_plan(gup).operation_count, 38)
        for change in (dict(edge_csv="extra"), dict(canonical_changes=[{}]), dict(ruleset_id="adnd1e"),
                       dict(provenance={}), dict(node_changes=dict(reclassifications=self.ops[:-1]))):
            with self.assertRaises(MigrationError):
                read_plan(dict(gup, **change))
        bad = copy.deepcopy(gup)
        bad["node_changes"]["reclassifications"][0]["kind"] = "stat"
        with self.assertRaises(MigrationError):
            read_plan(bad)

    def test_supplement_evidence_and_focus(self):
        links = [json.loads(line) for p in cleanup.BOOKS.glob("*/jsonl/edge_passage_links.jsonl")
                 for line in p.read_text().splitlines()]
        self.assertEqual(len({r["assertion_id"] for r in links}), len(self.graph.edges))
        self.assertEqual(sum(bool(r.get("supporting_passage_ids")) for r in links), 4)
        self.assertFalse([r for r in links if r["match_status"] == "unresolved"])
        for r in links:
            if r["cited_section"] == "CONTROL WEATHER" and r["target_node_id"] == "spell_control_water":
                self.assertEqual(r["passage_section"], "CONTROL WATER")
                self.assertTrue(r["citation_defect"])
        for r in links:
            if r["book_id"] != "sd":
                self.assertFalse(r["citation_defect"])
            if r["source_node_id"] == "rule_focus" and r["target_node_id"] == "spell_sending":
                self.assertIn("instant", r["semantic_warning"])
