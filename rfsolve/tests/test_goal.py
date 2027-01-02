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
        self.assertEqual([sweep.sought(s(v), names, None) for v in (["L=7:9mm"], ["L=7:9mm", "w=1:2mm"])], [["L"], ["L", "W"]])
        for vary, more, why in ((["L=7:9mm", "W=1mm"], {}, "range for W"), (["L=7:9mm", "W=2:3mm"], {}, "W = .* outside its range"), (["L=8mm"], {}, "needs a range"), (["L=7:9mm"], dict(grid=True), "without --grid")):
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
            more = lambda case: add("x%d" % len(todo), case[1]["L"])
            said = io.StringIO()
            r = sweep.seek(s, names, todo, files, out, more, lambda *x: print(*x, file=said))
            self.assertTrue(r["found"]["reached"])
            self.assertAlmostEqual(r["found"]["value"], 7.5e-3, delta=1e-5)
            self.assertLessEqual(len(todo), 5)
            self.assertRegex(said.getvalue(), r"L = 7\.(49|50)\d* mm puts “S21 −3 dB, centre” at 6\.[34]")
            again = sweep.settings(out / "sweep.toml")                      # written before each step: nothing is lost after a stop
            self.assertEqual(again["goal"], s["goal"])
            self.assertEqual(len(sweep.values(again["sweep"]["L"]["values"])[0]), len(todo) - 1)


class SeveralGoals(unittest.TestCase):
    """L moves mostly the centre, W mostly the width, and each a little of the other."""
    RANGES, NEAR = [(7e-3, 9e-3), (0.5e-3, 1.5e-3)], (8e-3, 1e-3)

    @staticmethod
    def band(x):
        l, w = (v * 1e3 for v in x)
        return 48 / l + 0.3 * (w - 1) - 0.1 * (l - 8) * (w - 1), 0.5 * w ** 1.4 + 0.05 * (8 - l)

    def made(self, goals, f=None, ranges=None, near=None):
        f, ranges, near = f or self.band, ranges or self.RANGES, near or self.NEAR
        t = goal.Together(near, ranges, goals, [g * p for g, p in zip(goals, (0.001, 0.01, 0.001))], lambda i, x: MM(x))
        ends = [tuple(v if k == i else n for k, n in enumerate(near)) for i, r in enumerate(ranges) for v in r]
        t.got = {x: f(x) for x in [near, *ends]}
        asked = []
        t.search(lambda x: asked.append(x) or {x: f(x)})
        return t, asked

    def test_several_in_one_text(self):
        self.assertEqual(goal.several("S21 -3 centre = 5; S21 -3 width = 0.4 ;"), ["S21 -3 centre = 5", "S21 -3 width = 0.4"])
        s = sweep.settings(vary=["L=7:9mm", "W=1:2mm"], goal="S21 -3 centre = 5; S31 -10 = 4")
        self.assertEqual((s["levels"], s["paths"], s["sweep"]["W"]["values"]), ([3, 10, 20], ["S21", "S31"], "1,2mm"))
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "sweep.toml"
            f.write_text('[study]\ngoal = ["S21 -3 centre = 5", "S31 -10 = 4"]\n[sweep.L]\nvalues = "7:9mm"\n')
            self.assertEqual(sweep.settings(f)["goal"], "S21 -3 centre = 5; S31 -10 = 4")
        with self.assertRaisesRegex(SystemExit, "not understood"):
            sweep.settings(vary=["L=7:9mm"], goal="S21 -3 centre = 5; wide")
        import argparse
        import main
        p = argparse.ArgumentParser()
        p.add_argument("--goal", action=main.Goals)
        self.assertEqual((p.parse_args(["--goal", "a=1", "--goal", "b=2"]).goal, p.parse_args([]).goal), ("a=1; b=2", None))

    def test_two_sizes_meet_two_goals(self):
        for goals in ((6.3, 0.6), (5.7, 0.35), (6.0, 0.8)):
            t, asked = self.made(goals)
            self.assertTrue(t.reached(), (goals, t.got))
            self.assertLessEqual(len(asked), 5)
            self.assertTrue(all(lo <= v <= hi for x in asked for v, (lo, hi) in zip(x, self.RANGES)))
            r = goal.together(t, ["L", "W"], ["centre", "width"], lambda i, v: "%.4g mm" % (1e3 * v), [0.0001, 0.05])
            self.assertIn("meets both goals", r["lines"][0])
            self.assertIn("less than", r["lines"][1])
            self.assertIn("do not trust it", r["lines"][2])

    def test_goals_outside_the_ranges_end_at_the_nearest_and_say_why(self):
        t, asked = self.made((6.3, 2.0))
        r = goal.together(t, ["L", "W"], ["centre", "width"], lambda i, v: "%.4g mm" % (1e3 * v), [None, None])
        self.assertFalse(r["reached"])
        self.assertAlmostEqual(r["value"][1], 1.5e-3)
        self.assertRegex(" ".join(r["lines"]), "not reached together.*W = 1.5 mm is at the end of its range")

    def test_sizes_that_do_the_same_and_too_few_sizes(self):
        text = lambda t, n: " ".join(goal.together(t, n, ["centre", "width"], lambda i, v: "%.4g" % v, [None, None])["lines"])
        t, _ = self.made((6.3, 0.4), lambda x: (48e-3 / (x[0] + x[1] - 1e-3), 4e-3 / (x[0] + x[1] - 1e-3)))
        self.assertIn("nearly the same way", text(t, ["L", "W"]))
        t, _ = self.made((6.3, 0.9), lambda x: self.band((x[0], 1e-3)), self.RANGES[:1], self.NEAR[:1])
        self.assertIn("fewer sizes than goals", text(t, ["L"]))

    def test_one_goal_with_two_sizes_changes_as_little_as_it_can(self):
        t, _ = self.made((6.1,), lambda x: self.band(x)[:1])
        self.assertTrue(t.reached())
        self.assertLess(abs(t.best()[1] - 1e-3), 0.3e-3)

    def test_a_lost_edge_and_a_board_that_cannot_be_drawn(self):
        def f(x):                                                           # the far corner has no board, and the end of W no edge
            return (None, None) if x[1] < 0.6e-3 or x[0] < 7.2e-3 and x[1] > 1.3e-3 else self.band(x)
        t, asked = self.made((6.6, 0.8), f)
        self.assertIn((8e-3, 0.75e-3), asked)                               # half way to the end that was lost
        self.assertTrue(t.reached(), t.got)

    def test_an_edge_that_leaves_the_band_is_the_reason_and_the_search_gives_up_soon(self):
        t, asked = self.made((6.8, 2.0), lambda x: (None, None) if x[0] < 7.4e-3 else self.band(x))
        r = goal.together(t, ["L", "W"], ["centre", "width"], lambda i, v: "%.4g mm" % (1e3 * v), [None, None])
        self.assertFalse(r["reached"])
        self.assertLessEqual(len(asked), 6)
        self.assertIn("L below 7.5 mm was not searched", " ".join(r["lines"]))

    def test_the_whole_way_with_a_made_up_solver(self):
        import skrf
        f = np.linspace(2, 10, 401)
        names = {"L": ("8", 8e-3, True), "W": ("1", 1e-3, True)}
        with tempfile.TemporaryDirectory() as t:
            out, files, todo = Path(t), {}, []
            def add(case):
                x = tuple(case[1].get(n, v[1]) for n, v in names.items())
                mid, wide = self.band(x)
                s = np.zeros((401, 2, 2), complex)
                s[:, 1, 0] = s[:, 0, 1] = 1 / (1 + 1j * (f - mid) / (wide / 2))
                skrf.Network(f=f, s=s, f_unit="GHz").write_touchstone(str(out / ("case%d" % len(todo))))
                files[case[0]] = out / ("case%d.s2p" % len(todo))
                todo.append(case)
            s = sweep.settings(vary=["L=7:9mm", "W=0.5:1.5mm"], goal="S21 -3 dB centre = 6.3; S21 -3 width = 0.6", mesh_check=False, band="2:10", points=401)
            for case in sweep.cases(s, names):
                add(case)
            said = io.StringIO()
            r = sweep.seek_together(s, names, todo, files, add, lambda *x: print(*x, file=said))["found"]
            self.assertTrue(r["reached"], said.getvalue())
            self.assertRegex(r["case"], r"^L-7\.\d+_W-1\.\d+$")
            self.assertLessEqual(len(todo), 10)
            self.assertIn("meets both goals", said.getvalue())
            self.assertEqual(sweep.settings(None, vary=["L=7:9mm"], goal=s["goal"])["goal"], s["goal"])
            with self.assertRaisesRegex(SystemExit, "mean the same"):
                sweep.seek_together(dict(s, goal="S21 -3 centre = 6; S21 -3 centre = 6.1"), names, todo, files, add, str)


if __name__ == "__main__":
    unittest.main()
