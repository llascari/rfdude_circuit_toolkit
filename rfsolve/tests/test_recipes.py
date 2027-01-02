"""The usual jobs by name: rf-solve and so on. What they ask, what they start, and their form on a screen that nobody sees."""
import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
from pathlib import Path
from unittest import mock

import needs
import test_window
from needs import INSTALLED, KICAD, MOM25D, PATIENCE, QUCS, SHELL

import browse
import form_window
import main
import recipes
import start_window

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT.parent))
CIRCUITS = ROOT.parent / "circuits"
NATIVE = CIRCUITS / "coupled-line-filter/native"
PORTS = ["--port=10.01,-10.5", "--port=50.631,-16.9"]
COMMANDS = {"run": "cmd_run", "check": "cmd_check", "elements": "cmd_elements", "convert": "cmd_convert", "study": "cmd_study", "sweep": "cmd_sweep", "new": "cmd_new", "window": "cmd_window"}


class Recipes(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name).resolve()
        self.board = self.dir / "my filter.kicad_pcb"
        for n in ("my filter.kicad_pcb", "a.sch", "a.sonx", "a.dxf", "a.step"):
            (self.dir / n).touch()
        p = mock.patch.object(recipes, "quick", return_value=["mom25d", "circuitrf"])
        p.start(), self.addCleanup(p.stop)

    def start(self, *words, answers=None):
        """(the commands that it starts, what it prints). answers: those of a person; None: a script."""
        out, done = io.StringIO(), []
        with contextlib.redirect_stdout(out), mock.patch.object(recipes.subprocess, "run", side_effect=lambda c, **k: done.append(c[2:]) or mock.Mock(returncode=0)), \
                mock.patch.object(recipes.sys, "stdin", mock.Mock(isatty=lambda: answers is not None)), mock.patch.object(out, "isatty", lambda: True, create=True), \
                mock.patch("builtins.input", side_effect=list(answers or [])) as asked, self.assertRaises(SystemExit) as end:
            recipes.main([str(w) for w in words])
        self.assertEqual(asked.call_count, len(answers or []))
        if end.exception.code:
            raise end.exception
        return done, out.getvalue()

    def test_each_recipe_starts_a_command_that_rfsolve_understands(self):
        b, sch, sonx = self.board, self.dir / "a.sch", self.dir / "a.sonx"
        for words, want in ((("look", b), [["check", b], ["elements", b]]), (("look", self.dir / "a.dxf"), [["check", self.dir / "a.dxf"], ["elements", self.dir / "a.dxf"]]),
                            (("solve", b, "1:6", "--fleet"), [["run", b, "--solvers", "mom25d", "--band", "1:6", "--fleet"]]),
                            (("solve", "1:6", b), [["run", b, "--solvers", "mom25d", "--band", "1:6"]]), (("compare", b, "1:6"), [["run", b, "--solvers", "mom25d,circuitrf", "--band", "1:6"]]),
                            (("compare", b, "1:6", "all"), [["run", b, "--solvers", "all", "--band", "1:6"]]), (("translate", b, "dxf,sonnet"), [["convert", b, "--to", "dxf,sonnet"]]),
                            (("schematic", b), [["convert", b, "--to", "qucs"]]), (("schematic", b, "--to=ltspice"), [["convert", b, "--to=ltspice"]]),
                            (("tolerances", b, "4:8", "height=5%", "er=0.05"), [["study", b, "--band", "4:8", "--tolerance", "height=5%", "--tolerance", "er=0.05"]]),
                            (("tolerances", sonx, "er=0.05"), [["study", sonx, "--tolerance", "er=0.05"]]), (("sizes", sch, "4:8", "W1=0.8:1.2:0.1mm"), [["sweep", sch, "--band", "4:8", "--vary", "W1=0.8:1.2:0.1mm"]]),
                            (("target", sch, "4:8", "L1=7:9mm", "W1=1:2mm", "S21 -3 centre = 5.6", "S21 -3 width = 0.4"), [["sweep", sch, "--band", "4:8", "--vary", "L1=7:9mm", "--vary", "W1=1:2mm", "--goal", "S21 -3 centre = 5.6; S21 -3 width = 0.4"]]),
                            (("target", sch, "4:8", "L1=7:9mm", "S21 -3 dB falling = 5.6", "--fleet"), [["sweep", sch, "--band", "4:8", "--vary", "L1=7:9mm", "--goal", "S21 -3 dB falling = 5.6", "--fleet"]]),
                            (("new", "x", "3.66", "0.508", "0.0037"), [["new", "x", "--er", "3.66", "--height", "0.508", "--tand", "0.0037"]])):
            with self.subTest(words):
                done, out = self.start(*words)
                self.assertEqual(done, [[str(w) for w in c] for c in want])
                self.assertEqual(re.findall(r"(?m)^\$ (.*)$", out), [recipes.shown(c) for c in done])
                for c in done:
                    with mock.patch.object(main, COMMANDS[c[0]]) as f, mock.patch.object(main, "need_fleet"), mock.patch("update.after_command"), mock.patch.object(sys, "argv", ["rfsolve", *c]):
                        main.main()
                    f.assert_called_once()

    def test_it_asks_only_for_what_is_missing_and_again_after_a_wrong_answer(self):
        done, out = self.start("solve", answers=["nothing.kicad_pcb", str(self.board), "6:1", "", "1:6"])
        self.assertEqual(done, [["run", str(self.board), "--solvers", "mom25d", "--band", "1:6"]])
        for text in ("nothing.kicad_pcb does not exist", "from a lower to a higher", "An answer is needed"):
            self.assertIn(text, out)
        self.assertEqual(self.start("solve", self.board, "1:6", "--solvers", "sonnet")[0], [["run", str(self.board), "--band", "1:6", "--solvers", "sonnet"]])
        self.assertEqual(self.start("compare", self.board, "--band", "1:6", answers=[""])[0], [["run", str(self.board), "--solvers", "mom25d,circuitrf", "--band", "1:6"]])
        self.assertEqual(self.start(answers=["5", str(self.board), ""])[0], [["convert", str(self.board), "--to", "qucs"]])      # the menu
        self.assertEqual(self.start(answers=["rf-new", "x", "", "", ""])[0][0][:4], ["new", "x", "--er", "4.5"])

    def test_a_circuit_folder_brings_its_band_and_its_settings(self):
        for name, words in (("solve", ["--solvers", "mom25d"]), ("tolerances", []), ("sizes", [])):
            folder = str(CIRCUITS / dict(solve="open-stub", tolerances="diplexer-kband", sizes="shorted-stubs")[name])
            self.assertEqual(self.start(name, folder, answers=[])[0], [[dict(solve="run", tolerances="study", sizes="sweep")[name], folder, *words]])
        board = str(CIRCUITS / "open-stub/open_stub.kicad_pcb")                 # the board in it: its band is proposed
        self.assertEqual(self.start("solve", board, answers=[""])[0][0][-2:], ["--band", "0.5:6"])

    def test_a_project_brings_its_band_and_a_drawing_is_asked_what_it_does_not_say(self):
        sonnet, dxf = str(NATIVE / "sonnet.sonx"), str(NATIVE / "kicad.dxf")
        self.assertEqual(self.start("solve", sonnet, answers=[])[0], [["run", sonnet, "--solvers", "mom25d"]])
        want = ["--height", "20mil", "--er", "3.66", "--tand", "0.0037", "--port=-1,2", "--port", "3,4"]
        self.assertEqual(self.start("solve", dxf, "5:6", answers=["20 mil", "3.66", "0.0037", "-1,2 3,4"])[0], [["run", dxf, "--solvers", "mom25d", "--band", "5:6", *want]])
        done = self.start("solve", dxf, "5:6", "--height", "20mil", "--er=3.66", answers=["0.0037", "3,4"])[0][0]
        self.assertEqual(done[4:], ["--band", "5:6", "--tand", "0.0037", "--port", "3,4", "--height", "20mil", "--er=3.66"])
        with self.assertRaisesRegex(SystemExit, "has no stackup"):
            self.start("solve", dxf, "5:6")

    def test_in_a_script_it_says_what_is_missing(self):
        for words, text in ((["solve", self.board], "missing: Band in GHz.*0.5:6"), (["tolerances", self.board, "1:6"], "missing: Limits"), (["translate"], "missing: Design"),
                            (["solve", "--fleet", self.board], "design comes first"), (["solve", self.board, "1:6", "what"], "what is what"), (["solve", self.dir / "a.step", "1:6"], "no design that can be read.*other-formats"), (["sizes", self.dir / "a.dxf", "1:6", "W=1,2mm"], "this takes .sch"),
                            (["nothing"], "There is no rf-nothing"), (["translate", self.board, "dxf", "--window"], "takes only the design")):
            with self.subTest(words), self.assertRaisesRegex(SystemExit, text):
                self.start(*words)

    def test_the_windows_that_exist_are_used(self):
        for name, target, args in (("translate", "window.main", ([str(self.board)],)), ("tolerances", "study_window.main", (str(self.board), None, "study")), ("sizes", "study_window.main", (str(self.dir / "a.sch"), None, "sweep")), ("tolerances", "form_window.main", ("tolerances", {"file": str(self.dir / "a.sonx")}, [])),
                                   ("start", "start_window.main", (str(self.board),)), ("solve", "form_window.main", ("solve", {"file": str(self.board), "band": "1:6"}, ["--fleet"]))):
            words = [args[1]["file"], "1:6", "--window", "--fleet"] if name == "solve" else [args[1]["file"] if "form" in target else args[0][0] if name == "translate" else args[0], "--window"]
            with self.subTest(name), mock.patch(target) as f:
                recipes.main([name, *words])
                f.assert_called_once_with(*args)

    def test_the_names_are_the_same_everywhere(self):
        names = list(recipes.RECIPES)
        scripts = tomllib.loads((ROOT.parent / "pyproject.toml").read_text(encoding="utf-8"))["project"]["scripts"]
        self.assertEqual([n[3:] for n in scripts if n.startswith("rf-")], names)
        self.assertEqual(re.search(r"for n in (.*?); do", (ROOT / "install.sh").read_text(encoding="utf-8"))[1].split(), names)
        self.assertEqual(re.findall(r"(?m)^\| `rf-(\w+)` \|", (ROOT.parent / "docs/howto.md").read_text(encoding="utf-8")), names)

    @SHELL
    @INSTALLED
    def test_a_link_to_the_command_is_a_recipe(self):
        (self.dir / "rf-solve").symlink_to(ROOT / "rfsolve")
        p = subprocess.run([self.dir / "rf-solve", self.board], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual((p.returncode, p.stderr.strip()[:30]), (1, "rf-solve: missing: Band in GHz"))

    def test_an_installed_command_is_a_recipe(self):
        import rfsolve
        for typed in ("/x/rf-solve", "rf-solve.exe"):
            with mock.patch.object(sys, "argv", [typed, "a", "b"]), mock.patch.object(rfsolve, "main") as f:
                rfsolve.named()
                self.assertEqual(sys.argv[1:], ["do", "solve", "a", "b"])
                f.assert_called_once()

    def test_what_a_command_made_is_found_in_its_words(self):
        report = self.dir / "with space" / "report.pdf"
        report.parent.mkdir()
        report.touch()
        for line in ("Report: %s", "Picture of what the solvers will get: %s", "%s in 2 s: nothing/overview.png", "%s: a 50.0 ohm line"):
            self.assertEqual(form_window.made(line % report), report, line)
        self.assertIsNone(form_window.made("  9 lines, 4 steps / 8 open ends"))


class Direct(unittest.TestCase):
    """A design of another program, named in place of a board."""
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name).resolve()

    def rfsolve(self, *words, ok=True):
        p = subprocess.run([sys.executable, str(ROOT / "core/main.py"), *map(str, words)], capture_output=True, text=True, stdin=subprocess.DEVNULL, cwd=self.dir)
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return p.stdout + p.stderr

    @KICAD
    def test_a_sonnet_project_becomes_a_board_only_for_another_solver(self):
        file = self.dir / "flt.sonx"
        shutil.copy(NATIVE / "sonnet.sonx", file)
        before = file.read_bytes()
        said = self.rfsolve("study", file, "--tolerance", "er=0.05")                    # Sonnet solves it: nothing is converted
        self.assertNotIn("Board made from", said)
        self.assertEqual({p.parent.name for p in (self.dir / "flt_study/sonnet").rglob("*.sonx")}, {"nominal", "er-low", "er-high", "mesh"})
        self.assertEqual(list(self.dir.rglob("*.kicad_pcb")), [])
        said = self.rfsolve("study", file, "--tolerance", "er=0.05", "--solver", "mom25d", "--list")
        self.assertIn("same: read again from the file: copper to 0.0 um, ports, stackup", said)
        self.assertIn("with mom25d, 5:6.6 GHz", said)                                    # its own band
        self.assertEqual(file.read_bytes(), before)
        board = next((self.dir / "flt_sonx_study").rglob("*.kicad_pcb"))
        board.write_text(board.read_text(encoding="utf-8") + "\n", encoding="utf-8")       # somebody works on it: it is not replaced
        self.assertIn("changed by hand", self.rfsolve("study", file, "--tolerance", "er=0.05", "--solver", "mom25d", "--list", ok=False))

    @KICAD
    def test_a_box_and_a_result_of_sonnet_come_along(self):
        shutil.copy(CIRCUITS / "diplexer-kband/native/sonnet.sonx", self.dir / "dip.sonx")
        said = self.rfsolve("check", "dip.sonx")
        self.assertIn("roughness, box", said)
        self.assertIn("this circuit has a metal box", said)
        self.assertTrue((self.dir / "dip_sonx_results/check.png").exists())
        a = mock.Mock(spec=["board", "out", "box", "reference"], board=str(self.dir / "dip.sonx"), out=None, box=False, reference=None)
        (self.dir / "dip.s3p").write_text("x")
        with mock.patch.object(main, "made_from", return_value=("kicad", self.dir, None)), contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(main.from_other(a, "results"))
        self.assertEqual(a.reference, [str(self.dir / "dip.s3p")])

    @KICAD
    def test_a_drawing_needs_its_answers_and_then_is_the_same_board(self):
        shutil.copy(NATIVE / "kicad.dxf", self.dir / "flt.dxf")
        self.assertIn("A DXF holds no stackup", self.rfsolve("check", "flt.dxf", ok=False))
        said = self.rfsolve("check", "flt.dxf", "--height", "20mil", "--er", "3.66", "--tand", "0.0037", *PORTS)
        self.assertRegex(said, r"same: .*copper to 0.0 um")
        self.assertIn("dielectric 0.508 mm, eps_r 3.66, tan d 0.0037", said)

    @QUCS
    @MOM25D
    def test_a_genesys_schematic_without_a_layout_is_drawn_and_solved(self):
        shutil.copy(NATIVE / "genesys.wsg", self.dir / "flt.wsg")
        said = self.rfsolve("run", "flt.wsg", "--band", "5:6.6", "--solvers", "mom25d", "--quality", "fast", "--points", "11")
        self.assertIn("holds no layout. It is drawn from the sizes in the schematic", said)
        self.assertTrue((self.dir / "flt_wsg_results/report.pdf").exists())


class Form(test_window.Base):
    def open(self, name, **given):
        w = form_window.Window(self.root, name, given)
        self.root.update()
        return w

    def wait(self, w, limit=120):
        until = time.monotonic() + limit * PATIENCE
        while (w.process or w.later or w.drawer) and time.monotonic() < until:
            self.root.update()
            time.sleep(0.02)
        self.assertIsNone(w.process, "it did not end")
        self.root.update()

    def test_the_form_says_what_is_missing_and_shows_the_command(self):
        w = self.open("solve")
        self.assertIn("Missing: Design", w.status.cget("text"))
        w.text["file"].set(str(CIRCUITS / "open-stub/open_stub.kicad_pcb"))
        self.assertIn("Missing: Band", w.status.cget("text"))
        w.text["band"].set("6:1")
        w.buttons["go"].invoke()
        self.assertIn("lower to a higher", w.status.cget("text"))
        w.text["band"].set("1:6"), w.extra.set("--quality fast")
        self.assertRegex(w.command.get(), r"^rfsolve run .*open_stub.kicad_pcb'? --solvers mom25d --band 1:6 --quality fast$")
        w.extra.set("--quality 'fast")
        self.assertIn("More options", w.status.cget("text"))

    def test_solvers_are_boxes_to_tick(self):
        self.assertEqual(set(recipes.SOLVERS), set(main.SOLVERS))
        sonx = str(NATIVE / "sonnet.sonx")
        with mock.patch.object(recipes, "lacking", side_effect=lambda k: "not here" if k in ("openems", "sonnet") else ""), mock.patch.object(recipes, "quick", return_value=["mom25d", "hertzon"]):
            w = self.open("compare", file=sonx)
            state = lambda k: str(w.entries["solvers:" + k].cget("state"))
            self.assertRegex(w.command.get(), r"--solvers mom25d,hertzon$")          # the quick ones are ticked
            self.assertEqual([state(k) for k in ("mom25d", "openems", "sonnet")], ["normal", "disabled", "disabled"])
            w.options["fleet"].var.set(True)                                         # other computers may have it; Sonnet stays where its licence is
            self.assertEqual([state(k) for k in ("openems", "sonnet")], ["normal", "disabled"])
            w.lock(True)
            self.assertEqual(state("mom25d"), "disabled")
            w.lock(False)
            self.assertEqual([state(k) for k in ("mom25d", "sonnet")], ["normal", "disabled"])
            w.entries["solvers:hertzon"].invoke(), w.entries["solvers:mom25d"].invoke()
            self.assertIn("tick at least one solver", w.status.cget("text"))
            w.close_preview()
            self.assertEqual(self.open("compare", file=sonx, solvers="all").text["solvers"].get(), "mom25d,circuitrf,hertzon,fieldforge,emerge")
        with mock.patch.object(recipes, "lacking", return_value=""):
            w = self.open("solve", file=sonx)
            self.assertRegex(w.command.get(), r"--solvers mom25d$")
            w.entries["solvers:sonnet"].invoke()
            self.assertRegex(w.command.get(), r"--solvers mom25d,sonnet$")
            w.entries["solvers:sonnet"].invoke(), w.entries["solvers:mom25d"].invoke()
            self.assertIn("tick at least one solver", w.status.cget("text"))
            w.close_preview()

    @KICAD
    def test_the_design_is_always_shown(self):
        w = self.open("solve")
        self.wait(w)
        self.assertIn("Choose a design", w.instead)
        shutil.copytree(CIRCUITS / "open-stub", self.dir / "stub", ignore=shutil.ignore_patterns("*.lck", "native", "report.pdf"))
        before = sorted(self.dir.rglob("*"))
        w.text["file"].set(str(self.dir / "stub"))
        self.wait(w)
        self.assertIsNotNone(w.image)
        self.assertIn("about 50.0 ohm", w.facts.get("1.0", "end"))
        w.text["file"].set(str(NATIVE / "sonnet.sonx"))
        self.wait(w)
        self.assertIn("same: read again from the file", w.facts.get("1.0", "end"))
        w.text["file"].set(str(NATIVE / "kicad.dxf"))                                 # no stackup: its copper, and what is missing
        self.wait(w)
        self.assertIsNotNone(w.image)
        self.assertIn("A DXF holds no stackup", w.facts.get("1.0", "end"))
        self.assertTrue(w.rows["er"][1].winfo_ismapped())
        w.text["file"].set(str(self.dir / "stub"))
        self.wait(w)
        self.assertFalse(w.rows["er"][1].winfo_ismapped())
        self.assertEqual(sorted(self.dir.rglob("*")), before)                          # nothing was written beside the design

    def test_the_form_has_every_option_of_its_command(self):
        for name, r in recipes.RECIPES.items():
            if name in recipes.OPENS:
                continue
            with self.subTest(name):
                command = r.steps({a.key: "x" for a in r.asks})[0]
                fields = {n for a in form_window.options(name) for n in a.option_strings}
                there = fields | {a.option for a in r.asks} | set(command) | {"-h", "--help", "--window"}
                real = {n for a in main.parser()[1][command[0]]._actions if a.help != main.argparse.SUPPRESS for n in a.option_strings}
                self.assertEqual(real - there, set())

    def test_options_go_from_the_command_line_to_fields_and_back(self):
        words = ["--fleet", "--reference", "a b.s2p", "--reference", "c.s2p", "--memory", "8G", "--quality", "fast"]
        w = form_window.Window(self.root, "solve", {"file": str(CIRCUITS / "open-stub")}, [*words, "--band=1:6", "--odd", "x"])
        self.root.update()
        self.assertEqual((w.options["fleet"].var.get(), w.options["quality"].var.get(), w.text["band"].get(), w.extra.get()), (True, "fast", "1:6", "--odd x"))
        given, extra = w.answers()
        self.assertEqual(sorted(extra), sorted([*words, "--odd", "x"]))
        self.assertIn("5 used", w.book.tab(w.more, "text"))
        t = form_window.Window(self.root, "tolerances", {"file": str(CIRCUITS / "diplexer-kband")}, ["--no-corners"])
        self.assertEqual(t.answers()[1], ["--no-corners"])
        t.options["corners"].var.set("yes"), t.options["random"].var.set("20")
        self.assertEqual(sorted(t.answers()[1]), ["--corners", "--random", "20"])
        a = main.parser()[0].parse_args(recipes.commands("tolerances", *t.answers())[0])
        self.assertEqual((a.corners, a.random), (True, 20))
        w.close_preview(), t.close_preview()

    @KICAD
    def test_formats_are_ticked_and_not_typed(self):
        with mock.patch.object(form_window.recipes.table, "missing", lambda k, read=False: "Hertzon is not installed" if k == "hertzon" else ""):
            w = form_window.Window(self.root, "translate", {"file": str(NATIVE / "sonnet.sonx"), "to": "dxf"})
        self.assertEqual([k for k, v in w.ticks["to"].items() if v.get()], ["dxf"])
        self.assertEqual(list(w.ticks["to"]), recipes.WRITTEN)
        w.entries["to:kicad"].invoke()
        self.assertEqual(w.text["to"].get(), ",".join(k for k in recipes.WRITTEN if k in ("dxf", "kicad")))
        self.assertIn("--to " + w.text["to"].get(), w.command.get())
        self.assertNotIn("to:hertzon", w.entries)                                           # grey, and stays so
        w.entries["to:kicad"].invoke(), w.entries["to:dxf"].invoke()
        self.assertEqual((w.text["to"].get(), w.command.get()), ("", ""))
        self.assertIn("Missing", w.status.cget("text"))

    def test_the_start_window_opens_each_job_with_the_design(self):
        w = start_window.Window(self.root)
        self.assertEqual(w.command("solve"), ["do", "solve", "--window"])                    # no design yet: the job asks
        board = str(CIRCUITS / "open-stub/open_stub.kicad_pcb")
        w.text["file"].set(board)
        w.process = None
        self.wait(w)
        if needs.READER:                                                                    # without KiCad nobody can read its board, and the window says so
            self.assertIsNotNone(w.image)
        self.assertEqual([str(w.buttons[n].cget("state")) for n in ("sizes", "target")], ["disabled"] * 2)                 # this board has no parts, and so no names
        self.assertEqual(str(w.buttons["browse"].cget("state")), "normal" if browse.folders(board) else "disabled")
        with mock.patch.object(start_window.subprocess, "Popen") as p:
            p.return_value.poll.return_value = None
            for name in start_window.JOBS:
                w.buttons[name].invoke()
            self.assertEqual([c[0][0][3:] for c in p.call_args_list], [[n, *([board] if n != "new" else []), "--window"] for n in start_window.JOBS if n not in ("sizes", "target", "browse")])
            self.assertEqual(p.call_args_list[0][1]["cwd"], CIRCUITS / "open-stub")
            p.reset_mock()
            w.buttons["tolerances form"].invoke()
            self.assertEqual(p.call_args[0][0][3:], ["tolerances", board, "--form"])
        w.started.clear()
        w.text["file"].set(str(NATIVE / "kicad.dxf"))                                       # what is typed here is not asked again
        w.text["er"].set("3.66"), w.text["height"].set("20 mil")
        self.assertEqual(w.command("translate")[3:], ["--form", "--height", "20mil", "--er", "3.66"])
        self.wait(w)

    def test_the_start_window_knows_the_designs_used_last(self):
        made = [self.dir / ("%d.dxf" % i) for i in range(12)]
        for f in made:
            f.write_text("")
        w = start_window.Window(self.root)
        self.assertEqual(str(w.buttons["last"].cget("state")), "disabled")
        labels = lambda: [w.menu.entrycget(i, "label") for i in range(w.menu.index("end") + 1) if w.menu.type(i) == "command"]
        with mock.patch.object(start_window.subprocess, "Popen") as p:
            p.return_value.poll.return_value = None
            w.text["file"].set(str(self.dir / "none.dxf")), w.start("look")                      # no design: nothing to keep
            self.assertEqual(start_window.last(), [])
            for f in (*made, made[5]):
                w.text["file"].set(str(f)), w.start("look")
        self.assertEqual(start_window.last(), [str(made[i]) for i in (5, 11, 10, 9, 8, 7, 6, 4, 3, 2)])
        self.assertEqual(str(w.buttons["last"].cget("state")), "normal")
        made[11].unlink()
        w.fill()
        self.assertEqual((len(labels()), labels()[-1]), (10, "Forget all"))                      # nine that are there
        self.assertTrue(labels()[1].startswith("10.dxf   in "))
        w.menu.invoke(1)
        self.assertEqual(w.text["file"].get(), str(made[10]))
        with mock.patch("tkinter.filedialog.askopenfilename", return_value="") as ask:
            w.buttons["browse"].configure(state="normal")
            w.browse()
            self.assertEqual(ask.call_args[1]["initialdir"], str(self.dir))
        w.menu.invoke("end")
        self.assertEqual((start_window.last(), str(w.buttons["last"].cget("state"))), ([], "disabled"))
        start_window.LAST.write_text("{broken")
        self.assertEqual(start_window.last(), [])
        w.started.clear(), w.close_preview()

    def test_the_start_window_starts_programs_and_says_why_one_did_not_open(self):
        w = start_window.Window(self.root)
        with mock.patch.object(w, "command", return_value=["do", "nothing"]):
            w.buttons["solve"].invoke()
        until = time.monotonic() + 30 * PATIENCE
        while w.started and time.monotonic() < until:
            self.root.update()
            time.sleep(0.02)
        self.assertIn("There is no rf-nothing", w.status.cget("text"))
        w.close_preview()

    @KICAD
    def test_look_runs_both_commands_and_finds_the_picture(self):
        shutil.copytree(CIRCUITS / "open-stub", self.dir / "open stub", ignore=shutil.ignore_patterns("*.lck"))
        here = os.getcwd()
        os.chdir(self.dir), self.addCleanup(os.chdir, here)
        w = self.open("look", file=str(self.dir / "open stub"))
        w.buttons["go"].invoke()
        self.wait(w)
        said = w.log.get("1.0", "end")
        self.assertEqual(w.status.cget("text"), "Done.", said)
        self.assertEqual(said.count("$ rfsolve "), 2)
        with mock.patch.object(form_window.system, "show") as show:
            w.buttons["report"].invoke()
        self.assertTrue(show.call_args[0][0].exists())

    @MOM25D
    def test_solve_ends_with_a_report_and_stop_stops(self):
        shutil.copytree(CIRCUITS / "open-stub", self.dir / "stub", ignore=shutil.ignore_patterns("*.lck", "report.pdf", "native"))
        w = self.open("solve", file=str(self.dir / "stub"))
        w.extra.set("--quality fast --points 11")
        w.buttons["go"].invoke()
        self.assertEqual(str(w.buttons["go"].cget("state")), "disabled")
        self.wait(w)
        self.assertEqual(w.status.cget("text"), "Done.", w.log.get("1.0", "end"))
        self.assertEqual(w.report(), self.dir / "stub/open_stub_results/report.pdf")
        self.assertEqual((w.shown.get(), w.pages["result"].name), ("result", "compare.png"))
        w.buttons["go"].invoke()
        self.root.update()
        with mock.patch.object(form_window.guard, "ask", return_value="keep"):
            w.close()                                                                       # closing asks too, and the window stays
        self.assertIsNotNone(w.process)
        with mock.patch.object(form_window.guard, "ask", return_value="now"):
            w.buttons["stop"].invoke()
        self.wait(w, 30)
        self.assertEqual(w.status.cget("text"), "Stopped.")


if __name__ == "__main__":
    unittest.main()
