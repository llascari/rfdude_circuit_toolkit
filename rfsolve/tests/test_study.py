"""rfsolve study: what the tolerances of a board do to a design. Most tests need no solver: a stand-in gives a filter whose edges follow a known rule."""
import argparse
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import main  # noqa: E402
from needs import KICAD, PATIENCE  # noqa: E402
from shapely.geometry import Point  # noqa: E402
import limits  # noqa: E402
import study  # noqa: E402

CIRCUITS = ROOT.parent / "circuits"


def options(**k):
    return argparse.Namespace(**dict(dict(list=False, fleet=False, on=None, threads=1, minutes=1, memory=None), **k))


def quiet(f, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return f(*a, **k)


class Study(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)

    def board(self, name="coupled-line-filter/coupled_line_filter"):
        return quiet(main.read, CIRCUITS / (name + ".kicad_pcb"), self.dir / "board", None)

    def solver(self, slope=None, broken=()):
        """In place of `rfsolve one`: a band-pass filter at 5.8 GHz, 0.2 GHz to each side at -3 dB, moved by the thickness and by etching."""
        import numpy as np
        import skrf
        self.calls = []

        def run(cmd, *a, **k):
            board, out = map(Path, cmd[cmd.index("one") + 2:][:2])
            m = json.loads(board.read_text())
            self.calls.append(out.name)
            if out.name in broken:
                return mock.Mock(returncode=1, stdout="", stderr="out of memory")
            h = m["dielectric_layers"][0]["z_top"] - m["dielectric_layers"][0]["z_bottom"]
            middle = 5.8 + 2.0 * (h - 0.508) + 4.0 * m.get("etch", 0) + (0.002 if m["mesh_of"]["cells"] != 1 else 0)
            f = np.linspace(5, 6.6, 401)
            s21 = 1 / np.sqrt(1 + ((f - middle) / 0.2) ** 6)
            s = np.zeros((len(f), 2, 2), complex)
            s[:, 0, 1] = s[:, 1, 0] = 0.9 * s21
            s[:, 0, 0] = s[:, 1, 1] = np.sqrt(1 - s21 ** 2)
            skrf.Network(f=f, s=s, z0=50, f_unit="ghz").write_touchstone("mom25d", dir=str(out))
            return mock.Mock(returncode=0, stdout="", stderr="")
        return mock.patch.object(limits, "run", side_effect=run)

    def go(self, d, broken=(), **k):
        s = study.settings(**dict(dict(tolerance=["height=0.02", "etch=0.01mm"], band="5:6.6"), **k))
        with self.solver(broken=broken), mock.patch("shutil.which", side_effect=lambda n, *a, **q: None):
            return study.run(options(), s, d, self.dir / "out", "test", "stand-in 1", lambda *_: None)

    # ---- what changes

    @KICAD
    def test_etching_moves_every_edge_the_same_and_no_strip(self):
        """Not as in the equations of the diplexer, which push its outer strips along."""
        import study_report
        d = self.board("diplexer-kband/diplexer")
        free = lambda b: sorted(g.bounds for g in b.copper.geoms if all(abs(g.distance(Point(p["x"], p["y"]))) > 1e-3 for p in b.ports))
        for etch in (-0.025, 0.025):
            e = study.prepared(study.changed(d.model, {"etch": etch}, d))
            self.assertEqual((len(free(d)), len(free(e))), (2, 2))
            for a, b in zip(free(d), free(e)):
                for i, out in enumerate((-1, -1, 1, 1)):
                    self.assertAlmostEqual((b[i] - a[i]) * out, etch / 2, 6)
            for a, b in zip(sorted(d.copper.geoms, key=lambda g: g.bounds), sorted(e.copper.geoms, key=lambda g: g.bounds)):
                self.assertAlmostEqual(a.bounds[0] + a.bounds[2], b.bounds[0] + b.bounds[2], 6)      # also those with a port stay in their place
        self.assertAlmostEqual(study_report.free_strip(d).bounds[2] - study_report.free_strip(d).bounds[0], 3.0, 3)

    @KICAD
    def test_etching_leaves_the_ports_where_they_are(self):
        for name in ("coupled-line-filter/coupled_line_filter", "filter-29ghz/filter_29ghz", "open-stub/open_stub", "diplexer-kband/diplexer", "lowpass-sheen/lowpass_sheen"):
            d = self.board(name)
            for etch in (-0.025, 0.025):
                with self.subTest(name, etch=etch):
                    e = study.prepared(study.changed(d.model, {"etch": etch}, d))
                    for p, q in zip(d.ports, e.ports):
                        self.assertEqual((p["x"], p["y"], p["d"]), (q["x"], q["y"], q["d"]))
                        self.assertAlmostEqual(q["w"] - p["w"], etch, 4)     # the width changes by the whole amount
                        i = 0 if p["d"][0] else 1                           # and the line still begins at the port
                        end = lambda c: c.bounds[i if p["d"][i] > 0 else i + 2]
                        if abs(end(d.copper) - p["xy"[i]]) < 1e-3:
                            self.assertAlmostEqual(end(e.copper), p["xy"[i]], 3)

    @KICAD
    def test_gaps_change_the_opposite_way(self):
        import study_report
        d = self.board("filter-29ghz/filter_29ghz")
        gap = study_report.closest(d.copper)[2]
        for etch in (-0.025, 0.025):
            self.assertAlmostEqual(study_report.closest(study.prepared(study.changed(d.model, {"etch": etch}, d)).copper)[2], gap - etch, 3)

    @KICAD
    def test_a_gap_that_closes_or_a_line_that_vanishes_is_refused(self):
        d = self.board()
        for etch in (0.2, -2.0):
            with self.assertRaisesRegex(SystemExit, "another circuit"):
                study.prepared(study.changed(d.model, {"etch": etch}, d))

    def test_which_studies_move_their_copper(self):
        """A new triangle mesh for each length made the curves eight times rougher than the grid does: these get the nominal one, moved."""
        on = lambda *names: dict(tolerance={n: dict(plus_minus="1", on=n != "etch") for n in names})
        for names, grid in ((("er", "height", "copper", "tand", "C1"), False), (("er", "etch"), True), (("shift",), True), (("drill",), True), (("scatter",), True)):
            self.assertEqual(study.moves(on(*names), None), grid, names)        # etch counts although it is switched off
        board = dict(polygons={"F.Cu": [[[0, 0], [1, 0], [1, 1]]]}, vias=[dict(x=0, y=0, r=0.1, z1=0.5)], ports=[], dielectric_layers=[1])
        for change, grid in (({}, False), (dict(dielectric_layers=[2]), False), (dict(vias=[dict(x=0, y=0, r=0.1, z1=0.6)]), False),
                             (dict(vias=[dict(x=0.1, y=0, r=0.1, z1=0.5)]), True), (dict(polygons={"F.Cu": [[[0, 0], [2, 0], [1, 1]]]}), True)):
            self.assertEqual(study.moves(on(), {"nominal": json.dumps(board), "a": json.dumps(dict(board, **change))}), grid, change)

    @KICAD
    def test_one_triangle_mesh_follows_the_copper_of_all_cases(self):
        """Etching, a hole that moves or grows, other lengths, and parts: always the same triangles, and they cover the copper of their own case."""
        import numpy as np
        import solve_mom25d
        from shapely.geometry import box
        f = np.array([5e9, 6.6e9])

        def mesh(model, nominal):
            d = study.prepared(dict(model, mesh_of=dict(model["mesh_of"], nominal=study.nominal_of(json.dumps(nominal)))))
            lay, _, _, cells = solve_mom25d.layout(d, f, "fast")
            m, word = solve_mom25d.followed(d, lay, cells, f, "fast")
            x0, y0, x1, y1 = d.copper.bounds
            inside = m.verts.mean(1) * 1e3
            on = (inside[:, 0] > x0) & (inside[:, 0] < x1) & (inside[:, 1] > y0) & (inside[:, 1] < y1)
            return word, len(m.tris), m.area[on].sum() * 1e6 / d.copper.area
        for name, changes in (("shorted-stubs/shorted_stubs", [{}, {"etch": 0.05}, {"etch": -0.05}, {"shift_x": 0.1}, {"drill": 0.1}, {"etch": 0.02, "shift_y": -0.05, "drill": -0.05}]),
                              ("lc-lowpass/lc_lowpass", [{}, {"etch": 0.03}, {"etch": -0.03}])):
            d = main.read(ROOT.parent / ("circuits/%s.kicad_pcb" % name), self.dir / name.split("/")[0], None)
            nominal, got = study.changed(d.model, {}, d), {}
            for c in changes:
                got[str(c)] = mesh(study.changed(d.model, c, d), nominal)
            self.assertEqual({g[:2] for g in got.values()}, {("triangles", got["{}"][1])}, name)
            for c, (_, _, area) in got.items():
                self.assertAlmostEqual(area / got["{}"][2], 1, delta=0.01, msg=(name, c))
        # so far away that its triangles would be squashed: its own ones, and a word about it
        d = main.read(ROOT.parent / "circuits/open-stub/open_stub.kicad_pcb", self.dir / "far", None)
        short = study.changed(d.model, {}, d)
        layer, (x0, y0, x1, y1) = d.signal, d.copper.bounds
        cut = d.copper.difference(box(x0, y0 if abs(y0 - d.ports[0]["y"]) > 5 else y1 - 14, x1, y0 + 14 if abs(y0 - d.ports[0]["y"]) > 5 else y1))
        other = json.loads(json.dumps(short))
        other["polygons"][layer] = [[list(p) for p in cut.exterior.coords[:-1]]]
        with contextlib.redirect_stdout(io.StringIO()) as said:
            word, _, _ = mesh(other, short)
        self.assertEqual(word, "its own triangles")
        self.assertIn("NOTE: this case has its own triangles", said.getvalue())

    def test_a_report_names_the_cases_with_their_own_triangles(self):
        with tempfile.TemporaryDirectory() as t:
            files = {}
            for n, word in (("nominal", "triangles"), ("a", "its own triangles"), ("b", "grid")):
                (Path(t) / n).mkdir()
                files[n] = Path(t) / n / "mom25d.s2p"
                files[n].with_name("mom25d.json").write_text(json.dumps(dict(info=dict(mesh=word))))
            said, = study.own_mesh(files, "mom25d")
            self.assertIn("copper of a: these", said)
            self.assertEqual(study.own_mesh({"nominal": files["nominal"]}, "mom25d"), [])

    @KICAD
    def test_the_grid_of_mom25d_follows_the_etched_copper(self):
        """The usual grid moves edges by up to a quarter of a cell, which is more than etching does, and may get a line more: both looked like an effect."""
        import numpy as np
        import solve_mom25d
        d, size, usual = self.board(), {-1: set(), 0: set(), 1: set()}, 0
        off = lambda lines, edges: max(min(abs(c - v) for v in lines) for c, _ in edges)
        for etch in (0, *(k * 0.00625 for k in (-4, -3, -2, -1, 1, 2, 3, 4))):
            e = study.prepared(study.changed(d.model, {"etch": etch} if etch else {}, d, etching=True))
            lay, _, _, cells = solve_mom25d.layout(e, np.array([5e9, 6.6e9]), "normal")
            edges, old = solve_mom25d.straight(lay), lay.mesh(**dict(cells, snap=None))      # as mom25d does it by itself
            mesh = solve_mom25d.etched(e, lay, np.array([5e9, 6.6e9]), "normal")
            size[int(np.sign(etch))].add((len(mesh.xg), len(mesh.yg)))
            usual = max(usual, off(old.xg, edges[0]), off(old.yg, edges[1]))
            self.assertLess(max(off(mesh.xg, edges[0]), off(mesh.yg, edges[1])), 0.6e-6, etch)
        self.assertEqual([len(v) for v in size.values()], [1, 1, 1], size)  # no line more or less from value to value. Edges on one line of the nominal board part: there it becomes three
        self.assertEqual({(x % 2, y % 2) for v in size.values() for x, y in v}, {(1, 0)}, size)     # an odd number more would turn the triangles, which moved a band edge by 40 MHz
        self.assertGreater(usual, 5e-6)                                     # so that the test would notice the old grid
        self.assertNotIn("etching", study.changed(d.model, {}, d)["mesh_of"])   # other studies keep the usual grid

    @KICAD
    def test_thickness_and_constants(self):
        d = self.board()
        e = study.prepared(study.changed(d.model, {"height": 0.02, "er": -0.05, "tand": 0.001, "copper": 0.005}, d))
        self.assertAlmostEqual(e.h, d.h + 0.02, 6)
        self.assertAlmostEqual(e.diel[0]["er"], d.diel[0]["er"] - 0.05, 6)
        self.assertAlmostEqual(e.diel[0]["tand"], d.diel[0]["tand"] + 0.001, 6)
        self.assertAlmostEqual(e.cu_t, d.cu_t + 0.005, 6)
        self.assertEqual(e.copper.symmetric_difference(d.copper).area, 0)
        m = study.changed(d.model, {}, d)
        m.pop("mesh_of")
        self.assertEqual(m, d.model)                                        # the nominal case is the board as it is

    # ---- which cases

    @KICAD
    def test_switches_corners_and_limits_in_percent(self):
        d = self.board()
        t = ["height=5%", "er=0.05", "etch=1mil"]
        names = lambda **k: [n for n, _ in study.cases(study.settings(tolerance=t, **k), d)]
        self.assertEqual(names(), ["nominal", "height-low", "height-high", "er-low", "er-high", "etch-low", "etch-high", "mesh"])
        self.assertEqual(names(only=["er"], mesh_check=False), ["nominal", "er-low", "er-high"])
        self.assertEqual(len(names(corners=True)), 8 + 8)
        c = dict(study.cases(study.settings(tolerance=t), d))
        self.assertAlmostEqual(c["height-high"]["height"], 0.05 * d.h)
        self.assertAlmostEqual(c["etch-low"]["etch"], -0.0254)
        for wrong, why in ((dict(tolerance=["size=1"]), "Unknown parameter"), (dict(tolerance=["er=1mm"]), "no tolerance"), (dict(tolerance=["height=2"]), "below"), (dict(tolerance=["etch=5%"]), "makes no sense"),
                           (dict(tolerance=t, only=[]), "Nothing varies"), (dict(tolerance=["er=0.1"], only=["height"]), "no tolerance yet"), (dict(tolerance=["er=0.1"], levels=[-3]), "levels")):
            with self.subTest(why), self.assertRaisesRegex(SystemExit, why):
                study.cases(study.settings(**wrong), d)

    def test_settings_file_goes_there_and_back(self):
        s = study.settings(tolerance=["height=0.02", "er=2%"], only=["er"], band="1:2", levels=[3, 10], paths=["s21"])
        s["limits"] = [{"path": "S21", "from": 1.2, "to": 1.5, "above": -2.0}]
        f = self.dir / "study.toml"
        f.write_text(study.as_toml(s), encoding="utf-8")
        self.assertEqual(study.settings(f), s)
        self.assertFalse(study.settings(f)["tolerance"]["height"]["on"])
        for text, why in (("[study]\nsolvr = 1", "solvr"), ("[tolerance]\ner = {on = true}", "plus_minus"), ("[[limits]]\npath = 'S21'", "limit needs"), ("[", "study.toml")):
            f.write_text(text)
            with self.subTest(why), self.assertRaisesRegex(SystemExit, why):
                study.settings(f)

    # ---- what comes out

    @KICAD
    def test_sensitivities_follow_the_rule_of_the_stand_in(self):
        import csv
        report = self.go(self.board())
        self.assertRegex(report.name, r"^report_20\d{12}\.pdf$")
        text = report.with_suffix(".md").read_text(encoding="utf-8")
        rows = {r["case"]: r for r in csv.DictReader((report.parent / "results.csv").read_text(encoding="utf-8").splitlines())}
        at = lambda c, e: float(rows[c]["S21 −3 dB, %s edge (GHz)" % e])
        for e in ("rising", "falling"):
            self.assertAlmostEqual(at("height-high", e) - at("nominal", e), 0.04, 3)
            self.assertAlmostEqual(at("etch-low", e) - at("nominal", e), -0.04, 3)
        self.assertAlmostEqual(float(rows["nominal"]["S21 −3 dB, width (GHz)"]), 0.4, 3)
        self.assertIn("| S21 −3 dB, centre | 5.8 GHz | -40 MHz / +40 MHz | -40 MHz / +40 MHz | ±2 MHz | -80 MHz to +80 MHz | ±57 MHz |", text)
        for f in ("geometry.png", "curves.png", "sensitivity.png", "study.toml"):
            self.assertTrue((report.parent / f).exists(), f)
        again = self.go(self.board())                       # nothing new to solve, but a report of its own
        self.assertEqual(study.reports(self.dir / "out"), [report.parent, again.parent])
        self.assertEqual(report.with_suffix(".md").read_text(encoding="utf-8"), text)

    def test_sensitivities_per_unit_are_plain_numbers(self):
        import study_report
        for v, unit, text in ((-0.1784, "GHz", "-178 MHz"), (0.0052, "GHz", "+5.2 MHz"), (0.0761, "dB", "+0.076 dB"), (-0.0018, "dB", "-0.0018 dB"), (0.0, "GHz", "+0 MHz")):
            self.assertEqual(study_report.per(v, unit), text)

    @KICAD
    def test_holes_move_and_their_pads_stay(self):
        d = self.board("shorted-stubs/shorted_stubs")
        s = study.settings(tolerance=["shift=0.1mm", "drill=0.05mm"], mesh_check=False)
        todo = dict(study.cases(s, d))
        self.assertEqual(list(todo), ["nominal", "shift_x-low", "shift_x-high", "shift_y-low", "shift_y-high", "drill-low", "drill-high"])       # extremes and nominal, nothing random
        self.assertEqual(study.how_many(s), len(todo))
        b = {n: study.prepared(study.changed(d.model, c, d)) for n, c in todo.items()}
        for n, x in b.items():
            self.assertAlmostEqual(x.copper.symmetric_difference(d.copper).area, 0, 6, n)
            self.assertTrue(all(v["diameter"] == v["drill"] for v in x.vias), n)                 # or a solver would draw a pad that moves along
        at = lambda n: [(round(v["x"], 4), round(v["y"], 4)) for v in b[n].vias]
        self.assertEqual(at("shift_y-high"), [(x, round(y + 0.1, 4)) for x, y in at("nominal")])
        self.assertEqual(at("shift_x-low"), [(round(x - 0.1, 4), y) for x, y in at("nominal")])
        self.assertAlmostEqual(b["drill-high"].vias[0]["drill"], 0.35)
        self.assertEqual(study.broken_out(b), {})
        far = {"nominal": d, "far": study.prepared(study.changed(d.model, {"shift_y": 0.3}, d))}
        self.assertGreater(study.broken_out(far)["far"], 0.3)
        with self.assertRaisesRegex(SystemExit, "another circuit"):
            study.broken_out({"nominal": d, "gone": study.prepared(study.changed(d.model, {"shift_y": 3}, d))})
        with self.assertRaisesRegex(SystemExit, "no holes"):
            study.cases(s, self.board())

    @KICAD
    def test_random_boards_are_the_same_each_time_and_stay_inside_the_limits(self):
        d = self.board("shorted-stubs/shorted_stubs")
        for how in ("normal", "uniform"):
            s = study.settings(tolerance=["height=0.02", "scatter=0.05"], random=200, distribution=how)
            todo = [c for n, c in study.cases(s, d) if n.startswith("random-")]
            self.assertEqual((len(todo), todo), (200, [c for n, c in study.cases(s, d) if n.startswith("random-")]))
            h, xy = [c["height"] for c in todo], [v for c in todo for hole in c["scatter"] for v in hole]
            self.assertTrue(max(map(abs, h)) <= 0.02 and max(map(abs, xy)) <= 0.05 and len(set(xy)) == 800)
            self.assertAlmostEqual((sum(v * v for v in xy) / 800) ** 0.5, 0.05 / (3 if how == "normal" else 3 ** 0.5), 2)
        self.assertEqual(study.how_many(study.settings(tolerance=["scatter=0.05"], mesh_check=False)), 1 + study.TRIALS)

    @KICAD
    def test_the_report_of_random_boards(self):
        report = self.go(self.board(), tolerance=["height=0.02"], random=12)
        text = report.with_suffix(".md").read_text(encoding="utf-8")
        self.assertIn("## Random boards", text)
        self.assertIn("12 boards on which everything that varies has a random value, bell curve", text)
        report = self.go(self.board("shorted-stubs/shorted_stubs"), tolerance=["scatter=0.05"], random=3)         # nothing goes to a limit
        self.assertNotIn("## Sensitivity", report.with_suffix(".md").read_text(encoding="utf-8"))

    @KICAD
    def test_mom25d_sees_a_small_move_of_a_hole(self):
        """Its grid had no lines at a hole: a hole that moved by 0.1 mm stayed in its cell or jumped to the next."""
        import skrf
        d = self.board("shorted-stubs/shorted_stubs")
        ends = [(v["y"] > -19) - (v["y"] < -19) for v in d.model["vias"]]                          # which way each stub goes
        runs = {}
        for name, move in (("nominal", 0), ("out", 0.05), ("in", -0.05)):
            m = study.changed(d.model, {"scatter": [[0, move * e] for e in ends]}, d)
            out = self.dir / name
            out.mkdir()
            (out / "b.json").write_text(json.dumps(m))
            runs[name] = subprocess.Popen([str(ROOT / "rfsolve"), "one", "mom25d", str(out / "b.json"), str(out), "--band", "9:12", "--points", "61", "--quality", "fast"], stdout=subprocess.DEVNULL)
        for p in runs.values():
            self.assertEqual(p.wait(110 * PATIENCE), 0)
        nets = {n: skrf.Network(str(self.dir / n / "mom25d.s2p")) for n in runs}
        what = {"edge": ("S21", "edge", -20, study.crossings(*study.curve(nets["nominal"], "S21"), -20)[0], "GHz")}
        at = {n: study.measure(x, what)["edge"] for n, x in nets.items()}
        self.assertTrue(0.02 < at["nominal"] - at["out"] < 0.09, at)                               # 0.05 mm of 9 mm at 9.7 GHz: 0.053
        self.assertTrue(0.02 < at["in"] - at["nominal"] < 0.09, at)

    @KICAD
    def test_limits_of_the_design(self):
        d = self.board()
        s = study.settings(tolerance=["height=0.02"], band="5:6.6", mesh_check=False)
        s["limits"] = [{"path": "S21", "from": 5.74, "to": 5.86, "above": -1.2}, {"path": "S21", "from": 6.1, "to": 6.6, "below": -10.0}]
        with self.solver():
            text = study.run(options(), s, d, self.dir / "out", "test", "x", lambda *_: None).with_suffix(".md").read_text(encoding="utf-8")
        self.assertIn("1 of 3 cases miss a limit: height-high", text)

    # ---- yield without a solver

    def yields(self, limits, broken=(), **k):
        s = study.settings(**dict(dict(tolerance=["height=0.06"], band="5:6.6", mesh_check=False), **k))
        s["limits"] = study.checked_limits(limits)
        import study_yield
        seen = {}

        def keep(*a):
            seen["e"] = real(*a)
            return seen["e"]
        real = study_yield.estimate
        with self.solver(broken=broken), mock.patch("shutil.which", side_effect=lambda n, *a, **q: None), mock.patch.object(study_yield, "estimate", keep):
            report = study.run(options(), s, self.board(k.pop("name", "coupled-line-filter/coupled_line_filter")), self.dir / "out", "test", "x", lambda *_: None)
        return seen["e"], report.with_suffix(".md").read_text(encoding="utf-8"), report

    @KICAD
    def test_a_known_shift_gives_a_known_share(self):
        """The middle moves by 2 GHz per mm of height: ±0.12 GHz at the limits, which are 3 sigma. So the edge at -10 dB, at 5.8 - 0.2 * 1.44 GHz in the nominal board, has a sigma of 0.04 GHz."""
        edge = 5.8 - 0.2 * (0.81 * 10 - 1) ** (1 / 6)
        for sigmas, share in ((0, 0.5), (1, 0.8413), (-1, 0.1587)):
            with self.subTest(sigmas):
                e, text, report = self.yields([{"path": "S21", "from": 5.0, "to": round(edge - 0.04 * sigmas, 4), "below": -10.0}])
                self.assertAlmostEqual(e["share"]["likely"], share, delta=0.015)
                self.assertRegex(text, r"\*\*About %d %% of the boards meet all limits" % round(100 * e["share"]["likely"]))
                self.assertIn("Not checked here", text)
                self.assertTrue((report.parent / "yield.png").exists())
        e, _, _ = self.yields([{"path": "S21", "from": 5.0, "to": round(edge - 0.06, 4), "below": -10.0}], distribution="uniform")
        self.assertAlmostEqual(e["share"]["likely"], 0.75, delta=0.015)       # 0.06 of 0.12 GHz: a quarter lies beyond

    @KICAD
    def test_two_edges_count_together_and_parameters_add_up(self):
        lower, upper = (5.8 + v * 0.2 * (0.81 * 10 ** 0.3 - 1) ** (1 / 6) for v in (-1, 1))             # -3 dB, absolute
        e, text, _ = self.yields([{"path": "S21", "from": round(lower + 0.04, 4), "to": round(upper - 0.04, 4), "above": -3.0}])
        self.assertEqual(len(e["limits"][0]["edges"]), 2)
        self.assertAlmostEqual(e["share"]["likely"], 0.6827, delta=0.015)    # one sigma to each side
        e, _, _ = self.yields([], tolerance=["height=0.06", "etch=0.02mm"])   # 0.12 and 0.08 GHz: sigmas add as squares, a little less for what is cut off at 3 sigma
        import statistics
        r = next(r for r in e["results"] if r["result"] == "S21 −3 dB, centre")
        self.assertAlmostEqual(statistics.pstdev(r["boards"]), (0.04 ** 2 + (0.08 / 3) ** 2) ** 0.5 * 0.9866, delta=0.001)
        self.assertIsNone(e["share"])

    @KICAD
    def test_solved_random_boards_are_estimated_and_compared(self):
        e, text, _ = self.yields([{"path": "S21", "from": 5.0, "to": 5.5, "below": -10.0}], random=12)
        r = next(r for r in e["results"] if r["result"] == "S21 −3 dB, centre")
        self.assertEqual((e["checked"], len(r["solved"])), (12, 12))
        self.assertLess(r["off"], 0.0005)                                    # the rule of the stand-in is a straight line
        for a, b in zip(r["solved"], r["boards"]):                           # the first estimated boards are the solved ones
            self.assertAlmostEqual(a, b, 3)
        self.assertIn("of 12 |", text)
        self.assertIn("It does for all results.", text)

    @KICAD
    def test_an_estimate_that_misses_is_not_shown(self):
        s = study.settings(tolerance=["height=0.02"], random=12)
        import study_yield
        todo = study.cases(s, self.board())
        value = {n: 5.8 + 2 * c.get("height", 0) for n, c in todo}
        value["random-003"] += 0.02                                          # half of the spread or so
        e = study_yield.estimate(s, self.board(), todo, {}, {n: {"edge": v} for n, v in value.items()}, {"edge": ("S21", "edge", -3, (5.8, True), "GHz")}, {})
        self.assertRegex(e["results"][0]["why"], "misses a solved board by")
        self.assertIn("It fails for 1 of 1", "\n".join(study_yield.text(e)))
        self.assertNotIn("yield.png", "\n".join(study_yield.text(e)))

    @KICAD
    def test_limits_without_one_clear_edge_are_not_estimated(self):
        e, text, _ = self.yields([{"path": "S21", "from": 5.7, "to": 5.9, "above": -90.0},        # no edge
                                  {"path": "S21", "from": 5.0, "to": 6.6, "below": -10.0},        # good on both sides of the band
                                  {"path": "S21", "from": 5.7, "to": 5.9, "above": -0.1},         # good nowhere
                                  {"path": "S21", "from": 5.75, "to": 5.85, "above": -3.0}])
        self.assertEqual([bool(l["why"]) for l in e["limits"]], [True, True, True, False])
        for why in ("no edge to follow", "2 separate parts", "nowhere good", "the limits that can be estimated, 1 of 4"):
            self.assertIn(why, text)

    @KICAD
    def test_another_part_of_the_curve_that_decides_is_noticed(self):
        """A second hump that rises above the limit only on a thick board has no edge in the nominal one."""
        import numpy as np
        import skrf
        import study_yield
        s, d = study.settings(tolerance=["height=0.02"], mesh_check=False), self.board()
        s["limits"] = study.checked_limits([{"path": "S21", "from": 5.0, "to": 5.5, "below": -20.0}])
        f = np.linspace(5, 6.6, 401)

        def net(hump):
            v = np.maximum(-100 * np.abs(f - 5.8), hump - 300 * np.abs(f - 5.2))
            return skrf.Network(f=f, s=(10 ** (v / 20)).reshape(-1, 1, 1) * np.ones((1, 2, 2)), z0=50, f_unit="ghz")
        todo = study.cases(s, d)
        for hump, said in ((-22, False), (-15, True)):
            nets = {"nominal": net(-25), "height-low": net(-28), "height-high": net(hump)}
            e = study_yield.estimate(s, d, todo, nets, {n: {} for n in nets}, {}, {n: study.margins(x, s["limits"]) for n, x in nets.items()})
            self.assertEqual("another part" in str(e["limits"][0]["why"]), said)

    @KICAD
    def test_scatter_is_left_out_and_said(self):
        d = self.board("shorted-stubs/shorted_stubs")
        text = self.go(d, tolerance=["height=0.02", "scatter=0.05"], random=3).with_suffix(".md").read_text(encoding="utf-8")
        self.assertIn("Each hole on its own is left out here", text)
        self.assertIn("With fewer than 10 solved boards", text)
        self.assertNotIn("## Yield", self.go(d, tolerance=["scatter=0.05"], random=3).with_suffix(".md").read_text(encoding="utf-8"))

    @KICAD
    def test_a_failed_limit_case_is_not_left_out_in_silence(self):
        with self.assertRaisesRegex(SystemExit, "NOT EVERY CASE"):
            self.go(self.board(), broken=["etch-low"])
        text = next((self.dir / "out").glob("report_*/report_*.md")).read_text(encoding="utf-8")
        self.assertIn("there is no value at both limits of `etch`", text)

    @KICAD
    def test_only_new_cases_are_solved_and_a_missing_one_is_told(self):
        d = self.board()
        with self.assertRaisesRegex(SystemExit, "NOT EVERY CASE was solved: 1 of 6"):
            self.go(d, broken=["etch-low"])
        self.assertEqual(len(self.calls), 6)
        self.assertIn("out of memory", next((self.dir / "out").glob("report_*/report_*.md")).read_text(encoding="utf-8"))
        self.go(d)
        self.assertEqual(self.calls, ["etch-low"])
        self.go(d, only=["height"])
        self.assertEqual(self.calls, [])
        self.go(d, tolerance=["height=0.03", "etch=0.01mm"])
        self.assertEqual(self.calls, ["height-low", "height-high"])
        with self.assertRaisesRegex(SystemExit, "nominal case failed"):
            self.go(d, broken=["nominal"], points=101)
        self.assertEqual(self.calls, ["nominal"])

    @KICAD
    def test_sonnet_projects_share_cells_and_walls_and_results_come_back(self):
        import re
        import skrf
        d = quiet(main.read, CIRCUITS / "diplexer-kband/diplexer.kicad_pcb", self.dir / "board", None, 1.9, {"walls": [0.9, 4.75, 22.9, 8.75], "cover": 1.5})
        s, said = study.settings(tolerance=["etch=0.025"], band="18:33", solver="sonnet", points=11), []
        go = lambda: study.run(options(), s, d, self.dir / "out", "test", "Sonnet", said.append)
        with mock.patch("shutil.which", return_value=None):
            self.assertIsNone(go())
            text = {n: (self.dir / "out/sonnet" / (n + ".sonx")).read_text(encoding="utf-8") for n in ("nominal", "etch-low", "etch-high")}
            corners = lambda t: [[tuple(map(float, c.split(","))) for c in re.findall(r"\(([-\d.,]+)\)", p)] for p in re.findall(r"<PlanarPolygon.*?<Points>(.*?)</Points>", t)]
            rest = lambda t: re.sub(r"<PlanarPolygon.*</PlanarPolygon>|<Date>.*?</Date>", "", t, flags=re.S)
            self.assertEqual(rest(text["nominal"]), rest(text["etch-low"]))     # box, cells, reference planes, ports' walls: all the same
            self.assertEqual(rest(text["nominal"]), rest(text["etch-high"]))
            wide = {n: max(x for x, _ in corners(t)[-1]) - min(x for x, _ in corners(t)[-1]) for n, t in text.items()}
            self.assertAlmostEqual(wide["etch-high"] - wide["nominal"], 25, 1)      # um: nothing is lost on the grid
            self.assertAlmostEqual(wide["etch-low"] - wide["nominal"], -25, 1)
            size = [len(corners(t)[-1]) for t in text.values()]
            self.assertEqual(len(set(size)), 1, size)       # no notch where a narrower line meets its port
            for i, n in enumerate(text):
                import numpy as np
                f = np.linspace(18, 33, 61)                                     # made up: two pass bands, one for each of ports 2 and 3
                made = np.zeros((61, 3, 3), complex)
                for port, middle in (1, 29), (2, 23):
                    made[:, 0, port] = made[:, port, 0] = 0.95 / np.sqrt(1 + ((f - middle) / 2) ** 6)
                nw = skrf.Network(f=f, s=made, z0=50, f_unit="ghz")
                nw.write_touchstone(n, dir=str(self.dir / "out/sonnet"))
            self.assertTrue(go().exists())
            for f in (self.dir / "out/sonnet").glob("*.key"):                   # copied from elsewhere without them: known by what is in the project
                f.unlink()
            self.assertTrue(go().exists())
            (self.dir / "out/sonnet/etch-low.key").unlink()
            (self.dir / "out/sonnet/etch-low.sonx").write_text("another project")
            self.assertIsNone(go())                                             # its result does not count

    @KICAD
    def test_the_command_lists_and_solves(self):
        env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
        call = lambda *a: subprocess.run([str(ROOT / "rfsolve"), "study", str(CIRCUITS / "line-50ohm"), "--out", str(self.dir / "o"), *a], capture_output=True, text=True, env=env, timeout=110)
        p = call("--tolerance", "height=0.1", "--list")
        self.assertIn("4 cases", p.stdout, p.stderr)
        self.assertTrue((self.dir / "o/geometry.png").exists())
        self.assertFalse((self.dir / "o/cases").exists())
        p = call()
        self.assertIn("Nothing varies", p.stderr)
        p = call("--tolerance", "height=0.1", "--quality", "fast", "--points", "21", "--band", "2:3", "--no-mesh-check")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(len(study.reports(self.dir / "o")), 1)


class Limits(unittest.TestCase):
    """A solver took 57 GB on 2026-12-30 and the whole desktop session went down with it."""

    def test_the_message_names_the_memory(self):
        """-9: the solver itself was killed. -15: a program that it had started, and systemd ended the rest."""
        for code in (-9, -15):
            with mock.patch.object(limits, "groups", return_value=True), mock.patch.object(limits.subprocess, "run", return_value=subprocess.CompletedProcess([], code, "", "")) as run:
                p = limits.run(["solver"], "12G")
            self.assertIn("MemoryMax=%d" % (12 << 30), run.call_args[0][0])
            self.assertIn("out of memory: it may take 12 GB", p.stderr)

    def test_a_solver_ends_with_its_fleet_job(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t, "cgroup")
            for text, want in (("0::/user.slice/app.slice/fleet-RF-1a2b-2026.service\n", "fleet-RF-1a2b-2026.service"), ("0::/user.slice/app.slice/terminal.service\n", None)):
                f.write_text(text)
                self.assertEqual(limits.job(f), want)
        for unit in ("fleet-x.service", None):
            with mock.patch.object(limits, "job", return_value=unit), mock.patch.object(limits, "groups", return_value=True), \
                    mock.patch.object(limits.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")) as run:
                limits.run(["solver"], "1G")
                self.assertEqual("BindsTo=fleet-x.service" in run.call_args[0][0], unit is not None)

    @unittest.skipUnless(os.environ.get("RFSOLVE_TEST_MEMORY") and limits.groups(), "set RFSOLVE_TEST_MEMORY=1: the desktop shows a notice for each program that is killed")
    def test_a_solver_that_takes_all_memory_is_stopped_alone(self):
        eat = "x = [bytearray(b'1' * 50_000_000) for _ in range(20)]"
        for code in (eat, "import subprocess, sys; subprocess.run([sys.executable, '-c', %r])" % eat):
            self.assertIn("out of memory", limits.run([sys.executable, "-c", code], "300M").stderr)

    @unittest.skipUnless(limits.groups(), "no systemd here")
    def test_threads(self):
        ok = limits.run([sys.executable, "-c", "import os; print(os.environ['OMP_NUM_THREADS'])"], "300M", 1, 3)
        self.assertEqual((ok.returncode, ok.stdout.strip()), (0, "3"))

    @unittest.skipUnless(limits.groups(), "no systemd here")
    def test_the_time_limit_stops_what_the_solver_started_too(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "alive"
            child = "import time, pathlib\nwhile True:\n    pathlib.Path(%r).write_text(str(time.time()))\n    time.sleep(0.05)" % str(f)
            p = limits.run([sys.executable, "-c", "import subprocess, sys; subprocess.run([sys.executable, '-c', %r])" % child], minutes=0.03)
            self.assertEqual(p.returncode, 124)
            self.assertIn("--minutes", p.stderr)
            time.sleep(0.3)
            last = f.read_text()
            time.sleep(0.3)
            self.assertEqual(f.read_text(), last)

    def test_sizes(self):
        self.assertEqual((limits.size("16G"), limits.size("500m")), (16 << 30, 500 << 20))
        with self.assertRaisesRegex(SystemExit, "16G"):
            limits.size("much")


if __name__ == "__main__":
    unittest.main()
