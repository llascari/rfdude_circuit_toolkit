"""Parts that are added after the field solver: values, circuit theory, and the copper that is solved only once."""
import contextlib
import copy
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from needs import KICAD, MOM25D, ROOT
import numpy as np

import design
import main
import part_values as pv
import run_report
import study

F = np.array([0.5e9, 1e9, 3e9])
BOARD = ROOT.parent / "circuits/lc-lowpass/lc_lowpass.kicad_pcb"


def part(ref, kind, value, x=0.0, **more):
    return dict(dict(ref=ref, type=kind, value=value, ny="x", layer="F.Cu", start=[x, 0, 0.5], stop=[x + 0.5, 0.5, 0.5], pads=[[x, 0], [x + 1, 0]], package="0402", esl=2.5e-10, esr=pv.LOSS.get(kind, 0.0)), **more)


class Values(unittest.TestCase):
    def test_values_as_people_write_them(self):
        for text, kind, want in (("4.7pF", "C", ("C", 4.7e-12)), ("4.7 pF", "C", ("C", 4.7e-12)), ("4.7p", "C", ("C", 4.7e-12)), ("4.7e-12", "C", ("C", 4.7e-12)), ("8.2nH", "L", ("L", 8.2e-9)),
                                 ("3n3", "L", ("L", 3.3e-9)), ("4k7", "R", ("R", 4700)), ("50", "R", ("R", 50)), ("50ohm", None, ("R", 50)), ("10 kΩ", "R", ("R", 10e3)), ("2µH", "L", ("L", 2e-6)),
                                 ("10ohm", "C", ("R", 10)), ("0", "R", ("R", 0)), (".5pF", "C", ("C", 0.5e-12)), ("15mohm", "R", ("R", 0.015)), ("1Mohm", "R", ("R", 1e6))):
            with self.subTest(text):
                got = pv.value(text, kind)
                self.assertEqual(got[0], want[0])
                self.assertAlmostEqual(got[1] / (want[1] or 1), 1 if want[1] else 0, 9)

    def test_a_value_that_cannot_be_meant_is_refused(self):
        for text, kind, why in (("4.7", "C", "Say the unit: 4.7pF"), ("8.2", "L", "Say the unit: 8.2nH"), ("4.7pF", None, None), ("50", None, "say the unit"), ("0pF", "C", "Say the unit"),
                                ("big", "R", "no value"), ("-3pF", "C", "no value"), ("4.7pFoo", "C", "no value"), ("nan", "R", "no value")):
            with self.subTest(text), contextlib.nullcontext() if why is None else self.assertRaisesRegex(SystemExit, why):
                pv.value(text, kind)

    def test_put_keeps_what_was_drawn_and_hides_an_open_part_from_the_solvers(self):
        m = dict(lumped_elements=[part("C1", "C", 3.6e-12), part("L1", "L", 8.2e-9, 2), part("D1", None, None, 4), part("R1", "R", 50.0, 6)])
        pv.put(m, ["C1=10ohm", "L1=open", "D1=2pF", "R1 = short"])
        by = {e["ref"]: e for e in pv.every(m)}
        self.assertEqual([e["ref"] for e in m["lumped_elements"]], ["C1", "D1", "R1"])
        self.assertEqual({k: (pv.words(e), e["drawn"]) for k, e in by.items()}, dict(C1=("10 ohm", "3.6 pF"), L1=("open", "8.2 nH"), D1=("2 pF", "no value, open"), R1=("short", "50 ohm")))
        self.assertEqual((by["C1"]["esr"], by["D1"]["esr"]), (0.0, 0.03))      # the loss belongs to the kind of part
        pv.put(m, ["L1=4nH"])                                                 # and back
        self.assertEqual((pv.words(pv.every(m)[2]), pv.every(m)[2]["drawn"], m["open_parts"]), ("4 nH", "8.2 nH", []))
        for text, why in (("C9=1pF", "no such part.*C1, D1, L1, R1"), ("C1", "NAME=VALUE"), ("C1=", "NAME=VALUE"), ("C1=x.s2p", "not possible yet"), ("D1=4.7", "--part D1=4.7: .*4.7pF")):
            with self.subTest(text), self.assertRaisesRegex(SystemExit, why):
                pv.put(copy.deepcopy(m), [text])


@KICAD
class Theory(unittest.TestCase):
    """Against formulas, without a field solver. The impedance of a part comes from RFsim, as for the other solvers."""

    def test_a_part_has_the_package_that_the_other_solvers_give_it(self):
        w = 2j * np.pi * F
        for e, z in ((part("C1", "C", 2e-12), 1 / (w * 2e-12) + 0.03 + w * 0.25e-9), (part("L1", "L", 5e-9), w * 5e-9 + 0.1), (part("R1", "R", 50.0), 50 + w * 0.25e-9), (part("R2", "R", 0.0), 0 * w)):
            g = pv.reflection(e, F)
            np.testing.assert_allclose(50 * (1 + g) / (1 - g), z, atol=1e-9, err_msg=e["ref"])
        for e in (part("D1", None, None), part("C1", "C", 2e-12, open=True)):  # a short until 2027-01-01, for a part without a value
            np.testing.assert_allclose(pv.reflection(e, F), 1)

    def test_joining_gives_the_formula_of_a_part_in_series_and_of_two(self):
        """P1 - part A - part B - P2 as a 4-port. In 50 ohm: S21 = 2 Z0 / (2 Z0 + Z), S11 = Z / (2 Z0 + Z)."""
        # currents i1 = iA = iB = -i2, v1 - v2 = vA + vB. Solve for b = S a with v = a + b, i = a - b (times sqrt 50)
        rows = []
        for v, i in (([1, -1, -1, -1], [0, 0, 0, 0]), ([0] * 4, [1, 1, 0, 0]), ([0] * 4, [1, 0, 1, 0]), ([0] * 4, [1, 0, 0, 1])):      # the port across a part drives its current against that through the part
            rows.append((np.array(v, float), np.array(i, float)))
        v, i = np.array([r[0] for r in rows]), np.array([r[1] for r in rows])
        s = np.tile(np.linalg.solve(v - i, -(v + i)), (len(F), 1, 1)).astype(complex)
        e = [part("L1", "L", 5e-9), part("C1", "C", 2e-12)]
        gs = [pv.reflection(x, F) for x in e]
        z = sum(50 * (1 + g) / (1 - g) for g in gs)
        got = pv.join(s, gs)
        np.testing.assert_allclose(got[:, 1, 0], 100 / (100 + z), atol=1e-12)
        np.testing.assert_allclose(got[:, 0, 0], z / (100 + z), atol=1e-12)
        np.testing.assert_allclose(pv.join(s, [np.ones(len(F)), gs[1]])[:, 1, 0], 0, atol=1e-12)      # one open: nothing goes through
        self.assertIs(pv.join(s, []), s)


@KICAD
class Copper(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        main.read(BOARD, cls.dir, None)
        cls.model = json.loads((cls.dir / "board.json").read_text())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def board(self, given=(), change=None):
        from solverenv import split_rings
        m = copy.deepcopy(self.model)
        pv.put(m, given)
        if change:
            change(m)
        f = self.dir / "changed.json"
        f.write_text(json.dumps(m))
        return design.load(f, split_rings)

    def test_the_key_follows_the_copper_and_not_the_values(self):
        key = lambda d, f=F, q="fast", v="1", n=1: pv.key(d, f, q, v, n)
        usual = key(self.board())
        for given in (["C1=4.7pF"], ["C1=open"], ["C1=open", "L1=short", "L2=3ohm"]):
            self.assertEqual(key(self.board(given)), usual, given)
        self.assertEqual(key(self.board(change=lambda m: [m[k].reverse() for k in ("lumped_elements", "vias")])), usual)        # KiCad gives them in another order each time
        self.assertEqual(key(self.board(change=lambda m: m["polygons"]["F.Cu"].reverse())), usual)

        def wider(m):
            m["lumped_elements"][0]["stop"][1] += 0.1
        others = [key(self.board(), F * 2), key(self.board(), q="normal"), key(self.board(), v="2"), key(self.board(), n=2), key(self.board(change=wider)),
                  key(self.board(change=lambda m: m["dielectric_layers"][0].update(epsilon=4.0))), key(self.board(change=lambda m: m["vias"][0].update(r=0.2))),
                  key(self.board(change=lambda m: m.update(roughness=1.5))), key(self.board(change=lambda m: m.update(box=dict(walls=[0, -14, 30, 0], cover=5.0)))),
                  key(self.board(change=lambda m: m["lumped_elements"].pop()))]
        self.assertEqual(len({usual, *others}), len(others) + 1)

    def test_a_copper_that_is_half_written_or_of_another_board_is_not_used(self):
        s = np.random.default_rng(1).random((3, 5, 5)) * (0.1 + 0.05j)
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            self.assertIsNone(pv.kept(t, "a"))
            pv.keep(t, "a", F, s, dict(z0=50.0), ["P1", "P2", "C1", "L1", "L2"])
            got, info = pv.kept(t, "a")
            np.testing.assert_allclose(got, s, atol=1e-14)
            self.assertEqual(info, dict(z0=50.0))
            self.assertIn("3 = C1", (t / "copper.s5p").read_text())
            self.assertIsNone(pv.kept(t, "b"))
            (t / "copper.json").write_text((t / "copper.json").read_text()[:40])
            self.assertIsNone(pv.kept(t, "a"))
            pv.keep(t, "a", F, s[:, :3, :3], {}, ["P1", "P2", "C1"])           # fewer parts: the old file goes
            self.assertEqual([f.name for f in t.glob("copper.s*p")], ["copper.s3p"])
            (t / "copper.s3p").unlink()
            self.assertIsNone(pv.kept(t, "a"))

    @MOM25D
    def test_another_value_does_not_solve_the_copper_again_and_gives_what_the_field_gives(self):
        import solve_mom25d
        import solverenv
        from mom25d import Layout, lumped
        f = np.array([0.5e9, 1e9, 2e9])
        solve = lambda d, out: solve_mom25d.solve(d, f, out, "fast")
        with tempfile.TemporaryDirectory() as t, contextlib.redirect_stdout(io.StringIO()):
            out = Path(t) / "mom25d"
            out.mkdir()
            drawn, info = solve(self.board(), out)
            self.assertEqual((drawn.shape, info["copper_kept"]), ((3, 2, 2), False))
            d = self.board(["C1=4.7pF", "L1=short"])
            with mock.patch.object(solve_mom25d, "copper", side_effect=AssertionError("solved again")):
                other, info = solve(d, out)
                with self.assertRaisesRegex(AssertionError, "solved again"):       # other copper is
                    solve(self.board(change=lambda m: m["dielectric_layers"][0].update(epsilon=4.0)), out)
            self.assertTrue(info["copper_kept"])

            def in_the_field(lay, ref, a, b, width):
                c = solverenv.components(next(e for e in pv.every(d.model) if e["ref"] == ref), True)
                lay.add_lumped(ref, a, b, width, lumped.series(*(getattr(lumped, k)(v) for k, v in c.items())))
            with mock.patch.object(Layout, "add_gap_port", in_the_field):
                field, _ = solve_mom25d.copper(d, f, "fast")
        self.assertLess(np.abs(other - field).max(), 0.003)                       # linear, no unit. 0.0016 on 2027-01-01: the impedance of the port lines, not the parts
        self.assertGreater(np.abs(other - drawn).max(), 0.2)

    def test_the_report_names_every_value_and_what_was_drawn(self):
        text = "\n".join(run_report.parts(self.board(["C1=4.7pF"]).model))
        self.assertIn("| C1 | 4.7 pF | 0402 | 3.6 pF |", text)
        self.assertIn("| L1 | 8.2 nH | 0402 | the same |", text)
        self.assertNotIn("On the board", "\n".join(run_report.parts(self.board().model)))
        self.assertEqual(run_report.parts(dict(lumped_elements=[])), [])

    def test_a_part_without_a_value_is_named(self):
        d = self.board(change=lambda m: m["lumped_elements"][0].update(ref="D1", type=None, value=None))
        self.assertTrue(any("for D1: left open" in w for w in d.warnings), d.warnings)
        self.assertFalse(any("left open" in w for w in self.board().warnings))

    def test_part_and_no_parts_exclude_each_other(self):
        with mock.patch.object(sys, "argv", ["rfsolve", "run", str(BOARD), "--band", "1:2", "--no-parts", "--part", "C1=1pF"]), self.assertRaisesRegex(SystemExit, "Only one of them"):
            main.main()

    def test_cases_of_a_study_with_parts_are_solved_again_and_others_are_not(self):
        """A study never mixes the way of before 2027-01-01 with this one."""
        import argparse
        import hashlib
        s = dict(solver="mom25d", quality="fast", band="1:2", points=3, tolerance={})
        for model, again in ((self.model, True), (dict(self.model, lumped_elements=[]), False)):
            with self.subTest(again=again), tempfile.TemporaryDirectory() as t:
                text = json.dumps(model)
                here = Path(t) / "cases" / "nominal"
                here.mkdir(parents=True)
                (here / "mom25d.s2p").write_text("")
                (here / "key").write_text(hashlib.sha256(json.dumps([text, "mom25d", "fast", "1:2", 3, "v", *study.INPUT["mom25d"]]).encode()).hexdigest())
                call = lambda: study.solve(s, [("nominal", {})], model, None, Path(t), "v", argparse.Namespace(so_far=True), texts=dict(nominal=text))
                if again:
                    self.assertRaisesRegex(SystemExit, "not solved yet", call)
                else:
                    self.assertEqual(list(call()[0]), ["nominal"])


if __name__ == "__main__":
    unittest.main()
