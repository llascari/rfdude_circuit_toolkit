"""rfsolve sweep: named sizes of a schematic get other values. A stand-in solver gives a notch whose frequency follows the length of the stubs."""
import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import formulas  # noqa: E402
import freecad  # noqa: E402
import main  # noqa: E402
from needs import INSTALLED, KICAD, QUCS  # noqa: E402
import study  # noqa: E402
import sweep  # noqa: E402
import test_study  # noqa: E402

STUBS = ROOT.parent / "circuits/shorted-stubs"
SHEET = '''<Components>
  <Eqn E1 1 0 0 0 0 0 0 "w=1.1 mm" 1 "Half=W/2" 1 "er=3.66" 1 "dB_S21=dB(S[2,1])" 1 "yes" 0>
  <SUBST Subst1 1 0 0 0 0 0 0 "er" 1 "0.508 mm" 1 "35 um" 1 "0.0037" 1 "1.72e-08" 1 "1.5e-07" 1>
  <MLIN MS1 1 0 0 0 0 0 0 "Subst1" 0 "W" 1 "2*Half + 1e-3" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0>
  <MLIN MS2 1 0 0 0 0 0 0 "Subst1" 0 "40 mil" 1 "Lx" 1 "Hammerstad" 0 "Kirschning" 0 "26.85" 0>
</Components>'''


def material(d):
    layer = d.model["dielectric_layers"][0]
    return layer["epsilon"], layer["loss_tangent"]


class Sweep(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)

    def test_names_and_formulas_become_numbers(self):
        self.assertEqual({k: v for k, (_, v) in formulas.qucs_names(SHEET).items()}, {"w": 0.0011, "Half": 0.00055, "er": 3.66})
        t = formulas.with_numbers(SHEET)
        self.assertIn('"Subst1" 0 "1.1 mm" 1 "2.1 mm" 1 "Hammerstad" 0', t)
        self.assertIn('0 "3.66" 1 "0.508 mm" 1', t)                         # er is no length
        self.assertIn('"40 mil" 1 "Lx" 1', t)                               # unknown: left alone, and refused later
        t = formulas.with_numbers(SHEET, {"W": 0.002})                      # what depends on it follows
        self.assertIn('"2 mm" 1 "3 mm" 1', t)

    def test_a_value_goes_into_the_equation_and_nothing_else_changes(self):
        t = formulas.with_values(SHEET, {"W": 0.002, "Half": 0.0007})
        self.assertEqual(t, SHEET.replace('"w=1.1 mm"', '"w=0.002"').replace('"Half=W/2"', '"Half=0.0007"'))
        self.assertEqual({k: v for k, (_, v) in formulas.qucs_names(t).items()}, {"w": 0.002, "Half": 0.0007, "er": 3.66})

    def test_which_names_change_the_board_and_which_are_lengths(self):
        t = SHEET.replace('"er=3.66" 1', '"er=3.66" 1 "f0=1e9" 1 "loss=0.0037" 1').replace('"0.0037" 1 "1.72', '"loss" 1 "1.72')
        self.assertEqual({n: v[2] for n, v in sweep.sizes(t).items()}, {"w": True, "Half": True, "er": False, "loss": False})
        self.assertEqual((sweep.usual(0.001112, True), sweep.usual(3.66, False), sweep.usual(0.0037, False)), ("1.001, 1.223 mm", "3.294, 4.026", "0.00333, 0.00407"))

    def test_values(self):
        self.assertEqual(sweep.values("0.8:1.2:0.1mm"), ([0.0008, 0.0009, 0.001, 0.0011, 0.0012], "mm"))
        self.assertEqual(sweep.values("30, 10 mil"), ([0.000254, 0.000762], "mil"))
        self.assertEqual(sweep.values("3.5:3.7:0.1"), ([3.5, 3.6, 3.7], ""))
        for bad in ("", "wide", "1:2", "2:1:0.1mm", "1:2:0", "1,,2mm", "1:2:-1"):
            with self.subTest(bad), self.assertRaisesRegex(SystemExit, "no sweep"):
                sweep.values(bad)

    def test_cases_change_one_name_at_a_time_unless_asked(self):
        names = {"Ls": ("", 0.008, True), "Ws": ("", 0.001, True)}
        s = sweep.settings(vary=["ls=7,8,9mm", "Ws=1,2mm"])
        self.assertEqual(sweep.cases(s, names), [("nominal", {}), ("Ls-7", {"Ls": 0.007}), ("Ls-9", {"Ls": 0.009}), ("Ws-2", {"Ws": 0.002})])
        s["grid"] = True
        self.assertEqual(len(sweep.cases(s, names)), 6)                     # 3 x 2, and the nominal one is among them
        for vary, why in ((["X=1,2mm"], "has no X that changes the board. It has: Ls, Ws"), ([], "Nothing varies"), (["Ls=1:9:0.001mm"], "too many")):
            with self.subTest(why), self.assertRaisesRegex(SystemExit, why):
                sweep.cases(sweep.settings(vary=vary), names)

    def test_settings_go_to_a_file_and_back(self):
        s = sweep.settings(vary=["Ls=7,8mm", "Ws=1:2:0.5mm"], only=["Ls"], grid=True, band="7:13", levels=[3.0, 10.0])
        f = self.dir / "sweep.toml"
        f.write_text(sweep.as_toml(s), encoding="utf-8")
        self.assertEqual(sweep.settings(f), s)
        f.write_text("[sweep]\nLs = {on = true}")
        with self.assertRaisesRegex(SystemExit, "needs values"):
            sweep.settings(f)

    @QUCS
    def test_the_example_is_the_board_of_its_schematic(self):
        """The schematic has names now; the board beside it was drawn from numbers."""
        d = test_study.quiet(main.read, STUBS / "shorted_stubs.kicad_pcb", self.dir / "a", None)
        got, bad = sweep.boards(STUBS / "shorted_stubs.sch", [("nominal", {}), ("Ls-9", {"Ls": 0.009}), ("Ls-0", {"Ls": -0.001})], self.dir)
        self.assertAlmostEqual(got["nominal"].copper.symmetric_difference(d.copper).area, 0, 6)
        self.assertEqual(list(bad), ["Ls-0"])
        far = lambda b: abs(b.vias[0]["y"] - b.vias[1]["y"])
        self.assertAlmostEqual(far(got["Ls-9"]) - far(got["nominal"]), 2 * (9 - 8.167), 3)

    @QUCS
    def test_an_edge_is_followed_far_away_and_solved_cases_stay(self):
        import numpy as np
        import skrf
        real, calls = subprocess.run, []

        def solver(cmd, **k):
            if "one" not in [str(c) for c in cmd]:
                return real(cmd, **k)
            board, out = map(Path, cmd[cmd.index("one") + 2:][:2])
            m = json.loads(board.read_text())
            calls.append(out.name)
            long = abs(m["vias"][0]["y"] - m["vias"][1]["y"]) / 2
            f = np.linspace(4, 16, 601)
            x = (f - 90 / long) / 0.5
            s = np.zeros((len(f), 2, 2), complex)
            s[:, 0, 1] = s[:, 1, 0] = abs(x) / np.sqrt(1 + x * x)
            s[:, 0, 0] = s[:, 1, 1] = 1 / np.sqrt(1 + x * x)
            skrf.Network(f=f, s=s, z0=50, f_unit="ghz").write_touchstone("mom25d", dir=str(out))
            return mock.Mock(returncode=0, stdout="", stderr="")
        a = argparse.Namespace(list=False, fleet=False)
        s = sweep.settings(vary=["Ls=6:12:1mm"], band="4:16", mesh_check=False)
        go = lambda: sweep.run(a, s, STUBS / "shorted_stubs.sch", self.dir / "o", "stand-in", lambda *_: None)
        which = shutil.which
        with mock.patch.object(study.subprocess, "run", side_effect=solver), mock.patch("shutil.which", side_effect=lambda n, *a, **k: None if n == "report-pdf" else which(n, *a, **k)):
            report = go()
            first = len(calls)
            again = go()
        self.assertEqual((first, len(calls)), (8, 8))                       # the boards are drawn anew, but nothing is solved twice
        self.assertNotEqual(report, again)
        text = report.with_suffix(".md").read_text(encoding="utf-8")
        self.assertIn("| Name | In the schematic | Values |", text)
        import csv
        rows = {r["case"]: r for r in csv.DictReader((report.parent / "results.csv").read_text(encoding="utf-8").splitlines())}
        edge = lambda c: float(rows[c]["S21 −3 dB, centre (GHz)"])
        self.assertGreater(edge("Ls-6") - edge("Ls-12"), 5)                 # 13.6 to 7.1 GHz: more than one look from the nominal case would find
        for f in ("geometry.png", "curves.png", "results_Ls.png", "sweep.toml"):
            self.assertTrue((report.parent / f).exists(), f)
        # every design is saved with its report, and linked in it
        import re
        links = re.findall(r"\]\(<(designs/[^>]+)>\)", text)
        self.assertEqual(len(links), 8 * 4)                                 # folder, schematic, board and result of the nominal one and seven others
        self.assertEqual([x for x in links if not (report.parent / x).exists()], [])
        one = report.parent / "designs/Ls-9"
        self.assertIn('"Ls=0.009"', (one / "shorted_stubs.sch").read_text())
        self.assertEqual((report.parent / "designs/nominal/shorted_stubs.sch").read_text(), (STUBS / "shorted_stubs.sch").read_text())
        far = lambda b: abs(b.vias[0]["y"] - b.vias[1]["y"])
        a2 = argparse.Namespace(board=str(one), band=None, ports=None, box=False, metal=None, reference=None)
        main.circuit(a2)                                                    # `rfsolve run designs/Ls-9` knows its band and its board
        self.assertEqual((a2.band, a2.board), ("4:16", str(one / "shorted_stubs.kicad_pcb")))
        saved = test_study.quiet(main.read, one / "shorted_stubs.kicad_pcb", self.dir / "b", None)
        again, _ = sweep.boards(one / "shorted_stubs.sch", [("nominal", {})], self.dir / "c")       # the saved schematic draws the saved board
        self.assertAlmostEqual(far(saved), far(again["nominal"]), 6)
        self.assertAlmostEqual(saved.copper.area, again["nominal"].copper.area, 6)
        s["sweep"]["Ls"]["values"] = "7,8mm"                                # a later sweep leaves the designs of this report alone
        with mock.patch.object(study.subprocess, "run", side_effect=solver), mock.patch("shutil.which", side_effect=lambda n, *a, **k: None if n == "report-pdf" else which(n, *a, **k)):
            go()
        self.assertTrue((one / "shorted_stubs.kicad_pcb").exists())

    @INSTALLED
    def test_what_is_no_schematic_with_names_is_refused_with_the_way(self):
        call = lambda *a: subprocess.run([str(ROOT / "rfsolve"), "sweep", *map(str, a)], capture_output=True, text=True, timeout=100)
        self.assertIn("convert", call(STUBS / "shorted_stubs.kicad_pro", "--band", "1:2").stderr)
        p = call(ROOT.parent / "circuits/open-stub", "--vary", "W=1,2mm", "--out", self.dir / "o")
        self.assertIn("no names at all", p.stderr)

    FAKE = """
import json, shutil, sys
todo = json.load(open("job.json"))
print("5 %)")
def board(c):
    if c.get("Len") == "0 mm":
        return {"error": "FreeCAD cannot build the model"}
    end = float(c.get("Len", "20 mm").split()[0])
    return {"ports": {"P1": [0, 0.5], "P2": [end, 0.5]}, "copper": 0.0, "height": 0.5, "er": float(c.get("er", 3.66)), "tand": None, "edges": []}
if "cases" in todo:
    out = {"cases": {n: board(c) for n, c in todo["cases"].items()}}
    for i, m in enumerate(out["cases"].values()):
        if "error" not in m:
            e = m["ports"]["P2"][0]
            q = [(0, 0), (e, 0), (e, 1), (0, 1), (0, 0)]
            t = ["0", "SECTION", "2", "ENTITIES"]
            for a, b in zip(q, q[1:]):
                t += ["0", "LINE", "8", "COPPER", "10", str(a[0]), "20", str(a[1]), "30", "0", "11", str(b[0]), "21", str(b[1]), "31", "0"]
            open("%d.dxf" % i, "w").write("\\n".join(t + ["0", "ENDSEC", "0", "EOF", ""]))
            shutil.copy("model.FCStd", "%d.FCStd" % i)
else:
    size = lambda v, u, c: {"value": v, "unit": u, "changes": c}
    out = {"nominal": board({}), "sizes": {"Len": size(20.0, "mm", True), "er": size(3.66, "", True), "housing": size(5.0, "mm", False)}}
json.dump(out, open("result.json", "w"))
"""

    @KICAD
    def test_a_freecad_model_is_a_source_too(self):
        """With a stand-in for FreeCAD, so this runs everywhere."""
        fake, model = self.dir / "fake.py", self.dir / "Line.fcstd"
        fake.write_text(self.FAKE)
        model.write_text("a model")
        with mock.patch.dict(os.environ, RFSOLVE_FREECAD='"%s" "%s"' % (sys.executable, fake)):
            names = sweep.sizes_of(model)
            self.assertEqual({n: v[1:] for n, v in names.items()}, {"Len": (0.02, True), "er": (3.66, False)})     # what does not change the board is not offered
            m = freecad.Model(model, dict(tand=0.004, er=9.9))
            todo = [("nominal", {}), ("Len-30", {"Len": 0.03}), ("er-4", {"er": 4.0}), ("Len-0", {"Len": 0.0})]
            drawn, bad = sweep.boards(model, todo, self.dir / "o", model=m)
            self.assertEqual(list(bad), ["Len-0"])
            self.assertIn("cannot build", bad["Len-0"])
            far = lambda d: abs(d.ports[0]["x"] - d.ports[1]["x"])
            self.assertAlmostEqual(far(drawn["Len-30"]) - far(drawn["nominal"]), 10, 3)                             # the ports move with the model
            self.assertEqual([(*material(d), d.h) for d in (drawn["nominal"], drawn["er-4"])], [(3.66, 0.004, 0.5), (4.0, 0.004, 0.5)])    # the model counts before what was typed
            self.assertTrue((self.dir / "o/boards/Len-30/Line.FCStd").exists())
            with self.assertRaisesRegex(SystemExit, "loss tangent.*--tand"):
                sweep.boards(model, todo[:1], self.dir / "o2", model=freecad.Model(model))
            with self.assertRaisesRegex(SystemExit, "FreeCAD model has no X that"):
                sweep.cases(sweep.settings(vary=["X=1,2mm"]), names, "FreeCAD model")
        with mock.patch.object(freecad, "program", return_value=None), self.assertRaisesRegex(SystemExit, "RFSOLVE_FREECAD"):
            sweep.sizes_of(model)
        s = sweep.settings(vary=["Len=1,2mm"], board=dict(tand=0.004, er=None, ports=["0,0.5"]))
        (self.dir / "sweep.toml").write_text(sweep.as_toml(s), encoding="utf-8")
        self.assertEqual(sweep.settings(self.dir / "sweep.toml")["board"], {"tand": 0.004, "ports": ["0,0.5"]})

    @unittest.skipUnless(sys.platform == "linux", "AppImages are for Linux")
    def test_the_newest_appimage_is_found(self):
        for name, when in (("FreeCAD_26.3-Linux-x86_64.AppImage", 2e9), ("FreeCAD_1.1.4-Linux-x86_64.AppImage", 1e9), ("Other.AppImage", 3e9)):
            f = self.dir / name
            f.write_text("")
            f.chmod(0o755)
            os.utime(f, (when, when))
        env = {k: v for k, v in os.environ.items() if k != "RFSOLVE_FREECAD"}
        with mock.patch.dict(os.environ, dict(env, PATH=str(self.dir)), clear=True), mock.patch.object(Path, "home", return_value=self.dir):
            self.assertEqual(freecad.program(), [str(self.dir / "FreeCAD_26.3-Linux-x86_64.AppImage"), "freecadcmd"])

    @unittest.skipUnless(sys.platform == "linux", "AppImages are for Linux")
    def test_a_link_named_freecad_to_an_appimage_is_found(self):
        target = self.dir / "FreeCAD_26.3-Linux-x86_64.AppImage"
        target.write_text("")
        target.chmod(0o755)
        (self.dir / "bin").mkdir()
        (self.dir / "bin" / "FreeCAD").symlink_to(target)
        (self.dir / "bin" / "ordinary").write_text("")          # no link to an AppImage: not a FreeCAD
        (self.dir / "bin" / "ordinary").chmod(0o755)
        env = {k: v for k, v in os.environ.items() if k != "RFSOLVE_FREECAD"}
        with mock.patch.dict(os.environ, dict(env, PATH=""), clear=True), mock.patch.object(Path, "home", return_value=self.dir):
            self.assertEqual(freecad.program(), [str(self.dir / "bin" / "FreeCAD"), "freecadcmd"])

    def no_freecad(self, **extra):
        """Environment with no FreeCAD anywhere: no override, no PATH, an empty config folder and home."""
        env = {k: v for k, v in os.environ.items() if k not in ("RFSOLVE_FREECAD", "XDG_CONFIG_HOME")}
        return mock.patch.dict(os.environ, dict(env, PATH="", XDG_CONFIG_HOME=str(self.dir / "cfg"), **extra), clear=True)

    def fake_command(self):
        f = self.dir / "fake_freecadcmd"
        f.write_text("#!/bin/sh\n", encoding="utf-8")
        f.chmod(0o755)
        return f

    @unittest.skipUnless(sys.platform == "linux", "the command is a script here")
    def test_a_saved_command_is_used_when_nothing_else_is_found(self):
        f = self.fake_command()
        (self.dir / "cfg" / "rfsolve").mkdir(parents=True)
        (self.dir / "cfg" / "rfsolve" / "freecad.txt").write_text(shlex.quote(str(f)) + "\n", encoding="utf-8")
        with self.no_freecad(), mock.patch.object(Path, "home", return_value=self.dir):
            self.assertEqual(freecad.program(), [str(f)])

    @unittest.skipUnless(sys.platform == "linux", "the command is a script here")
    def test_the_prompt_asks_once_in_a_terminal_and_saves_the_answer(self):
        f = self.fake_command()
        stdin = mock.Mock(isatty=mock.Mock(return_value=True))
        with self.no_freecad(), mock.patch.object(Path, "home", return_value=self.dir), mock.patch.object(freecad.sys, "stdin", stdin), \
                mock.patch("builtins.input", return_value=str(f)) as asked, mock.patch("builtins.print"):
            self.assertEqual(freecad.program(ask=True), [str(f)])
            self.assertEqual(freecad.saved(), [str(f)])
            self.assertEqual(asked.call_count, 1)

    def test_no_prompt_without_a_terminal_and_the_message_says_where_it_looked(self):
        stdin = mock.Mock(isatty=mock.Mock(return_value=False))
        with self.no_freecad(), mock.patch.object(Path, "home", return_value=self.dir), mock.patch.object(freecad.sys, "stdin", stdin), \
                mock.patch("builtins.input") as asked:
            self.assertIsNone(freecad.program(ask=True))
            asked.assert_not_called()
            self.assertIn("It looked in", freecad.missing_text())
            self.assertIn("RFSOLVE_FREECAD", freecad.missing_text())

    @unittest.skipUnless(freecad.program(), "FreeCAD is not here")
    def test_freecad_itself_changes_the_example(self):
        import math
        with tempfile.TemporaryDirectory(prefix="rfsolve-test-", dir=Path.home()) as t:                             # a snap sees only the home folder
            shutil.copy(ROOT / "extra/freecad_example.py", t)
            env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
            subprocess.run([*freecad.program(), "freecad_example.py", "--pass", "stub.FCStd"], cwd=t, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=100)
            model = Path(shutil.copy(Path(t) / "stub.FCStd", self.dir))
        m = freecad.Model(model)
        names = m.sizes()
        self.assertLessEqual({"ls", "pad", "len", "er", "tand"}, set(names))
        self.assertLess(list(names).index("w"), list(names).index("cu"))                     # the window ticks the first one: something to see
        drawn, bad = sweep.boards(model, [("nominal", {}), ("ls-10", {"ls": 0.01}), ("len-24", {"len": 0.024}), ("er-4", {"er": 4.0})], self.dir / "o", model=m)
        self.assertEqual(bad, {})
        area = lambda c: drawn[c].copper.area - drawn["nominal"].copper.area
        width = names["w"][1] * 1e3
        self.assertAlmostEqual(area("ls-10"), 2 * width, 2)
        self.assertAlmostEqual(area("len-24"), 4 * width, 2)
        self.assertAlmostEqual(abs(drawn["len-24"].ports[0]["x"] - drawn["len-24"].ports[1]["x"]), 24, 3)
        self.assertEqual((material(drawn["nominal"])[0], material(drawn["er-4"])[0]), (3.66, 4.0))
        self.assertTrue(math.isclose(drawn["nominal"].h, 0.508, abs_tol=1e-6))


if __name__ == "__main__":
    unittest.main()
