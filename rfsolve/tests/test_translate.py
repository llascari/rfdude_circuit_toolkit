"""translate.py: schematics with Python alone. It runs here as another program would ship it: a copy of the file, core/ and ltspice/, without any package and without fcntl."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import netlist  # noqa: E402
from formats import drawings, table  # noqa: E402

PAGE = ROOT.parent / "docs" / "rfnet.md"
PLAIN = ["netlist", "qucs", "circuitrf-sch", "kicad-sch", "ltspice"]
START = "import sys, runpy; sys.modules['fcntl'] = None; sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')"
TREE = lambda d: {str(f.relative_to(d)): f.read_bytes() for f in sorted(Path(d).rglob("*")) if f.is_file()}


class Translate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        t = tempfile.TemporaryDirectory()
        cls.addClassCleanup(t.cleanup)
        cls.ship = Path(t.name)
        shutil.copy(ROOT / "translate.py", cls.ship)
        for part in ("core", "ltspice"):
            shutil.copytree(ROOT / part, cls.ship / part, ignore=shutil.ignore_patterns("__pycache__"))
        cls.examples = {json.loads(t)["name"]: t for t in re.findall(r"```json\n(.*?)```", PAGE.read_text(encoding="utf-8"), re.S)}

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)

    def file(self, name, text=None):
        f = self.dir / (name + ".rfnet")
        f.write_text(text or self.examples[name], encoding="utf-8")
        return f

    def run_it(self, *a, packages=False):
        """-S leaves the packages out, -E the settings of the user. A file without a named encoding is an error: on Windows it would be written in another one."""
        p = subprocess.run([sys.executable, *([] if packages else ["-S"]), "-E", "-X", "warn_default_encoding", "-W", "error::EncodingWarning", "-c", START, str(self.ship / "translate.py"), *map(str, a)],
                           capture_output=True, encoding="utf-8", timeout=100, cwd=self.dir,
                           env={**os.environ, "WINEPREFIX": str(self.dir)})      # no LTspice under Wine: only that needs fcntl, and Windows has neither
        self.assertNotIn("Traceback", p.stderr)
        return p.returncode, p.stdout + p.stderr

    def test_python_alone_makes_the_same_files_as_rfsolve(self):
        for name in self.examples:
            with self.subTest(name):
                code, said = self.run_it(self.file(name), "--to", ",".join(PLAIN), "--out", "made", "--allow", "placeholders")
                self.assertEqual(code, 0, said)
                for key in PLAIN:
                    (self.dir / "own" / name / key).mkdir(parents=True)
                    drawings.write(table.read(self.dir / (name + ".rfnet"), {}, ("schematic",))[0][0], key, self.dir / "own" / name / key, ("placeholders",))
                    self.assertEqual(TREE(self.dir / "made" / name / key), TREE(self.dir / "own" / name / key))

    def test_there_and_back_with_a_board(self):
        code, said = self.run_it(self.file("line"), "--to", "qucs,circuitrf-sch,ltspice", "--out", "made")
        self.assertEqual(code, 0, said)
        made = self.dir / "made" / "line"
        code, said = self.run_it(made / "qucs" / "line.sch", made / "circuitrf-sch" / "line" / "schematic" / "line.csch", made / "ltspice" / "line.asc", "--to", "netlist", "--out", "back", "--band", 2, 3)
        self.assertEqual(code, 0, said)
        for name in ("line", "line_2", "line_3"):                           # three inputs of one name do not write over each other
            s = netlist.read(self.dir / "back" / name / "netlist" / "line.rfnet")
            self.assertEqual(s.band, (2, 3))
            self.assertAlmostEqual(next(p for p in s.parts if p.name == "TL1").sizes["L"][3], 5.2, 4)

    def test_genesys_needs_numpy_and_says_so(self):
        f = self.file("match")
        code, said = self.run_it(f, "--to", "genesys,netlist", "--out", "made")
        self.assertEqual(code, 1)
        self.assertIn("needs the Python package numpy", said)
        self.assertTrue((self.dir / "made/match/netlist/match.rfnet").exists())      # the others are still made
        code, said = self.run_it(f, "--to", "genesys", "--out", "made", packages=True)
        self.assertEqual(code, 0, said)
        code, said = self.run_it(self.dir / "made/match/genesys/match.wsg", "--to", "netlist", "--out", "back", packages=True)
        self.assertEqual(code, 0, said)

    def test_files_that_are_there_stay(self):
        f = self.file("match")
        go = lambda *a: self.run_it(f, "--to", "qucs", "--out", "made", *a)
        self.assertEqual(go()[0], 0)
        file = self.dir / "made/match/qucs/match.sch"
        was = file.read_bytes()
        file.write_bytes(b"mine")
        code, said = go()
        self.assertEqual((code, file.read_bytes()), (1, b"mine"))
        self.assertIn("--force", said)
        self.assertEqual((go("--force")[0], file.read_bytes()), (0, was))

    def test_what_is_wrong_is_said(self):
        d = json.loads(self.examples["match"])
        d["parts"].append({"name": "U1", "kind": "placeholder", "nets": ["in", "0"], "model": "AMP"})
        f = self.file("amp", json.dumps(d))
        code, said = self.run_it(f, "--to", "qucs", "--out", "a")
        self.assertEqual(code, 1)
        self.assertIn("U1", said)
        self.assertFalse((self.dir / "a").exists())
        self.assertEqual(self.run_it(f, "--to", "qucs", "--out", "b", "--allow", "placeholders")[0], 0)
        (self.dir / "x.txt").write_text("?")
        for bad in ("none.rfnet", "x.txt"):
            code, said = self.run_it(bad, "--to", "qucs")
            self.assertEqual(code, 1)
            self.assertIn("NOT READ", said)
        for wrong in (("--to", "word"), ("--to", "qucs", "--allow", "all"), ("--to", "qucs", "--band", 3, 2)):
            self.assertEqual(self.run_it(f, *wrong)[0], 2)


if __name__ == "__main__":
    unittest.main()
