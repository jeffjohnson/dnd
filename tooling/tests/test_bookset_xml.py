"""Whole-book Ingestor regressions. No validation disposition is issued here."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tooling/common"))
from ingestion.workflow import Job, actor, render


class Cyclopedia(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.job = Job(ROOT, "basicdnd", "rc", "rc-steward-intake", 4)
        cls.doc, proposal = cls.job.plan(actor("test", "fixture"), "source/rc-steward-intake",
                                         "whole_book", xsd="bookset.xsd")
        cls.rows = render(cls.doc, proposal)
        cls.meta = list(map(json.loads, proposal.metadata.splitlines()))
        cls.by_id = {r["passage_id"]: r for r in cls.rows}
        cls.xml = ET.parse(ROOT / cls.job.home / "source/rc-steward-intake/RC.xml").getroot()
        for x in cls.xml.iter():
            x.tag = x.tag.split("}")[-1]

    def test_exact_pairing(self):
        self.assertEqual(len(self.by_id), len(self.rows))
        for row, meta in zip(self.rows, self.meta, strict=True):
            for key in ("passage_id", "source_sha256", "is_optional", "unit_type"):
                self.assertEqual(meta[key], row[key])
            self.assertEqual(meta["text_sha256"], hashlib.sha256(row["text"].encode()).hexdigest())
            self.assertEqual([b["block_id"] for b in meta["blocks"]], row["block_ids"])

    def test_all_print_references(self):
        refs = {e.get("id"): e for e in self.xml.findall("book/refs/ref")}
        self.assertEqual(len(refs), 510)
        self.assertEqual(sum(not e.findtext("text") for e in refs.values()), 31)
        expected = Counter((key, x.tag, " ".join("".join(x.itertext()).split()))
                           for x in self.xml.iter() for key in x.get("ref", "").split())
        found = Counter()
        for m in self.meta:
            changes = [c for b in m["blocks"] for c in b["changes"]]
            self.assertEqual(set(m["errata"]), {c["id"] for c in changes})
            for c in changes:
                found[c["id"], c["element"], c["corrected"]] += 1
            for k, v in m["errata"].items():
                self.assertEqual(v["original"], refs[k].findtext("text"))
                self.assertEqual(v["rationale"], refs[k].findtext("rationale"))
                self.assertEqual(v["kind"], "correction" if v["original"] else "addition")
        self.assertEqual(found, expected)
        self.assertEqual(found.total(), 795)

    def test_scope_and_spells(self):
        spells = [m["spell"] for m in self.meta if m["unit_type"] == "spell"]
        self.assertEqual(Counter(s["tradition"] for s in spells),
                         dict(clerical=56, druidic=28, magical=117))
        self.assertEqual(sum(s["reversible"] for s in spells), 37)
        wishes = [m for m in self.meta if m["unit_type"] == "spell" and m["section"] == "Wish"]
        self.assertEqual([set(m["errata"]) for m in wishes],
                         [set("r043 r044 r045".split()), set("r091 r092 r043 r044 r045".split())])
        optional = [r for r in self.rows if r["section"] == "Touch Dispel (Optional)"]
        self.assertEqual(len(optional), 2)
        for r in optional:
            parent = self.by_id[r["parent_passage_id"]]
            self.assertTrue(r["is_optional"])
            self.assertFalse(parent["is_optional"])
            self.assertNotIn("Touch Dispel (Optional)", parent["text"])
        self.assertTrue(all(r["is_optional"] for r in self.rows if 75 <= r["page_start"] <= 86))

    def test_markdown_regressions(self):
        def one(name):
            row, = [r for r in self.rows if r["section"] == name]
            return row
        self.assertIn("Prismatic Wall Effects", one("Prismatic Wall")["text"])
        self.assertEqual(one("Prismatic Wall")["unit_type"], "spell")
        self.assertEqual(one("Learning Spells")["heading_path"][-2], "Clerical Spells")
        self.assertNotIn("Learning Spells", one("Druidic Spells List")["text"])
        self.assertEqual(one("Number and Types of Spells")["heading_path"][-2], "Clerical Spells")
        self.assertEqual(one("Understanding the Tables")["unit_type"], "rule")
        self.assertTrue(one("The Player Character’s Spell Book"))
        self.assertIn("Unarmed Attack Equivalents", one("Martial Arts")["text"])
        self.assertEqual(self.by_id[one("Druid Spells")["parent_passage_id"]]["section"], "Druid (Optional)")
        classes = [r for r in self.rows if r["unit_type"] == "class"]
        self.assertEqual(len(classes), 9)
        for r in classes:
            self.assertEqual(r["parent_passage_id"], "basicdnd:RC:chapter-2-the-character-classes")
            for title in ("Experience Table", "Saving Throws Table"):
                table = one(r["section"].split(" (")[0]+" "+title)
                self.assertEqual(table["unit_type"], "table")
                self.assertEqual(table["parent_passage_id"], r["passage_id"])

    def test_validator_regressions(self):
        sections = {r["section"]: r for r in self.rows}
        for name in ("Chaos (or Chaotic)", "Neutrality (or Neutral)", "Law (or Lawful)",
                     "Alignment Behavior", "Alignment Languages"):
            self.assertEqual(sections[name]["parent_passage_id"],
                             sections["Choose Character Alignment"]["passage_id"])
        thief = sections["Thief Special Abilities Table (Percentages)"]
        self.assertEqual(thief["heading_path"][-3:-1], ["Thief", "Special Abilities"])
        for name in ("Tactics Table (Optional)", "Morale (ML)"):
            self.assertTrue(sections[name]["is_optional"])
        self.assertIn("Clerics and the Create Food Spell Table", sections)
        self.assertIn("\n   - flying beings: +10\nd.", sections["Quick Battle Ratings"]["text"])
        self.assertTrue(sections["Treasure"]["text"].endswith("| gems: | gems: | gems: |"))
        body = "\n".join(r["text"] for r in self.rows)
        self.assertEqual(body.count("<ul>"), 7)
        self.assertEqual(body.count("</ul>"), 7)
        self.assertEqual(body.count("</ul></li>"), 2)

    def test_bestiary_and_continuations(self):
        monsters = [r for r in self.rows if r["unit_type"] == "monster"]
        self.assertEqual(len(monsters), 314)
        self.assertEqual(sum(self.by_id[r["parent_passage_id"]]["section"] != "Monster List" for r in monsters), 176)
        m, = [m for m in self.meta if m["pages"] == [96,98]]
        self.assertIn("PCs demonstrate", self.by_id[m["passage_id"]]["text"])
        self.assertTrue(any("baboons" in r["text"] and r["page_start"]==54 for r in self.rows))

    def test_metadata_replay_rejects_modified_reason(self):
        from unittest.mock import patch
        from ingestion.review import inspect
        from artifact_io import digest
        report = ROOT / self.job.candidate / "conversion.json"
        read = Job.read

        def corrupt(job, path):
            data = read(job, path)
            if path.name == "passage_metadata.jsonl":
                return data.replace(b'"rationale": "', b'"rationale": "altered ', 1)
            return data

        with patch.object(Job, "read", corrupt):
            _, result, _ = inspect(ROOT, report, digest(report.read_bytes()))
        self.assertIn("XML passage metadata differs from source replay", result["replay_errors"])
