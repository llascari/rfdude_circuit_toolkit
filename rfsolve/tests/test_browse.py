"""The browser of cases: reports, a run that is working, its log, a report on a part, and stopping only on purpose. A stand-in for the solver makes the runs slow or quick as a test needs it."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

import test_window
from needs import KICAD, PATIENCE, QUCS

import browse
import browse_window
import guard
import limits
import live
import study

ROOT = Path(__file__).resolve().parents[1]
CIRCUITS = ROOT.parent / "circuits"
# instead of a solver: says something, waits, and writes a low-pass whose edge depends on the board
STAND_IN = r'''
import hashlib, json, pathlib, sys, time
to, seconds = pathlib.Path(sys.argv[1]), float(sys.argv[2])
for i in range(5):
    print("iteration", i, flush=True); time.sleep(seconds / 5)
edge = 3 + int(hashlib.sha256((to / "board.json").read_bytes()).hexdigest()[:4], 16) / 65536 * 0.3
lines = ["# GHz S RI R 50"]
for k in range(61):
    f = 0.5 + 5.5 * k / 60; t = 1 / complex(1, (f / edge) ** 3); r = (1 - abs(t) ** 2) ** 0.5
    lines.append("%g %g 0 %g %g %g %g %g 0" % (f, r, t.real, t.imag, t.real, t.imag, r))
(to / "mom25d.json").write_text(json.dumps(dict(seconds=seconds, version="stand-in")))
(to / "mom25d.s2p").write_text("\n".join(lines))
'''
START = r'''
import sys
sys.path.insert(0, %r)
import limits, main
real = limits.run
def run(cmd, *a, **k):
    return real([sys.executable, "-c", %r, cmd[cmd.index("one") + 3], %r], *a, **k)
limits.run = run
main.main()
'''


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name).resolve()

    def start(self, *words, seconds=0.5):
        p = subprocess.Popen([sys.executable, "-c", START % (str(ROOT / "core"), STAND_IN, str(seconds)), *map(str, words)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=self.dir, stdin=subprocess.DEVNULL)
        self.addCleanup(lambda: (p.poll() is None and p.kill(), p.wait(), p.stdout.close()))
        return p

    def study(self, seconds=0.5, *more):
        """A study of two parameters: nominal, four limits, the mesh check."""
        if not (self.dir / "stub").exists():
            shutil.copytree(CIRCUITS / "open-stub", self.dir / "stub", ignore=shutil.ignore_patterns("*.lck", "native", "report.pdf", "*_study", "*_sweep", "*_results"))
        self.out = self.dir / "stub/open_stub_study"
        return self.start("study", "stub", "--tolerance", "height=5%", "--tolerance", "er=0.05", *more, seconds=seconds)

    def until(self, what, limit=60):
        end = time.monotonic() + limit * PATIENCE
        while not (got := what()) and time.monotonic() < end:
            time.sleep(0.05)
        self.assertTrue(got, "it did not happen")
        return got

    def solved(self, n):
        return lambda: live.read(self.out) and len(list(self.out.glob("cases/*/key"))) >= n


@KICAD
class Runs(Base):
    def test_a_run_tells_how_far_it_is_and_ends_with_its_report(self):
        p = self.study(1)
        self.until(self.solved(2))
        r = browse.opened(browse.folders(self.dir / "stub")[0])
        self.assertIsInstance(r, browse.Live)
        self.assertEqual(r.state()[0], "running")
        self.assertRegex(r.state()[1], r"^\d of 6 cases solved\. Now: \S+, for \d+ s\. About \d+ s left$")
        self.assertEqual({s for s, _ in r.states.values()}, {"solved", "solving", "waiting"})
        self.assertIsNotNone(r.nominal.values["S21 −3 dB, falling edge"])
        self.assertIsNone(r.cases[-1].values["S21 −3 dB, falling edge"])
        self.assertIn("iteration", self.until(lambda: browse.tail(self.out / "cases" / live.read(self.out)["now"] / "run.txt")))          # while it solves
        self.assertIn("Another run is working", self.study(1).communicate()[0])             # nobody disturbs it
        self.assertEqual(p.wait(60 * PATIENCE), 0)
        found = browse.folders(self.dir / "stub")
        self.assertEqual([f.name[:7] for f in found], ["report_"])
        done = browse.opened(found[0])
        r.refresh()
        self.assertEqual({c.name: c.values for c in done.cases}, {c.name: c.values for c in r.cases})      # the live numbers are those of the report
        for c in done.cases:
            done.copper(c.name)

    def test_a_report_on_a_part_does_not_touch_the_run(self):
        p = self.study(2)
        self.until(self.solved(3))
        before = {f: f.stat().st_mtime_ns for f in self.out.glob("cases/*/key")}
        part = browse.partial(self.out)
        r = browse.opened(part)
        self.assertEqual(r.part["of"], 6)
        self.assertEqual(len(r.cases), r.part["solved"])
        self.assertTrue((part / (part.name + ".pdf")).exists())
        self.assertIn("not solved yet", (part / (part.name + ".md")).read_text(encoding="utf-8"))
        self.assertEqual({f: f.stat().st_mtime_ns for f in before}, before)
        self.assertEqual(p.wait(90 * PATIENCE), 0, p.stdout.read())
        found = [browse.opened(f) for f in browse.folders(self.out)]
        self.assertEqual([(len(f.cases), bool(f.part)) for f in found], [(6, False), (len(r.cases), True)])

    def test_a_report_with_only_the_nominal_case(self):
        p = self.study(6)
        self.until(self.solved(1))
        part = browse.partial(self.out)
        self.assertEqual([c.name for c in browse.opened(part).cases], ["nominal"])
        live.stop(self.out, "now")
        p.communicate(timeout=30 * PATIENCE)

    def test_show_opens_the_new_report_only(self):
        import convert
        import main
        old = self.dir / "x_study/report_20260101000000"
        new = self.dir / "x_study/report_20260101000001"
        for h in (old, new):
            h.mkdir(parents=True)
            (h / (h.name + ".pdf")).write_text("")
        with mock.patch.object(convert, "show") as show:
            main.opened(types.SimpleNamespace(show=True), *main.new_report(old.parent, [old, new]))
            show.assert_not_called()
            main.opened(types.SimpleNamespace(show=True), *main.new_report(old.parent, [old]))
        show.assert_called_once_with(new / (new.name + ".pdf"))

    def test_stopping_after_a_case_or_now_keeps_what_is_solved_and_goes_on_later(self):
        p = self.study(1)
        self.until(self.solved(1))
        live.stop(self.out, "after")
        said = p.communicate(timeout=60 * PATIENCE)[0]
        self.assertIn("Stopped by you", said)
        r = browse.opened(browse.folders(self.out)[0])
        n = r.counts()[0]
        self.assertEqual((r.state()[0], r.counts()[1]), ("stopped", 0))
        p = self.study(30)
        self.until(lambda: live.running(self.out) and (self.out / "cases" / (live.read(self.out)["now"] or "-") / "run.txt").exists())
        t = time.monotonic()
        live.stop(self.out, "now")
        self.assertIn("Stopped by you", p.communicate(timeout=60 * PATIENCE)[0])
        self.assertLess(time.monotonic() - t, 15 * PATIENCE)
        r.refresh()
        self.assertEqual(r.counts()[0], n)                                                 # the one that was given up does not count
        p = self.study(0.1)
        said = p.communicate(timeout=60 * PATIENCE)[0]
        self.assertIn("%d of 6 cases are there already" % n, said)
        self.assertEqual(p.returncode, 0, said)

    def test_a_run_that_was_killed_is_not_called_running(self):
        p = self.study(20)
        self.until(lambda: live.running(self.out))
        p.kill(), p.wait()
        r = browse.opened(browse.folders(self.out)[0])
        self.until(lambda: not live.running(self.out))
        r.refresh()
        self.assertEqual(r.state()[0], "failed")
        self.assertIn("ended without a word", r.state()[1])


@QUCS
class Sweeps(Base):
    def test_a_variant_becomes_a_new_design(self):
        shutil.copytree(CIRCUITS / "shorted-stubs", self.dir / "stubs", ignore=shutil.ignore_patterns("*.lck", "*_study", "*_sweep", "*_results", "native", "report.pdf"))
        p = self.start("sweep", "stubs", "--vary", "Ls=8,8.4mm", "--only", "Ls", "--band", "0.5:6", "--no-mesh-check", seconds=0.1)
        said = p.communicate(timeout=90 * PATIENCE)[0]
        self.assertEqual(p.returncode, 0, said)
        r = browse.opened(browse.folders(self.dir / "stubs")[0])
        self.assertEqual([(c.name, c.values["Ls"]) for c in r.cases[1:]], [("Ls-8", 8.0), ("Ls-8.4", 8.4)])          # mm, as it was typed
        file = r.save("Ls-8.4", self.dir / "better")
        self.assertEqual(file.suffix, ".sch")
        self.assertTrue((self.dir / "better/circuit.toml").exists() and list((self.dir / "better").glob("*.kicad_pcb")))
        with self.assertRaisesRegex(SystemExit, "Nothing is written over"):
            r.save("Ls-8", self.dir / "better")
        wide = [r.copper(n)[0].bounds[3] - r.copper(n)[0].bounds[1] for n in ("Ls-8", "Ls-8.4")]
        self.assertAlmostEqual(wide[1] - wide[0], 0.8, places=2)                            # two stubs


class Sonnet(Base):
    """Cases that somebody solves in Sonnet. The curves are made up."""
    def test_what_is_solved_so_far_is_there(self):
        shutil.copy(CIRCUITS / "coupled-line-filter/native/sonnet.sonx", self.dir / "flt.sonx")
        words = [sys.executable, str(ROOT / "core/main.py"), "study", "flt.sonx", "--tolerance", "er=0.05"]
        go = lambda: subprocess.run(words, cwd=self.dir, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual(go().returncode, 0)
        out = self.dir / "flt_study"
        r = browse.opened(browse.folders(self.dir / "flt.sonx")[0])
        self.assertEqual((r.state()[0], r.counts()), ("sonnet", [0, 0, 4]))

        def solve(case, best):
            x = ["%g -20 0 %g 0 %g 0 -20 0" % (f / 10, v, v) for f in range(50, 67) for v in [best - 200 * (f / 10 - 5.8) ** 2]]
            (out / "sonnet" / case / "flt.s2p").write_text("# GHz S DB R 50\n" + "\n".join(x))
        (out / "sonnet/nominal/flt.s2p").write_text("# GHz S DB R 50\n5 -20 0 -1")           # half written
        r.refresh()
        self.assertEqual(r.counts()[0], 0)
        solve("nominal", -1), solve("er-low", -1.5)
        self.assertTrue(r.refresh())
        self.assertEqual((r.counts(), r.case("er-low").values["S21 best"]), ([2, 0, 2], -1.5))
        part = browse.opened(browse.partial(out))
        self.assertEqual((part.part, [c.name for c in part.cases]), (dict(solved=2, of=4), ["nominal", "er-low"]))
        self.assertEqual(browse.folders(out)[0], out)                                     # still open
        solve("er-high", -1.2), solve("mesh", -1)
        self.assertEqual(go().returncode, 0)
        self.assertEqual(len(browse.opened(browse.folders(out)[0]).cases), 4)


EM = r"""#!%s
import pathlib, sys, time
file = pathlib.Path(sys.argv[-1]); case = file.resolve().parent.name
print("em", case, flush=True)
for i in range(10):
    time.sleep((min(%%s, 1) if case == "nominal" else %%s) / 10)
if case == %%r:
    print("No licence was found", file=sys.stderr); sys.exit(1)
best = {"er-low": -1.5, "er-high": -1.2}.get(case, -1)
file.with_suffix(".s2p").write_text("# GHz S DB R 50\n" + "\n".join("%%%%g -20 0 %%%%g 0 %%%%g 0 -20 0" %%%% (f / 10, v, v) for f in range(50, 67) for v in [best - 200 * (f / 10 - 5.8) ** 2]))
""" % sys.executable


@unittest.skipIf(os.name == "nt", "the stand-in is a script")
class Em(test_window.Base):
    """Starting Sonnet, with a stand-in for its em."""
    def setUp(self):
        super().setUp()
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name).resolve()
        shutil.copy(CIRCUITS / "coupled-line-filter/native/sonnet.sonx", self.dir / "flt.sonx")
        self.out = self.dir / "flt_study"
        (self.dir / "bin").mkdir()
        (self.dir / "bin/sonnet").write_text("")
        self.em(0.1)
        p = mock.patch.dict(os.environ, PATH="%s:%s" % (self.dir / "bin", os.environ["PATH"]), SONNET_DIR="")
        p.start(), self.addCleanup(p.stop)

    def em(self, seconds, broken=""):
        (self.dir / "bin/em").write_text(EM % (seconds, seconds, broken))
        (self.dir / "bin/em").chmod(0o755)

    def go(self, *more):
        p = subprocess.run([sys.executable, str(ROOT / "core/main.py"), "study", "flt.sonx", "--tolerance", "er=0.05", *more], cwd=self.dir, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        return p.returncode, p.stdout + p.stderr

    def pump(self, until, limit=40):
        end = time.monotonic() + limit * PATIENCE
        while not until() and time.monotonic() < end:
            self.root.update()
            time.sleep(0.02)
        self.assertTrue(until(), "it did not happen")

    def test_it_solves_only_when_asked(self):
        code, said = self.go()
        self.assertEqual((code, list(self.out.glob("sonnet/*/*.s2p"))), (0, []))
        code, said = self.go("--solve")
        self.assertEqual(code, 0, said)
        r = browse.opened(browse.folders(self.out)[0])
        self.assertEqual({c.name: c.values["S21 best"] for c in r.cases}, {"nominal": -1, "er-low": -1.5, "er-high": -1.2, "mesh": -1})
        self.assertEqual([f.name for f in browse.logs_of(self.out, "er-low")], ["flt.em.txt"])

    def test_without_a_licence_it_says_so_and_solves_no_more(self):
        self.em(0, "nominal")
        code, said = self.go("--solve")
        self.assertEqual(code, 1)
        self.assertIn("The nominal case failed, so the others were not solved: No licence was found", said)
        self.assertEqual(live.read(self.out)["failed"], {"nominal": "No licence was found"})
        self.em(0, "er-high")
        code, said = self.go("--solve")
        self.assertIn("NOT EVERY CASE was solved: 1 of 4", said)

    def test_another_em_is_not_started(self):
        (self.dir / "bin/sonnet").unlink()
        with mock.patch.dict(os.environ, PATH=str(self.dir / "bin")):
            self.assertIsNone(browse_window.sonnet_run.program())

    def test_the_question_in_a_terminal(self):
        a = types.SimpleNamespace(solve=False, browse=False)
        with mock.patch.object(sys, "stdin") as i, mock.patch.object(sys, "stdout") as o:
            i.isatty.return_value = o.isatty.return_value = True
            for answer, want in (("", True), ("y", True), ("n", False)):
                with mock.patch("builtins.input", return_value=answer) as ask:
                    self.assertEqual(browse_window.sonnet_run.wanted(a, 4), want)
                self.assertIn("Solve 4 cases now", ask.call_args[0][0])

    def test_the_button_in_the_browser(self):
        self.go()
        self.em(120)                                                                        # the first case is quick, the next one works until it is stopped: on a slow computer too
        with mock.patch.object(browse_window, "LOOK", 100):
            w = browse_window.Window(self.root, self.out)
            self.assertIn("WAITING FOR SONNET", w.badge.cget("text"))
            self.assertTrue(w.buttons["sonnet"].grid_info())
            w.buttons["sonnet"].invoke()
            w.buttons["sonnet"].invoke()                                                    # a second click does nothing
            self.pump(lambda: w.results.counts()[0] == 1 and "RUNNING" in w.badge.cget("text"))
            self.assertFalse(w.buttons["sonnet"].grid_info())
            with mock.patch.object(guard, "ask", return_value=guard.NOW):
                w.buttons["stop"].invoke()
            self.pump(lambda: "STOPPED" in w.badge.cget("text"))
            self.pump(lambda: w.buttons["sonnet"].grid_info() and str(w.buttons["sonnet"].cget("state")) == "normal")
            self.em(0.1)
            w.buttons["sonnet"].invoke()                                                    # goes on from there
            self.pump(lambda: "FINISHED" in w.badge.cget("text"))
            self.assertEqual(len(w.results.cases), 4)

    def test_the_button_in_the_form(self):
        import form_window
        w = form_window.Window(self.root, "tolerances", {"file": str(self.dir / "flt.sonx"), "tolerance": "er=0.05"}, [])
        self.assertEqual(w.buttons["sonnet"].winfo_manager(), "pack")
        with mock.patch.object(w, "next") as go:
            w.buttons["sonnet"].invoke()
            go.assert_called_once()
        self.assertEqual(w.todo[0][-2:], ["--solve", "--browse"])
        w.bar.stop()
        w.text["file"].set(str(CIRCUITS / "open-stub/open_stub.kicad_pcb"))
        self.assertEqual(w.buttons["sonnet"].winfo_manager(), "")                           # a board goes to an open solver


class Reports(Base):
    """Without any program: a report that is written by hand."""
    def report(self, edge="3.1"):
        out = self.dir / "x_study"
        here = out / "report_20270101120000"
        (out / "cases/er-low").mkdir(parents=True)
        here.mkdir()
        (here / "study.toml").write_text("")
        (here / "results.csv").write_text("case,height,er,S21 best (dB),\"S21 −3 dB, falling edge (GHz)\"\nnominal,0.5,3.6,-0.1,3\ner-low,0.5,3.5,-0.2,%s\ner-high,0.5,3.7,-0.15,\n" % edge, encoding="utf-8")
        return out, here

    def test_columns_units_and_filters(self):
        out, here = self.report()
        for place in (out, here, self.dir):
            self.assertEqual(browse.folders(place), [here])
        r = browse.opened(here)
        self.assertEqual([browse.title(c) for c in r.columns], ["er", "S21 best [dB]", "S21 −3 dB, falling edge [GHz]"])        # the height is the same in all
        keep = lambda *f: [c.name for c in r.cases if browse.keeps(c, f)]
        edge = "S21 −3 dB, falling edge"
        self.assertEqual((keep((edge, 3.05, None)), keep((edge, None, 3.2)), keep(("er", 3.55, 3.8), (edge, None, None))), (["er-low"], ["nominal", "er-low"], ["nominal"]))
        self.assertIn("S21 best [dB]", browse.text(r))
        with self.assertRaisesRegex(SystemExit, "not a design"):
            r.design("er-low")

    def test_a_curve_of_other_settings_is_not_shown(self):
        out, here = self.report()
        flat = lambda db: "# GHz S DB R 50\n" + "\n".join("%g -20 0 %g 0 %g 0 -20 0" % (f, db, db) for f in (1, 2, 3, 4))
        (out / "cases/er-low/mom25d.s2p").write_text(flat(-0.2))
        self.assertEqual(len(browse.opened(here).curve("er-low", "S21")[0]), 20001)
        (out / "cases/er-low/mom25d.s2p").write_text(flat(-0.5))
        with self.assertRaisesRegex(SystemExit, "solved again with other settings"):
            browse.opened(here).curve("er-low", "S21")
        with self.assertRaisesRegex(SystemExit, "no curve of er-high"):
            browse.opened(here).curve("er-high", "S21")


class Limits(unittest.TestCase):
    def test_the_log_is_there_while_it_runs_and_both_ways_to_end(self):
        with tempfile.TemporaryDirectory() as t:
            log = Path(t) / "log"
            p = limits.run([sys.executable, "-c", "import sys; print('a'); print('b', file=sys.stderr); sys.exit(3)"], log=log)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (3, "a\n", "b\n"))
            self.assertEqual(sorted(log.read_text().split()), ["a", "b"])
            slow = [sys.executable, "-c", "import time; print('begun', flush=True); time.sleep(60)"]
            p = limits.run(slow, log=log, stop=lambda: log.read_text() != "")
            self.assertEqual((p.returncode, log.read_text()), (limits.STOPPED, "begun\n"))
            self.assertIn("the limit that --minutes set", limits.run(slow, minutes=0.03, log=log).stderr)


class Windows(test_window.Base):
    study, start, until, solved = Base.study, Base.start, Base.until, Base.solved

    def pump(self, until, limit=60):
        end = time.monotonic() + limit * PATIENCE
        while not until() and time.monotonic() < end:
            self.root.update()
            time.sleep(0.02)
        self.assertTrue(until(), "it did not happen")

    def test_the_question_before_stopping_is_safe(self):
        for do, want in ((lambda w: w.event_generate("<Return>"), guard.KEEP), (lambda w: w.event_generate("<Escape>"), guard.KEEP), (lambda w: w.parts["now"].invoke() or w.parts["keep"].invoke(), guard.KEEP),
                         (lambda w: (w.parts["tick"].invoke(), w.parts["now"].invoke()), guard.NOW)):
            def answer():
                w = next(x for x in self.root.winfo_children() if x.winfo_class() == "Toplevel")
                w.focus_force()
                w.update()
                do(w)
            self.root.after(300, answer)
            self.assertEqual(guard.ask(self.root, "It is lost.", after=True), want)

    @KICAD
    def test_following_a_run_to_its_report(self):
        p = self.study(1.5)
        self.until(self.solved(1))
        with mock.patch.object(browse_window.system, "show") as show, mock.patch.object(browse_window, "LOOK", 100):
            w = browse_window.Window(self.root, self.out)
            self.assertIn("RUNNING", w.badge.cget("text"))
            self.assertEqual(w.buttons["stop"].cget("text"), "Stop the run …")
            w.book.select(w.log_page)
            self.pump(lambda: "iteration" in w.log.get("1.0", "end"))
            with mock.patch.object(guard, "ask", return_value=guard.KEEP) as ask:          # nothing happens
                w.buttons["stop"].invoke()
            ask.assert_called_once()
            self.assertFalse((self.out / live.STOP).exists())
            w.table.selection_set("nominal")
            w.buttons["now"].invoke()
            self.pump(lambda: show.called)
            self.assertEqual(len([f for f in w.found if (f / browse.PARTIAL).exists()]), 1)
            self.pump(lambda: "FINISHED" in w.badge.cget("text"), 90)
            self.assertEqual((len(w.table.get_children()), w.results.part), (6, None))
            self.assertEqual(p.wait(30), 0)
            w.table.selection_set("er-low", "er-high")
            self.root.update()
            self.assertEqual(set(w.lines), {(n, "S21") for n in ("nominal", "er-low", "er-high")})
            color = w.slots["er-high"]
            w.table.selection_set("er-high")
            self.root.update()
            self.assertEqual(w.slots, {"er-high": color})
            w.hover(types.SimpleNamespace(inaxes=w.plot, xdata=3.0, ydata=-3))
            self.assertIn("er-high", w.cross[1].get_text())
            self.assertEqual((w.near.get_linewidth(), list(w.shown_paths)), (3.8, ["S11", "S21", "S12", "S22"]))
            w.path_row.winfo_children()[0].invoke()                                         # S11 too
            self.assertEqual(set(w.lines), {(n, p) for n in ("nominal", "er-high") for p in ("S11", "S21")})
            self.assertEqual((w.lines["er-high", "S11"].get_color(), w.lines["er-high", "S21"].get_color()), (color, color))
            self.assertEqual((w.lines["er-high", "S11"].get_linestyle(), w.lines["er-high", "S21"].get_linestyle()), ("--", "-"))
            w.path_row.winfo_children()[1].invoke(), w.nominal_too.set(False), w.draw()      # only S11, only one case
            self.assertEqual(set(w.lines), {("er-high", "S11")})
            size = w.book.winfo_height()                                                     # a larger window is a larger plot
            self.root.geometry("%dx%d" % (self.root.winfo_width(), self.root.winfo_height() + 200))
            self.root.update()
            self.assertGreater(w.book.winfo_height(), size + 80)
            w.buttons["all"].invoke()
            self.root.update()
            self.assertEqual((len(w.lines), len({str(l.get_color()) for l in w.lines.values()})), (6, 6))
            w.hover(types.SimpleNamespace(inaxes=w.plot, xdata=3.0, ydata=-3))
            w.buttons["none"].invoke()
            self.root.update()
            self.assertEqual(set(w.lines), {("nominal", "S11")})
            w.table.selection_set("er-high")
            w.change.set(True), w.fill()
            self.assertRegex(str(w.table.set("er-high", "S21 −3 dB, falling edge")), r"^[+-]")
            w.low.set("0"), w.high.set("4.42"), w.column.set("er"), w.add_filter()
            self.assertEqual(set(w.table.get_children()), {"nominal", "er-low", "height-low", "height-high", "mesh"})

    @KICAD
    def test_stopping_from_the_browser_and_closing_it_does_not(self):
        p = self.study(1.5)
        self.until(self.solved(1))
        w = browse_window.Window(self.root, self.out)
        with mock.patch.object(guard, "ask", return_value=guard.AFTER) as ask:
            w.buttons["stop"].invoke()
        self.assertIn("They stay", ask.call_args[0][1])
        self.assertIn("STOPPING", w.badge.cget("text"))
        self.pump(lambda: "STOPPED" in w.badge.cget("text"))
        self.assertIn("Stopped by you", p.communicate()[0])


if __name__ == "__main__":
    unittest.main()
