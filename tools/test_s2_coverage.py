"""Generated S2 matrix checks using invented SCRM headers and independent IDs."""

import contextlib
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent / "s2"))
import s2_coverage as coverage


def scene_bytes(parts):
    header = struct.pack("<4s8I6f", b"SCRM", 5, 3, 3, len(parts) + 1, 256, 1, 1, 0, *([0.] * 6))
    records = [(b"road", 0, 0)] + [(part.encode() + b"_body", 1, i) for i, part in enumerate(parts)]
    meshes = b"".join(struct.pack("<32s4I4f", name, 0, 3, kind, owner, 0, 0, 0, 0)
                      for name, kind, owner in records)
    return header + meshes + bytes(3 * 48 + 12 + 1024) + struct.pack("<I", 4) + bytes(64)


def write_set(path, parts):
    path.write_bytes(scene_bytes(parts))


class CoverageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.expected = dict(tracks=["s2_cobalt", "s2_quartz"], cars=["s2_one", "s2_two"])
        ix = coverage.content_index.Index(str(self.root))
        for stem in ("cobalt", "quartz"):
            files = [self.root / f"{stem}.scrm", self.root / f"{stem}_extra.scrm"]
            for path, model in zip(files, ("one", "two")):
                write_set(path, [model])
            self.assertTrue(ix.add_track("s2", "s2_" + stem, "same", "label", [str(p) for p in files]))
        self.index = dict(format="openscreamer-content-index", version=1, games=[dict(id="s2", **self.expected)],
                          cars=list(ix.cars.values()), tracks=ix.tracks, problems=ix.problems)

    def verify(self, passed=False, hd=False):
        result = coverage.coverage(self.index, self.expected, self.root, hd)
        self.assertEqual(passed, result["passed"], result)
        return result

    def test_complete_sets_and_other_game(self):
        self.index["tracks"].append(dict(id="other", game="other", sets=[]))
        self.index["cars"].append(dict(id="sibling", game="other"))
        result = self.verify(True)
        self.assertEqual(result["counts"]["available"], 4)
        self.assertEqual(result["counts"]["hd_missing"], 4)
        self.assertEqual(len(result["cases"]), 4)
        self.assertEqual(self.verify(hd=True)["counts"]["hd_available"], 0)

    def test_complete_hd_and_missing_pair_member(self):
        for row in self.index["tracks"]:
            for group in row["sets"]:
                group["hd"] = True
                path = (self.root / group["file"]).with_suffix("")
                for suffix in ("_hd.bin", "_hd.png"):
                    path.with_name(path.name + suffix).write_bytes(b"fixture")
        self.assertEqual(self.verify(True, True)["counts"]["hd_available"], 4)
        (self.root / "cobalt_hd.bin").unlink()
        self.assertIn(("s2_cobalt", "s2_one"), self.verify()["invalid"])

    def test_missing_layout_even_when_catalogue_also_omits_it(self):
        self.index["tracks"].pop()
        self.index["games"][0]["tracks"] = ["s2_cobalt"]
        result = self.verify()
        self.assertEqual(result["counts"]["missing"], 2)
        self.assertIn("game tracks: missing s2_quartz", result["problems"])

    def test_duplicate_and_foreign_keep_independent_counts(self):
        groups = self.index["tracks"][0]["sets"]
        groups.append(groups[0].copy())
        groups[1]["cars"] = ["s2_wrong"]
        result = self.verify()
        self.assertEqual(result["duplicates"], [dict(track="s2_cobalt", car="s2_one", occurrences=2)])
        self.assertEqual(result["foreign"], [("s2_cobalt", "s2_wrong")])
        self.assertEqual(result["missing"], [("s2_cobalt", "s2_two")])
        self.assertEqual(result["counts"]["available"], 2)

    def test_explicit_owner_pair_list(self):
        self.expected["pairs"] = [["s2_cobalt", "s2_one"], ["s2_quartz", "s2_two"]]
        self.assertEqual(self.verify()["counts"]["foreign"], 2)
        self.index["tracks"][0]["sets"].pop()
        self.index["tracks"][1]["sets"].pop(0)
        self.assertEqual(self.verify(True)["counts"]["planned"], 2)
        self.expected["pairs"].append(self.expected["pairs"][0])
        with self.assertRaisesRegex(ValueError, "duplicate expected pair"):
            self.verify()

    def test_empty_duplicate_and_self_derived_expectations(self):
        for bad in (self.index, dict(cars=[], tracks=["road"]), dict(cars=["a", "a"], tracks=["road"]),
                    dict(cars=["a"], tracks=["road"], pairs=[])):
            with self.assertRaises(ValueError):
                coverage.catalogue(bad)

    def test_model_owner_mismatch_and_missing_file(self):
        write_set(self.root / "cobalt.scrm", ["two"])
        (self.root / "quartz_extra.scrm").unlink()
        result = self.verify()
        self.assertEqual(result["invalid"], [("s2_cobalt", "s2_one"), ("s2_quartz", "s2_two")])
        self.assertTrue(any("owner" in problem for problem in result["problems"]))

    def test_invalid_catalogue_records(self):
        self.index["cars"].append(self.index["cars"][0])
        self.index["games"][0]["cars"] = ["s2_two", "s2_two"]
        result = self.verify()
        self.assertIn("car records: duplicate s2_one", result["problems"])
        self.assertIn("game cars: duplicate s2_two", result["problems"])
        self.assertEqual(result["counts"]["available"], 0)
        self.assertEqual(result["counts"]["invalid"], 4)

    def test_process_fails_and_reports_without_claiming_installed_evidence(self):
        index, expected, report = (self.root / (name + ".json") for name in ("index", "expected", "report"))
        self.index["tracks"][0]["sets"].pop()
        index.write_text(json.dumps(self.index), encoding="utf-8")
        expected.write_text(json.dumps(self.expected), encoding="utf-8")
        cmd = [str(index), "--expected", str(expected), "--report", str(report)]
        result = subprocess.run([sys.executable, "-B", "-I", coverage.__file__, *cmd], capture_output=True)
        self.assertEqual(result.returncode, 1)
        data = json.loads(report.read_text())
        self.assertEqual(data["installed_acceptance"], "not run")
        self.assertEqual(data["attempted"], 0)
        self.assertEqual(data["missing"], [["s2_cobalt", "s2_two"]])
        self.assertEqual(len(data["index_sha256"]), 64)
        expected.write_text('{"cars": [], "cars": []}', encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(coverage.main(cmd), 1)
        self.assertIn("duplicate JSON key", report.read_text())


if __name__ == "__main__":
    unittest.main()
