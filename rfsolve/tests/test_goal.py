"""The search of `rfsolve sweep --goal`: how a goal is read, which value comes next, and the whole way on a made-up solver."""
import contextlib
import io
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import goal
import study
import sweep

WHAT = {"S21 best": ("S21", "best", None, None, "dB"), "S21 −3 dB, rising edge": ("S21", "edge", -3, (4.0, True), "GHz"), "S21 −3 dB, falling edge": ("S21", "edge", -3, (6.0, False), "GHz"),
        "S21 −3 dB, centre": ("S21", "centre", -3, [(4.0, True), (6.0, False)], "GHz"), "S21 −3 dB, width": ("S21", "width", -3, [(4.0, True), (6.0, False)], "GHz")}
MM = lambda x: goal.rounded(x, True, True)


class Goal(unittest.TestCase):
    def test_how_a_goal_is_written(self):
        for text, want in (("S21 -20 dB rising = 4.6 GHz", ("S21", 20, "rising", 4.6)), ("s21 −3 = 5.6", ("S21", 3, "", 5.6)), ("S11, -10 dB, width = 90 MHz", ("S11", 10, "width", 0.09)),
                           ("S21 -3 dB falling edge=5.6GHz", ("S21", 3, "falling", 5.6)), ("S31 at -3 center = 2", ("S31", 3, "centre", 2))):
            self.assertEqual(goal.read(text), want)
        for text in ("", "S21 = 4", "S21 -3 dB rising", "S21 -3 dB up = 4", "S21 -0 = 4", "S21 -3 = 0"):
            with self.assertRaisesRegex(SystemExit, "not understood"):
                goal.read(text)

    def test_a_range_becomes_its_ends(self):
        self.assertEqual([goal.ends(x) for x in ("7:9mm", "7mm:9mm", "3.3 : 4.7 pF", "7:9:0.5mm", "7,8,9mm")], ["7,9mm", "7,9mm", "3.3,4.7pF", "7:9:0.5mm", "7,8,9mm"])

    def test_the_edge_that_is_meant(self):
        for text, want in (("S21 -3 = 4.4", "rising edge"), ("S21 -3 = 5.9", "falling edge"), ("S21 -3 rising = 5.9", "rising edge"), ("S21 -3 centre = 9", "centre"), ("S21 -3 width = 1", "width")):
            self.assertEqual(goal.edge(text, WHAT), "S21 −3 dB, " + want)
        with self.assertRaisesRegex(SystemExit, "no such edge"):
            goal.edge("S21 -20 = 4", WHAT)

    def test_a_search_ends_near_the_goal(self):
        f = lambda x: 80 / (x * 1e3) ** 1.1                                 # GHz, like a stub: shorter is higher
        for want in (7.5, 8.0, 9.2):
            got, asked = {x: f(x) for x in (7e-3, 8.167e-3, 9e-3)}, []
            goal.search(lambda x: asked.append(x) or {x: f(x)}, got, want, 1e-3 * want, 8.167e-3, MM)
            self.assertLess(min(abs(v - want) for v in got.values()), 1e-3 * want)
            self.assertLessEqual(len(asked), 2)
            self.assertTrue(all(7e-3 < x < 9e-3 for x in asked))

    def test_a_goal_outside_the_range_is_not_searched(self):
        got = {7e-3: 9.5, 8e-3: 8.4, 9e-3: 7.7}
        self.assertIsNone(goal.following(got, 12, 8e-3, MM))
        r = goal.answer("S21 -3 falling = 12", "S21 −3 dB, falling edge", WHAT, got, 0.001, 8e-3)
        self.assertEqual((r["reached"], r["between"], r["value"]), (False, False, 7e-3))
        self.assertIn("goes only from 7.7 to 9.5 GHz", goal.sentences(r, "L", str, 8e-3)[0])

    def test_an_edge_that_got_lost_is_found_again_from_nearer(self):
        f = lambda x: 20 - 1.2 * x * 1e3
        solved = [8.167e-3, 9e-3]
        def all_of(x=None):                                                 # an edge is followed only if no step between two values is longer than 0.9 mm
            solved.extend([x] if x else [])
            near = lambda v: v >= 8.167e-3 or any(0 < o - v <= 0.9e-3 for o in solved)
            return {v: f(v) if near(v) else None for v in [7e-3, *solved]}
        got = goal.search(all_of, all_of(), 11.55, 0.0116, 8.167e-3, MM)
        self.assertIsNotNone(got[7e-3])
        self.assertLess(min(abs(v - 11.55) for v in got.values()), 0.0116)
        self.assertLessEqual(len(got), 5)
        self.assertIsNone(goal.following({7e-3: None, 8e-3: 10.0, 9e-3: 9.0}, 8.5, 8e-3, MM))      # the lost side is not that of the goal

    def test_what_cannot_be_searched(self):
        names = {"L": ("1", 8e-3, True), "W": ("1", 1e-3, True)}
        s = lambda vary, **k: sweep.settings(vary=vary, goal="S21 -3 = 5", **k)
        self.assertEqual(sweep.sought(s(["L=7:9mm"]), names, None), "L")
        for vary, more, why in ((["L=7:9mm", "W=1:2mm"], {}, "one size"), (["L=8mm"], {}, "needs a range"), (["L=7:9mm"], dict(grid=True), "without --grid")):
            with self.assertRaisesRegex(SystemExit, why):
                sweep.sought(s(vary, **more), names, None)
        with self.assertRaisesRegex(SystemExit, "licence"):
            sweep.sought(s(["L=7:9mm"]), names, object())

    def test_the_level_and_the_path_of_the_goal_are_followed_and_it_is_kept(self):
        s = sweep.settings(vary=["L=7:9mm"], goal="S31 -10 = 5", levels=[3], paths=["S21"])
        self.assertEqual((s["levels"], s["paths"]), ([3, 10], ["S21", "S31"]))
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "sweep.toml"
            f.write_text(sweep.as_toml(s), encoding="utf-8")
            self.assertEqual(sweep.settings(f), s)

    def test_the_search_of_a_sweep(self):
        """The whole way, with a band-pass of a formula in place of the drawing and the solver."""
        import skrf
        f = np.linspace(2, 10, 161)
        names = {"L": ("8", 8e-3, True)}
        with tempfile.TemporaryDirectory() as t:
            out = Path(t)
            files, todo = {}, []
            def add(case, x):
                s = np.zeros((161, 2, 2), complex)
                s[:, 1, 0] = s[:, 0, 1] = 1 / (1 + 1j * (f - 48e-3 / x) / 0.5) ** 3
                skrf.Network(f=f, s=s, f_unit="GHz").write_touchstone(str(out / case))
                files[case] = out / (case + ".s2p")
                todo.append((case, {} if case == "nominal" else {"L": x}))
            add("nominal", 8e-3), add("low", 7e-3), add("high", 9e-3)
            s = sweep.settings(vary=["L=7:9mm"], goal="S21 -3 dB centre = 6.4", mesh_check=False, band="2:10", points=161)
            def more(c):
                (_, change), = sweep.cases(c, names)[1:]
                add("x%d" % len(todo), change["L"])
            said = io.StringIO()
            r = sweep.seek(s, names, todo, files, out, more, lambda *x: print(*x, file=said))
            self.assertTrue(r["found"]["reached"])
            self.assertAlmostEqual(r["found"]["value"], 7.5e-3, delta=1e-5)
            self.assertLessEqual(len(todo), 5)
            self.assertRegex(said.getvalue(), r"L = 7\.(49|50)\d* mm puts “S21 −3 dB, centre” at 6\.[34]")
            again = sweep.settings(out / "sweep.toml")                      # written before each step: nothing is lost after a stop
            self.assertEqual(again["goal"], s["goal"])
            self.assertEqual(len(sweep.values(again["sweep"]["L"]["values"])[0]), len(todo) - 1)


if __name__ == "__main__":
    unittest.main()
