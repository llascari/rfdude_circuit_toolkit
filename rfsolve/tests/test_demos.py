"""The demos: every command is a real one, each has its script, and what is missing is skipped. No solver runs here."""
import contextlib
import importlib.util
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
TOP = ROOT.parent
sys.path.insert(0, str(ROOT / "core"))
import main  # noqa: E402

FILE = TOP / "demos" / "demo.py"
if FILE.exists():
    spec = importlib.util.spec_from_file_location("demo", FILE)
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
ALL = {"KiCad", "mom25d", "circuitRF", "Hertzon", "Fieldforge", "openEMS", "RFsim", "EMerge", "Qucs-RFlayout"}


@unittest.skipUnless(FILE.exists(), "an installed package has no demos")
class Demos(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()                                   # in place of the repository: no command runs here
        self.addCleanup(t.cleanup)
        self.top, self.out = Path(t.name).resolve(), "test_results"
        p = mock.patch.object(demo, "ROOT", self.top)
        p.start()
        self.addCleanup(p.stop)

    def start(self, *args, programs=ALL, code=0):
        """(exit status, what it says, the commands). The commands are not run; code: how each ends."""
        ran, real = [], subprocess.run

        def fake(command, **k):
            if command[0] != "rfsolve-here":
                return real(command, **k)
            ran.append(command[1:])
            return subprocess.CompletedProcess(command, code)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(demo, "command", lambda: ["rfsolve-here"]), mock.patch.object(demo, "here", lambda start: programs), \
                mock.patch.object(demo.subprocess, "run", fake), mock.patch.object(demo, "screen", lambda: False):
            status = demo.main([*args, "--out", self.out])
        return status, out.getvalue(), ran

    def test_every_command_is_one_that_rfsolve_knows_and_its_files_exist(self):
        for name, d in demo.DEMOS.items():
            for step in d.steps:
                args = [a.format(out="x_results", solvers="mom25d") for a in step.args]
                with self.subTest(name, args=args):
                    seen = []
                    commands = [k for k in vars(main) if k.startswith("cmd_")]
                    with contextlib.ExitStack() as s:
                        for k in commands:
                            s.enter_context(mock.patch.object(main, k, seen.append))
                        s.enter_context(mock.patch.object(sys, "argv", ["rfsolve", *args]))
                        s.enter_context(mock.patch("update.after_command"))
                        main.main()
                    self.assertEqual(len(seen), 1)
                    for a in args:
                        if a.startswith("circuits/"):
                            self.assertTrue((TOP / a).exists(), a)

    def test_every_demo_has_its_script_and_its_line_in_the_readme(self):
        scripts = {f.stem: f for f in FILE.parent.glob("*.sh")}
        self.assertEqual(set(scripts), {*demo.DEMOS, "showcase"})
        for name, f in scripts.items():
            text = f.read_text(encoding="utf-8")
            self.assertIn('demo.py" "$@"' if name == "showcase" else 'demo.py" %s "$@"' % name, text)
            if os.name == "posix":
                self.assertTrue(os.access(f, os.X_OK), f)
        self.assertEqual(set(re.findall(r"^\| \[`(\w+)\.sh`\]", (FILE.parent / "README.md").read_text(encoding="utf-8"), re.M)), set(demo.DEMOS))

    def test_what_is_not_here_is_skipped_and_named(self):
        status, said, ran = self.start(programs={"KiCad", "circuitRF"})
        self.assertEqual(status, 0, said)
        self.assertRegex(said, r"planes +skipped .*not here: mom25d")
        self.assertRegex(said, r"solve +done")
        run, = (c for c in ran if c[0] == "run")
        self.assertEqual(run[run.index("--solvers") + 1], "circuitrf")
        self.assertIn("not here: mom25d", (self.top / self.out / "index.html").read_text(encoding="utf-8"))
        status, said, ran = self.start("solve", programs={"KiCad"})
        self.assertEqual((status, ran), (0, []))
        self.assertIn("not here: a solver", said)

    def test_without_hertzon_the_others_are_still_translated(self):
        for programs, to in ((ALL, "kicad,dxf,sonnet,circuitrf,hertzon"), (ALL - {"Hertzon"}, "kicad,dxf,sonnet,circuitrf")):
            _, said, ran = self.start("translate", programs=programs)
            self.assertEqual(ran[0][ran[0].index("--to") + 1], to)
            self.assertEqual("Hertzon is not here" in said, "Hertzon" not in programs)

    def test_the_solvers_are_the_quick_ones_unless_asked(self):
        for extra, want in (((), "mom25d,circuitrf,hertzon"), (("--all-solvers",), "mom25d,circuitrf,hertzon,fieldforge,openems,emerge"), (("--solvers", "openems"), "openems")):
            _, _, ((*_, solvers, _, _),) = self.start("solve", *extra)
            self.assertEqual(solvers, want)
        self.assertEqual(set(demo.SOLVERS), set(main.SOLVERS) - set(main.ON_REQUEST))
        self.assertEqual({p for v in demo.SOLVERS.values() for p in v}, {p for n, v in __import__("versions").MADE_BY.items() if n in demo.SOLVERS for p in v})

    def test_a_failure_is_said_and_one_demo_keeps_the_page_of_all(self):
        self.assertEqual(self.start("look", "schematic")[0], 0)
        whole = self.top / self.out / "index.html"
        before = whole.read_bytes()
        status, said, _ = self.start("look", code=1)
        self.assertEqual(status, 1)
        self.assertIn("FAILED (1)", said)
        self.assertEqual(whole.read_bytes(), before)
        self.assertIn("class=failed", (self.top / self.out / "look.html").read_text(encoding="utf-8"))

    def test_it_replaces_only_what_a_demo_made(self):
        mine = self.top / self.out / "look" / "mine.txt"
        mine.parent.mkdir(parents=True)
        mine.write_text("mine")
        with self.assertRaisesRegex(SystemExit, "was not made by a demo"):
            self.start("look")
        self.assertTrue(mine.exists())
        with tempfile.TemporaryDirectory() as t, contextlib.redirect_stderr(io.StringIO()):
            for bad in (t, "circuits", "../x_results", "."):
                with self.assertRaises(SystemExit):
                    demo.main(["look", "--out", bad])

    def test_the_programs_here_are_read_from_the_command(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "versions.py"
            f.write_text("print('''                   fixed       here       newest\nmom25d  2a9  0.2.0 (2a9)  -\nEMerge  2.8  not installed  -\nEMerge in Hertzon  -  3.0  -\n\nFixed: by x''')")
            self.assertEqual(demo.here([sys.executable, str(f)]) & (ALL | {"EMerge in Hertzon"}), {"mom25d", "EMerge in Hertzon"})


if __name__ == "__main__":
    unittest.main()
