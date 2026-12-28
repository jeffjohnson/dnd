"""Exercise RC import safeguards without writing a persistent database."""
import unittest
from unittest.mock import patch

from rc_database import BASE, SOURCE, checksum, inputs, project
from benchmark_rc import read_xml, search_xml, stream_xml


class RCChecks(unittest.TestCase):
    def test_unapproved_and_unpinned(self):
        with patch("rc_database.subprocess.run") as replay:
            rejected = BASE / "jsonl/validations" / SOURCE / "r03.json"
            with self.assertRaisesRegex(ValueError, "unapproved"):
                inputs("r03", checksum(rejected))
            with self.assertRaisesRegex(ValueError, "changed validation"):
                inputs("r04", checksum(rejected))
            replay.assert_not_called()

    def test_approved_shape(self):
        rows = project(BASE / "jsonl/candidates" / SOURCE / "r04", {}).rows
        self.assertEqual(len(rows["Passage"]), 2217)
        self.assertEqual(len(rows["Erratum"]), 510)
        self.assertEqual(len(rows["CHANGE"]), 795)
        self.assertEqual(len(rows["NEXT"]), 2216)
        self.assertEqual(sum(row["is_optional"] for row in rows["Passage"]), 299)

    def test_streaming_keeps_both_wishes_and_excludes_historical_text(self):
        tree = read_xml()
        wishes = search_xml(stream_xml(), "spell", "Wish")
        self.assertEqual(wishes, search_xml(tree, "spell", "Wish"))
        self.assertEqual([w[1:3] for w in wishes], [("clerical", 7), ("magical", 9)])
        self.assertEqual(search_xml(stream_xml(), "phrase", "turn undead"), 19)
