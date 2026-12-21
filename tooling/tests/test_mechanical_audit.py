from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import mechanical_audit as audit


class Gate(unittest.TestCase):
    def setUp(self):
        self.report = dict(snapshot="graph", source_snapshot="source", citation_failures=[],
                           units={"a": dict(source_lines=[1, 2], selected=["first"])})
        self.graph = {"first": ("spell", "GATES", "action"), "next": ("action", "MODIFIES", "damage")}
        self.inputs = {role: dict(role=role, actor=role, source_snapshot="source",
                                  units={"a": [dict(id="1", lines=[1, 2], effect="pin action")]})
                       for role in ["analyst", "reviewer"]}
        self.row = dict(source_ref="a", basis="condition", effect="pin action",
                        findings=["analyst/1", "reviewer/1"], disposition="represented",
                        references=["first", "next"], remove="spell", affected="damage", impact="lost action")
        self.resolution = dict(snapshot="graph", decisions=[self.row])

    def check(self):
        return audit.reconcile(self.report, self.graph, self.inputs, self.resolution)

    def test_removal(self):
        self.assertEqual(self.check()["removal_tests"], 1)

    def test_unresolved(self):
        for patch in [dict(references=["next"]), dict(references=["first"]),
                      dict(disposition="blocked"), dict(basis=""), dict(findings=["analyst/1"])]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                audit.reconcile(self.report, self.graph, self.inputs,
                                dict(self.resolution, decisions=[dict(self.row, **patch)]))

    def test_extra_finding(self):
        self.inputs["reviewer"]["units"]["a"].append(dict(id="2", lines=[2], effect="dice"))
        with self.assertRaises(ValueError):
            self.check()
        self.resolution["decisions"].append(dict(source_ref="a", basis="quantity", effect="dice",
                                                  findings=["reviewer/2"], disposition="excluded", reason="numeric"))
        self.assertEqual(self.check()["dispositions"]["excluded"], 1)

    def test_independence_and_pins(self):
        for patch in [dict(actor="Analyst"), dict(units={}), dict(source_snapshot="old")]:
            with self.assertRaises(ValueError):
                audit.reconcile(self.report, self.graph,
                                dict(self.inputs, reviewer=dict(self.inputs["reviewer"], **patch)), self.resolution)
        self.resolution["snapshot"] = "old"
        with self.assertRaises(ValueError):
            self.check()

    def test_candidate_omission(self):
        self.inputs["analyst"]["units"]["a"][0]["lines"] = [1]
        with self.assertRaises(ValueError):
            self.check()

    def test_cross_reference(self):
        self.graph["first"] = ("spell", "CROSS_REFERENCES", "action")
        with self.assertRaises(ValueError):
            self.check()

    def test_citations(self):
        self.report["citation_failures"].append(9)
        with self.assertRaises(ValueError):
            self.check()

    def test_names(self):
        tree = audit.lexicon({"a": "Luck", "b": "Luck Token"}, {"b": ["Luck Tokens"]})
        self.assertEqual(set(audit.mentions(tree, "**LUCK TOKENS**")), {"a", "b"})
        self.assertEqual(list(audit.mentions(tree, "unlucky")), [])
        with self.assertRaises(ValueError):
            audit.lexicon({}, {"a": ["Luck"]})


class Corpus(unittest.TestCase):
    def test_shadowdark(self):
        report, graph = audit.scan(audit.ROOT, "shadowdark")
        blind, hidden = audit.scan(audit.ROOT, "shadowdark", blind=True)
        self.assertFalse(hidden)
        self.assertEqual(report["source_snapshot"], blind["source_snapshot"])
        self.assertFalse(report["citation_failures"])
        pid = "shadowdark:CS1:magic:spells:pin-doll"
        self.assertNotIn("selected", blind["units"][pid])
        self.assertGreaterEqual(sum("rule_focus" in hit["nodes"]
                                    for hit in report["units"][pid]["lines"].values()), 2)
        units = report["units"]
        pit = 0
        for key, unit in units.items():
            if "pit-fighting" in key and any("rule_carousing" in h["nodes"] for h in unit["lines"].values()):
                pit += 1
                self.assertTrue(any("rule_carousing" in graph[a][::2] for a in unit["selected"]))

        self.assertEqual(pit, 4)
        luck = {k for k, u in units.items() if any("rule_luck_token" in graph[a][::2] for a in u["selected"])}
        self.assertGreaterEqual(len(luck), 20)

    def test_cross_ruleset_scope(self):
        with self.assertRaises(ValueError):
            audit.scan(audit.ROOT, "basicdnd", {"shadowdark:CS1:magic:spells:pin-doll"}, blind=True)
