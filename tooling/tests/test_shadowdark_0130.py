"""Joint C05/G11 replay and negative controls for the sealed baseline."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[2]
for part in ("common", "builder/src", "integrator/src"):
    sys.path.insert(0, str(ROOT / "tooling" / part))

from artifact_io import PublicationError
from adnd1e_builder import shadowdark_0130 as m


class JointPlans(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if m.digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            raise unittest.SkipTest("Exact replay requires INT-20261223-002")
        cls.projection = m.project()
        cls.ops = cls.projection["operations"]
        cls.edges = m.CanonicalGraph.load(m.CanonicalPaths(ROOT, "shadowdark")).edges
        cls.published = (ROOT / m.REPORTS[0]).exists()
        cls.suite = (json.loads((ROOT / m.REPORTS[0]).read_bytes())["test_result"] if cls.published
                     else dict(ran=True, passed=True, tests=1, errors=0, failures=0, skipped=0))
        cls.files = m.outputs(cls.projection, cls.suite)

    def test_both_bundle_formats_and_checksums(self):
        self.assertEqual([], m.validate_outputs(ROOT, self.files))
        m.verify_pair(self.files, self.projection, self.suite)
        for f in self.files:
            if self.published:
                self.assertEqual(f.path.read_bytes(), f.content)
        self.assertEqual(len(self.projection["projected_files"]), 13)
        self.assertEqual(len(self.projection["mechanical_coverage"]), 61)
        self.assertEqual(self.projection["candidate_review"]["nonblank_lines"], 87)
        screen = self.projection["candidate_review"]["node_screen"]
        self.assertEqual(list(screen), sorted(screen))
        for i, pos in enumerate((3, 5)):
            plan = yaml.safe_load(self.files[pos].content)
            self.assertEqual((plan["revision"], plan["supersedes"]), (2, m.PRIOR[i]))

    def test_drop_or_corrupt_each_operation(self):
        for group, count in (("updates", 4), ("additions", 1), ("removals", 2)):
            for n in range(count):
                for mutate in ("drop", "corrupt", "duplicate"):
                    with self.subTest(group=group, n=n, mutate=mutate):
                        index = deepcopy(self.ops["index"])
                        direct = dict(authority=[m.KEY], **m.direct_fields(deepcopy(self.ops)))
                        entries = direct["canonical_removals"] if group == "removals" else index[group]
                        if mutate == "drop":
                            entries.pop(n)
                        elif mutate == "duplicate":
                            entries.append(entries[n])
                        elif group == "removals":
                            entries[n]["before"]["page"] = "99"
                        else:
                            entries[n]["ref"] = "f"*64
                        with self.assertRaises(ValueError):
                            m.replay(self.edges, self.ops, index, self.ops["rows"], direct)

    def test_stale_before_images_and_order(self):
        direct = dict(authority=[m.KEY], **m.direct_fields(self.ops))
        for n in (211, 1481, 194, 1411, 353, 478):
            stale = list(self.edges)
            stale[n-2] = dict(stale[n-2], section="Changed")
            with self.assertRaises(ValueError):
                m.replay(stale, self.ops, self.ops["index"], self.ops["rows"], direct)
        with self.assertRaises(ValueError):
            m.replay(self.edges, self.ops, self.ops["index"], self.ops["rows"][::-1], direct)

    def test_projection_and_pair_integrity(self):
        for i in range(len(self.files)):
            partial = self.files[:i]+self.files[i+1:]
            with self.assertRaises(ValueError):
                m.verify_pair(partial, self.projection, self.suite)
        for i, j in ((2, 4), (3, 5)):
            swapped = list(self.files)
            swapped[i] = replace(swapped[i], content=self.files[j].content)
            with self.assertRaises(ValueError):
                m.verify_pair(swapped, self.projection, self.suite)
        changed = list(self.files)
        joint = deepcopy(self.projection)
        joint["projected_files"][m.EDGE] = "sha256:"+"0"*64
        changed[0] = replace(changed[0], content=m.json_bytes(joint))
        with self.assertRaises(ValueError):
            m.verify_pair(changed, self.projection, self.suite)
        plan = yaml.safe_load(self.files[3].content)
        plan["revision"] += 1
        changed = list(self.files)
        changed[3] = replace(changed[3], content=m._dump(plan).encode())
        with self.assertRaises(ValueError):
            m.verify_pair(changed, self.projection, self.suite)

    def test_create_only_preflight_and_stale_inputs(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = [root / f.path.name for f in self.files]
            outputs = [m.Output(path, f.content) for path, f in zip(paths, self.files, strict=True)]
            paths[-1].write_bytes(b"pre-existing")
            with self.assertRaises(PublicationError):
                m.publish(root, outputs)
            with self.assertRaises(PublicationError):
                m.publish(root, outputs[:-1], expected_inputs={paths[-1].name: m.PIN})
            self.assertEqual(list(root.iterdir()), [paths[-1]])
            self.assertEqual(paths[-1].read_bytes(), b"pre-existing")


if __name__ == "__main__":
    unittest.main()
