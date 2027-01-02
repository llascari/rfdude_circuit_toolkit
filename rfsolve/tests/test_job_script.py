"""A job as a Python script: what it calls is what the windows show, its own readers agree with the real ones, and it needs nothing of rfsolve but the command. A stand-in for the command notes what it is given."""
import ast
import contextlib
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import skrf

import test_window
from needs import KICAD, SHELL, ROOT

import job_script
import main

CIRCUITS = ROOT.parent / "circuits"
# in place of rfsolve: notes its words, and fails where a test wants it
STAND_IN = '''#!%s
import json, os, sys
with open(os.environ["NOTES"], "a") as f:
    f.write(json.dumps([os.getcwd(), *sys.argv[1:]]) + "\\n")
sys.exit(sys.argv[1] in os.environ.get("BROKEN", "").split(","))
'''


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name).resolve() / "my work"                          # a space, which a terminal would split
        self.dir.mkdir()
        self.board = self.dir / "lc.kicad_pcb"
        shutil.copy(CIRCUITS / "lc-lowpass/lc_lowpass.kicad_pcb", self.board)

    def make(self, *words):
        a = main.parser()[0].parse_args(["script", *map(str, words)])
        with contextlib.redirect_stdout(io.StringIO()):
            a.f(a)
        return Path(a.out) if a.out else job_script.proposed(a.design)

    def module(self, file):
        """The helpers of a script, without its steps."""
        code = file.read_text(encoding="utf-8").split("# ---- 3.")[0]
        m = type(sys)("job")
        m.__file__ = str(file)
        exec(compile(code, str(file), "exec"), m.__dict__)
        return m

    def run_it(self, file, *words, broken=""):
        """What it called."""
        here = self.dir.parent / "bin"
        here.mkdir(exist_ok=True)
        (here / "rfsolve").write_text(STAND_IN % sys.executable)
        (here / "rfsolve").chmod(0o755)
        notes = self.dir.parent / "notes"
        notes.write_text("")
        p = subprocess.run([sys.executable, "-I", str(file), *words], capture_output=True, text=True, cwd="/", env=dict(os.environ, PATH="%s:%s" % (here, os.environ["PATH"]), NOTES=str(notes), BROKEN=broken))
        return p, [json.loads(x) for x in notes.read_text().splitlines()]


@SHELL
class Scripts(Base):
    ALL = ("--steps", "look,solve,compare,translate,tolerances,sizes", "--band", "0.1:3", "--to", "sonnet,qucs", "--solvers", "mom25d,openems", "--tolerance", "C*=5%", "--tolerance", "height=2%", "--vary", "C1=3.3,3.9pF")

    def test_the_whole_job(self):
        file = self.make(self.board, *self.ALL)
        self.assertEqual(file, self.dir / "lc_job.py")
        text = file.read_text(encoding="utf-8")
        self.assertNotIn(str(self.dir), text)                                  # the folder can move, and nobody reads where it was
        p, called = self.run_it(file)
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertEqual({c[0] for c in called}, {str(self.dir)})
        out = lambda n: ["--out", "lc_job_results/" + n]
        board = "lc.kicad_pcb"
        self.assertEqual([c[1:] for c in called], [
            ["check", board, *out("look")], ["elements", board, *out("elements")], ["run", board, "--solvers", "mom25d", "--band", "0.1:3", *out("solve")], ["run", board, "--solvers", "mom25d,openems", "--band", "0.1:3", *out("compare")],
            ["convert", board, "--to", "sonnet,qucs", *out("translated")], ["study", board, "--band", "0.1:3", "--tolerance", "C*=5%", "--tolerance", "height=2%", *out("tolerances")],
            ["sweep", board, "--band", "0.1:3", "--vary", "C1=3.3,3.9pF", *out("sizes")]])
        for c in called:                                                       # rfsolve understands each
            main.parser()[0].parse_args(c[1:])
        shown, none = self.run_it(file, "--show")
        self.assertEqual(none, [])
        self.assertEqual([shlex.split(x)[2:] for x in shown.stdout.splitlines() if x.startswith("$ ")], [c[1:] for c in called])

    def test_it_stops_at_an_error_but_not_for_one_format(self):
        file = self.make(self.board, *self.ALL)
        p, called = self.run_it(file, broken="convert")
        self.assertEqual((p.returncode, called[-1][1]), (0, "sweep"))
        self.assertIn("NOT EVERYTHING", p.stdout)
        p, called = self.run_it(file, broken="check")
        self.assertEqual((p.returncode, len(called)), (1, 1))

    def test_a_script_that_is_there_is_not_replaced(self):
        file = self.make(self.board, "--band", "1:3")
        file.write_text("mine")
        with self.assertRaisesRegex(SystemExit, "may hold your changes"):
            self.make(self.board, "--band", "1:3")
        self.assertEqual(file.read_text(), "mine")
        self.make(self.board, "--band", "1:3", "--force")
        self.assertIn("BAND", file.read_text())

    def test_what_is_missing_is_said(self):
        for words, text in ((("--steps", "solve"), "solve: missing: Band"), (("--steps", "translate"), "translate: missing: Translate to"), (("--steps", "cook"), "possible are look"), (("--steps", "sizes", "--band", "1:2"), "sizes: missing"),
                            (("--steps", "solve", "--band", "3:1"), "from a lower to a higher")):
            with self.subTest(words), self.assertRaisesRegex(SystemExit, text):
                self.make(self.board, *words)

    def test_a_circuit_folder_and_a_drawing(self):
        folder = self.dir / "c"
        folder.mkdir()
        shutil.copy(self.board, folder / "lc.kicad_pcb")
        (folder / "circuit.toml").write_text('board = "lc.kicad_pcb"\nband = "1:3"\n')
        file = self.make(folder, "--steps", "solve")
        self.assertEqual(file, folder / "c_job.py")
        p, called = self.run_it(file)
        self.assertEqual(called[0][1:], ["run", str(folder), "--solvers", "mom25d", "--out", "c_job_results/solve"])
        dxf = self.dir / "a.dxf"
        shutil.copy(CIRCUITS / "coupled-line-filter/native/kicad.dxf", dxf)
        flat = ["--height", "20mil", "--er", "3.66", "--tand", "0.004", "--port=-1,2", "--port", "30,-12"]
        p, called = self.run_it(self.make(dxf, "--steps", "solve", "--band", "1:3", *flat))
        self.assertEqual(called[0][1:], ["run", "a.dxf", "--solvers", "mom25d", "--band", "1:3", "--height", "20mil", "--er", "3.66", "--tand", "0.004", "--port=-1,2", "--port", "30,-12", "--out", "a_job_results/solve"])

    def test_the_commands_of_a_window(self):
        """With options that have no name of their own, files of parts, and a results folder that somebody chose."""
        (self.dir / "a.s2p").write_text("")
        here = os.getcwd()
        os.chdir(self.dir)
        self.addCleanup(os.chdir, here)
        out = self.dir.parent / "elsewhere"
        file = job_script.write([["sweep", str(self.board), "--band", "1:3", "--vary", "C1=a.s2p", "--grid", "--levels", "3,10", "--browse", "--out", str(out)]], self.dir.parent / "x.py")
        p, called = self.run_it(file)
        self.assertEqual(called[0][1:], ["sweep", "my work/lc.kicad_pcb", "--band", "1:3", "--vary", "C1=my work/a.s2p", "--grid", "--levels", "3,10", "--out", "elsewhere"])
        two = [str(self.board), str(self.dir / "a.s2p")]
        p, called = self.run_it(job_script.write([["convert", *two, "--to", "dxf"]], self.dir / "two.py"))
        self.assertEqual(called[0][1:], ["convert", "lc.kicad_pcb", "a.s2p", "--to", "dxf", "--out", "two_job_results/translated"])

    def test_it_is_python_that_older_versions_read(self):
        ast.parse(self.make(self.board, *self.ALL).read_text(encoding="utf-8"), feature_version=(3, 9))

    def test_its_readers(self):
        m = self.module(self.make(self.board, *self.ALL))
        f = np.linspace(1e9, 3e9, 21)
        for ports in (1, 2, 3, 5):
            r = np.random.default_rng(ports)
            n = skrf.Network(f=f, s=(r.normal(size=(21, ports, ports)) + 1j * r.normal(size=(21, ports, ports))) / 9, z0=50, f_unit="hz")
            for form in ("ri", "ma", "db"):
                n.write_touchstone("x", dir=str(self.dir), form=form)
                g, s = m.touchstone(self.dir / ("x.s%dp" % ports))
                np.testing.assert_allclose(g, f / 1e9)
                np.testing.assert_allclose(s, n.s, atol=1e-9)
        here = self.dir / "r/report_20270101120000"
        here.mkdir(parents=True)
        (here / "results.csv").write_text('case,er,S21 best (dB),"S21 −3 dB, falling edge (GHz)"\nnominal,3.6,-0.1,3\nlow,3.5,-0.2,3.1\nhigh,3.7,-0.15,\n', encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()) as said:
            m.cases(self.dir / "r")
        self.assertEqual([x.split()[-3:] for x in said.getvalue().splitlines()[1:]], [["-0.1", "-0.2", "-0.1"], ["3", "3", "3.1"]])


@SHELL
class Windows(test_window.Base):
    def board(self):
        shutil.copy(CIRCUITS / "lc-lowpass/lc_lowpass.kicad_pcb", self.dir / "lc.kicad_pcb")
        return str(self.dir / "lc.kicad_pcb")

    def test_the_form_makes_a_script(self):
        import form_window
        w = form_window.Window(self.root, "script", {"file": self.board(), "band": "1:3"})
        self.root.update()
        seen = lambda: {k for k in ("band", "solvers", "to", "tolerance", "vary") if w.rows[k][0].winfo_manager()}
        self.assertEqual((w.text["steps"].get(), seen()), ("look,solve", {"band"}))
        w.ticks["steps"]["tolerances"].set(True), w.ticks["steps"]["translate"].set(True)
        w.text["steps"].set("solve,translate,tolerances")
        self.assertEqual(seen(), {"band", "to", "tolerance"})
        w.ticks["to"]["dxf"].set(True), w.text["to"].set("dxf"), w.text["tolerance"].set("C*=5% er=0.05")
        text = w.command.get()
        self.assertEqual(shlex.split(text)[3:], ["--steps", "solve,translate,tolerances", "--to", "dxf", "--band", "1:3", "--tolerance", "C*=5%", "--tolerance", "er=0.05"])
        self.assertFalse(hasattr(w.line, "python"))
        w.close_preview()

    def test_each_window_gives_its_job(self):
        import form_window
        w = form_window.Window(self.root, "solve", {"file": self.board()})
        self.root.update()
        self.assertEqual(str(w.line.python.cget("state")), "disabled")         # no band yet
        w.text["band"].set("1:3")
        self.assertEqual(str(w.line.python.cget("state")), "normal")
        w.line.save(self.dir / "a.py")
        self.assertIn('rfsolve("run", DESIGN, "--solvers", SOLVERS, "--band", BAND', (self.dir / "a.py").read_text(encoding="utf-8"))
        self.assertIn("python a.py", w.status.cget("text"))
        w.close_preview()

    @KICAD
    def test_the_windows_for_translating_and_tolerances(self):
        import study_window
        w = self.open(self.board())
        self.choose(w, "kicad", "dxf")
        w.command.save(self.dir / "t.py")
        self.assertIn('FORMATS = "kicad,dxf"', (self.dir / "t.py").read_text(encoding="utf-8"))
        for x in self.root.winfo_children():
            x.destroy()
        w = study_window.Window(self.root, self.board())
        self.wait(w)
        self.assertEqual(w.mode, "study")                                      # a board with parts is for both, and the window that was asked for opens
        w.text["band"].set("1:3"), w.edited()
        w.command.save(self.dir / "s.py")
        text = (self.dir / "s.py").read_text(encoding="utf-8")
        self.assertIn('rfsolve("study", DESIGN, "--band", BAND, *each("--tolerance", TOLERANCES)', text)


if __name__ == "__main__":
    unittest.main()
