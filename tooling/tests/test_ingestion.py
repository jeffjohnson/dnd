"""End-to-end ADR-0002 checks. All submissions and approvals stay in disposable repositories."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
COMMON = REPO/"tooling/common"
sys.path.insert(0, str(COMMON))
from ingestion.workflow import Job, actor, decode, digest, json_bytes
from ingestion.review import inspect, packet, review, verify_release
from artifact_io import PublicationError

EXAMPLES = COMMON/"ingestion/examples"
AUTHOR = actor("author","session-one")
VALIDATOR = actor("independent","session-two")
MD = "# Journeys {#p4}\n\n**Forecast.** Choose at sunrise.\n\nClouds gather. {#p5}\n"


class Ingestion(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.job = Job(self.root,"basicdnd","rc","rc-steward-intake",1)
        for rel in [self.job.home/"book.yaml",self.job.registry.parent/"ruleset.yaml",
                    self.job.registry/"books.yaml",self.job.registry/"sources.yaml"]:
            (self.root/rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO/rel,self.root/rel)
        self.location = "source/rc-steward-intake"
        self.src = self.root/self.job.home/self.location
        self.src.mkdir(parents=True)
        self.md = self.src/"one.md"
        self.md.write_text(MD)
        self.report = self.root/self.job.candidate/"conversion.json"
        self.release = self.root/self.job.validation

    def plan(self, **kwargs):
        return self.job.plan(AUTHOR,self.location,"partial",**kwargs)[0]

    def submit(self, **kwargs):
        doc = self.plan(**kwargs)
        results = self.job.build(doc, AUTHOR)
        self.assertEqual(results[-1]["checksum"],digest(self.report.read_bytes()))
        return doc

    def decision(self, approved=True):
        doc = decode((EXAMPLES/"changes-requested.json").read_bytes())
        doc["conversion_checksum"] = digest(self.report.read_bytes())
        if approved:
            doc.update(disposition="approved", findings=[], evidence="Fixture checked against original")
            doc["checks"]["boundaries"] = "passed"
        return doc

    def sign(self, approved=True):
        return review(self.root,self.report,self.decision(approved),VALIDATOR)[0]["checksum"]

    def test_plan_has_no_prose_and_does_not_publish(self):
        doc = self.plan()
        self.assertNotIn("Clouds gather",json.dumps(doc))
        self.assertFalse(self.report.parent.exists())
        self.assertEqual(doc["sections"][0]["block_ids"],["B0001","B0002","B0003"])
        self.assertEqual(doc["sections"][0]["page_end"],5)
        self.assertFalse((self.root/"rulesets/basicdnd/canonical").exists())

    def test_splits_and_joins_are_executable(self):
        pid = "basicdnd:RC:journeys"
        edits = [dict(op="split",passage_id=pid,first_block="B0003",new_id=pid+":clouds",reason="Distinct topic")]
        split = self.plan(adjustments=edits)
        _,rows = self.job.reproduce(split)
        self.assertEqual([r["page_start"] for r in rows],[4,5])
        self.assertEqual(rows[1]["parent_passage_id"],pid)
        self.assertEqual(rows[1]["text"],"Clouds gather.")
        edits.append(dict(op="join",passage_id=pid,next_id=pid+":clouds",reason="Keep topic together"))
        self.assertEqual(self.job.reproduce(self.plan(adjustments=edits)),self.job.reproduce(self.plan()))

    def test_pandoc_grid_must_remain_intact(self):
        grid = "+----+----+\n| A  | B  |\n+====+====+\n| 1  | 2  |\n+----+----+"
        self.md.write_text(MD + "\n" + grid + "\n")
        plan = self.plan()
        self.assertIn(grid, self.job.reproduce(plan)[1][0]["text"])
        pid = plan["sections"][0]["passage_id"]
        with self.assertRaisesRegex(ValueError, "grid table"):
            self.plan(adjustments=[dict(op="split", passage_id=pid, first_block="B0005",
                                        new_id=pid+":extra", reason="Test grid protection")])

    def test_tampered_boundary_or_unexplained_exclusion_fails(self):
        for mutate in [lambda d:d["sections"][0]["block_ids"].pop(),
                       lambda d:d["sections"][0].update(page_end=7),
                       lambda d:d["sections"][0].update(is_optional=True),
                       lambda d:d["sections"][0].update(text="replacement"),
                       lambda d:d["files"].clear()]:
            doc = self.plan()
            mutate(doc)
            with self.assertRaises(ValueError):
                self.job.build(doc,AUTHOR)
        self.assertFalse(self.report.parent.exists())

    def test_stale_and_ambiguous_inputs(self):
        doc = self.plan()
        (self.src/"new.md").write_text(MD)
        with self.assertRaises(ValueError):
            self.job.build(doc,AUTHOR)
        (self.src/"foreign.xml").write_text("<book/>")
        with self.assertRaises(ValueError):
            self.plan()

    def test_unknown_or_foreign_source(self):
        with self.assertRaises(ValueError):
            self.job.plan(AUTHOR,"../../shadowdark/sd","partial")
        with self.assertRaises(ValueError):
            Job(self.root,"basicdnd","rc","unknown",1).plan(AUTHOR,"source/unknown","partial")
        with self.assertRaises(ValueError):
            Job(self.root,"basicdnd","../rc","rc-steward-intake",1)
        with self.assertRaises(ValueError):
            decode('{"x":1,"x":2}')

    def test_prohibit_symlinks(self):
        (self.src/"another.md").symlink_to(self.md)
        with self.assertRaisesRegex(ValueError,"Symlink"):
            self.plan()
        (self.src/"another.md").unlink()
        (self.root/self.job.home/"jsonl").symlink_to(self.src)
        with self.assertRaisesRegex(ValueError,"Unsafe path"):
            self.submit()

    def test_no_automatic_release_or_overwrite(self):
        doc = self.submit()
        self.assertFalse(self.release.exists())
        self.assertEqual(inspect(self.root,self.report,digest(self.report.read_bytes()))[1]["replay_errors"],[])
        with self.assertRaises(PublicationError):
            self.job.build(doc,AUTHOR)
        with self.assertRaises(FileNotFoundError):
            verify_release(self.root,self.release,"unknown")
        self.sign()
        with self.assertRaises(PublicationError):
            self.sign()

    def test_interrupted_publication_rolls_back(self):
        with patch("artifact_io.os.fsync",side_effect=[None,OSError("disk full")]):
            with self.assertRaisesRegex(OSError,"disk full"):
                self.submit()
        self.assertFalse(list(self.report.parent.glob("*")))

    def test_self_review_or_reused_session_refused(self):
        self.submit()
        for who in (AUTHOR,actor("independent","session-one"),actor("author","session-two")):
            with self.assertRaisesRegex(ValueError,"Independent"):
                review(self.root,self.report,self.decision(),who)
        self.assertFalse(self.release.exists())

    def test_approval_requires_all_checks_and_no_findings(self):
        self.submit()
        for case in ("failing","findings","wrong digest","missing"):
            decision = self.decision()
            if case == "failing":
                decision["checks"]["optionality"] = "failed"
            elif case == "findings":
                decision["findings"] = self.decision(False)["findings"]
            elif case == "missing":
                del decision["checks"]["boundaries"]
            else:
                decision["conversion_checksum"] = digest(b"wrong")
            with self.assertRaises(ValueError):
                review(self.root,self.report,decision,VALIDATOR)
        self.assertFalse(self.release.exists())

    def test_stale_source_blocks_approval_allows_return(self):
        self.submit()
        self.md.write_text(MD+"\nLater change.\n")
        with self.assertRaises(ValueError):
            self.sign()
        self.sign(False)
        self.assertTrue(decode(self.release.read_bytes())["replay_errors"])

    def test_rejection_and_successor(self):
        self.submit()
        rev2 = Job(self.root,self.job.ruleset,self.job.book,self.job.source,2)
        with self.assertRaises(FileNotFoundError):
            rev2.plan(AUTHOR,self.location,"partial")
        checksum = self.sign(False)
        with self.assertRaisesRegex(ValueError,"requires changes"):
            verify_release(self.root,self.release,checksum)
        self.md.write_text(MD.replace("gather","disperse"))
        plan,_ = rev2.plan(AUTHOR,self.location,"partial")
        self.assertEqual(plan["predecessor"]["checksum"],checksum)
        rev2.build(plan, AUTHOR)
        report = decode((self.root/rev2.candidate/"conversion.json").read_bytes())
        self.assertEqual(report["changes"]["changed"],["basicdnd:RC:journeys"])
        self.release.write_bytes(self.release.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError,"predecessor"):
            rev2.reproduce(plan)

    def test_successor_requires_consistent_predecessor(self):
        self.submit()
        self.sign()
        rev2 = Job(self.root, self.job.ruleset, self.job.book, self.job.source, 2)
        signed = self.release.read_bytes()
        for key, value in [("producer", actor("stranger", "different")),
                           ("review", dict(self.decision(), conversion_checksum=digest(b"other"))),
                           ("replay_errors", ["approval with unresolved errors"])]:
            with self.subTest(field=key):
                record = decode(signed)
                record[key] = value
                self.release.write_bytes(json_bytes(record))
                with self.assertRaises(ValueError):
                    rev2.plan(AUTHOR, self.location, "partial")

    def test_release_and_packet_are_pinned(self):
        self.submit()
        checksum = self.sign()
        pid = "basicdnd:RC:journeys"
        packet_id = "PKT-RC-004-005-journeys"
        draft = packet(self.root,self.release,checksum,packet_id,[pid],[])
        self.assertEqual(draft["validation"]["checksum"],checksum)
        self.assertEqual(draft["status"],"draft")
        self.assertFalse((self.root/self.job.home/"packets").exists())
        for context in [[pid],["shadowdark:SD:journeys"]]:
            with self.assertRaises(ValueError):
                packet(self.root,self.release,checksum,packet_id,[pid],context)
        for wrong in ("PKT-RC-001-004-journeys", "PKT-SD-004-005-journeys", "../draft"):
            with self.assertRaisesRegex(ValueError, "primary pages"):
                packet(self.root, self.release, checksum, wrong, [pid], [])
        with self.assertRaises(ValueError):
            verify_release(self.root,self.release,digest(b"other"))
        self.report.with_name("passages.jsonl").write_bytes(b"")
        with self.assertRaisesRegex(ValueError,"Component"):
            verify_release(self.root,self.release,checksum)

    def test_adoption_never_overwrites_unverified_bytes(self):
        target = self.root/self.job.home/"jsonl/passages.jsonl"
        target.parent.mkdir()
        target.write_bytes(b"stale")
        with self.assertRaisesRegex(ValueError,"Existing JSONL"):
            self.submit(adopt=True)
        self.assertEqual(target.read_bytes(),b"stale")
        self.assertFalse(self.report.exists())

    def test_cli(self):
        def run(*args, session="first", expected=0):
            result = subprocess.run([sys.executable, COMMON/"ingest.py","--root",self.root,*args],
                text=True,capture_output=True,env=dict(os.environ,CODEX_THREAD_ID=session))
            self.assertEqual(result.returncode,expected,result.stderr)
            return json.loads(result.stdout) if not expected else result.stderr
        doc = run("plan","--ruleset","basicdnd","--book","rc","--source",self.job.source,
                  "--actor","one","--source-dir",self.location,"--coverage","partial")
        plan = self.root/"draft.json"
        plan.write_bytes(json_bytes(doc))
        refs = run("build",plan,"--actor","one")
        run("check",self.report,"--checksum",refs[-1]["checksum"])
        request = self.root/"decision.json"
        request.write_bytes(json_bytes(self.decision()))
        args = ("review",self.report,"--decision",request,"--actor","two")
        run(*args,expected=2)
        run(*args,"--session-id","second",expected=2)
        approved, = run(*args,session="second")
        run("verify-release",self.release,"--checksum",approved["checksum"])

    def xml_fixture(self):
        self.md.unlink()
        for f in ("book.xml","book.xsd"):
            shutil.copy2(EXAMPLES/f,self.src/f)

    def test_xml_schema_namespace_and_replay(self):
        self.xml_fixture()
        doc = self.submit(xsd="book.xsd")
        self.assertEqual(doc["sections"][1]["element_path"],"/book/section[1]/section[1]/section[1]")
        rows = [decode(s) for s in self.report.with_name("passages.jsonl").read_bytes().splitlines()]
        self.assertTrue(rows[1]["has_table"] and rows[1]["is_optional"])
        self.assertEqual(rows[1]["parent_passage_id"],rows[0]["passage_id"])
        self.assertEqual(rows[1]["page_end"],5)
        self.assertEqual(rows[0]["bold_terms"],["Forecast"])
        self.assertEqual(self.sign(),digest(self.release.read_bytes()))

    def test_xml_rejects_schema_violations_mixed_text_and_entities(self):
        self.xml_fixture()
        path = self.src/"book.xml"
        original = path.read_text()
        for text in [original.replace("urn:example:passages","wrong"),
                     original.replace('id="rain"', 'id="weather"'),
                     original.replace("</p>", "</p>lost text"),
                     '<!DOCTYPE book><book/>']:
            path.write_text(text)
            with self.assertRaises(ValueError):
                self.plan(xsd="book.xsd")
        path.write_text(original)
        (self.src/"book.xsd").write_text('<schema xmlns="http://www.w3.org/2001/XMLSchema"><include schemaLocation="x"/></schema>')
        with self.assertRaisesRegex(ValueError, "External XSD"):
            self.plan(xsd="book.xsd")


class ExistingExports(unittest.TestCase):
    def test_reproduce_rc_and_shadowdark(self):
        for ruleset,book in [("basicdnd","rc")]+[("shadowdark",b) for b in ("sd","cs1","cs2","cs3")]:
            with self.subTest(book=book):
                job = Job(REPO,ruleset,book,book+"-steward-intake",1)
                doc,_ = job.plan(AUTHOR,"packets/completed" if book=="rc" else "packets/incoming",
                                 "partial",adopt=book != "rc")
                data, rows = job.reproduce(doc)
                original = job.read(job.home/"jsonl/passages.jsonl")
                if book == "rc":
                    changed = 0
                    for old, new in zip(map(decode, original.splitlines()), rows, strict=True):
                        if old != new:
                            changed += 1
                            self.assertEqual({k for k in old if old[k] != new[k]}, {"text", "approx_tokens"})
                            self.assertEqual(old["text"].replace("\n\n", "\n"), new["text"].replace("\n\n", "\n"))
                    self.assertEqual(changed, 12)
                else:
                    self.assertEqual(original, data)
                self.assertTrue(rows)
