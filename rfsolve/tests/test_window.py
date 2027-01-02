"""The window of rfsolve on a screen that nobody sees (Xvfb). Every step goes through the buttons and fields that a user has."""
import atexit
import gc
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "core")]
import convert  # noqa: E402
from needs import PATIENCE  # noqa: E402
import window  # noqa: E402
from formats import table  # noqa: E402

CIRCUITS = ROOT.parent / "circuits"
STUB, SONNET = CIRCUITS / "coupled-line-filter/native/kicad.dxf", CIRCUITS / "coupled-line-filter/native/sonnet.sonx"


_SCREEN = {}


def screen():
    """The one screen of this test process, started at the first use and stopped when the process ends. A screen per class leaves a
    connection of the last class open to a screen that is gone, and the next class then ends the process with an X error."""
    if "display" not in _SCREEN:
        r, w = os.pipe()
        proc = subprocess.Popen(["Xvfb", "-displayfd", str(w), "-screen", "0", "1400x900x24", "-nolisten", "tcp"], pass_fds=(w,), stderr=subprocess.DEVNULL)
        os.close(w)
        with os.fdopen(r) as f:
            number = f.readline().strip()
        _SCREEN.update(display=":" + number, proc=proc)
        atexit.register(lambda: (proc.terminate(), proc.wait()))
    return _SCREEN["display"]


@unittest.skipUnless(shutil.which("Xvfb"), "no Xvfb here, for a screen that nobody sees")
class Base(unittest.TestCase):
    """The screen and the helpers of the window tests. No tests here: a class built on it runs only its own."""
    @classmethod
    def setUpClass(cls):
        """Never the screen of the person who works here."""
        cls.env = mock.patch.dict(os.environ, DISPLAY=screen())
        cls.env.start()
        os.environ.pop("WAYLAND_DISPLAY", None)

    @classmethod
    def tearDownClass(cls):
        gc.collect()                                   # a destroyed Tk window keeps its connection to the screen until it is collected
        cls.env.stop()

    def setUp(self):
        import tkinter as tk
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name).resolve()
        import start_window
        p = mock.patch.object(start_window, "LAST", self.dir / "used/last-designs.json")           # never the list of the person who works here
        p.start(), self.addCleanup(p.stop)
        self.root = tk.Tk()
        self.root.geometry("1400x900+0+0")
        self.addCleanup(self.root.destroy)
        for name in ("askyesno",):
            p = mock.patch("tkinter.messagebox." + name, side_effect=AssertionError("a question came up"))
            setattr(self, name, p.start())
            self.addCleanup(p.stop)

    def open(self, *files):
        w = window.Window(self.root, files)
        self.root.update()
        return w

    def translate(self, w, limit=90):
        w.go.invoke()
        self.wait(w, limit)
        return w.status.cget("text")

    def wait(self, w, limit=90):
        end = time.time() + limit * PATIENCE
        while w.process and time.time() < end:
            self.root.update()
            time.sleep(0.01)
        self.assertIsNone(w.process, "the run did not end")
        self.root.update()

    def choose(self, w, *keys):
        for k, v in w.to.items():
            v.set(k in keys)

class Windows(Base):
    """The window of rfsolve, through its buttons and fields."""

    def test_a_dxf_is_answered_by_typing_and_by_clicking_the_ends_of_its_lines(self):
        shutil.copy(STUB, self.dir / "stub.dxf")
        w = self.open(self.dir / "stub.dxf")
        self.choose(w, "sonnet", "dxf")
        self.assertEqual(self.translate(w), "NOT EVERYTHING was translated: 1 waiting for an answer.")
        self.assertIn("Still needed: dielectric constant, dielectric height, loss tangent, ports.", w.about.cget("text"))
        for key, text in dict(er="9.9", height="0.127", tand="0.002", copper="3 um", band="5:20").items():
            w.fields[key].set(text)
        self.assertIn("a length needs its unit", w.wrong.cget("text"))
        w.go.invoke()
        self.assertIsNone(w.process)                                                # not started with a wrong answer
        w.fields["height"].set("5 mil")
        self.assertEqual(w.wrong.cget("text"), "")
        s = w.shown()["scale"]
        (x0, y0, x1, y1), (u0, v0, u1, v1) = s["pixels"], s["mm"]
        for x, y in ((10.05, -10.6), (50.6, -16.9)):
            at = (w.corner[0] + w.zoom * (x0 + (x - u0) / (u1 - u0) * (x1 - x0)), w.corner[1] + w.zoom * (y0 + (y - v0) / (v1 - v0) * (y1 - y0)))
            w.canvas.event_generate("<Button-1>", x=round(at[0]), y=round(at[1]))
            self.root.update()
        self.assertEqual(len(w.picked()), 2)
        self.assertEqual(self.translate(w), "Done. Everything was translated.")
        (made, _), = table.read(self.dir / "converted/stub/dxf/stub.dxf", dict(er=9.9, height=0.127, tand=0.002))
        self.assertEqual([(round(p.x, 3), round(p.y, 3), round(p.w, 3)) for p in made.ports], [(10.01, -10.525, 0.5), (50.631, -16.925, 0.5)])

    def test_the_job_of_a_run_works_without_the_window_and_opens_again(self):
        shutil.copy(STUB, self.dir / "stub.dxf")
        w = self.open(self.dir / "stub.dxf")
        self.choose(w, "dxf")
        for key, text in dict(er="9.9", height="127e-6 m", tand="0.002", port="10.01,-10.525 50.631,-16.925").items():
            w.fields[key].set(text)
        self.assertEqual(self.translate(w), "Done. Everything was translated.")
        job = self.dir / "converted/job.toml"
        p = subprocess.run([sys.executable, str(ROOT / "core/main.py"), "convert", str(job)], capture_output=True, text=True, timeout=60)
        self.assertEqual((p.returncode, "there already" in p.stdout), (0, True), p.stdout + p.stderr)
        again = self.open(job)
        self.assertEqual({k: again.fields[k].get() for k in ("er", "height", "tand", "port")}, dict(er="9.9", height="0.127 mm", tand="0.002", port="10.01,-10.525  50.631,-16.925"))
        self.assertEqual(again.table.item(str(self.dir / "stub.dxf"), "values")[1:], ("", "ok") + ("",) * (len(table.FORMATS) - 2))        # the results are shown at once

    def test_a_job_file_of_a_person_is_not_replaced_and_its_other_answers_stay(self):
        shutil.copy(STUB, self.dir / "stub.dxf")
        (self.dir / "converted").mkdir()
        mine = self.dir / "converted/job.toml"
        mine.write_text('# mine\ninputs = ["../stub.dxf"]\n[convert]\nto = ["dxf"]\nout = "."\nminutes = 3\n[[answer]]\nfiles = "../*.dxf"\nunit = "mm"\nlayer = ["F.Cu"]\n')
        w = self.open(mine)
        for key, text in dict(er="9.9", height="5 mil", tand="0.002", port="10.01,-10.525 50.631,-16.925").items():
            w.fields[key].set(text)
        self.assertEqual(self.translate(w), "Done. Everything was translated.")
        self.assertTrue(mine.read_text().startswith("# mine"))
        made = convert.load(self.dir / "converted/job_2.toml")
        self.assertEqual((made["minutes"], made["answer"][0]["unit"], made["answer"][0]["layer"]), (3, "mm", ["F.Cu"]))

    def test_a_folder_shows_every_file_and_a_bad_one_beside_the_good_ones(self):
        (self.dir / "in").mkdir()
        shutil.copy(SONNET, self.dir / "in/good.sonx")
        (self.dir / "in/bad.sonx").write_text("nothing")
        w = self.open(self.dir / "in")
        self.choose(w, "dxf")
        self.assertEqual(self.translate(w), "NOT EVERYTHING was translated: 1 refused.")
        line = lambda n: w.table.item(str(self.dir / "in" / n))
        self.assertEqual((line("good.sonx")["values"][2], line("bad.sonx")["values"][2], line("bad.sonx")["tags"][0]), ("ok", "refused", "refused"))
        w.table.selection_set(str(self.dir / "in/bad.sonx"))
        self.root.update()
        self.assertIn("is no Sonnet XML project", w.text.get("1.0", "end"))
        self.assertEqual(str(w.entries["er"].cget("state")), "disabled")            # a Sonnet file says it itself
        w.buttons["remove"].invoke()
        self.assertEqual([l for _, l in w.rows], ["good"])
        self.assertEqual(self.translate(w), "Done. Everything was translated.")

    def test_stop_ends_the_run_and_the_next_one_goes_on(self):
        (self.dir / "in").mkdir()
        for i in range(12):
            shutil.copy(SONNET, self.dir / ("in/%02d.sonx" % i))
        w = self.open(self.dir / "in")
        self.choose(w, "dxf", "sonnet")
        w.go.invoke()
        end = time.time() + 60
        while w.done < 2 and time.time() < end:
            self.root.update()
            time.sleep(0.01)
        with mock.patch.object(window.guard, "ask", return_value="keep"):
            w.stop.invoke()
        self.assertIsNotNone(w.process)
        with mock.patch.object(window.guard, "ask", return_value="now"):
            w.stop.invoke()
        self.wait(w, 20)
        self.assertEqual(w.status.cget("text"), "Stopped. The same command again goes on from here.")
        made = len(list(self.dir.glob("converted/*/dxf/*.dxf")))
        self.assertTrue(2 <= made < 12, made)
        self.assertEqual(self.translate(w), "Done. Everything was translated.")
        self.assertEqual(len(list(self.dir.glob("converted/*/dxf/*.dxf"))), 12)

    def test_files_changed_by_hand_go_only_after_a_question(self):
        shutil.copy(SONNET, self.dir / "a.sonx")
        w = self.open(self.dir / "a.sonx")
        self.choose(w, "dxf")
        self.translate(w)
        f = self.dir / "converted/a/dxf/a.dxf"
        f.write_text(f.read_text() + "999\nmine\n")
        self.translate(w)
        self.assertIn("mine", f.read_text())
        self.askyesno.side_effect = None
        for answer in (False, True):
            self.askyesno.return_value = answer
            w.again.invoke()
            self.wait(w)
            self.assertEqual("mine" in f.read_text(), not answer)

    def test_a_missing_program_turns_its_format_off_and_the_examples_still_work(self):
        hertzon, kicad = table.module("hertzon"), table.module("kicad")
        with mock.patch.object(hertzon, "missing", lambda read: "Hertzon is not installed"), mock.patch.object(kicad, "missing", lambda read: "KiCad 10 is not installed"):
            w = self.open()
            self.assertEqual(str(w.checks["hertzon"].cget("state")), "disabled")
            self.assertIn("Hertzon (not here)", w.checks["hertzon"].cget("text"))
            w.out.set(str(self.dir / "out"))
            w.own_out = True
            w.buttons["examples"].invoke()
        self.assertEqual({p.suffix for p, _ in w.rows}, {".sonx", ".wsg"})
        self.assertFalse(w.to["kicad"].get() or w.to["hertzon"].get())
        self.assertNotIn("WRONG", self.translate(w))
        self.assertEqual(len(list((self.dir / "out").rglob("*.dxf"))), 4)

    def test_an_output_folder_may_be_typed_short(self):
        shutil.copy(SONNET, self.dir / "a.sonx")
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.dir)
        for typed, home in (("out", "nowhere"), ("~/out", "home")):
            with self.subTest(typed), mock.patch.dict(os.environ, HOME=str(self.dir / home)):
                w = self.open(self.dir / "a.sonx")
                self.choose(w, "dxf")
                w.out.set(typed)
                self.assertEqual(self.translate(w), "Done. Everything was translated.")
        self.assertTrue((self.dir / "out/a/dxf/a.dxf").exists() and (self.dir / "home/out/a/dxf/a.dxf").exists())

    def test_everything_is_inside_the_window_with_all_formats(self):
        w = self.open()
        w.out.set(str(self.dir / "out"))
        w.own_out = True
        w.buttons["examples"].invoke()
        self.root.geometry("1240x800")
        self.root.update()
        def ends(x):
            yield from ([(x, x.winfo_rootx() + x.winfo_width())] if x.winfo_ismapped() else [])
            for y in x.winfo_children():
                yield from ends(y)
        edge = self.root.winfo_rootx() + self.root.winfo_width()
        self.assertEqual([str(x) for x, end in ends(self.root) if end > edge], [])
        self.assertGreaterEqual(w.table.column("#0", "width"), 180)

    def test_formats_stay_in_the_window_when_their_programs_are_not_here(self):
        with mock.patch.object(table, "missing", lambda key, read=False: "A program that is not here (%s), and a long way to get it" % ("x" * 200)):
            w = self.open()
        self.root.update()
        self.assertEqual(w.checks["freecad"].cget("text"), table.FORMATS["freecad"].name + " (not here)")
        self.assertLess(max(c.winfo_rootx() + c.winfo_width() for c in w.checks.values()), self.root.winfo_rootx() + 1240)

    def test_nothing_chosen_is_said_and_starts_nothing(self):
        w = self.open()
        self.assertEqual(self.translate(w), "Add a design first.")
        w.add([str(SONNET)])
        w.out.set(str(self.dir / "out"))
        self.choose(w)
        self.assertEqual(self.translate(w), "Choose at least one format to translate to.")
        self.assertFalse((self.dir / "out").exists())


if __name__ == "__main__":
    unittest.main()
