"""`rfsolve convert` with many files, as a user starts it: the report, the pictures, what happens the second time, and files with faults."""
import contextlib
import csv
import dataclasses
import io
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "core")]
import numpy as np  # noqa: E402
from shapely.affinity import scale  # noqa: E402

import convert  # noqa: E402
import main  # noqa: E402
import picture  # noqa: E402
from needs import SHELL  # noqa: E402
from formats import table  # noqa: E402

CIRCUITS = ROOT.parent / "circuits"
STUB, SONNET, BOX = (CIRCUITS / p for p in ("coupled-line-filter/native/kicad.dxf", "coupled-line-filter/native/sonnet.sonx", "diplexer-kband/native/sonnet.sonx"))
ANSWER = '[[answer]]\nfiles = "%s"\ner = 9.9\nheight = "5 mil"\ntand = 0.002\ncopper = "3 um"\nport = ["10.01,-10.525", "50.631,-16.925"]\nband = "5:20"\n'
RED = (211, 34, 42)


def red(file):
    """How many pixels of a picture are red."""
    from PIL import Image
    with Image.open(file) as p:
        a = np.asarray(p.convert("RGB")).astype(int)
    return int((np.abs(a - RED).max(axis=2) < 40).sum())


class Convert(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name).resolve()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.dir)

    def rfsolve(self, *args):
        """(what it printed, what it ended with or None)"""
        said = io.StringIO()
        with mock.patch.object(sys, "argv", ["rfsolve", "convert", *map(str, args)]), contextlib.redirect_stdout(said):
            try:
                main.main()
            except SystemExit as e:
                return said.getvalue(), str(e)
        return said.getvalue(), None

    def rows(self, out="converted"):
        with open(self.dir / out / "report.csv", newline="", encoding="utf-8") as f:
            return {(r["input"], r["format"]): r for r in csv.DictReader(f)}

    def job(self, text):
        (self.dir / "job.toml").write_text(text, encoding="utf-8")
        return "job.toml"

    def test_one_file_gives_the_files_a_picture_and_a_report(self):
        said, end = self.rfsolve(SONNET, "--to", "dxf,sonnet")
        self.assertIsNone(end)
        for f in ("sonnet/dxf/sonnet.dxf", "sonnet/sonnet/sonnet.sonx", "sonnet/picture.png", "overview.png", "report.md", "report.csv"):
            self.assertTrue((self.dir / "converted" / f).exists(), f)
        self.assertIn("exact: read again from the file: copper to 0.", said)
        self.assertEqual(red(self.dir / "converted/sonnet/picture.png"), 0)

    def test_a_bad_file_does_not_stop_the_others_and_the_report_names_it(self):
        shutil.copy(SONNET, "good.sonx")
        for e in ("dxf", "sonx", "son", "clay", "wsg", "wsx", "wsp", "sch"):
            Path("text." + e).write_text("this is no design")
            Path("binary." + e).write_bytes(b"\xff" * 3000)
        Path("folder").mkdir()
        Path("folder/circuit.toml").write_text("title = ")
        said, end = self.rfsolve(".", "--to", "dxf")
        self.assertEqual(end, "NOT EVERYTHING was translated: 17 refused.")
        rows = self.rows()
        self.assertEqual(rows["good.sonx", "dxf"]["state"], "ok")
        for (name, _), r in rows.items():
            if name != "good.sonx":
                self.assertEqual(r["state"], "refused", name)
                self.assertNotRegex(r["text"], "Error|Traceback|/tmp", name)
        self.assertEqual(len(rows), 18)

    def test_an_error_in_the_program_is_named_without_python(self):
        spec = dict(input=str(SONNET), label="x", out=str(self.dir), to=["dxf", "sonnet"], answers={}, unused=[], allow=[], force=False, key="k")
        with mock.patch.object(table.module("dxf"), "write", side_effect=KeyError("oops")):
            convert.work(spec)
        d, = convert.remembered(self.dir, "x")["designs"]
        self.assertEqual({k: t["state"] for k, t in d["targets"].items()}, {"dxf": "failed", "sonnet": "losses"})
        self.assertIn("error.txt", d["targets"]["dxf"]["text"])
        self.assertIn("oops", (self.dir / ".rfsolve/x/error.txt").read_text())

    def test_a_dxf_waits_for_its_answers_and_goes_on_when_it_has_them(self):
        Path("in").mkdir()
        shutil.copy(STUB, "in/stub.dxf")
        shutil.copy(SONNET, "in/other.sonx")
        head = 'inputs = ["in/*"]\n[convert]\nto = ["dxf", "sonnet"]\nout = "made"\n'
        _, end = self.rfsolve(self.job(head))
        self.assertEqual(end, "NOT EVERYTHING was translated: 1 waiting for an answer.")
        report = (self.dir / "made/report.md").read_text()
        self.assertIn('[[answer]]\nfiles = "in/stub.dxf"\n# er     = 3.6\n# height = "0.254 mm"\n# tand   = 0.0015\n# port ', report)
        self.assertTrue((self.dir / "made/stub/picture.png").exists())              # to read the places of the ports
        said, end = self.rfsolve(self.job(head + ANSWER % "in/*.dxf"))
        self.assertIsNone(end)
        self.assertRegex(said, r"other +1 ok, with losses, 1 ok +\(there already\)")
        self.assertEqual(self.rows("made")["in/stub.dxf", "sonnet"]["state"], "ok, with losses")
        self.assertIn("0.127 mm of er 9.9, tan d 0.002; copper 0.003 mm", self.rows("made")["in/stub.dxf", "dxf"]["messages"])

    def test_a_dxf_without_a_unit_asks_for_it_together_with_the_rest(self):
        import ezdxf
        doc = ezdxf.readfile(STUB)
        doc.units = 0
        doc.saveas("nothing.dxf")
        head = 'inputs = ["nothing.dxf"]\n[convert]\nto = ["sonnet"]\nout = "made"\n'
        said, end = self.rfsolve(self.job(head))
        self.assertEqual(end, "NOT EVERYTHING was translated: 1 waiting for an answer.")
        self.assertIn("does not say its unit. Its copper is ", said)
        self.assertIn('# unit   = "mil"', (self.dir / "made/report.md").read_text())
        _, end = self.rfsolve(self.job(head + ANSWER % "nothing.dxf" + 'unit = "mm"\n'))
        self.assertIsNone(end)

    def test_the_second_time_only_what_is_missing_is_made_and_changes_by_hand_are_kept(self):
        shutil.copy(SONNET, "a.sonx")
        shutil.copy(BOX, "b.sonx")
        self.rfsolve("a.sonx", "b.sonx", "--to", "dxf,sonnet")
        made = {f: f.stat().st_mtime_ns for f in self.dir.glob("converted/[ab]/*/*.*")}
        self.assertEqual(len(made), 4)
        said, end = self.rfsolve("a.sonx", "b.sonx", "--to", "dxf,sonnet")
        self.assertEqual((said.count("there already"), end), (2, None))
        (self.dir / "converted/a/dxf/a.dxf").unlink()                               # gone: made again, and nothing else
        self.rfsolve("a.sonx", "b.sonx", "--to", "dxf,sonnet")
        self.assertEqual([f.name for f, t in made.items() if f.stat().st_mtime_ns != t], ["a.dxf"])

        mine = self.dir / "converted/a/sonnet/a.sonx"
        mine.write_text(mine.read_text() + "<!-- mine -->")
        _, end = self.rfsolve("a.sonx", "b.sonx", "--to", "dxf,sonnet")
        self.assertIsNone(end)                                                      # the source is the same: nothing is out of date
        self.assertIn("mine", mine.read_text())
        shutil.copy(BOX, "a.sonx")
        _, end = self.rfsolve("a.sonx", "b.sonx", "--to", "dxf,sonnet")
        self.assertEqual(end, "NOT EVERYTHING was translated: 1 kept, not renewed.")
        self.assertIn("mine", mine.read_text())
        _, end = self.rfsolve("a.sonx", "b.sonx", "--to", "dxf,sonnet")              # and it goes on saying so
        self.assertEqual(end, "NOT EVERYTHING was translated: 1 kept, not renewed.")
        _, end = self.rfsolve("a.sonx", "b.sonx", "--to", "dxf,sonnet", "--force")
        self.assertIsNone(end)
        self.assertNotIn("mine", mine.read_text())

    def test_stopped_before_the_check_it_knows_its_files_again(self):
        """They were taken for somebody else's and kept for ever: now and then after Stop in the window."""
        shutil.copy(SONNET, "a.sonx")
        spec = dict(input=str(self.dir / "a.sonx"), label="a", out=str(self.dir / "converted"), to=["dxf"], answers={}, unused=[], allow=[], force=False, key="x")
        with mock.patch.object(convert, "_read_layout", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            convert.work(spec)
        file = self.dir / "converted/a/dxf/a.dxf"
        self.assertTrue(file.is_file())
        self.assertEqual(convert.remembered(self.dir / "converted", "a"), {})
        text = file.read_text()
        file.write_text(text + "mine")                                              # changed after that: not touched
        self.assertEqual(self.rfsolve("a.sonx", "--to", "dxf")[1], "NOT EVERYTHING was translated: 1 kept, not renewed.")
        file.write_text(text)
        self.assertIsNone(self.rfsolve("a.sonx", "--to", "dxf")[1])
        self.assertEqual(list((self.dir / "converted").rglob("begun-*")), [])

    def test_files_of_somebody_else_are_never_replaced(self):
        Path("converted/sonnet/dxf").mkdir(parents=True)
        Path("converted/sonnet/dxf/sonnet.dxf").write_text("not ours")
        _, end = self.rfsolve(SONNET, "--to", "dxf")
        self.assertEqual(end, "NOT EVERYTHING was translated: 1 kept, not renewed.")
        self.assertEqual(Path("converted/sonnet/dxf/sonnet.dxf").read_text(), "not ours")

    def test_a_time_limit_ends_one_input_and_the_programs_that_it_started(self):
        slow = self.dir / "slow.py"
        slow.write_text("import subprocess, sys, pathlib\np = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\npathlib.Path(%r).write_text(str(p.pid))\np.wait()\n" % str(self.dir / "pid"))
        spec = dict(input=str(SONNET), label="x", out=str(self.dir), to=["dxf"], answers={}, unused=[], allow=[], force=False, key="k")
        real = convert.subprocess.Popen
        start = time.time()
        with mock.patch.object(convert.subprocess, "Popen", lambda cmd, **k: real([cmd[0], str(slow)] if cmd[0] == sys.executable else cmd, **k)):
            (_, record), = convert.run([spec], self.dir, 0.02, 1, lambda *a: None)
        self.assertLess(time.time() - start, 20)
        self.assertEqual(record["designs"][0]["state"], "failed")
        self.assertIn("stopped after 0.02 minutes", record["designs"][0]["text"])
        pid = (self.dir / "pid").read_text()
        for _ in range(50):
            state = Path("/proc/%s/stat" % pid).read_text().split()[2] if Path("/proc/%s/stat" % pid).exists() else "gone"
            if state in ("gone", "Z"):
                break
            time.sleep(0.05)
        self.assertIn(state, ("gone", "Z"))

    @SHELL
    def test_a_command_that_is_ended_leaves_no_program_behind_and_says_how_to_go_on(self):
        Path("in").mkdir()
        for i in range(12):
            shutil.copy(SONNET, "in/%02d.sonx" % i)
        p = convert.subprocess.Popen([sys.executable, str(ROOT / "core/main.py"), "convert", "in", "--to", "dxf,sonnet"], stdout=convert.subprocess.PIPE, stderr=convert.subprocess.PIPE, text=True,
                                     env=dict(os.environ, PYTHONUNBUFFERED="1"))
        p.stdout.readline()
        p.terminate()
        _, err = p.communicate(timeout=20)
        self.assertIn("Stopped. The same command again goes on from here.", err)
        self.assertNotIn("Traceback", err)
        mine = [c for c in Path("/proc").glob("[0-9]*/environ") if self._in(c)]
        self.assertEqual(mine, [])
        self.assertIsNone(self.rfsolve("in", "--to", "dxf,sonnet")[1])

    def _in(self, environ):
        """Whether a process works in the folder of this test."""
        try:
            return environ.parent.name != str(os.getpid()) and os.readlink(environ.parent / "cwd") == str(self.dir)
        except OSError:
            return False

    @unittest.skipIf(table.module("kicad").missing(True), "KiCad is not here")
    def test_a_mirrored_outline_and_a_missing_via_are_seen(self):
        (source, _), = table.read(CIRCUITS / "format-test")

        def mirrored(l):
            x0, _, x1, _ = l.top.copper.bounds
            turn = lambda o: dataclasses.replace(o, x=x0 + x1 - o.x)
            return dataclasses.replace(l, signals=[dataclasses.replace(l.top, copper=scale(l.top.copper, -1, 1, origin=((x0 + x1) / 2, 0)))],
                                       ports=[turn(p) for p in l.ports], vias=[turn(v) for v in l.vias])
        faults = dict(good=lambda l: l, mirrored=mirrored, via=lambda l: dataclasses.replace(l, vias=[]))
        keys = [k for k in ("kicad", "dxf", "sonnet", "circuitrf") if k != "circuitrf" or shutil.which("circuitrf")]
        for name, fault in faults.items():
            panels = []
            for key in keys:
                m = table.module(key)
                with mock.patch.object(m, "write", lambda l, folder, real=m.write: real(fault(l), folder)):
                    e, back, d = convert._target(source, key, dict(key="k", force=False, allow=[], out=str(self.dir), label=name), self.dir / name, None)
                panels.append((key, e["state"], e["text"], back, d))
                with self.subTest("%s %s" % (name, key)):
                    self.assertEqual(e["state"] == "wrong", name != "good", e["text"])
                    if name == "via":
                        self.assertIn("vias: 1 missing", e["text"])
                    if name == "mirrored":
                        self.assertIn("copper: the edges differ", e["text"])
            picture.design(name, source, panels, self.dir / (name + ".png"))
            picture.small(source, panels, self.dir / (name + "_small.png"))
        for kind in (".png", "_small.png"):
            good, mirror, via = (red(self.dir / (n + kind)) for n in faults)
            self.assertEqual(good, 0)
            self.assertGreater(mirror, 200)
            self.assertGreater(via, 30)
        if "circuitrf" not in keys:
            self.skipTest("no circuitRF here: the other formats are checked")

    def test_names_of_results_are_clear_and_never_the_same(self):
        for f in ("x/a.dxf", "x/a.sonx", "x/deep/b.sonx", "x/c/dxf.dxf", "x/skip_results/d.dxf", "x/.hidden/e.dxf", "y/b.sonx"):
            Path(f).parent.mkdir(parents=True, exist_ok=True)
            Path(f).write_text("")
        names = lambda *a: {p.relative_to(self.dir).as_posix(): l for p, l in convert.inputs(a, self.dir, self.dir / "out")}
        self.assertEqual(names("x"), {"x/a.dxf": "a_dxf", "x/a.sonx": "a_sonx", "x/deep/b.sonx": "deep/b", "x/c/dxf.dxf": "c/dxf_dxf"})
        self.assertEqual(names("x/**/*.sonx"), {"x/a.sonx": "a", "x/deep/b.sonx": "deep/b"})
        self.assertEqual(names("x/deep/b.sonx", "y/b.sonx"), {"x/deep/b.sonx": "deep/b_sonx", "y/b.sonx": "y/b_sonx"})
        for wrong in ("nothing.dxf", "x/*.wsg", "x/skip_results"):
            Path("x/skip_results/d.dxf").unlink(missing_ok=True)
            with self.assertRaises(SystemExit):
                names(wrong)

    def test_a_job_file_with_a_mistake_says_which(self):
        shutil.copy(STUB, "s.dxf")
        for text, what in (('inputs = ["s.dxf"]\n[convert]\nto = ["pdf"]', "possible are"), ('input = ["s.dxf"]', "unknown: input"), ("inputs = [", "is not readable"),
                           ('inputs = ["s.dxf"]\n[convert]\nto = ["dxf"]\n[[answer]]\nheight = 0.254', "a length needs its unit"),
                           ('inputs = ["s.dxf"]\n[convert]\nto = ["dxf"]\n[[answer]]\nfiles = "t.dxf"\ner = 3', "fits none of the inputs"),
                           ('inputs = ["s.dxf"]\n[convert]\nto = ["dxf"]\n[[answer]]\neps = 3', "unknown: answer.eps"),
                           ('inputs = ["s.dxf"]\n[convert]\nto = ["dxf"]\n[[answer]]\nband = "5"', "START:STOP"),
                           ('inputs = ["s.dxf"]\n[convert]\nto = ["dxf"]\n[[answer]]\nport = "5;6"', "in mm of the drawing")):
            with self.subTest(what):
                self.assertIn(what, self.rfsolve(self.job(text))[1])
        self.assertFalse((self.dir / "converted").exists())

    def test_a_command_can_be_saved_as_a_job(self):
        Path("in").mkdir()
        shutil.copy(STUB, "in/stub.dxf")
        _, end = self.rfsolve("in/stub.dxf", "--to", "sonnet", "--er", 9.9, "--height", "5mil", "--tand", 0.002, "--port", "10.01,-10.525", "--port", "50.631,-16.925", "--band", "5:20",
                              "--save", "stub.toml")
        self.assertIsNone(end)
        said, end = self.rfsolve("stub.toml")
        self.assertIsNone(end)
        self.assertIn("there already", said)
        self.assertIn('height = "0.127 mm"', Path("stub.toml").read_text())
        self.assertIn("exists", self.rfsolve("in/stub.dxf", "--to", "sonnet", "--save", "stub.toml")[1])

    def test_list_writes_nothing(self):
        said, end = self.rfsolve(SONNET, "--to", "dxf", "--list")
        self.assertIsNone(end)
        self.assertIn("1 inputs to dxf", said)
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_two_at_a_time_in_one_folder_are_refused(self):
        import system
        (self.dir / "converted/.rfsolve").mkdir(parents=True)
        with open(self.dir / "converted/.rfsolve/lock", "w") as f:
            self.assertTrue(system.lock(f))
            self.assertIn("Another rfsolve convert works", self.rfsolve(SONNET, "--to", "dxf")[1])

    def test_a_long_batch_gets_several_overviews(self):
        pages = picture.overview([("name %d" % i, "ok", None, "text") for i in range(100)], self.dir / "overview.png")
        self.assertEqual([p.name for p in pages], ["overview_1.png", "overview_2.png"])

    def test_an_emerge_script_holds_the_board(self):
        """The script itself needs EMerge, which the tests do not: it is compiled, and its own calculations are run."""
        from formats import emerge
        from formats.records import Dielectric, Layout, Port, Signal, Via
        from shapely.geometry import box
        copper = box(0, -0.6, 20, 0.6).union(box(8, -4, 14, 4)).difference(box(10, -1, 12, 1))              # a hole
        l = Layout('a "b" \\\\ c', [Signal(copper, 0.018, [Dielectric(0.3, 3.0, 0.001), Dielectric(0.2, 4.0, 0.002)])], [Port(0, 0, 1.2), Port(20, 0, 1.2)], vias=[Via(13, 3, 0.4)], band=(1, 5))
        (file,), said = table.write(l, "emerge", self.dir)
        back = emerge.drawn(file)
        self.assertLess(back.top.copper.symmetric_difference(copper).area, 1e-3)
        self.assertEqual([(d.t, d.er, d.tand) for d in back.top.under], [(0.3, 3.0, 0.001), (0.2, 4.0, 0.002)])
        self.assertEqual(([(p.x, p.y, p.w) for p in back.ports], [(v.x, v.y, v.drill) for v in back.vias], tuple(back.band)), ([(0, 0, 1.2), (20, 0, 1.2)], [(13, 3, 0.4)], (1, 5)))
        text = file.read_text(encoding="utf-8")
        self.assertNotIn("TITLE", text)
        self.assertNotIn("THISFILE", text)
        made = {"__name__": "script", "__file__": str(file)}
        exec(compile(text, str(file), "exec"), made)
        (void, (at, across, up)), _ = made["port_faces"]()
        self.assertEqual((at[0], void[3], across[0], up[2] > 0.5), (0, 0, 0, True))                       # upright, where the line ends, with the void behind it
        self.assertTrue(1 < made["line_index"](1.2) < 2)
        s = np.arange(9).reshape(1, 3, 3) * (1 + 0j)
        made["touchstone"](self.dir / "t.s3p", [1e9], s)
        import skrf
        np.testing.assert_allclose(skrf.Network(str(self.dir / "t.s3p")).s, s)
        made["touchstone"](self.dir / "t.s2p", [1e9], s[:, :2, :2])
        np.testing.assert_allclose(skrf.Network(str(self.dir / "t.s2p")).s, s[:, :2, :2])

    def test_an_emerge_script_needs_a_band(self):
        said, end = self.rfsolve(STUB, "--to", "emerge", "--er", "9.9", "--height", "0.127", "--tand", "0.002", "--port", "10.01,-10.525", "--port", "50.631,-16.925")
        self.assertIn("band", said)
        self.assertIsNotNone(end)

    @unittest.skipUnless((table.module("hertzon").BIN / "hertzon-cli").exists(), "no Hertzon here")
    def test_a_hertzon_project_is_checked_too(self):
        said, end = self.rfsolve(BOX, "--to", "hertzon")
        self.assertIsNone(end)
        self.assertRegex(said, "read again from the file: copper to 0.. um, ports, stackup, roughness, box")


if __name__ == "__main__":
    unittest.main()
