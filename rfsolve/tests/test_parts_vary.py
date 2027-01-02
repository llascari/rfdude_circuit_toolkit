"""R, L and C of a board in tolerance studies and sweeps, and under [parts] in circuit.toml. A stand-in gives the copper, so no solver is needed."""
import contextlib
import csv
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from needs import KICAD
import numpy as np
import skrf

import test_window

import limits
import main
import part_values as pv
import study
import sweep
from test_block_sheet import metal
from test_part_values import BOARD, part, series, write
from test_study import options

F = metal(2).f


def quiet(f, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return f(*a, **k)


class Words(unittest.TestCase):
    MODEL = dict(lumped_elements=[part("C1", "C", 3.6e-12), part("C2", "C", 1e-12, 2), part("L1", "L", 8.2e-9, 4), part("D1", None, None, 6)], open_parts=[])

    def setUp(self):
        self.addCleanup(study.known, {})

    def test_tolerances_of_parts(self):
        s = study.settings(tolerance=["C*=5%", "C2=2%", "L1=0.2nH", "height=0.1"])
        study.with_parts(self.MODEL, s)
        self.assertEqual({n: t["plus_minus"] for n, t in s["tolerance"].items()}, {"C1": "5%", "C2": "2%", "L1": "0.2nH", "height": "0.1"})
        self.assertEqual([study.PARAMETERS[n][1] for n in ("C1", "L1")], ["pF", "nH"])
        for text, n, want in (("5%", "C1", 0.18), ("0.2pF", "C1", 0.2), ("±0.2 pF", "C1", 0.2), ("200fF", "C1", 0.2), ("+-0.2nH", "L1", 0.2)):
            with self.subTest(text):
                self.assertAlmostEqual(study.amount(text, {"C1": 3.6, "L1": 8.2}[n], n), want)
        for text, n in (("0.2nH", "C1"), ("0.2", "C1"), ("thin", "L1")):
            with self.subTest(text), self.assertRaises(SystemExit):
                study.amount(text, 1.0, n)

    def test_a_slip_is_found(self):
        with self.assertRaisesRegex(SystemExit, "Unknown parameter heigth"):
            study.settings(tolerance=["heigth=5%"])
        for n, says in (("C7", "no such part.*C1, C2, L1"), ("R*", "no such part"), ("D1", "nothing to vary")):
            with self.subTest(n), self.assertRaisesRegex(SystemExit, says):
                study.with_parts(self.MODEL, study.settings(tolerance=[n + "=5%"]))

    def test_the_settings_go_to_a_file_and_back(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "study.toml"
            s = study.settings(tolerance=["C*=5%", "L1=0.2nH"])
            f.write_text(study.as_toml(s), encoding="utf-8")
            self.assertEqual(study.settings(f), s)

    def test_values_of_a_sweep(self):
        for text, want, unit in (("3.3,3.9,4.7pF", [3.3e-12, 3.9e-12, 4.7e-12], "pF"), ("3.3pF, 3.9pF", [3.3e-12, 3.9e-12], "pF"), ("6:8:1 nH", [6e-9, 7e-9, 8e-9], "nH"), ("47,50ohm", [47, 50], "ohm"), ("0.8,1mm", [0.8e-3, 1e-3], "mm")):
            with self.subTest(text):
                v, u = sweep.values(text)
                np.testing.assert_allclose(v, want, rtol=1e-9)
                self.assertEqual(u, unit)
        v, u = sweep.values("a/x.s2p, b/y.s2p", "C1")
        self.assertEqual(([x.label for x in v], list(v), u), (["x.s2p", "y.s2p"], [1, 2], "file"))
        for bad in ("a/x.s2p,b/x.s2p", "3.3pF,a.s2p", "1pF,2nF"):
            with self.subTest(bad), self.assertRaises(SystemExit):
                sweep.values(bad, "C1")

    def test_cases_of_a_sweep(self):
        names = {"W1": ("1 mm", 1e-3, True), **sweep.parts(self.MODEL)}
        go = lambda *v, **k: [n for n, _ in sweep.cases(sweep.settings(vary=v, **k), names, "board")]
        self.assertEqual(go("C1=3.3,3.6,4.7pF"), ["nominal", "C1-3.3pF", "C1-4.7pF"])                  # 3.6 pF is the nominal one
        self.assertEqual(go("c1=4.7pF", "W1=1.2mm", grid=True), ["nominal", "C1-4.7pF_W1-1.2"])
        for v, says in (("C1=3.3,4.7nH", "need its unit"), ("C1=3.3,4.7", "need its unit"), ("W1=3pF", "no part"), ("C9=1pF", "no C9"), ("L1=0,1nH", "above 0")):
            with self.subTest(v), self.assertRaisesRegex(SystemExit, says):
                go(v)

    def test_a_value_loses_no_digit(self):
        for v, kind, text in ((4.7e-12, "C", "4.7pF"), (9e-9, "L", "9nH"), (0.0, "R", "0ohm"), (4700.0, "R", "4.7kohm"), (1 / 3 * 1e-12, "C", None)):
            t = pv.as_typed(v, kind)
            self.assertEqual(pv.value(t, kind)[0], kind)
            self.assertAlmostEqual(pv.value(t, kind)[1] / (v or 1), 1 if v else 0, 11)
            self.assertIn(text, (None, t))

    def test_sizes_are_drawn_once_and_parts_get_their_values_on_them(self):
        import types
        d, asked = types.SimpleNamespace(model=dict(self.MODEL)), []
        names = {"W1": ("1 mm", 1e-3, True), **sweep.parts(self.MODEL)}
        todo = [("nominal", {}), ("a", {"W1": 2e-3, "C1": 1e-12}), ("b", {"W1": 2e-3, "C1": 2e-12}), ("c", {"C1": 2e-12})]

        def boards(sch, need, *a):
            asked.extend(need)
            return {n: d for n, _ in need}, {}
        with mock.patch.object(sweep, "boards", side_effect=boards):
            got, failed, which = sweep.drawn_with_parts(Path("x.sch"), todo, names, None, None, None, None)
        self.assertEqual((asked, failed), ([("nominal", {}), ("a", {"W1": 2e-3})], {}))
        self.assertEqual(which, {"nominal": "nominal", "a": "a", "b": "a", "c": "nominal"})
        self.assertEqual([pv.every(got[n].model)[0]["value"] for n in "abc"], [1e-12, 2e-12, 2e-12])
        self.assertEqual(self.MODEL["lumped_elements"][0]["value"], 3.6e-12)


class Command(unittest.TestCase):
    def test_what_a_sweep_takes_as_its_source(self):
        """A board only when parts vary; a model or schematic stays the source of its sizes."""
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            shutil.copy(BOARD, t / "a.kicad_pcb"), shutil.copy(BOARD, t / "b.kicad_pcb")
            shutil.copy(BOARD.parents[1] / "shorted-stubs/shorted_stubs.sch", t / "a.sch")
            (t / "m.FCStd").write_bytes(b"PK")
            for file, vary, source in (("m.FCStd", "ls=6,8mm", "m.FCStd"), ("a.sch", "Ls=8,8.2mm", "a.sch"), ("a.sch", "C1=1,2pF", "a.sch"), ("b.kicad_pcb", "C1=1,2pF", "b.kicad_pcb"),
                                       ("a.kicad_pcb", "C1=1,2pF", "a.kicad_pcb")):
                with self.subTest(file=file, vary=vary), mock.patch.object(sweep, "run", return_value=None) as run, mock.patch.object(main, "read", return_value="the board"), \
                        mock.patch.object(main, "describe"), mock.patch.object(main.gaps, "stop"), mock.patch.object(main, "opened"), \
                        mock.patch("sys.argv", ["rfsolve", "sweep", str(t / file), "--vary", vary, "--band", "1:3"]):
                    quiet(main.main)
                    self.assertEqual((run.call_args.args[2].name, run.call_args.args[-1]), (source, "the board" if source.endswith("pcb") else None))


@KICAD
class Studies(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.addCleanup(study.known, {})
        self.dir = Path(t.name)

    def solver(self, name="mom25d", broken=()):
        """In place of `rfsolve one`: a made-up copper that changes with the thickness of the board, with its parts."""
        self.calls = []

        def run(cmd, *a, **k):
            text, out = map(Path, cmd[cmd.index("one") + 2:][:2])
            m = json.loads(text.read_text())
            self.calls.append(out.name)
            if out.name in broken:
                return mock.Mock(returncode=1, stdout="", stderr="out of memory")
            parts = pv.every(m)
            h = m["dielectric_layers"][0]["z_top"] - m["dielectric_layers"][0]["z_bottom"]
            s = metal(2 + len(parts), seed=int(round(h * 1000))).s
            if name == "mom25d":
                pv.keep(out, "k", F, s, {}, ["P1", "P2"] + [e["ref"] for e in parts])
            skrf.Network(f=F, s=pv.join(s, [pv.reflection(e, F) for e in parts]), z0=50, f_unit="hz").write_touchstone(name, dir=str(out))
            (out / (name + ".json")).write_text(json.dumps(dict(seconds=9, version="1", info={})))
            return mock.Mock(returncode=0, stdout="", stderr="")
        return mock.patch.object(limits, "run", side_effect=run)

    def study(self, *tolerance, broken=(), **k):
        d = quiet(main.read, BOARD, self.dir / "board", None)
        s = study.settings(tolerance=list(tolerance), **{**dict(band="1:3", mesh_check=False, points=5), **k})
        study.with_parts(d.model, s)
        with self.solver(s["solver"], broken):
            return study.run(options(), s, d, self.dir / "out", "test", "1", lambda *_: None)

    def net(self, case, name="mom25d"):
        return skrf.Network(str(next((self.dir / "out/cases" / case).glob(name + ".s*p")))).s

    def direct(self, h=508, **values):
        """The same by hand."""
        e = [part("C1", "C", values.get("C1", 3.6e-12)), part("L1", "L", values.get("L1", 8.2e-9)), part("L2", "L", 8.2e-9)]
        return pv.join(metal(5, seed=h).s, [pv.reflection(x, F) for x in e])

    def test_the_copper_is_solved_once_for_all_parts(self):
        report = self.study("C1=5%", "L1=0.5nH", random=4)
        self.assertEqual(self.calls, ["nominal"])
        np.testing.assert_allclose(self.net("C1-low"), self.direct(C1=3.42e-12), atol=1e-8)
        np.testing.assert_allclose(self.net("L1-high"), self.direct(L1=8.7e-9), atol=1e-8)
        self.study("C1=5%", "L1=0.5nH", "L2=5%", random=4)                        # one more part later: nothing to solve
        self.assertEqual(self.calls, [])
        rows = list(csv.DictReader((report.parent / "results.csv").read_text(encoding="utf-8").splitlines()))
        self.assertEqual((rows[1]["case"], rows[1]["C1 (pF)"], rows[1]["L1 (nH)"]), ("C1-low", "3.42", "8.2"))
        text = report.with_suffix(".md").read_text(encoding="utf-8")
        self.assertIn("| C1 | 3.6 pF | ±0.18 pF |", text)
        self.assertIn("C1, per 1 % of its value", text)
        import browse
        r = browse.Results(report.parent)
        self.assertEqual([(c.name, c.unit) for c in r.columns if c.given], [("C1", "pF"), ("L1", "nH")])

    def test_another_board_has_another_copper(self):
        self.study("C1=5%", "height=0.05")
        self.assertEqual(sorted(self.calls), ["height-high", "height-low", "nominal"])
        np.testing.assert_allclose(self.net("height-low"), self.direct(h=458), atol=1e-8)
        np.testing.assert_allclose(self.net("C1-high"), self.direct(C1=3.78e-12), atol=1e-8)

    def test_other_solvers_get_every_case(self):
        self.study("C1=5%", solver="openems")
        self.assertEqual(self.calls, ["nominal", "C1-low", "C1-high"])

    def test_a_tolerance_that_leaves_nothing_is_refused(self):
        with self.assertRaisesRegex(SystemExit, "leaves no part"):
            self.study("C1=100%")

    def test_other_values_in_the_browser(self):
        import browse
        report = self.study("C1=5%", "height=0.05")
        r = browse.Results(report.parent)
        self.assertEqual(r.parts("C1-low")["C1"], ("3.42 pF", "C"))                # of a case that has the copper of another one
        np.testing.assert_allclose(r.tried("C1-low", {"L1": "10nH"}).s, self.direct(C1=3.42e-12, L1=10e-9), atol=1e-8)
        np.testing.assert_allclose(r.tried("height-low", {"C1": "4.7pF"}).s, self.direct(h=458, C1=4.7e-12), atol=1e-8)
        self.assertEqual(set(r.measured(r.tried("nominal", {}))), {c.name for c in r.columns if not c.given})
        with self.assertRaisesRegex(SystemExit, "no such part"):
            r.tried("nominal", {"C9": "1pF"})
        f = self.dir / "out/cases/nominal/copper.json"                             # the copper of other settings: nothing is made of it
        pv.keep(f.parent, "k", F, metal(5, seed=1).s, {}, json.loads(f.read_text())["ports"])
        with self.assertRaisesRegex(SystemExit, "no such copper"):
            browse.Results(report.parent).parts("nominal")

    def test_a_study_of_another_solver_has_no_table(self):
        import browse
        report = self.study("C1=5%", solver="openems")
        with self.assertRaisesRegex(SystemExit, "no such copper"):
            browse.Results(report.parent).parts("nominal")

    def one_run(self):
        out = self.dir / "b_results"
        quiet(main.read, BOARD, out, None)
        with self.solver():
            limits.run(["one", "mom25d", str(out / "board.json"), str(out)])
        (out / "run.json").write_text(json.dumps(dict(band="1:3")))
        return out

    def test_one_run_can_be_opened_too(self):
        import browse
        out = self.one_run()
        for place in (out, self.dir):
            self.assertEqual(browse.folders(place), [out])
        r = browse.opened(out)
        self.assertEqual([c.name for c in r.cases], ["nominal"])
        self.assertIn("S21 best [dB]", browse.text(r))
        np.testing.assert_allclose(r.tried("nominal", {"C1": "4.7pF"}).s, self.direct(C1=4.7e-12), atol=1e-8)
        with self.assertRaisesRegex(SystemExit, "one run"):
            r.design("nominal")

    def sweep(self, *vary, **k):
        out = self.dir / "out"
        base = quiet(main.read, BOARD, out, None)
        s = sweep.settings(vary=vary, band="1:3", mesh_check=False, points=5, **k)
        with self.solver():
            return sweep.run(options(), s, BOARD, out, "1", lambda *_: None, None, base)

    def test_a_sweep_of_values_and_files(self):
        z = series(0.2, 0.3e-9, 2e-12)
        files = [str(write(self.dir / n, z)) for n in ("a.s2p", "b.s2p")]
        report = self.sweep("C1=" + ",".join(files), "L1=6.8,10nH")
        self.assertEqual(self.calls, ["nominal"])
        np.testing.assert_allclose(self.net("C1-b"), pv.join(metal(5, seed=508).s, [(z(F) - 50) / (z(F) + 50), *(pv.reflection(part("L", "L", 8.2e-9), F) for _ in "12")]), atol=3e-5)
        text = report.with_suffix(".md").read_text(encoding="utf-8")
        self.assertIn("| C1 | 3.6 pF | a.s2p, b.s2p |", text)
        self.assertNotIn(str(self.dir), text)
        d = quiet(main.read, *self.folder(report.parent / "designs/C1-b"))                              # a design can be solved as it is
        self.assertEqual([pv.words(e) for e in pv.every(d.model)], ["b.s2p", "8.2 nH", "8.2 nH"])
        d = quiet(main.read, *self.folder(report.parent / "designs/L1-10nH"))
        self.assertEqual([pv.words(e) for e in pv.every(d.model)], ["3.6 pF", "10 nH", "8.2 nH"])

    def folder(self, folder):
        import argparse
        a = argparse.Namespace(board=str(folder), ports=None)
        main.circuit(a)
        return Path(a.board), self.dir / "again", None, None, None, True, 0.0, a.values

    def test_a_file_without_the_whole_band_is_told_before_anything_is_solved(self):
        f = write(self.dir / "short.s2p", series(0.2, 0.3e-9, 2e-12), f=np.linspace(1e9, 2e9, 11))
        with self.assertRaisesRegex(SystemExit, "goes from 1 to 2 GHz"):
            self.sweep("C1=%s" % f)
        self.assertEqual(self.calls, [])

    def test_parts_in_circuit_toml(self):
        here = self.dir / "c"
        here.mkdir()
        shutil.copy(BOARD, here / "b.kicad_pcb")
        write(here / "m.s2p", series(0.2, 0.3e-9, 2e-12))
        (here / "circuit.toml").write_text('board = "b.kicad_pcb"\nband = "1:3"\n[parts]\nC1 = "m.s2p"\nL1 = "10nH"\nL2 = "open"\n')
        d = quiet(main.read, *self.folder(here))
        self.assertEqual([pv.words(e) for e in pv.every(d.model)], ["m.s2p", "10 nH", "open"])
        from formats import kicad
        (here / "circuit.toml").write_text('board = "b.kicad_pcb"\nband = "1:3"\n[parts]\nC1 = "4.7pF"\n')
        self.assertEqual({p.name: p.value for p in kicad.read(here, {})[0][0].parts}["C1"], 4.7e-12)


@KICAD
class Typed(test_window.Base):
    solver, one_run, direct = Studies.solver, Studies.one_run, Studies.direct

    def test_typing_a_value_draws_its_curve(self):
        import browse_window
        w = browse_window.Window(self.root, self.one_run())
        self.root.update()
        p = w.panel
        self.assertEqual((list(p.has), p.net, str(p.copy.cget("state"))), (["C1", "L1", "L2"], None, "disabled"))
        p.fields["C1"].set("4.7 pF"), p.take()
        self.assertIn((browse_window.TYPED, "S21"), w.lines)
        np.testing.assert_allclose(p.net.s, self.direct(C1=4.7e-12), atol=1e-8)
        p.step("C1", True), p.take()
        self.assertEqual(p.typed, {"C1": "5.1pF"})
        p.copied()
        self.assertEqual(self.root.clipboard_get(), "--part C1=5.1pF")
        p.fields["C1"].set("much"), p.take()
        self.assertIn("is no value", p.says.cget("text"))
        self.assertNotIn((browse_window.TYPED, "S21"), w.lines)
        p.forget()
        self.assertEqual((p.typed, p.net, p.fields["C1"].get()), ({}, None, "3.6pF"))


if __name__ == "__main__":
    unittest.main()
