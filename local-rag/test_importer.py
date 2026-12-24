"""Synthetic fixtures only. Never invoke the repository loader or the live destination."""
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ladybug

import build_database as imp


def fixture():
    books = [dict(citation_code=code, book_id=code.lower(), title=code, source_authority="test")
             for code in ("SD", "CS1")]
    nodes = [dict(id=x, label=x, kind="test", degree=4, core_degree=3, in_degree=2, out_degree=2)
             for x in ("sample", "other")]
    passages = [dict(passage_id=pid, citation_code=code, section="Sample", context_header="Sample > test",
                     text="Example's text\n| one | 二 |", unit_type="rule", page_start=1, page_end=2,
                     is_optional=code != "SD", has_table=True, source_id="test", source_file="example.md",
                     next_passage_id="two" if pid == "one" else None,
                     parent_passage_id="one" if pid == "two" else None)
                for pid, code in [("one", "SD"), ("two", "SD"), ("extra", "CS1")]]
    edges, links = [], []
    for status, selected, candidates in [("exact_page_section", "one", ["one"]),
                                         ("multi_passage_shared", None, ["one", "two"]),
                                         ("citation_source_conflict", "two", ["one", "two"]),
                                         ("unresolved", None, []), ("supplement", "extra", ["extra"])]:
        core = status != "supplement"
        edge = dict(source_id="sample", target_id="other", edge_type="TEST", aspect=status,
                    condition="", polarity="neutral", book="SD" if core else "CS1", page="1",
                    section="Sample", status="core" if core else "optional")
        edges.append(edge)
        links.append(dict(citation_code=edge["book"], assertion_id=imp.compute_assertion_id("shadowdark", edge),
                              match_status=status, citation_defect=not selected or len(candidates)>1,
                              candidate_passage_ids=candidates, passage_id=selected))
    evidence = [dict(assertion_id=links[2]["assertion_id"], passage_id="extra", role="conflict", primary=False)]
    return dict(nodes=nodes, edges=edges, books=books, passages=passages, links=links,
                evidence=evidence, pins={"example": "fixture"})


class ImportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "test.lbug"
        self.data = fixture()
        self.plan = imp.project(**self.data)

    def test_roundtrip(self):
        imp.build(self.path, self.plan, lambda: self.plan.pins)
        imp.verify(self.path, self.plan)
        with ladybug.Database(self.path, read_only=True, **imp.OPTIONS) as db, ladybug.Connection(db) as conn:
            def query(q):
                return conn.execute(q).get_all()
            self.assertEqual(query("MATCH (:Entity)-[m:MECHANIC]->(:Entity) RETURN count(m)"), [[5]])
            self.assertEqual(query("MATCH (:Entity)-[:SUBJECT_OF]->(a:Assertion)-[c:CITATION]->(p:Passage) "
                                   "WHERE c.selected RETURN p.id ORDER BY p.id"), [["extra"], ["one"]])
            self.assertEqual(query("MATCH (:Entity {id:'sample'})-[:SUBJECT_OF]->(a:Assertion)"
                                   "-[c:CITATION]->(p:Passage) WHERE c.selected AND a.book='SD' "
                                   "AND NOT p.is_optional RETURN a.edge_type, p.id"), [["TEST", "one"]])
            self.assertEqual(query("MATCH (a:Assertion)-[e:EVIDENCE]->(p:Passage) "
                                   "RETURN e.role, p.id"), [["conflict", "extra"]])
            self.assertEqual(query("MATCH (a:Assertion) WHERE a.match_status='unresolved' "
                                   "RETURN count(a)"), [[1]])
        with self.assertRaisesRegex(ValueError, "exists"):
            imp.build(self.path, self.plan, lambda: self.plan.pins)

    def test_focus_spell_lookup_excludes_monster_powers(self):
        from query_graph import Reader
        self.data["nodes"][0]["label"] = "Focus"
        for i, unit in enumerate(("spell", "monster")):
            passage = self.data["passages"][i]
            passage.update(unit_type=unit, section=unit.upper())
            edge = self.data["edges"][i]
            edge.update(edge_type="FEEDS_INTO", aspect="sustained duration", condition=unit)
            self.data["links"][i].update(
                assertion_id=imp.compute_assertion_id("shadowdark", edge),
                match_status="exact_page_section", citation_defect=False,
                passage_id=passage["passage_id"], candidate_passage_ids=[passage["passage_id"]])
        plan = imp.project(**self.data)
        imp.build(self.path, plan, lambda: plan.pins)
        with patch.object(imp, "TARGET", self.path):
            reader = Reader()
            try:
                self.assertEqual([r[0] for r in reader.fetch("focus", "Focus")], ["SPELL"])
                self.assertEqual({r[0] for r in reader.fetch("direct", "Focus")}, {"SPELL", "MONSTER"})
            finally:
                reader.close()

    def test_named_snapshot_preserves_default_and_rejects_stale_inputs(self):
        from query_graph import Reader
        release = "INT-20260101-001"
        pins = {f"rulesets/shadowdark/manifests/{release}.json": "abc"}
        plan = imp.project(**dict(self.data, pins=pins))
        self.path.write_bytes(b"prior snapshot")
        with (patch.object(imp, "TARGET", self.path), patch.object(imp, "read_repository", return_value=plan),
              patch.object(imp, "fingerprints", return_value=pins), patch("sys.stdout", new_callable=io.StringIO),
              patch("sys.stderr", new_callable=io.StringIO)):
            self.assertEqual(imp.database_path(), self.path)
            with self.assertRaises(ValueError):
                imp.database_path("../elsewhere")
            with self.assertRaises(SystemExit):
                imp.main(["build", "--integration", "INT-20260202-002"])
            imp.main(["build", "--integration", release])
            imp.main(["verify", "--integration", release])
            self.assertEqual(self.path.read_bytes(), b"prior snapshot")
            with self.assertRaises(SystemExit):
                imp.main(["build", "--integration", release])
            with patch("query_graph.fingerprints", return_value=pins):
                Reader(integration=release).close()
            with patch("query_graph.fingerprints", return_value={**pins, "changed": "abc"}):
                with self.assertRaisesRegex(ValueError, "does not match"):
                    Reader(integration=release)

    def test_warning_and_additional_evidence(self):
        self.data["links"][0]["semantic_warning"] = "fixture"
        self.data["links"][-1]["supporting_passage_ids"] = ["two"]
        self.data["nodes"][0]["subtype"] = "primary_attribute"
        rows = imp.project(**self.data).rows
        self.assertFalse(rows["CITATION"][0]["selected"])
        self.assertEqual(rows["SUPPORTING"][0]["dst"], "two")
        self.assertEqual(rows["Entity"][0]["subtype"], "primary_attribute")

    def test_changed_inputs(self):
        with self.assertRaisesRegex(ValueError, "Inputs changed"):
            imp.build(self.path, self.plan, lambda: {})
        self.assertFalse(self.path.exists())

    def test_multiple_batches_and_changed_payload(self):
        sample = self.data["passages"][-1]
        for i in range(270):
            self.data["passages"].append(dict(sample, passage_id=f"extra-{i}", text="a" * 5000))
        plan = imp.project(**self.data)
        imp.build(self.path, plan, lambda: plan.pins)
        plan.rows["Passage"][-1]["text"] = "changed"
        with self.assertRaisesRegex(ValueError, "parity failed for Passage"):
            imp.verify(self.path, plan)

    def test_reader_checks_saved_links_against_regenerated_records(self):
        root = self.path.parent
        rules = root / "rulesets/shadowdark"
        def write(path, obj):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(imp.encode(obj), encoding="utf-8")
        def lines(path, rows):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("".join(imp.encode(r) + "\n" for r in rows), encoding="utf-8")
        write(rules / "canonical/graph.json", {"nodes": self.data["nodes"]})
        for name in ("edges_master.csv", "nodes_master.csv"):
            (rules / "canonical" / name).touch()
        write(rules / "registries/books.yaml", {"ruleset_id": "shadowdark", "books": self.data["books"]})
        write(rules / "registries/sources.yaml", {})
        (rules / "registries/nodes.csv").touch()
        evidence = rules / "cross-book/assertion_evidence.jsonl"
        lines(evidence, self.data["evidence"])
        sd = root / "books/shadowdark/sd/jsonl"
        def scoped(code):
            return [r for r in self.data["links"] if r["citation_code"] == code.upper()]
        for code in ("SD", "CS1"):
            folder = root / "books/shadowdark" / code.lower() / "jsonl"
            lines(folder / "passages.jsonl",
                  [dict(p, ruleset_id="shadowdark", book_id=code.lower())
                   for p in self.data["passages"] if p["citation_code"] == code])
            lines(folder / "edge_passage_links.jsonl", scoped(code))
            write(folder / "edge_link_report.json", {})
        with (patch.object(imp, "ROOT", root),
              patch.multiple(imp.retrieval, RULESET=rules, EVIDENCE=evidence, BOOKS=("SD", "CS1")),
              patch.object(imp.retrieval, "verified_snapshot",
                           return_value=(self.data["edges"], self.data["evidence"])),
              patch.object(imp, "link_book_edges", side_effect=lambda code, *a, **kw: (scoped(code), {}))):
            def checksum(path):
                return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
            approval = sd / "validations/test/r01.json"
            write(approval, {"review": {"disposition": "approved"},
                             "passages": {"checksum": checksum(sd / "passages.jsonl")}})
            manifest = rules / "manifests/INT-20260101-001.json"
            def publish():
                write(manifest, {"integration_id": manifest.stem, "status": "integrated",
                                 "ruleset_id": "shadowdark", "release": {
                                     "data": {str(p.relative_to(root)): checksum(p) for p in imp.release_files()},
                                     "validator_release": {"path": str(approval.relative_to(root)),
                                                           "checksum": checksum(approval)}}})
            publish()
            self.assertEqual(imp.read_repository().rows["Assertion"], self.plan.rows["Assertion"])
            with (patch.object(imp, "TARGET", self.path), patch.object(ladybug, "Database") as database,
                  patch("sys.stdout", new_callable=io.StringIO) as output):
                imp.main(["preflight"])
                database.assert_not_called()
                report = json.loads(output.getvalue())
                self.assertEqual(report["integration"], manifest.stem)
                self.assertIsNone(report["verified_database"])
                self.assertEqual(report["selected_citations"], 2)
                self.assertFalse(self.path.exists())
            passages = sd / "passages.jsonl"
            original = passages.read_bytes()
            passages.write_bytes(original + b"\n")
            with self.assertRaisesRegex(ValueError, "Core export differs"):
                imp.read_repository()
            passages.write_bytes(original)
            lines(sd / "edge_passage_links.jsonl", scoped("SD")[:-1])
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                imp.read_repository()
            publish()
            with self.assertRaisesRegex(ValueError, "Stale SD"):
                imp.read_repository()

    def test_bad_data(self):
        for key in ("nodes", "edges", "passages", "links"):
            data = fixture()
            data[key].append(data[key][0])
            with self.assertRaises(ValueError):
                imp.project(**data)
        self.data["evidence"][0]["passage_id"] = "missing"
        with self.assertRaisesRegex(ValueError, "Dangling"):
            imp.project(**self.data)


if __name__ == "__main__":
    unittest.main()
