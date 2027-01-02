"""Quick tests (half a minute; of the solvers only mom25d runs, on small boards): <RFSOLVE_HOME>/main/bin/python -m unittest discover -s tests"""
import argparse
import ast
import contextlib
import io
import itertools
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import tomllib
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(os.environ.get("RFSOLVE_HOME", "~/.local/share/rfsolve")).expanduser()
CIRCUITRF = Path("~/.local/share/circuitRF/current/examples").expanduser()
LAYOUT = (HOME / "rflayout/bin/qucsrflayout").exists() and shutil.which("qucs-s")
sys.path[:0] = [str(ROOT / "core"), str(HOME / "rfsim" / "plugins")]
import ezdxf  # noqa: E402
import numpy as np  # noqa: E402
import skrf  # noqa: E402
from shapely.affinity import scale, translate  # noqa: E402
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

import cells  # noqa: E402
import design  # noqa: E402
import examples  # noqa: E402
import limits  # noqa: E402
import main  # noqa: E402
from needs import KICAD, MOM25D, QUCS, SHELL  # noqa: E402

try:
    import solverenv
except ImportError:                                            # comes with the reader of KiCad boards
    solverenv = None
import read_clay  # noqa: E402
import read_dxf  # noqa: E402
import read_genesys  # noqa: E402
from genesys_drawing import read as read_drawing  # noqa: E402
import read_sonnet  # noqa: E402
import report  # noqa: E402
import solve_circuitrf  # noqa: E402
import solve_fieldforge  # noqa: E402
import solve_hertzon  # noqa: E402
import solve_mom25d  # noqa: E402
import solve_rfsim  # noqa: E402
import truth  # noqa: E402
import vary  # noqa: E402
import netlist  # noqa: E402
from formats import drawings, geometry, records, table  # noqa: E402



MEASURED = Path(os.environ["RFSOLVE_MEASURED"]).expanduser() if os.environ.get("RFSOLVE_MEASURED") else None

def measured(test, name):
    """A file of lowpass-measured or stub-measured, which are not in the repository: read from the folder that RFSOLVE_MEASURED names, else skip."""
    if MEASURED is None or not (MEASURED / name).exists():
        test.skipTest("%s is not in the repository: set RFSOLVE_MEASURED to a folder that has it" % name)
    return MEASURED / name

class Board(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def load(self, board, ports=None):
        return main.read(Path(board), self.dir / (Path(board).stem + "_out"), ports)

    @KICAD
    def test_new_board_is_a_50_ohm_line_between_its_ports(self):
        main.cmd_new(argparse.Namespace(board=str(self.dir / "n"), er=3.66, height=0.508, tand=0.0037, z0=50.0, length=20.0))
        d = self.load(self.dir / "n.kicad_pcb")
        self.assertEqual([p["name"] for p in d.ports], ["P1", "P2"])
        self.assertAlmostEqual(abs(d.ports[1]["x"] - d.ports[0]["x"]), 20.0, 3)
        self.assertAlmostEqual(d.h, 0.508, 4)
        self.assertAlmostEqual(d.diel[0]["er"], 3.66, 4)
        self.assertAlmostEqual(design.er_eff_z0(d.ports[0]["w"], d.h, 3.66)[1], 50.0, 0)

    @KICAD
    def test_every_stored_circuit_is_complete_and_can_be_read(self):
        folders = [f.parent for f in (ROOT.parent / "circuits").glob("*/circuit.toml")]
        self.assertGreaterEqual(len(folders), 2)
        for folder in folders:
            a = argparse.Namespace(board=str(folder), band=None, reference=None, ports=None)
            main.circuit(a)
            main.band(a.band, 11)
            for f in a.reference:
                self.assertTrue(Path(f).exists(), f)
            d = self.load(a.board, a.ports)
            self.assertGreaterEqual(len(d.ports), 1, folder)

    @KICAD
    def test_a_dxf_in_metres_becomes_a_board_with_its_ports_in_order(self):
        out = self.dir / "dxf.kicad_pcb"
        main.cmd_from_dxf(argparse.Namespace(drawing=str(ROOT.parent / "circuits/diplexer-kband/source/diplexer.dxf"), out=str(out), force=False,
                                             unit=None, layer=None, port=["11.5,3.75", "16.7,0.25", "5.6,0.25"], er=3.6, height=0.254,
                                             tand=0.0015, copper=0.018))
        d = self.load(out)
        self.assertEqual(len(d.copper.geoms), 5)
        self.assertAlmostEqual(d.copper.bounds[2] - d.copper.bounds[0], 13.8, 3)
        self.assertEqual([p["d"] for p in d.ports], [(0, -1), (0, 1), (0, 1)])
        self.assertGreater(d.ports[1]["x"], d.ports[2]["x"])               # not mirrored: the high band stays on the right
        self.assertAlmostEqual(d.cu_t, 0.018, 4)

    def test_blocks_and_lines_with_a_width_in_a_dxf_are_copper(self):
        doc = ezdxf.new(units=4)
        b = doc.blocks.new("LINE")
        b.add_lwpolyline([(0, 0), (4, 0), (4, 1), (0, 1)], close=True)
        doc.modelspace().add_blockref("LINE", (0, 0))
        doc.modelspace().add_blockref("LINE", (10, 0), dxfattribs=dict(rotation=90))
        doc.modelspace().add_lwpolyline([(4, 0.5), (9.5, 0.5)], dxfattribs=dict(const_width=0.2))
        doc.saveas(self.dir / "b.dxf")
        copper, notes = read_dxf.outlines(self.dir / "b.dxf")
        self.assertAlmostEqual(copper.area, 4 + 4 + 5 * 0.2, 3)            # the thin line ends 0.5 mm inside the second block
        self.assertEqual(notes, ["3 outlines on layer 0"])

    def test_a_path_that_klayout_writes_is_copper(self):
        """It is an older POLYLINE with the width at both ends. Three stubs of a filter were lost."""
        doc = ezdxf.new("R12")                                       # it does not say its unit
        doc.modelspace().add_polyline2d([(0, 0), (0, 5)], dxfattribs=dict(default_start_width=1.1, default_end_width=1.1))
        doc.modelspace().add_polyline2d([(3, 0), (3, 5)], dxfattribs=dict(default_start_width=1.1, default_end_width=0.5))       # a taper: not understood, and told
        doc.modelspace().add_polyline2d([(6, 0), (7, 0), (7, 1), (6, 1)], close=True)
        doc.saveas(self.dir / "p.dxf")
        copper, notes = read_dxf.outlines(self.dir / "p.dxf", "mm")
        self.assertAlmostEqual(copper.area, 5.5 + 1, 6)
        self.assertIn("1 x POLYLINE", " ".join(notes))

    @KICAD
    def test_circles_on_a_layer_vias_become_vias(self):
        doc = ezdxf.new(units=4)
        doc.modelspace().add_lwpolyline([(0, 0), (10, 0), (10, 1), (0, 1)], close=True, dxfattribs=dict(layer="COPPER"))
        doc.modelspace().add_circle((9.5, 0.5), 0.15, dxfattribs=dict(layer="VIAS"))
        doc.saveas(self.dir / "v.dxf")
        with contextlib.redirect_stdout(io.StringIO()):
            main.cmd_from_dxf(types.SimpleNamespace(drawing=str(self.dir / "v.dxf"), out=str(self.dir / "v.kicad_pcb"), force=True, unit=None, layer=None, port=["0,0.5"], er=3.66, height=0.508, tand=0.0037, copper=0.035))
        d = self.load(self.dir / "v.kicad_pcb")
        self.assertEqual([v["drill"] for v in d.vias], [0.3])
        self.assertAlmostEqual(abs(d.vias[0]["x"] - d.ports[0]["x"]), 9.5, 3)
        self.assertEqual(read_dxf.vias(self.dir / "v.dxf", None, ["COPPER"]), [])                # only what was asked for

    def test_which_gerber_file_is_which(self):
        sys.path.insert(0, str(ROOT / "extra"))
        import gerber_to_dxf
        gerber, drill = "%FSLAX46Y46*%\n", "M48\nMETRIC\n"
        for name, text, want in (("a.GTL", gerber, 1), ("a.gbl", gerber, 1000), ("b-F_Cu.gbr", gerber, 1), ("b-In2_Cu.gbr", gerber, 3), ("c.G1", gerber, 2), ("a.gto", gerber, None), ("a.top", "a readme", None), ("LAYER1.gbr", gerber, None),
                                 ("x.gbr", "%TF.FileFunction,Copper,L1,Top*%\n" + gerber, 1), ("wrong.gtl", "G04 #@! TF.FileFunction,Copper,L4,Bot*\n" + gerber, 1000), ("m.gtl", "%TF.FileFunction,Soldermask,Top*%\n" + gerber, None),
                                 ("a.txt", drill, "drill"), ("a-NPTH.drl", drill, "npth"), ("h.drl", "M48\n; #@! TF.FileFunction,NonPlated,1,2,NPTH\n", "npth")):
            (self.dir / name).write_text(text)
            self.assertEqual(gerber_to_dxf.kind(str(self.dir / name)), want, name)

    @KICAD
    def test_a_ring_with_a_via_on_two_dielectrics_survives_kicad(self):
        ring = box(0, 0, 20, 10).difference(box(2, 2, 18, 8)).union(box(-5, 4.5, 0, 5.5))
        out = self.dir / "ring.kicad_pcb"
        main.draw_board(ring, [(-5, 5, 1)], [(19, 5, 0.3)], [(0.1, 3.0, 0.001), (0.4, 9.8, 0.002)], 0.018, out)
        d = self.load(out)
        self.assertAlmostEqual(d.copper.area, ring.area, 2)
        self.assertEqual(len(d.copper.geoms[0].interiors), 1)
        self.assertEqual([(round(l["t"], 4), l["er"], l["tand"]) for l in d.diel], [(0.1, 3.0, 0.001), (0.4, 9.8, 0.002)])
        self.assertEqual(len(d.vias), 1)
        self.assertLess(d.ground_open, 0.002)                              # KiCad kept the plane connected to the via

    @unittest.skipUnless((CIRCUITRF / "Planar Filters").exists(), "circuitRF is not installed")
    def test_a_circuitrf_cell_becomes_a_board_and_is_not_changed(self):
        cell = CIRCUITRF / "Planar Filters/Interdigital"
        before = sorted((str(f), f.stat().st_mtime) for f in cell.parent.rglob("*"))
        m = read_clay.load(cell)
        self.assertEqual(sorted((str(f), f.stat().st_mtime) for f in cell.parent.rglob("*")), before)
        self.assertEqual((m["name"], len(m["ports"]), len(m["vias"]), len(m["copper"].geoms)), ("Interdigital", 2, 5, 5))
        self.assertEqual(m["diel"], [(0.508, 3.66, 0.0037)])
        out = self.dir / "Interdigital_results" / "Interdigital.kicad_pcb"
        main.cmd_from_circuitrf(argparse.Namespace(layout=cell, out=str(out), force=False))
        self.assertEqual(main.results_folder(out, argparse.Namespace(box=False)), out.parent)
        d = self.load(out)
        self.assertEqual((len(d.vias), [p["d"] for p in d.ports], d.warnings), (5, [(1, 0), (-1, 0)], []))

    def test_curves_are_found_and_mitred_corners_are_not(self):
        ring = Point(0, 0).buffer(5).difference(Point(0, 0).buffer(4.5)).union(box(-12, -0.5, -4.8, 0.5))
        self.assertAlmostEqual(design.curve_width(ring), 0.5, 1)
        self.assertAlmostEqual(design.curve_width(LineString([(0, 0), (9, 5)]).buffer(0.3, cap_style="flat")), 0.6, 2)
        corner = Polygon([(0, 0), (10, 0), (11, 1), (11, 9), (10, 9), (10, 1), (0, 1)])
        self.assertIsNone(design.curve_width(corner))
        self.assertIsNone(design.curve_width(box(0, 0, 9, 1)))

    def test_values_of_parts_with_units_and_variables(self):
        v = dict(Cs="1.5 pF", A="2", K="10^(6/20)", Rsh="50*(K+1)/(K-1)", loop="loop")
        for text, want in (("100 Ohm", 100), ("4.7 kOhm", 4700), ("6 p", 6e-12), ("Cs", 1.5e-12), ("Cs pF", 1.5e-12), ("A pF", 2e-12),
                           ("2*Cs+1pF", 4e-12), ("Rsh Ohm", 150.476), ("0 Ohm", 0)):
            self.assertAlmostEqual(read_clay.value(text, v)[0] / (want or 1), 1 if want else 0, 5, text)
        for text in ("", "loop", "unknown*2", "3 mm", "1/0", "__import__('os')"):
            self.assertIsNone(read_clay.value(text, v), text)

    @unittest.skipUnless((CIRCUITRF / "Planar Filters").exists(), "circuitRF is not installed")
    def test_parts_of_a_circuitrf_layout_bridge_their_gaps(self):
        out = self.dir / "lc.kicad_pcb"
        main.cmd_from_circuitrf(argparse.Namespace(layout=CIRCUITRF / "Planar Filters/Lumped LC", out=str(out), force=False))
        d = self.load(out)
        got = {e["ref"]: e for e in d.model["lumped_elements"]}
        self.assertEqual({k: (e["type"], round(e["value"] * 1e12, 3), e["package"], e["ny"]) for k, e in got.items()},
                         dict(L1=("L", 3979, "0402", "x"), L2=("L", 3979, "0402", "x"), C1=("C", 3.183, "0402", "y")))
        for e in got.values():                                             # copper on both sides, none between the pads
            gap = box(*e["start"][:2], *e["stop"][:2])
            self.assertLess(d.copper.intersection(gap).area, 0.01 * gap.area)
            self.assertTrue(all(d.copper.distance(Point(p)) < 1e-3 for p in e["pads"]), e["ref"])
        m, _ = solve_rfsim.model(d, np.array([1e9, 3e9]), "openems", "coarse", solverenv)   # its pads are drawn smaller: the parts must still reach them
        metal = solve_rfsim.unary_union([Polygon(q) for q in m["polygons"][d.signal]])
        for e in m["lumped_elements"]:
            gap = box(*e["start"][:2], *e["stop"][:2])
            i = "xy".index(e["ny"])
            for end in (e["start"], e["stop"]):
                mid = [(u + v) / 2 for u, v in zip(e["start"][:2], e["stop"][:2])]
                mid[i] = end[i]
                self.assertLess(metal.distance(Point(mid)), 2e-6, e["ref"])
            self.assertLess(metal.intersection(gap).area, 0.01 * gap.area)
        s, _ = solve_mom25d.solve(d, np.array([1e9, 3e9]), None, "fast")    # the drawing has gaps of 16 and 33 um at two pads: open. The grid closed them until 2026-12-29
        self.assertLess(abs(s[0, 1, 0]), 0.01)
        self.assertEqual([g[:8] for g in d.model["gaps"]], ["L1 pad 1", "L2 pad 1"])
        with self.assertRaisesRegex(SystemExit, "(?s)L1 pad 1.*0.0164 mm.*L2 pad 1.*0.0328 mm.*--close-gaps"):
            main.gaps.stop(d, False)
        main.gaps.stop(d, True)
        drawn, d = d, main.read(out, self.dir / "closed", None, close=0.05)
        main.gaps.stop(d, False)
        self.assertEqual((len(d.copper.geoms), len(d.model["closed_gaps"]), "gaps" in d.model), (4, 2, False))
        self.assertLess(d.copper.difference(drawn.copper).area, 0.05 * 1.1)                                    # two narrow strips, and nothing else moved
        self.assertLess(drawn.copper.difference(d.copper).area, 1e-4)
        s, _ = solve_mom25d.solve(d, np.array([1e9, 3e9]), None, "fast")
        self.assertGreater(abs(s[0, 1, 0]), 0.9)
        self.assertLess(abs(s[1, 1, 0]), 0.2)
        with self.assertRaisesRegex(SystemExit, "R/L/C parts"):
            main.one("fieldforge", self.dir / "lc_out/board.json", self.dir / "skipped", np.array([1e9, 3e9]), "fast")
        d = main.read(out, self.dir / "copper_only", None, parts=False)
        self.assertEqual(d.parts, [])

    @KICAD
    def test_port_lines_reach_the_walls_of_the_box(self):
        a = argparse.Namespace(board=str(ROOT.parent / "circuits/diplexer-kband"), band=None, reference=None, ports=None, box=True)
        main.circuit(a)
        d = main.read(Path(a.board), self.dir / "box_out", None, a.roughness, a.metal)
        copper, ends = solve_mom25d.reach_walls(d)
        self.assertEqual([round(e[2], 3) for e in ends], [0.25, 0.25, 0.25])
        x0, y0, x1, y1 = d.box["walls"]
        self.assertAlmostEqual(copper.bounds[1], y0, 3)
        self.assertAlmostEqual(copper.bounds[3], y1, 3)
        self.assertEqual(len(copper.geoms), 5)

    @KICAD
    def test_etching_gives_no_grid_line_more_or_less(self):
        """Two things moved band edges by up to 0.2 GHz: a corner left in a straight edge, where the port line goes on to the wall, had a line at some etch values only;
        and at the slanted corners of the strips single cells were copper at one value and not at the next (fine mesh)."""
        import study
        a = argparse.Namespace(board=str(ROOT.parent / "circuits/diplexer-kband"), band=None, reference=None, ports=None, box=True)
        main.circuit(a)
        d, f = main.read(Path(a.board), self.dir / "etch_out", None, a.roughness, a.metal), np.array([18e9, 33e9])
        copper = {"normal": [], "fine": []}
        for sign, quality in ((-1, "normal"), (1, "normal"), (-1, "fine"), (1, "fine")):
            size = set()
            for etch in (0.00625, 0.0125, 0.01875, 0.025):
                e = study.prepared(study.changed(d.model, {"etch": sign * etch}, d, etching=True))
                mesh = solve_mom25d.etched(e, solve_mom25d.layout(e, f, quality)[0], f, quality)
                size.add((len(mesh.xg), len(mesh.yg), len(mesh.tris)))
                copper[quality].append(mesh.area.sum() / solve_mom25d.reach_walls(e)[0].area * 1e6)
            self.assertEqual(len(size), 1, size)
        for c in copper.values():                                           # it is still the copper of its own etch value. mom25d draws it 4 to 8 % larger, its edge correction
            self.assertLess(max(c) - min(c), 0.015)

    @KICAD
    def test_a_port_that_a_wall_shorts_is_refused(self):
        def line(gap, side=0):                                              # a line along x or y, with the walls `gap` mm behind its ports
            turn = (lambda *b: b) if not side else (lambda x0, y0, x1, y1: (y0, x0, y1, x1))
            ports = [(0, 0), (6, 0)] if not side else [(0, 0), (0, 6)]
            return design.of_layout(records.Layout("x", [records.Signal(box(*turn(0, -0.55, 6, 0.55)), 0.035, [records.Dielectric(0.5, 3.66, 0.004)])],
                                                   [records.Port(*p, 1.1) for p in ports], box=records.Box(turn(-1, -3, 6 + gap, 3), 3.0)))
        for side in (0, 1):
            self.assertEqual(design.shorted_port(line(0.25, side)), "")
            self.assertRegex(design.shorted_port(line(0.2, side)), "0.2 mm behind port P2, closer than half the board height .0.25 mm")
        d = line(0.3)
        self.assertRegex(design.shorted_port(d, (-1, -3, 6, 3)), "is 0 mm behind port P2")       # moved there by a grid
        self.assertEqual(design.shorted_port(d, cell=0.6), "")
        self.assertIn("closer than half a cell of its grid (0.35 mm)", design.shorted_port(d, cell=0.7))
        d.box = None
        self.assertEqual(design.shorted_port(d), "")
        with self.assertRaisesRegex(SystemExit, "skipped: on the grid of Fieldforge .* behind port P2, closer than half the board height"):
            solve_fieldforge.solve(line(0.26), np.array([1e9, 2e9]), self.dir, "fast")
        near = self.dir / "near"                                            # a circuit whose walls are 0.01 mm behind its ports
        shutil.copytree(ROOT.parent / "circuits/open-stub", near, ignore=shutil.ignore_patterns("*.lck", "*results*"))
        ports = main.read(near / "open_stub.kicad_pcb", self.dir / "walls", None).ports
        x = [p["x"] for p in ports]
        (near / "circuit.toml").write_text((near / "circuit.toml").read_text() + "\n[box]\nwalls = [%r, %r, %r, %r]\ncover = 5\n" % (min(x) - 0.01, ports[0]["y"] - 30, max(x) + 0.01, ports[0]["y"] + 30))
        for name, refused in ((near, True), (ROOT.parent / "circuits/diplexer-kband", False)):
            a = argparse.Namespace(board=str(name), band=None, reference=None, ports=None, box=True)
            main.circuit(a)
            out = self.dir / ("walls_" + name.name)
            d = main.read(Path(a.board), out, None, a.roughness, a.metal)
            self.assertEqual(bool(design.shorted_port(d)), refused, name)
            for solver in ("fieldforge", "hertzon-fem") if refused else ():
                with self.assertRaisesRegex(SystemExit, "^skipped: a wall of the metal box is 0.01 mm behind port"):
                    main.one(solver, out / "board.json", out, np.array([5e9, 6e9]), "normal")

    def test_gaps_in_a_curve_read_from_a_plot(self):
        f = self.dir / "c.csv"
        f.write_text("# note\nGHz,S21 dB\n1,-1\n2,\n3,-3\n4,-48\n5,\n")
        r = report.read_csv(f, 2)
        self.assertTrue(np.allclose(report.db(r["s"][:, 1, 0]), [-1, -2, -3, -48, -80]))

    def test_the_emerge_runner_fits_version_2_and_3(self):
        import emerge_ports
        class Two:
            def __init__(self, face, number, modetype=None, mixed_materials=False):
                self.port_number, self.mixed = number, mixed_materials
        class Three:
            def __init__(self, face, number, modetype=None, target_neff=None):
                self.port_number, self.target_neff = number, target_neff
        runner = types.SimpleNamespace(_mode_search="of RFsim")
        emerge_ports.for_emerge_3(runner, Two)
        self.assertEqual((runner._mode_search, Two(0, 1, mixed_materials=True).mixed), ("of RFsim", True))
        emerge_ports.for_emerge_3(runner, Three)
        ports = [Three(0, n, modetype="TEM", mixed_materials=True) for n in (1, 2)]
        runner._mode_search(types.SimpleNamespace(bc=types.SimpleNamespace(oftype=lambda c: ports)), {1: 1.8})
        self.assertEqual([p.target_neff for p in ports], [1.8, None])
        # EMerge 3.1 at 3.25 GHz twice, but for rounding: the slope between the two is noise, and the mode was lost
        k = lambda ghz: 2e9 * np.pi * ghz / 299792458
        port = types.SimpleNamespace(_ermur=3.8, _tracks=[{k(3.25): (3.395 * k(3.25) ** 2 * (1 + 1e-12), 0), k(3.25) * (1 + 2e-16): (3.395 * k(3.25) ** 2, 0)}])
        self.assertAlmostEqual(emerge_ports.predicted(port, k(2.975))[0] / k(2.975) ** 2, 3.32, delta=0.03)
        port._tracks[0][k(3.525)] = 3.41 * k(3.525) ** 2, 0
        self.assertAlmostEqual(emerge_ports.predicted(port, k(3.8))[0] / k(3.8) ** 2, 3.42, delta=0.01)
        port.port_number, port.available_modes = 1, {k(6): [types.SimpleNamespace(k0=k(6))]}
        sim = types.SimpleNamespace(bc=types.SimpleNamespace(boundary_conditions=[object(), port]))
        self.assertEqual(emerge_ports.own_modes(lambda _, frequency_groups: frequency_groups)(sim), 4)
        port.available_modes[k(0.5)] = [types.SimpleNamespace(k0=k(3.25))]
        with self.assertRaisesRegex(SystemExit, "port 1 at 3.25 GHz for 0.5 GHz"):
            emerge_ports.own_modes(lambda *_, **__: "data")(sim)
        class Field:
            def _farfield(self, theta, phi, faces, **_):
                return "E", "H", theta.size
            def farfield_3d(self, *_, **__):
                return types.SimpleNamespace(_E=np.zeros((3, 37, 73)))
        emerge_ports.old_far_field(Field)
        self.assertEqual((Field().farfield(np.zeros(5), np.zeros(5), None), Field().farfield_3d(None)._E.shape), (("E", "H", 5), (3, 73, 37)))

    def test_faces_of_emerge_ports_do_not_lie_over_each_other(self):
        """The two outputs of a Wilkinson divider are 4 mm apart, and RFsim makes each face 11 mm wide."""
        import emerge_ports
        wide = lambda p, *_: ((p["x"], p["y"] - 5.6, 0, p["x"] + 1, p["y"] + 5.6, 6), ((p["x"], p["y"] - 5.6, 0), (0.0, 11.2, 0.0), (0.0, 0.0, 6)))
        ports = [dict(number=n, x=x, y=y, direction=[d, 0]) for n, x, y, d in ((1, 0, 2, 1), (2, 30, 0, -1), (3, 30, 4, -1))]
        (_, (o1, u1, _)), (v2, (o2, u2, _)), (v3, (o3, u3, _)) = (emerge_ports.with_ports_apart(wide, ports)(p) for p in ports)
        self.assertAlmostEqual(o1[1], -3.6)
        self.assertAlmostEqual(u1[1], 11.2)                                 # far from the others: as RFsim has it
        self.assertAlmostEqual(o2[1], -5.6)
        self.assertAlmostEqual(o2[1] + u2[1], 1.8)
        self.assertAlmostEqual(o3[1], 2.2)
        self.assertAlmostEqual(o3[1] + u3[1], 9.6)
        self.assertLess(v2[4], v3[1])
        self.assertEqual(emerge_ports.with_ports_apart(lambda p, *_: "it has no track", ports)(ports[1]), "it has no track")

    @KICAD
    def test_emerge_gets_no_copper_edges_of_some_nanometres(self):
        """The rounded port lines of the divider made steps of 5 nm, and gmsh said: Could not create line."""
        for name in ("wilkinson", "attenuator-10db", "open-stub"):
            d = self.load(next((ROOT.parent / "circuits" / name).glob("*.kicad_pcb")))
            m, _ = solve_rfsim.model(d, np.array([1e9, 3e9]), "emerge", "coarse", solverenv)
            shortest = min(float(np.hypot(p[0] - q[0], p[1] - q[1])) for r in m["polygons"][d.signal] for p, q in zip(r, r[1:] + r[:1]))
            self.assertGreater(shortest, 0.01, name)

    def test_every_copper_edge_has_its_mesh_line(self):
        """openEMS: a line 3 nm beside the edge of the copper made eps_eff 3.24 of 2.9."""
        got = cells.on_edges([0, 1.000003, 1.5, 2.01, 2.6, 4], {1.0, 2.0, 2.05}, 0.15)
        self.assertEqual(got, [0, 1.0, 1.5, 2.0, 2.05, 2.6, 4])             # exact, and also where two edges are close
        self.assertEqual(cells.on_edges([0, 1, 2], [], 0.1), [0, 1, 2])

    def test_mesh_cells_grow_slowly(self):
        """openEMS: a cell of 4 mm beside one of 0.3 mm made 21 ohm of a 50 ohm line."""
        absorber = list(np.arange(9) * 4.6)
        lines = [v - 36.8 - 4 for v in absorber] + [0, .17, .34, .67, 1.0, 1.17, 1.34] + [v + 5.3 for v in absorber]
        out = cells.graded(lines)
        self.assertGreater(cells.jump(lines), 20)
        self.assertLess(cells.jump(out[4:-4]), 5)
        inner = np.diff(out)[9:-9]
        self.assertLessEqual(np.maximum(inner[1:] / inner[:-1], inner[:-1] / inner[1:]).max(), 2.001)
        self.assertTrue(all(np.abs(out - v).min() < 1e-9 for v in lines))      # no line moved
        self.assertGreaterEqual(np.diff(out).min(), np.diff(lines).min() - 1e-9)      # so the time step is the same
        self.assertTrue(np.allclose(np.diff(out)[[*range(8), *range(-8, 0)]], 4.6))      # the absorbers
        self.assertLess(len(out), len(lines) + 12)
        even = np.arange(30) * 0.5
        self.assertTrue(np.array_equal(cells.graded(even), even))

    @unittest.skipUnless(LAYOUT, "Qucs-S or Qucs-RFlayout is not installed")
    def test_schematics_become_one_piece_of_copper(self):
        for name in ("lowpass-measured/lpf", "stub-measured/stub"):
            sch = measured(self, name + ".sch")
            out = self.dir / (Path(name).name + ".kicad_pcb")
            main.cmd_from_qucs(argparse.Namespace(schematic=str(sch), out=str(out), force=True))
            self.assertFalse(sch.with_suffix(".net").exists())      # it would hold private paths
            d = self.load(out)
            self.assertEqual((len(d.ports), len(d.copper.geoms)), (2, 1), name)

    STUB = (ROOT.parent / "circuits/open-stub/open_stub.sch").read_text()
    OPEN = re.search(r"  <MOPEN MS4 .*\n", STUB)[0]

    @QUCS
    def test_lines_joined_by_name_are_joined_on_the_board(self):
        """Our own schematics from a .rfnet join by name. Until 2026-12-29 their lines lay apart on the board, and it was called exact."""
        line = lambda n, a, b, mm: {"name": n, "kind": "microstrip", "nets": [a, b], "values": {"W": 1.1e-3, "L": mm / 1e3}}
        port = lambda n, a: {"name": "P%d" % n, "kind": "port", "number": n, "nets": [a], "values": {"R": 50}}
        bend = lambda n, a, b: {"name": n, "kind": "bend", "nets": [a, b], "values": {"W": 1.1e-3}}
        pair = [port(1, "a"), line("TL1", "a", "b", 6), {"name": "CL1", "kind": "coupled-lines", "nets": ["b", "o1", "c", "o2"], "values": {"W": 1.1e-3, "L": 7.6e-3, "S": 0.2e-3}},
                line("TL2", "c", "d", 6), port(2, "d")]
        curl = [port(1, "a"), line("TL1", "a", "b", 10), bend("B1", "b", "c"), line("TL2", "c", "d", 4), bend("B2", "d", "e"), line("TL3", "e", "f", 4), bend("B3", "f", "g"), line("TL4", "g", "h", 10), port(2, "h")]
        for name, parts in (("pair", pair), ("curl", curl)):
            f = self.dir / (name + ".rfnet")
            f.write_text(json.dumps({"rfnet": 1, "name": name, "band": [1e9, 6e9], "board": {"dielectrics": [{"height": 5.08e-4, "er": 3.66, "tand": 0.0037}], "copper": 35e-6}, "parts": parts}))
            (self.dir / name).mkdir()
            sch = drawings.write(netlist.read(f), "qucs", self.dir / name)[0][0]
            self.assertIn('"net_b"', sch.read_text())
            args = argparse.Namespace(schematic=str(sch), out=str(self.dir / (name + ".kicad_pcb")), force=True)
            if name == "curl":                                              # its symbols all lie the same way: Qucs-RFlayout draws no bend, and lines over each other
                with self.assertRaisesRegex(SystemExit, "(?s)lie over each other|belong together.*Turn the symbols"):
                    main.cmd_from_qucs(args)
                self.assertFalse(Path(args.out).exists())
                continue
            main.cmd_from_qucs(args)
            d = self.load(Path(args.out))
            self.assertEqual(len(d.copper.geoms), 2)
            self.assertAlmostEqual(d.copper.bounds[2] - d.copper.bounds[0], 6 + 7.6 + 6, 2)
            self.assertAlmostEqual(d.copper.area, 2 * 1.1 * 13.6, 1)

    def from_qucs(self, name, *changes):
        text = self.STUB
        for old, new in changes:
            self.assertEqual(text.count(old), 1, old)
            text = text.replace(old, new)
        sch = self.dir / (name + ".sch")
        sch.write_text(text)
        main.cmd_from_qucs(argparse.Namespace(schematic=str(sch), out=None, force=True))
        return self.load(sch.with_suffix(".kicad_pcb"))

    @unittest.skipUnless(LAYOUT, "Qucs-S or Qucs-RFlayout is not installed")
    def test_a_stub_shorted_in_the_schematic_is_shorted_on_the_board(self):
        d = self.from_qucs("short", (self.OPEN, '  <MVIA MS4 1 270 100 20 0 0 0 "Subst1" 0 "0.6 mm" 1 "26.85" 0>\n'), ("<250 130 250 150 ", "<250 100 250 150 "))
        self.assertEqual((len(d.ports), len(d.vias), len(d.copper.geoms)), (2, 1, 1))
        self.assertAlmostEqual(abs(d.vias[0]["y"] - d.ports[0]["y"]), 3.062 / 2 + 16.136, 2)     # at the end of the stub

    @unittest.skipUnless(LAYOUT, "Qucs-S or Qucs-RFlayout is not installed")
    def test_a_schematic_that_the_board_cannot_hold_is_refused_and_the_old_board_stays(self):
        port = '  <Pac P2 1 460 330 18 -26 0 1 "2" 1 '
        resistor = '  <R R1 1 250 100 15 -26 0 1 "50 Ohm" 1 "26.85" 0 "0.0" 0 "0.0" 0 "26.85" 0 "US" 0>\n  <GND * 1 250 70 0 0 0 2>\n'
        for name, change, why in (("part", (self.OPEN, resistor), r"R1 \(R\)"), ("gap", (port, port.replace('"2"', '"3"')), "without gaps, not 1, 3")):
            board = self.dir / (name + ".kicad_pcb")
            board.write_text("mine")
            with self.assertRaisesRegex(SystemExit, why):
                self.from_qucs(name, change)
            self.assertEqual(board.read_text(), "mine")

    @unittest.skipUnless(LAYOUT, "Qucs-S or Qucs-RFlayout is not installed")
    def test_a_wider_line_at_coupled_lines_keeps_out_of_their_gap(self):
        text = (ROOT.parent / "circuits/coupled-line-filter/coupled_line_filter.sch").read_text()

        def board(name, *changes):
            t = text
            for old, new in changes:
                t = t.replace(old, new)
            (self.dir / (name + ".sch")).write_text(t)
            main.cmd_from_qucs(argparse.Namespace(schematic=str(self.dir / (name + ".sch")), out=None, force=True))
            return self.load(self.dir / (name + ".kicad_pcb"))
        near = lambda d: min(a.distance(b) for a, b in itertools.combinations(d.copper.geoms, 2))
        d = board("wide")
        self.assertEqual(len(d.copper.geoms), 5)
        self.assertAlmostEqual(near(d), 0.1278, 3)                          # centred steps: 0.026 and 0.039
        stored = self.load(ROOT.parent / "circuits/coupled-line-filter/coupled_line_filter.kicad_pcb")
        self.assertLess(stored.copper.symmetric_difference(d.copper).area, 1e-3)
        self.assertEqual([p["w"] for p in d.ports], [p["w"] for p in stored.ports])
        d = board("narrow", ("1.112 mm", "0.5 mm"))                         # a narrower line is centred on the coupled one, as before
        first = min(d.copper.geoms, key=lambda g: g.bounds[0])
        x0, y0, x1, y1 = first.bounds
        self.assertAlmostEqual(abs(next(p["y"] for p in d.ports if p["name"] == "P1") - (y0 + y1) / 2), 0, 3)
        self.assertAlmostEqual(near(d), 0.1278, 3)

    def test_the_inductance_of_a_step_agrees_with_mode_matching(self):
        import microstrip
        for narrow, u, expect in ((1, .02, 415.05), (1, .95, 1102.79), (2, .5, 180.63), (2, .95, 409.60), (3, .8, 56.11), (3, .95, 77.51)):      # our mode matching, pH
            l = 8 / u                                                           # 4 mm wide, common edge, one dielectric 0.508 mm high; u: 2 widths / wavelength
            got = microstrip.step_of_guides(4, narrow, l, l, 376.73 * 0.508 / 4, 299792458.0 / l * 1e3, True) * 1e12
            self.assertAlmostEqual(got / expect, 1, delta=0.01)

    def test_a_common_edge_adds_inductance_to_a_step(self):
        import microstrip
        more = lambda a, b: (microstrip.step_inductance(a, b, 0.508, 3.66, True) - microstrip.step_inductance(a, b, 0.508, 3.66, False)) * 1e12
        self.assertAlmostEqual(more(3.0, 1.112), 73, delta=2)                   # mom25d: 57 to 58 at 1 GHz
        self.assertAlmostEqual(more(1.112, 3.0), more(3.0, 1.112), 9)

    @unittest.skipUnless(LAYOUT, "Qucs-S or Qucs-RFlayout is not installed")
    def test_the_inductor_of_a_common_edge_is_no_part_of_the_board(self):
        text = (ROOT.parent / "circuits/impedance-step/impedance_step.sch").read_text()
        step = re.search(r'<MSTEP (\w+) 1 (\d+) (\d+) ', text)
        x, y = int(step[2]), int(step[3])
        moved = text.replace(step[0], "<MSTEP %s 1 %d %d " % (step[1], x, y - 200), 1)        # the step goes up, the inductor stands in its wires
        wires = '<Wires>\n  <%d %d %d %d "" 0 0 0 "">\n  <%d %d %d %d "" 0 0 0 "">\n' % (x - 30, y, x - 30, y - 200, x + 30, y - 200, x + 30, y - 100)
        wires += '  <%d %d %d %d "" 0 0 0 "">\n' % (x + 30, y - 40, x + 30, y)
        moved = moved.replace("<Wires>\n", wires, 1).replace("<Components>\n", '<Components>\n  <L %s_common_edge 1 %d %d 15 -26 0 1 "7e-11" 1 "" 0>\n' % (step[1], x + 30, y - 70), 1)
        boards = []
        for name, t in (("plain", text), ("edge", moved)):
            (self.dir / (name + ".sch")).write_text(t)
            main.cmd_from_qucs(argparse.Namespace(schematic=str(self.dir / (name + ".sch")), out=None, force=True))
            boards.append(self.load(self.dir / (name + ".kicad_pcb")).copper)
        self.assertAlmostEqual(boards[0].area, boards[1].area, 3)
        self.assertEqual([len(getattr(b, "geoms", [b])) for b in boards], [1, 1])

    @unittest.skipUnless(LAYOUT, "Qucs-S or Qucs-RFlayout is not installed")
    def test_a_step_between_plain_lines_stays_centred(self):
        main.cmd_from_qucs(argparse.Namespace(schematic=str(ROOT.parent / "circuits/impedance-step/impedance_step.sch"), out=str(self.dir / "i.kicad_pcb"), force=True))
        d = self.load(self.dir / "i.kicad_pcb")
        self.assertAlmostEqual(d.ports[0]["y"], (d.copper.bounds[1] + d.copper.bounds[3]) / 2, 3)

    @unittest.skipUnless(LAYOUT, "Qucs-S or Qucs-RFlayout is not installed")
    def test_sizes_in_mil_are_drawn_and_a_line_of_another_size_is_refused(self):
        d = self.from_qucs("mil", ('"3.062 mm" 1 "16.136 mm" 1', '"3.062 mm" 1 "400 mil" 1'))
        self.assertAlmostEqual(d.copper.bounds[3] - d.copper.bounds[1], 3.062 + 10.16, 2)
        with tempfile.TemporaryDirectory() as t:                           # a layout program that draws a line without width
            fake = Path(t) / "layout"
            fake.write_text('#!/bin/sh\n%s "$@"\nfor f; do last=$f; done\nsed -i "s/1\\.531/0.000/g" "$last"/*.kicad_pcb\n' % (HOME / "rflayout/bin/qucsrflayout"))
            fake.chmod(0o755)
            with self.assertRaisesRegex(SystemExit, "drew MS. with .* but the schematic says"):
                main.system_python("from_qucs.py", ROOT.parent / "circuits/open-stub/open_stub.sch", Path(t) / "o.kicad_pcb", fake)
            self.assertFalse((Path(t) / "o.kicad_pcb").exists())

    def test_loose_lines_of_a_dxf_are_joined_and_a_loop_inside_another_is_a_hole(self):
        def drawing(order, name):
            doc = ezdxf.new(units=4)
            loop = lambda *c: list(zip(c, [*c[1:], c[0]]))
            lines = loop((0, 0), (10, 0), (10, 6), (0, 6)) + loop((2, 2), (4, 2), (4, 4), (2, 4))
            for a, b in order(lines):
                doc.modelspace().add_line(a, b)
            doc.modelspace().add_line((20, 0), (25, 0))                    # belongs to nothing
            doc.modelspace().add_circle((8, 3), 0.2)
            doc.saveas(self.dir / name)
            return read_dxf.outlines(self.dir / name)
        mixed = lambda s: [(b, a) if k % 3 else (a, b) for k, (a, b) in enumerate(s[::2] + s[1::2])]
        for order, name in ((list, "in_order.dxf"), (mixed, "mixed.dxf")):
            copper, notes = drawing(order, name)
            self.assertAlmostEqual(copper.area, 60 - 4, 3, name)
            text = "\n".join(notes)
            self.assertIn("1 outlines lie inside another one: they are holes", text)
            self.assertIn("NOT used: 1 x LINE or ARC", text)
            self.assertIn("1 circles lie inside the copper", text)         # a via that a DXF cannot name

    @unittest.skipUnless(shutil.which("kicad-cli"), "KiCad is not installed")
    def test_a_dxf_that_kicad_wrote_is_read_back_the_same(self):
        for name in examples.EXAMPLES:
            d, board = examples.master(name)
            f = self.dir / (name + ".dxf")
            subprocess.run(["kicad-cli", "pcb", "export", "dxf", board, "-l", "F.Cu", "--output-units", "mm", "--mode-single", "-o", f], capture_output=True, check=True,
                           env={k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")})
            self.assertEqual(examples.check(name, "DXF", f)[1], [], name)

    @KICAD
    def test_the_files_that_other_programs_saved_are_read_back_the_same(self):
        seen = 0
        for name in examples.EXAMPLES:
            for kind in examples.FILES:
                f = ROOT.parent / "circuits" / name / "native" / examples.FILES[kind]
                with self.subTest("%s %s" % (name, kind)):
                    if not f.exists():
                        continue
                    seen += 1
                    if kind == "circuitRF" and not shutil.which("circuitrf") or kind == "Genesys" and not (shutil.which("circuitrf") and shutil.which("qucs-s")):
                        self.skipTest("the program is not here")
                    self.assertEqual(examples.check(name, kind, f)[1], [])
        self.assertEqual(seen, 9)

    @KICAD
    def test_the_comparison_of_examples_sees_each_kind_of_mistake(self):
        d, _ = examples.master("format-test")
        ports, vias = [(p["x"], p["y"], p["w"]) for p in d.ports], [(v["x"], v["y"], v["drill"]) for v in d.vias]
        diel = [(l["t"], l["er"], l["tand"]) for l in d.diel]
        look = lambda c=d.copper, p=ports, v=vias, l=diel: " / ".join(examples.compare(d, c, p, v, l)[1])
        self.assertEqual(look(), "")
        self.assertEqual(look(translate(d.copper, 3, 4), [(x + 3, y + 4, w) for x, y, w in ports], [(x + 3, y + 4, q) for x, y, q in vias]), "")      # only moved
        for sign in ((-1, 1), (1, -1)):
            self.assertIn("edges differ", look(scale(d.copper, *sign)))
        self.assertIn("edges differ", look(scale(d.copper, 1.001, 1.001)))
        self.assertIn("port P1", look(p=ports[::-1]))
        self.assertIn("1 ports instead of 2", look(p=ports[:1]))
        self.assertIn("0 vias instead of 1", look(v=[]))
        self.assertIn("dielectric", look(l=[(diel[0][0], 3.48, diel[0][2])]))

    @KICAD
    def test_each_board_is_the_same_as_its_origin_file_and_its_schematic(self):
        every, kinds = truth.circuits(), set()
        for name, c in every.items():
            for question, state, text, wrong in truth.check(name, c):
                with self.subTest("%s %s" % (name, question)):
                    if state == "skipped":
                        self.skipTest(text)
                    self.assertEqual(wrong, [])
                    kinds |= truth.origin_formats(name, c)
        self.assertLessEqual({"DXF"}, kinds)      # the Qucs-S boards are not in the repository any more: see circuits/README.md

    @KICAD
    def test_the_check_of_an_origin_file_sees_mistakes(self):
        c, folder = truth.circuits(), ROOT.parent / "circuits"
        self.assertIn("edges differ", str(truth.same_copper("lowpass-sheen", c["lowpass-sheen"], folder / "diplexer-kband/source/diplexer.dxf", 0.001)))
        a, b = box(0, 0, 10, 1), box(20, 0, 21, 1)
        self.assertEqual(truth.without_pieces(unary_union([a, b]), a, 1).area, 10)
        self.assertEqual(truth.without_pieces(translate(unary_union([a, b]), 5, 5), a, 1).area, 10)      # it counts from another corner
        self.assertEqual(truth.without_pieces(unary_union([a, b, box(30, 0, 31, 1)]), a, 1).area, 12)    # two are too many, and say so later
        self.assertEqual(truth.without_pieces(unary_union([a, b]), a, 0).area, 11)

    @unittest.skipUnless(shutil.which("kicad-cli"), "KiCad is not installed")
    def test_the_check_of_a_kicad_schematic_sees_mistakes(self):
        name = "bandpass-kicad"
        c = truth.circuits()[name]
        good = (ROOT.parent / "circuits" / name / "source/rf915.kicad_sch").read_text()
        for old, new, says in (("15nH", "18nH", "L1 is 1.8e-08 in the schematic"), ("15nH", "18nH", "published curve differ"), ("/N1", "/N1", ""), ('"L1"', '"L9"', "KiCad: ")):
            f = self.dir / "x.kicad_sch"
            f.write_text(good.replace(old, new))
            wrong = " / ".join(truth.kicad_schematic(name, c, f)[1])
            self.assertIn(says, wrong)
            self.assertEqual(bool(says), bool(wrong), wrong)

        text = "Vin IN 0 1\nL1 IN a 2n\nC1 a OUT 3p\nR1 a 0 50\n.control\nL9 a 0 1n\n"
        self.assertEqual([p[0] for p in truth._parts(text, "LC")], ["L1", "C1"])            # a deck up to .control, and only the kinds that were asked for

    @unittest.skipUnless(shutil.which("kicad-cli"), "KiCad is not installed")
    def test_a_resistor_with_another_wording_is_the_same_and_one_with_another_value_is_not(self):
        name = "bandpass-9th-kicad"
        c = truth.circuits()[name]
        good = ROOT.parent / "circuits" / name / "source/bandpass_filter.kicad_sch"           # r=50 there, 50 on the board
        self.assertEqual(truth.kicad_schematic(name, c, good)[1], [])
        f = self.dir / "x.kicad_sch"
        f.write_text(good.read_text().replace('"r=50"', '"r=75"'))
        self.assertIn("R1 is 75 in the schematic", " / ".join(truth.kicad_schematic(name, c, f)[1]))

    @unittest.skipUnless(shutil.which("circuitrf"), "circuitRF is not installed")
    def test_the_tuned_filter_follows_its_bank(self):
        """Both benches of uhf-pin-filter, the schematic and the solved board, peak where the table of its README says."""
        folder = ROOT.parent / "circuits/uhf-pin-filter"
        for cell, peaks in ("uhf_pin_filter", {4: 592, 43: 340, 255: 157}), ("uhf_pin_filter_cosim", {4: 583, 43: 334, 255: 154}):
            for bank, want in peaks.items():                                                # MHz
                out = self.dir / ("%s_%d.s2p" % (cell, bank))
                p = read_clay._circuitrf("sparam", folder / "source" / cell / "schematic" / (cell + ".csch"), "--freq", "1e8:1e9:3e6", "--set", "tr1=%d" % bank, "-o", out)
                self.assertEqual(p.returncode, 0, p.stderr[-300:])
                n = skrf.Network(str(out))
                got = n.f[int(np.argmax(np.abs(n.s[:, 1, 0])))] / 1e6
                self.assertLess(abs(got - want), 5, (cell, bank, got, want))

    @unittest.skipUnless(shutil.which("circuitrf"), "circuitRF is not installed")
    def test_the_check_of_a_circuitrf_schematic_sees_another_length(self):
        name = "lowpass-circuitrf"
        root = self.dir / "crf"
        shutil.copytree(ROOT.parent / "circuits" / name / "source", root)
        f = root / "Stub Lowpass/schematic/Stub Lowpass.csch"
        text = f.read_text()
        self.assertIn("L=10.864mm", text)
        f.write_text(text.replace("L=10.864mm", "L=10.964mm"))
        self.assertIn("edges differ by up to 0.2 mm", str(truth.same_copper(name, truth.circuits()[name], f, 0.001)[1]))      # the stub grows by 0.1 mm at both ends

    def test_the_values_of_parts_and_ideal_circuits(self):
        for text, value in (("15n", 15e-9), ("15nH", 15e-9), ("1.8 pF", 1.8e-12), ("50", 50), ("2.2k", 2200), ("1Meg", 1e6)):
            self.assertAlmostEqual(truth._value(text) / value, 1, 12, text)
        self.assertTrue(np.isnan(truth._value("4k7")))
        s = truth.ideal([("R1", "a", "b", 100.0)], [1e9], ["a", "b"])
        self.assertAlmostEqual(s[0, 1, 0], 0.5, 12)
        self.assertAlmostEqual(s[0, 0, 0], 0.5, 12)

    def test_outside_values_are_read_from_a_curve(self):
        f = np.linspace(1e9, 3e9, 201)
        db = -np.abs(f / 1e9 - 2) * 20                                          # a peak at 2 GHz, -10 dB at 1.5 and 2.5
        n = skrf.Network(f=f, s=10 ** (db / 20)[:, None, None] * np.ones((1, 2, 2)), z0=50, f_unit="hz")
        point = lambda **k: truth.values(n, [dict(dict(path="S21", level=-10, ghz=2.5, within=1, kind="measured"), **k)])[0]
        self.assertAlmostEqual(point()[1], 0, 6)
        self.assertTrue(point(ghz=1.51)[2])
        self.assertFalse(point(ghz=1.6)[2])
        self.assertFalse(point(level=-90)[2])                                   # it never gets there
        self.assertTrue(point(level="lowest", ghz=1.0)[2])

    def test_hertzon_does_not_get_a_board_with_parts(self):
        a = argparse.Namespace(board=str(self.dir / "p.kicad_pcb"), out=None, band="1:2", points=11, box=False, force=True, ports=None, roughness=None, metal=None,
                               no_parts=False, quality="normal")
        with mock.patch.object(main, "read", return_value=mock.Mock(parts=["R1"])), mock.patch.object(solve_hertzon, "project") as project:
            with self.assertRaisesRegex(SystemExit, "R1.*--no-parts"):
                main.cmd_to_hertzon(a)
            project.assert_not_called()

    def test_snap_removes_micrometre_steps_only(self):
        d = self.load(measured(self, "stub-measured/stub.kicad_pcb"))
        g = solve_rfsim.snap(d.copper, 0.01 * d.h)
        self.assertLess(abs(g.area / d.copper.area - 1), 1e-3)
        x = np.unique([c[0] for p in getattr(g, "geoms", [g]) for c in p.exterior.coords])
        self.assertGreater(np.diff(x).min(), 0.01 * d.h)

    def test_the_fieldforge_grid_draws_the_lines_with_their_width(self):
        d = self.load(measured(self, "stub-measured/stub.kicad_pcb"))
        w = d.ports[0]["w"]
        n, wrong = solve_fieldforge.cells(d, w, 2)
        self.assertLess(wrong, 0.06)
        self.assertGreater(solve_fieldforge.drawn(d, w / 5, 10 * w / 5), 0.3)       # a 1.04 mm line became 0.56 mm

    @MOM25D
    def test_a_finer_mesh_does_not_shorten_the_port_lines_of_mom25d(self):
        import mom25d

        class Stop(Exception):
            pass
        d = self.load(ROOT.parent / "circuits/open-stub/open_stub.kicad_pcb")

        def length(quality, curve=None, start=3e9):
            with mock.patch.object(mom25d.Layout, "add_port") as port, mock.patch.object(mom25d.Layout, "mesh", side_effect=Stop) as mesh, \
                    mock.patch.object(design, "curve_width", return_value=curve):
                with self.assertRaises(Stop):
                    solve_mom25d.solve(d, np.array([start, 6e9]), None, quality)
            return port.call_args.args[4], mesh.call_args.kwargs["max_cell"]
        usual, cell = length("normal")
        for grid in ("", "1"):
            for case in (("fine",), ("normal", 0.3), ("fine", 0.3)):          # the last two: on the grid, a curved line makes the cells small too
                with self.subTest(grid=grid, case=case), mock.patch.dict(os.environ, RFSOLVE_GRID=grid):
                    self.assertEqual(length(*case)[1] < cell, bool(grid) or case[0] == "fine")
                    self.assertAlmostEqual(length(*case)[0], usual, 9)          # shorter, the open stub gave out 1.43 times the power at 0.5 GHz
        self.assertGreater(length("fast")[0], usual)
        wave = lambda f: 0.2 * 299792458 / f / max(l["er"] for l in d.diel) ** 0.5
        self.assertAlmostEqual(length("normal", start=0.5e9)[0], wave(0.5e9), 9)    # long waves need a longer line, up to 100 mm
        self.assertAlmostEqual(length("fine", start=0.5e9)[0], wave(0.5e9), 9)
        self.assertAlmostEqual(length("normal", start=0.1e9)[0], 0.1, 9)

    @KICAD
    def test_fine_is_finer_in_fieldforge_or_says_that_it_is_not(self):
        for name, finer in (("open-stub/open_stub", True), ("impedance-step/impedance_step", True)):
            d = self.load(ROOT.parent / ("circuits/%s.kicad_pcb" % name))
            w = d.ports[0]["w"]
            (n, _, no), (m, wrong, why) = (solve_fieldforge.grid(d, w, q) for q in ("normal", "fine"))
            self.assertEqual(no, "")
            self.assertEqual((m >= 1.5 * n, why == ""), (finer, finer), name)
            self.assertLess(wrong, 0.06)
            if not finer:
                self.assertEqual(m, n)
                self.assertIn("fine has the same mesh as normal", why)

    def test_fine_on_the_measured_stub_keeps_the_mesh_of_normal(self):
        d = self.load(measured(self, "stub-measured/stub.kicad_pcb"))
        w = d.ports[0]["w"]
        (n, _, no), (m, wrong, why) = (solve_fieldforge.grid(d, w, q) for q in ("normal", "fine"))
        self.assertEqual(no, "")
        self.assertEqual(m, n)
        self.assertIn("fine has the same mesh as normal", why)
        self.assertLess(wrong, 0.06)

    def test_hertzons_planar_solver_says_that_it_has_no_finer_mesh(self):
        d, out = mock.Mock(box=None, ports=[1, 2]), self.dir / "no_finer"
        out.mkdir()
        (out / "raw.s2p").write_text("")
        with mock.patch.object(solve_hertzon, "project"), mock.patch.object(solve_hertzon, "run", return_value=mock.Mock(returncode=0, stderr="", stdout='{"converged": true}')), \
                mock.patch.object(skrf, "Network"):
            said = lambda name, q: "same mesh as normal" in " ".join(solve_hertzon.solve(d, [], out, q, name)[2]["solver_warnings"])
            self.assertEqual([said("hertzon", "fine"), said("hertzon", "normal"), said("hertzon-fem", "fine")], [True, False, False])

    def test_the_cell_follows_the_narrow_lines_and_not_the_port(self):
        d = self.load(measured(self, "stub-measured/stub.kicad_pcb"))
        self.assertAlmostEqual(d.ports[0]["w"], 2.786, 3)
        self.assertAlmostEqual(design.narrow(d), 1.085, 2)
        self.assertLess(solve_rfsim.cell_limit(d, "normal"), 0.8)

    @KICAD
    def test_mom25d_sees_a_stub_with_a_round_end(self):
        """Its grid ended at the last straight edge: no stub at all, and S21 of a bare line."""
        d = self.load(ROOT.parent / "circuits/open-stub/open_stub.kicad_pcb")
        p, q = d.ports
        x, y, w = (p["x"] + q["x"]) / 2, p["y"], p["w"]
        line = box(min(p["x"], q["x"]), y - w / 2, max(p["x"], q["x"]), y + w / 2)
        for up in (1, -1):
            d.copper = MultiPolygon([line.union(box(x - w / 2, min(y, y + 8 * up), x + w / 2, max(y, y + 8 * up))).union(Point(x, y + 8 * up).buffer(2))])
            for grid in ("", "1"):
                with self.subTest(up=up, grid=grid), mock.patch.dict(os.environ, RFSOLVE_GRID=grid):
                    s, i = solve_mom25d.solve(d, np.linspace(2e9, 5e9, 31), None, "fast")
                    self.assertEqual(i["mesh"], "grid" if grid else "triangles")
                    self.assertLess(abs(s[:, 1, 0]).min(), 0.1)

    @KICAD
    def test_the_signal_pin_of_a_connector_is_no_way_to_ground(self):
        """Two band-pass filters showed -70 dB where they pass: the plated hole of the centre pin was taken for a via, and mom25d's line behind the port touched the ground pads beside it."""
        for name, holes, cut in (("bandpass-9th-kicad", 18, ["P1", "P2"]), ("bandpass-kicad", 88, ["J1", "J2"])):
            a = argparse.Namespace(board=str(ROOT.parent / "circuits" / name), band=None, reference=None, ports=None, box=False)
            main.circuit(a)
            d = main.read(Path(a.board), self.dir / name, a.ports)
            self.assertEqual(len(d.vias), holes, name)
            self.assertEqual(len([w for w in d.warnings if "2 plated holes are not on the ground net" in w]), 1)
            copper, at = solve_mom25d.room_for_lines(d)
            self.assertEqual(at, cut)
            self.assertLess(d.copper.area - copper.area, 2.5)
        d = self.load(ROOT.parent / "circuits/shorted-stubs/shorted_stubs.kicad_pcb")
        self.assertTrue(d.vias)                                             # a board whose holes are all on the ground loses none
        self.assertEqual(solve_mom25d.room_for_lines(d)[1], [])

    @MOM25D
    def test_a_slanted_line_is_as_long_as_it_is_drawn(self):
        """Two corners and 4.2 or 17 mm at 45 degrees between them: the corners are the same, so the electrical length must grow as the line does. On the grid it grew by 0.4 mm too much."""
        w, f, off, beta = 1.112, np.array([5e9]), [], None
        for side in (3, 12):
            line = LineString([(0, 0), (10, 0), (10 + side, side), (20 + side, side)])
            d = design.of_layout(records.Layout("x", [records.Signal(line.buffer(w / 2, cap_style=2, join_style=2), 0.035, [records.Dielectric(0.508, 3.66, 0.004)])],
                                                [records.Port(0, 0, w), records.Port(20 + side, side, w)]))
            s, i = solve_mom25d.solve(d, f, None, "normal")
            beta = beta or 2 * np.pi * f[0] * i["eeff"] ** 0.5 / 299.792458e9       # one wave speed for both: each run finds its own within 0.2 %
            turn = -np.angle(s[0, 1, 0]) - beta * line.length
            off.append((turn + np.pi) % (2 * np.pi) / beta - np.pi / beta)
        self.assertLess(abs(off[1] - off[0]), 0.06, off)

    @MOM25D
    def test_a_hole_nearly_as_wide_as_its_track_gives_no_triangle_without_area(self):
        """bandpass-9th-kicad, fine: mom25d's finer model of a hole left one, and the solver said "matrix is singular"."""
        class Mesh:
            def __init__(self, flat):
                self.verts = np.array([[[0, 0], [1e-4, 0], [0, 0 if flat else 1e-4]]])
                self.area = np.array([0.0 if flat else 5e-9])
        hole, far = types.SimpleNamespace(wall=True, xy=(0, 0), drill=3e-4), types.SimpleNamespace(wall=True, xy=(5e-3, 0), drill=3e-4)
        lay = types.SimpleNamespace(vias=[hole, far], mesh=lambda **c: Mesh(hole.wall))
        self.assertGreater(solve_mom25d.triangles(lay, {}).area[0], 0)
        self.assertEqual((hole.wall, far.wall), (False, True))
        lay.mesh = lambda **c: Mesh(True)
        with self.assertRaisesRegex(SystemExit, "--mesh grid"):
            solve_mom25d.triangles(lay, {})

    @KICAD
    def test_mom25d_keeps_the_size_of_a_round_pad(self):
        """A solid pad of 4.4 mm had 15 % too much copper with the fast mesh and 19 % too little with the normal one."""
        d = self.load(ROOT.parent / "circuits/shorted-stubs/shorted_stubs.kicad_pcb")
        p, q = d.ports
        x, y, w = (p["x"] + q["x"]) / 2, p["y"], p["w"]
        c = box(min(p["x"], q["x"]), y - w / 2, max(p["x"], q["x"]), y + w / 2).union(box(x - w / 2, y, x + w / 2, y + 8)).union(Point(x, y + 8).buffer(2.2, 32))
        d.vias, d.copper = [], MultiPolygon([c])
        exact = c.intersection(box(x - 5, y + 6.5, x + 5, y + 20)).area
        for quality in ("fast", "normal"):
            lay, _, _, cells = solve_mom25d.layout(d, np.linspace(2e9, 5e9, 31), quality)
            m = solve_mom25d.triangles(lay, cells)
            pad = m.area[m.verts.mean(1)[:, 1] * 1e3 > y + 6.5].sum() * 1e6
            self.assertAlmostEqual(pad / exact, 1, delta=0.08, msg=quality)   # the edge correction of mom25d makes copper a little larger
            with mock.patch.dict(os.environ, RFSOLVE_GRID="1"):
                lay, _, _, cells = solve_mom25d.layout(d, np.linspace(2e9, 5e9, 31), quality)
            m = lay.mesh(**cells)
            u, v = np.meshgrid((m.xg[1:] + m.xg[:-1]) / 2, (m.yg[1:] + m.yg[:-1]) / 2)
            got = np.outer(np.diff(m.yg), np.diff(m.xg))[lay.contains(u, v) & (v * 1e3 > y + 6.5)].sum() * 1e6
            self.assertAlmostEqual(got / exact, 1, delta=0.03, msg=quality)

    def test_openems_gets_each_inductor_as_a_parallel_part(self):
        """The series part of openEMS never comes to rest. The script starts a solver when it is imported, so only its class is taken."""
        tree = ast.parse((ROOT / "core/openems_planes.py").read_text())
        part = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Structure"]
        got = {}
        csx = types.SimpleNamespace(ContinuousStructure=type("Fake", (), {"AddLumpedElement": lambda self, name, **kw: got.update({name: kw})}))
        space = dict(CSXCAD=csx, inductors={"le_IND1", "le_L2"}, BESIDE=5e-15)
        exec(compile(ast.Module(part, []), "openems_planes", "exec"), space)
        s = space["Structure"]()
        s.AddLumpedElement("le_IND1", ny="x", LEtype=1, L=4e-9)
        with contextlib.redirect_stdout(io.StringIO()) as said:
            s.AddLumpedElement("le_L2", ny="x", LEtype=1, L=1e-9, R=0.1)
        s.AddLumpedElement("le_R1", ny="x", LEtype=1, L=2.5e-10, R=100)
        self.assertEqual(got["le_IND1"], dict(ny="x", LEtype=0, L=4e-9, C=5e-15))
        self.assertEqual(got["le_L2"], dict(ny="x", LEtype=0, L=1e-9, C=5e-15))
        self.assertIn("without its loss of 0.1 ohm", said.getvalue())
        self.assertEqual(got["le_R1"], dict(ny="x", LEtype=1, L=2.5e-10, R=100))

    def test_an_inductor_shortens_the_time_step_of_openems_only_if_it_is_very_small(self):
        tree = ast.parse((ROOT / "core/openems_planes.py").read_text())
        part = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_time_step_rule" or isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "STABLE"]
        rfsim = lambda m: (0.5, "a resistor") if any(e["type"] == "R" for e in m["lumped_elements"]) else (None, "nothing")
        space = {"r": types.SimpleNamespace(_time_step_rule=rfsim)}
        exec(compile(ast.Module(part, []), "openems_planes", "exec"), space)
        rule = lambda *parts: space["_time_step_rule"]({"lumped_elements": [dict(type=t, value=v) for t, v in parts]})[0]
        self.assertIsNone(rule())
        self.assertIsNone(rule(("L", 20e-9), ("L", 0.2e-9)))
        self.assertEqual(rule(("L", 20e-9), ("R", 100)), 0.5)
        self.assertAlmostEqual(rule(("L", 0.05e-9)), 1 / 1.5)
        self.assertAlmostEqual(rule(("L", 0.01e-9), ("R", 100)), (1 / 5) ** 0.5 / 1.5)

    @KICAD
    def test_openems_gets_copper_smaller_by_a_third_of_the_cell_at_its_edges(self):
        d = self.load(ROOT.parent / "circuits/filter-29ghz/filter_29ghz.kicad_pcb")
        self.assertAlmostEqual(solve_rfsim.gap(d), 0.125, 2)
        edge = solve_rfsim.edge_cell(d, "normal")
        m, _ = solve_rfsim.model(d, np.linspace(22e9, 36e9, 11), "openems", "coarse", solverenv)
        self.assertAlmostEqual(m["ports"][0]["track_width"], 0.75 - 2 * edge / 3, 4)
        y = np.array([c[1] for p in m["polygons"][d.signal] for c in p])
        full = np.array([c[1] for p in d.copper.geoms for c in p.exterior.coords])
        self.assertAlmostEqual(np.ptp(full) - np.ptp(y), 2 * edge / 3, 3)
        off = [abs(v - round(v, 6)) for p in m["polygons"][d.signal] for c in p for v in c]
        self.assertLess(max(off), 1e-12)                      # else mesh lines miss the copper by a rounding error

    def test_openems_gets_even_lines_across_a_curve_and_no_correction_there(self):
        r, e = 3.0, 0.15
        ring = Point(0, 0).buffer(r + 0.3).difference(Point(0, 0).buffer(r - 0.3)).union(box(-12, -0.55, -r, 0.55)).union(box(r, -0.55, 12, 0.55))
        d = types.SimpleNamespace(copper=ring)
        self.assertAlmostEqual(design.curve_width(ring), 0.6, 1)
        runs = solve_rfsim.curved(ring, e)
        self.assertEqual([round(max(c.bounds[2] - c.bounds[0], c.bounds[3] - c.bounds[1]), 1) for c in runs if c.length > 2], [6.5, 6.5, 5.4])
        self.assertEqual(solve_rfsim.curved(box(0, 0, 9, 1), e), [])

        at = cells.straight(solve_rfsim._polys(ring), e)
        self.assertEqual([sorted(v) for v in at], [[-12, 12], [-0.55, 0.55]])      # no line for the pieces of the ring, nor for the slit to its hole
        lines = cells.across([-5.0, -4.0, -0.55, 0.55, 4.0, 5.0], [(-3.3, 3.3)], e)
        steps = np.diff(lines)
        self.assertEqual((steps[0], steps[-1]), (1.0, 1.0))                        # outside of the curve nothing changes
        self.assertLessEqual(steps[1:-1].max(), e + 1e-9)
        self.assertGreater(steps[1:-1].min(), e / 2)                               # so the time step stays long
        self.assertLessEqual({-0.55, 0.55}, set(lines))

    def test_openems_gets_flat_cells_beside_thin_copper_on_a_thick_board(self):
        """0.39 mm above and below a line of 0.345 mm: 6 % too little inductance."""
        pml = [0.4 * k for k in range(1, 9)]
        z = [-12 - v for v in pml[::-1]] + [-12.0, -8.0, -4.0] + [0.0, 0.3875, 0.775, 1.1625, 1.55] + [1.9375, 2.325, 5.0, 9.0, 13.0] + [13 + v for v in pml]
        new = cells.beside(z, 1.55, 0.09)
        above, below = min(v - 1.55 for v in new if v > 1.5501), min(1.55 - v for v in new if v < 1.5499)
        self.assertAlmostEqual(above, 0.09)
        self.assertAlmostEqual(below, 0.09)
        self.assertLessEqual(set(np.round(z, 6)), set(np.round(new, 6)))           # no line moves
        self.assertLessEqual(cells.jump(new), 2.01)
        self.assertIs(cells.beside(z, 1.55, 0.3), z)                               # wide copper: as before

    @KICAD
    def test_the_copper_of_openems_keeps_the_size_of_its_curves(self):
        d = self.load(ROOT.parent / "circuits/line-50ohm/line_50ohm.kicad_pcb")
        x, y = d.copper.centroid.x, d.copper.centroid.y
        d.copper = d.copper.union(Point(x, y).buffer(4)).difference(Point(x, y).buffer(3))
        m, _ = solve_rfsim.model(d, np.linspace(1e9, 6e9, 11), "openems", "coarse", solverenv)
        c = np.array([c for p in m["polygons"][d.signal] for c in p])
        self.assertAlmostEqual(np.ptp(c[:, 1]), 8, 1)                              # its straight lines are a third of a cell smaller on each side, the ring is not
        self.assertEqual(len([b for b in m["settings"]["curves"] if b[3] - b[1] > 2]), 3)                  # above, below, and the hole
        self.assertLess(m["ports"][0]["track_width"], d.ports[0]["w"])

    @unittest.skipUnless((solve_hertzon.BIN / "hertzon-cli").exists(), "Hertzon is not installed")
    def test_a_hertzon_project_has_both_designs_with_every_port_and_the_height_as_a_variable(self):
        d, f = self.load(ROOT.parent / "circuits/filter-29ghz/filter_29ghz.kicad_pcb"), self.dir / "h.hzn"
        solve_hertzon.project(d, np.linspace(22e9, 36e9, 11), f)
        r = json.loads(solve_hertzon.run("hertzon-cli", "describe", f, capture_output=True).stdout)["designs"]
        self.assertEqual([x["name"] for x in r], ["MoM", "FEM"])
        for x in r:
            self.assertEqual([(p["number"], p["z0_ohm"]) for p in x["ports"]], [(1, 50.0), (2, 50.0)])
            self.assertAlmostEqual({v["name"]: v["value"] for v in x["variables"]}["h"], 0.254e-3, 9)
            self.assertEqual(x["setups"][0]["sweeps"][0]["points"], 11)

    @unittest.skipUnless((solve_hertzon.BIN / "hertzon-cli").exists(), "Hertzon is not installed")
    def test_a_hertzon_project_in_a_metal_box_has_the_3d_design_only_and_the_cover_as_a_variable(self):
        f = self.dir / "box.hzn"
        subprocess.run([str(ROOT / "rfsolve"), "to-hertzon", str(ROOT.parent / "circuits/diplexer-kband"), "--box", "--out", str(f)], check=True, capture_output=True)
        r = json.loads(solve_hertzon.run("hertzon-cli", "describe", f, capture_output=True).stdout)["designs"]
        self.assertEqual([(x["name"], len(x["ports"])) for x in r], [("FEM", 3)])
        self.assertAlmostEqual({v["name"]: v["value"] for v in r[0]["variables"]}["cover"], 1.5e-3, 9)

    def test_no_solver_leaves_a_raw_file_with_the_name_of_its_result(self):
        for f in (ROOT / "core").glob("solve_*.py"):
            for n in main.SOLVERS:
                self.assertNotIn('"%s.s' % n, f.read_text(), f.name)                 # the fleet collects results by name

    @KICAD
    def test_mom25d_has_a_feed_long_enough_for_a_line_wider_than_the_board_is_high(self):
        d = self.load(ROOT.parent / "circuits/filter-29ghz/filter_29ghz.kicad_pcb")
        for quality in ("fast", "normal"):
            s, _ = solve_mom25d.solve(d, np.array([22e9, 36e9]), None, quality)      # it raised "feed line too short"
            self.assertEqual(s.shape, (2, 2, 2))


class Sonnet(unittest.TestCase):
    """Projects made here, with invented numbers: no real design belongs in this repository."""
    PROJECT = """<?xml version="1.0"?><SonnetProject Version="20" Type="GEO" xmlns="https://www.sonnetsoftware.com/schema/project">
<Units><Frequency>GHZ</Frequency><Length>MIL</Length><Roughness>UM</Roughness></Units><Geometry YDirection="Negative">
<Dielectric Name="Air"><Eps Value="1"/><Tan Value="0"/></Dielectric><Dielectric Name="Sub"><Eps><Table>1e9,3.5,5e9,3.6</Table></Eps><Tan Value="0.002"/></Dielectric>
<Conductor Name="Cu" Conductivity="5.8e7"/><Variable Name="h" Value="t*2"/><Variable Name="t" Value="10"/>
<Box><BoxCover Type="TOP" MaterialType="%s"/><BoxCover Type="BOTTOM" MaterialType="PERFECT_CONDUCTOR"/><Size X="1000" Y="600" Z="0"/>
<RefPlane Type="FIXED" Side="LEFT" RefLength="100"/><Symmetry On="%s"/></Box>
<Level Number="0" MaterialName="Air"><DielectricMaterialModel Thickness="100"/><Objects><PlanarTechLayer Name="m" MaterialName="Cu"><PlanarMaterialModel Thickness="0.7"/>
<Objects><PlanarPolygon Id="1"><Points>(0,280) (1000,280) (1000,320) (0,320)</Points><Objects>%s</Objects></PlanarPolygon>
<PlanarPolygon Id="2"><Points>(500,100) (540,100) (540,280) (500,280)</Points></PlanarPolygon></Objects></PlanarTechLayer></Objects></Level>
<Level Number="1" MaterialName="Sub"><DielectricMaterialModel Thickness="h"/></Level></Geometry>
<Sweeps><Set On="TRUE"><Frequencies><Sweep On="TRUE" Start="1" Stop="8"/></Frequencies></Set></Sweeps></SonnetProject>"""
    PORTS = '<Port Number="1" Vertex="3"><Type Type="BOX"/></Port><Port Number="2" Vertex="1"><Type Type="BOX"/></Port>'

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)

    def project(self, lid="MATERIAL", symmetry="FALSE", ports=PORTS):
        f = self.dir / "a.sonx"
        f.write_text(self.PROJECT % (lid, symmetry, ports))
        return read_sonnet.load(f)

    def test_y_points_down_and_results_count_from_the_reference_planes(self):
        m, mil = self.project(), 0.0254
        np.testing.assert_allclose(m["copper"].bounds, [100 * mil, 280 * mil, 1000 * mil, 500 * mil], atol=1e-4)     # the stub goes up on the screen
        np.testing.assert_allclose(m["ports"], [[100 * mil, 300 * mil, 40 * mil], [1000 * mil, 300 * mil, 40 * mil]], atol=1e-6)
        np.testing.assert_allclose(m["diel"], [[20 * mil, 3.6, 0.002]])                                             # a formula, and the value near 4.5 GHz
        self.assertEqual((m["band"], round(m["box"]["cover"], 6)), ((1, 8), 100 * mil))

    def test_symmetry_mirrors_the_upper_half_and_an_open_top_gives_no_box(self):
        self.assertAlmostEqual(self.project(symmetry="TRUE")["copper"].bounds[1], 100 * 0.0254, 4)
        self.assertIsNone(self.project(lid="FREE_SPACE")["box"])

    def test_what_cannot_become_a_board_is_refused_with_the_reason(self):
        for ports, why in (("", "no ports"), (self.PORTS.replace("BOX", "GAP"), "GAP port"), (self.PORTS.replace('"2"', '"-1"'), "negative side")):
            with self.assertRaisesRegex(SystemExit, why):
                self.project(ports=ports)
        (self.dir / "old.son").write_text("FTYP SONPROJ 18\n")
        with self.assertRaisesRegex(SystemExit, "save it as .sonx"):
            read_sonnet.load(self.dir / "old.son")

    def there_and_back(self, board, *more):
        """The design, and the same after a way through a Sonnet project."""
        for c in (["to-sonnet", str(board), "--out", str(self.dir / "s.sonx"), *more], ["from-sonnet", str(self.dir / "s.sonx"), "--out", str(self.dir / "s")]):
            p = subprocess.run([sys.executable, str(ROOT / "core/main.py"), *c], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        c = tomllib.loads((self.dir / "s/circuit.toml").read_text())
        return main.read(self.dir / "s/s.kicad_pcb", self.dir / "r", None, c.get("roughness"), c.get("box")), c

    @KICAD
    def test_a_board_with_a_via_and_a_hole_comes_back_the_same(self):
        cu = box(0, 0, 20, 1.2).union(box(8, 1.2, 12, 6)).difference(box(9.6, 3, 10.4, 4))
        main.draw_board(cu, [(0, 0.6, 1.2), (20, 0.6, 1.2)], [(10, 5.2, 0.4)], [(0.5, 3.66, 0.0037)], 0.035, self.dir / "v.kicad_pcb")
        a = main.read(self.dir / "v.kicad_pcb", self.dir / "q", None)
        b, c = self.there_and_back(self.dir / "v.kicad_pcb", "--band", "1:6")
        move = lambda d: translate(d.copper, -d.ports[0]["x"], -d.ports[0]["y"])
        self.assertLess(move(a).symmetric_difference(move(b)).area, 0.01 * a.copper.area)
        self.assertEqual(sum(len(g.interiors) for g in design.polygons(b.copper)), 1)
        self.assertEqual((len(b.vias), round(b.vias[0]["drill"], 2), round(b.h, 3), b.diel[0]["er"], c["band"]), (1, 0.4, 0.5, 3.66, "1:6"))

    @KICAD
    def test_a_port_almost_at_the_wall_gets_no_reference_plane(self):
        import write_sonnet
        main.draw_board(box(0, 0, 10, 1), [(0, 0.5, 1), (10, 0.5, 1)], [], [(0.5, 3.66, 0.0037)], 0.035, self.dir / "w.kicad_pcb")
        d = main.read(self.dir / "w.kicad_pcb", self.dir / "q", None)
        x0, y0, x1, y1 = d.bounds
        d.box = dict(walls=[x0 - 0.01, y0 - 3, x1 + 1, y1 + 3], cover=3)
        s, i = write_sonnet.text(d, (1, 5))
        self.assertNotIn('Side="LEFT"', s)
        self.assertIn('Side="RIGHT"', s)

    @KICAD
    def test_the_diplexer_keeps_its_place_in_its_metal_box(self):
        folder = ROOT.parent / "circuits/diplexer-kband"
        c = tomllib.loads((folder / "circuit.toml").read_text())
        a = main.read(folder / c["board"], self.dir / "q", None, c["roughness"], c["box"])
        b, _ = self.there_and_back(folder, "--box")
        self.assertEqual((b.box["cover"], b.rough), (a.box["cover"], a.rough))
        for p, q in zip(a.ports, b.ports):
            np.testing.assert_allclose([p["x"] - a.box["walls"][0], p["y"] - a.box["walls"][1]], [q["x"] - b.box["walls"][0], q["y"] - b.box["walls"][1]], atol=0.002)


class Genesys(unittest.TestCase):
    """A workspace made here, with invented numbers: no real design belongs in this repository."""
    F = np.linspace(1e9, 2e9, 5)

    def agrees(self, program, wrong):
        """No difference in the connections. If the program is missing, the test shows as skipped, and the rest of it still runs."""
        with self.subTest(program):
            if wrong is None:
                self.skipTest("no %s here" % program)
            self.assertEqual(wrong, [])

    @staticmethod
    def digits(n):
        s = ""
        while n:
            s, n = s + read_genesys.DIGITS[n & 63], n >> 6
        return s

    @classmethod
    def array(cls, kind, shape, values):
        def one(v):
            if kind == "Array_I64":
                return cls.digits(int(v))
            q = struct.unpack("<Q", struct.pack("<d", v))[0]
            return cls.digits(q).ljust(11, "0").lstrip("0") if q else ""
        return "<T>%s</T><D>%s</D>" % (kind, ";".join(map(str, [len(shape), *shape])) + ";" + ";".join(map(one, values)))

    SHAPES = (("*Line", "1 1 1.0 5.0", 2, 6, 0), ("*Taper", "1 1 1.0 0.5 1.0", 7, 6, 0), ("*Line", "1 1 0.5 3.0", 8, 6, 0), ("*PortA", "1 1 0 0 0 0", 2, 6, np.pi),
              ("*CPN ", "1 2 2 0.4 3.0 0.2", 14, 5, np.pi / 2))                # towards smaller y in the file, so up on the screen

    @staticmethod
    def block(shapes=SHAPES, unit=1.0, more=(), names=("", ""), thick=0.018, height=0.5):
        """A layout as Genesys keeps it. more: other records, whole; names: of the substrates before the number of shapes."""
        text = lambda s: struct.pack("<H", len(s)) + s.encode()
        layer = lambda name, kind, er, h, typed="": text(name) + bytes([kind, 255, 0, 0, 0, 0, 1, 0, 0, 0, 0]) + text(typed) + struct.pack(
            "<3fI4f", 1, thick, thick / 18, 5, er, 1, h, 0.002) + text("sub") + b"\0\0\5\0"
        b = b"head LOD\0" + b"\0\x93\x14\x7a\0" + struct.pack("<H", 4)
        b += layer("cover", 4, 1.0, 4 * height) + layer("TOP", 3, 3.0, height, "0.7") + layer("SUB", 4, 3.0, height) + layer("BOT", 3, 3.0, height) + layer("Default", 1, 1.0, 1.0)
        b += struct.pack("<d2f", unit, 20, 8) + b"settings" + text("DEFAULT.EWF") + struct.pack("<2f", 0.3, 25) + b"\1\0" + struct.pack("<f", 12.7)
        b += text(names[0]) + text(names[1]) + b"\x02\xf9" + struct.pack("<H", len(shapes) + len(more))
        for name, size, x, y, angle in shapes:
            b += struct.pack("<BBH4f", 1, 1, 2, x, y, angle, 1) + text(name) + text(size) + b"\0\0\0\0\1\0" + text("d." + name.strip("* "))
        return b + b"".join(more) + text("DEFAULT.TBL") + bytes(20)

    @staticmethod
    def words(b):
        return np.array([len(b), *struct.unpack("<%dI" % (-(-len(b) // 4)), b + bytes(-len(b) % 4))])

    def read_block(self, *a, **k):
        lay = read_genesys.layout(self.words(self.block(*a, **k)))
        return lay, read_genesys.copper(lay)

    @classmethod
    def workspace(cls, file):
        words = cls.words(cls.block())
        s = np.array([[[0.1 * k, 0.5j], [0.5j, -0.2]] for k in range(5)] * 2)
        flat = np.stack([s.real, s.imag], -1).ravel()
        var = lambda name, a: '<Item Type="Variable" XName="%s"><Data>%s</Data></Item>' % (name, a)
        file.write_text('<?xml version="1.0"?>\n<!DOCTYPE GENESYSV1.00>\n<Item Type="WorkspaceData"><Item Type="Equation" XName="Eq"><Text>w=tune(2e-3) %% wide\n'
                        'g=(w-1e-3)/2; bad=f(3)</Text></Item><Item Type="Design" XName="d"><Item Type="Layout" XName="Layout"><OLDDATA>%s</OLDDATA></Item></Item>'
                        '<Item Type="DataSet" XName="Sweep1_Data">%s</Item></Item>' % (
                            cls.array("Array_I64", [1, len(words)][1:], words), "".join((
                                var("F", cls.array("Array_Dbl64", [10], np.tile(cls.F, 2))), var("S", cls.array("Array_Cplx64", [4, 2, 10], flat)),
                                var("ZPORT", cls.array("Array_Cplx64", [4, 10], [50, 0] * 20)),
                                var("Equation_gap_Swp_F", cls.array("Array_Dbl64", [10], np.repeat([0.25, 0.5], 5)))))))
        return file

    def test_numbers_are_lowest_digit_first_and_r_and_s_are_exchanged(self):
        self.assertEqual(read_genesys.double("914"), 50.0)
        self.assertEqual([read_genesys.integer(c) for c in ("Q", "S", "R", "T", "}", "a1", "")], [26, 27, 28, 29, 63, 100, 0])
        self.assertEqual(read_genesys.double(""), 0.0)

    @KICAD
    def test_a_workspace_becomes_a_board_a_box_and_one_file_for_each_swept_value(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            out = t / "o"
            text = read_genesys.extract(self.workspace(t / "a.wsg"), out, main.draw_board)
            self.assertIn("5 shapes in 3 pieces of copper, 1 ports, box 20 x 8 mm, cover 2 mm", text)
            self.assertIn("2 cases of gap", text)
            for gap in ("0.25", "0.5"):
                n = skrf.Network(str(out / "results" / ("Sweep1_Data__gap=%s.s2p" % gap)))
                np.testing.assert_allclose(n.f, self.F)
                np.testing.assert_allclose(n.s[3], [[0.3, 0.5j], [0.5j, -0.2]], atol=1e-9)
            d = main.read(out / "d" / "d.kicad_pcb", t / "r", None)
            self.assertAlmostEqual(d.h, 0.5, 4)
            self.assertAlmostEqual(d.copper.area, 5 + 0.75 + 1.5 + 2 * 1.2, 2)
            self.assertEqual(d.ports[0]["w"], 1.0)
            box = tomllib.loads((out / "d" / "circuit.toml").read_text())["box"]["walls"]
            x0, y0, x1, y1 = d.copper.bounds                               # y up here, down in the box
            self.assertAlmostEqual(x0 - box[0], 2, 3)                      # the line starts 2 mm from the left wall
            self.assertAlmostEqual(-y0 - box[1], 6.5, 3)                   # and its lower edge is 6.5 mm below the upper one
            self.assertAlmostEqual(-y1 - box[1], 2, 3)                     # the coupled pair goes up, to 2 mm from it

    def test_a_bend_keeps_its_full_width_at_both_ends_and_turns_towards_plus_y(self):
        rings, _ = read_genesys.outline(dict(shape="*Bend+", size=[2, 2, 1, 0, np.pi / 2, 0, 0.25, 0.3]))
        edge = Polygon(rings[0]).exterior.buffer(1e-9)
        for end in (LineString([(0, -0.125), (0, 0.125)]), LineString([(0, 0.125), (0.25, 0.125)])):      # in at x = 0, out at y = +w/2
            self.assertTrue(edge.contains(end))
        self.assertFalse(Polygon(rings[0]).covers(Point(0.249, -0.124)))   # the outer corner is the one that is cut

    def test_a_tee_is_a_piece_as_long_as_its_side_line_is_wide(self):
        rings, remark = read_genesys.outline(dict(shape="*Tee3", size=[1, 2, 0.4, 0.4, 0.4, 0]))
        self.assertEqual((Polygon(rings[0]).bounds, remark), ((0, -0.2, 0.4, 0.2), None))
        self.assertIn("assumed", read_genesys.outline(dict(shape="*Tee3", size=[1, 2, 0.4, 0.4, 0.2, 0]))[1])

    def test_a_layout_in_mil_or_metres_gives_the_same_board(self):
        for unit, thick, height in ((1, 0.018, 0.5), (0.0254, 0.018 / 0.0254, 0.5 / 0.0254), (1000, 18e-6, 0.5e-3), (1, 18e-6, 0.5e-3)):
            with self.subTest(unit=unit, height=height):
                lay, (metal, ports, _, top, diel, _) = self.read_block(unit=unit, thick=thick, height=height)
                self.assertAlmostEqual(top["copper"], 0.018, 7)
                self.assertAlmostEqual(top["rough"], 0.001, 7)
                self.assertAlmostEqual(diel[0][0], 0.5, 6)
                self.assertAlmostEqual(metal.area, 5 + 0.75 + 1.5 + 2 * 1.2, 5)          # shapes and box are mm in each of them
                self.assertEqual((lay["box"], ports), ((20, 8), [(2, -6)]))

    def test_substrates_that_are_named_before_the_shapes_do_not_hide_them(self):
        self.assertEqual(len(self.read_block(names=("my_board", "another board, 1 oz"))[0]["shapes"]), 5)

    def test_a_chip_from_a_library_without_a_part_in_the_schematic_does_not_stop_the_reading(self):
        text = lambda s: struct.pack("<H", len(s)) + s.encode()
        chip = struct.pack("<BBH4f", 1, 1, 2, 9, 3, 0, 1) + text("ANY.LIB") + text("0603 Chip") + b"\1" + bytes(13) + b"\1\0\1\0\1\0" + text("")
        shapes = self.read_block(more=[chip, chip])[0]["shapes"]
        self.assertEqual([(s["shape"], s["part"]) for s in shapes[5:]], [("0603 Chip of ANY.LIB", "")] * 2)

    def test_shapes_that_do_not_end_where_they_should_are_refused_and_not_guessed(self):
        b = self.block(more=[struct.pack("<BBH", 77, 1, 2) + bytes(12)])
        with self.assertRaisesRegex(ValueError, "a shape of kind 77, which is not known here"):
            read_genesys.layout(self.words(b))
        with self.assertRaisesRegex(ValueError, "it is empty"):
            read_genesys.layout(self.words(b"Layout"))

    def test_lines_drawn_by_hand_are_copper_and_ports_of_the_field_solver_count_if_there_are_no_others(self):
        line = struct.pack("<BBH4ff8x", 4, 1, 2, 11, 6, 11, 2, 0.5)
        port = lambda n, x, y: struct.pack("<BBH6fI2H", 11, 1, 2, x, y, 0, 0, 0, 0.5, 0, n, 0)
        lay, (metal, ports, _, _, _, notes) = self.read_block(self.SHAPES[:3], more=[line, port(1, 11, 2), port(0, 2, 6), struct.pack("<BBH", 8, 1, 2) + bytes(26)])
        self.assertTrue(metal.covers(LineString([(11, -6), (11, -2)]).buffer(0.249, cap_style="flat")))
        self.assertAlmostEqual(metal.bounds[3], -2, 4)                     # its end is straight
        self.assertEqual(ports, [(2, -6), (11, -2)])
        self.assertIn("1 lines were drawn by hand", "".join(notes))
        self.assertIn("1 small points", "".join(notes))
        _, (_, ports, _, _, _, notes) = self.read_block(more=[port(0, 11, 6)])
        self.assertEqual((ports, notes), ([(2, -6)], []))                  # the port of the schematic is on the copper: it counts
        away = tuple(s if s[0] != "*PortA" else (*s[:2], 0.5, 6, 0) for s in self.SHAPES)
        _, (_, ports, _, _, _, notes) = self.read_block(away, more=[port(0, 2, 6)])
        self.assertEqual(ports, [(2, -6)])
        self.assertIn("not on the copper", "".join(notes))

    def test_a_curve_turns_towards_plus_y_and_ends_where_its_pin_is(self):
        s = dict(shape="*Curve", size=[1, 2, 0.5, np.pi / 2, 2.0], x=0, y=0, angle=0, scale=1)
        ring = Polygon(read_genesys.outline(s)[0][0])
        self.assertAlmostEqual(ring.area, np.pi / 2 * 2 * 0.5, 2)
        np.testing.assert_allclose(read_genesys.ends(s), [(0, 0), (2, 2)], atol=1e-9)
        for end in (LineString([(0, -0.25), (0, 0.25)]), LineString([(1.75, 2), (2.25, 2)])):
            self.assertTrue(ring.exterior.buffer(1e-9).contains(end))
        fan, remark = read_genesys.outline(dict(shape="*NewRadStub", size=[1, 1, 6.0, 2 * np.pi / 3, 1e-5]))
        self.assertAlmostEqual(Polygon(fan[0]).area / (np.pi * 36 / 3), 1, 2)
        self.assertIsNone(remark)

    def test_coupled_lines_can_be_more_than_two(self):
        s = dict(shape="*CPN", size=[1, 2, 4, 0.5, 3.0, 0.2, 0.4, 0.3], x=0, y=0, angle=0, scale=1)
        rings, _ = read_genesys.outline(s)
        np.testing.assert_allclose([Polygon(r).bounds for r in rings], [(0, y - 0.25, 3, y + 0.25) for y in (0, 0.7, 1.6, 2.4)], atol=1e-9)
        np.testing.assert_allclose(read_genesys.ends(s), [(0, 0), (0, 0.7), (0, 1.6), (0, 2.4), (3, 2.4), (3, 1.6), (3, 0.7), (3, 0)], atol=1e-9)

    def test_tags_that_begin_with_a_digit_are_read_and_damage_is_named(self):
        with tempfile.TemporaryDirectory() as t:
            good, bad = Path(t) / "a.wsx", Path(t) / "b.wsx"
            text = self.workspace(good).read_text()
            good.write_text(text.replace("</Item></Item>", "</Item><3dMetal >1</3dMetal ></Item>", 1))
            self.assertEqual(read_genesys.load(good).find(".//_3dMetal").text, "1")
            bad.write_text(text[:-40])
            with self.assertRaisesRegex(SystemExit, "b.wsx is damaged"):
                read_genesys.load(bad)

    def test_a_layout_with_a_shape_that_is_not_known_is_refused_and_not_called_ok(self):
        b = self.block(self.SHAPES + (("*Spiral", "1 2 3", 5, 5, 0),))
        with tempfile.TemporaryDirectory() as t, mock.patch.object(type(self), "block", staticmethod(lambda *a: b)):
            f = self.workspace(Path(t) / "a.wsg")
            (name, why), = table.module("genesys").read(f, {})
            self.assertIsInstance(why, ValueError)
            self.assertRegex(str(why), "copper would be missing: .*Spiral.* not known here")
            self.assertIn("Spiral (*Spiral): not drawn", read_genesys.extract(f))      # from-genesys still brings the rest, with its NOTE

    def test_an_empty_layout_is_no_layout(self):
        root = read_genesys.ET.fromstring('<Item><Item Type="Design" XName="d"><Item Type="Layout" XName="l"><OLDDATA>%s</OLDDATA></Item></Item></Item>' % self.array(
            "Array_I64", [len(self.words(self.block(())))], self.words(self.block(()))))
        self.assertEqual(list(read_genesys.layouts(root[0], root, {})), [])

    def test_formulas_are_worked_out_and_nothing_else_is_run(self):
        names = read_genesys.assignments("w=tune(2e-3) % wide\ng=(w-1e-3)/2;h=2^3\nbad=__import__('os').getpid()\nhuge=9^9^9^9")
        self.assertEqual({k: round(v, 9) for k, v in names.items()}, {"w": 0.002, "g": 0.0005, "h": 8})

    @staticmethod
    def drawing(taper=False):
        """A line with an open stub between two ports, as Genesys keeps it: parts with nets, and their places. One wire joins the last line,
        or a taper in its place."""
        d = lambda k, v: "<%s><T>Double</T><D>%s</D></%s>" % (k, v, k)
        x = '<Item Type="Design" XName="d">'
        for name, model, nets, at, par in (
                ("Port_1", "*INP", "1", (0, 1000, 180, 83), {}), ("TL1", "MLI", "1 2", (0, 1000, 0, 125), dict(W="w", L="len")),
                ("TE1", "MTE", "2 3 4", (1000, 1000, 0, 333), dict(W1="w", W2="w", WS="ws")),
                ("TL2", "MLI", "4 5", (4000 / 3, 4000 / 3, 90, 125), dict(W="ws", L="2*len")),
                ("TL3", "MTAPER" if taper else "MLI", "3 6", (2000, 1000, 0, 125), dict(W1="w", W2="ws", LEN="len") if taper else dict(W="w", L="len")), ("Port_2", "*OUT", "6", (3000, 1000, 0, 83), {})):
            px, py, turn, cy = at
            x += '<Item Type="Part" XName="%s"><Model>%s</Model><Netlist>%s</Netlist>' % (
                name, model, "|".join("Port_%d,%s" % (k + 1, n) for k, n in enumerate(nets.split())))
            x += "".join('<Item Type="PartParam" XName="%s"><DataEntry>%s</DataEntry><Unit>6004</Unit></Item>' % q for q in par.items()) + "</Item>"      # lengths, in m
            x += '<Item Type="SchPart" XName="s%s"><Designator>%s</Designator>%s</Item>' % (
                name, name, d("PosX", px) + d("PosY", py - cy) + d("CenterY", cy) + d("Rotate", turn))
        x += '<Item Type="SchConnector" XName="c">%s%s<Coords>%s</Coords></Item></Item>' % (
            d("PosX", 5000 / 3), d("PosY", 1000), Genesys.array("Array_Dbl64", [4], [0, 0, 1000 / 3, 0]))
        shapes = [dict(part="TL1", size=[1, 1, 1.0, 5.0]), dict(part="TE1", size=[1, 2, 1.0, 1.0, 0.5, 0]), dict(part="TL2", size=[1, 1, 0.5, 10.0]),
                  dict(part="TL3", size=[1, 1, 1.0, 0.5, 5.0] if taper else [1, 1, 1.0, 6.0])]
        return read_genesys.ET.fromstring(x), dict(shapes=shapes)

    def test_a_design_becomes_a_schematic_with_its_formulas_and_its_connections(self):
        import write_qucs
        d, lay = self.drawing()
        formulas = {}
        read_genesys.assignments("w=tune(1e-3)\nws=w/2\nlen=5e-3", {}, formulas)
        with tempfile.TemporaryDirectory() as t:
            sch = Path(t) / "d.sch"
            top = dict(substrate="sub", copper=0.018, rough=0.001)
            notes, expect = write_qucs.write(read_drawing(d, lay, top, [(0.5, 3.0, 0.002)], formulas, {"Er": "3"}, (1, 6)), sch)
            text = sch.read_text()
            self.assertIn('"ws=w/2"', text)                                # formulas stay formulas
            self.assertIn('"tl2_l=2*len"', text)
            self.assertIn('<MOPEN TL2_open2 ', text)                      # the free end of the stub
            self.assertEqual(text.count("<MOPEN"), 1)
            self.assertEqual(len(notes), 1)                                # the last line is longer in the layout than its formula says
            self.assertRegex(notes[0], "TL3: L=len gives 0.005, but the layout has 6 mm")
            self.assertRegex(text, r'<MLIN TL3 [^>]*"6 mm"')
            wrong = write_qucs.compare(sch, expect)
            if wrong is None:
                self.skipTest("no Qucs-S here")
            self.assertEqual(wrong, [])
            self.assertTrue(write_qucs.compare(sch, dict(expect, TL2=("4", "1"))))      # a wrong connection is seen
            q = main.qucs_model(sch, Path(t), 2)
            if q is not None:
                notch = q["f"][np.argmin(abs(q["s"][:, 1, 0]))]
                self.assertTrue(4.3e9 < notch < 5.2e9, notch)              # 10 mm of 0.5 mm line is a quarter wave near 4.8 GHz

    def test_a_schematic_with_names_does_not_spoil_the_board(self):
        import write_qucs
        d, lay = self.drawing()
        formulas = {}
        read_genesys.assignments("w=1e-3\nws=w/2\nlen=5e-3", {}, formulas)
        with tempfile.TemporaryDirectory() as t:
            sch, board = Path(t) / "d.sch", Path(t) / "d.kicad_pcb"
            write_qucs.write(read_drawing(d, lay, dict(substrate="sub", copper=0.018, rough=0.001), [(0.5, 3.0, 0.002)], formulas, {}, (1, 6)), sch)
            board.write_text("mine")
            if not LAYOUT:
                self.skipTest("no Qucs-S or Qucs-RFlayout here")
            whole = sch.read_text()
            sch.write_text(re.sub(r'"w=[^"]*"', '"w=elsewhere"', whole))
            args = main.argparse.Namespace(schematic=str(sch), out=str(board), force=True)
            with self.assertRaisesRegex(SystemExit, "value is not known"):
                main.cmd_from_qucs(args)
            self.assertEqual(board.read_text(), "mine")
            sch.write_text(whole)                                          # with every value known it is drawn
            main.cmd_from_qucs(args)
            self.assertIn("kicad_pcb", board.read_text()[:40])

    def test_each_program_gets_the_same_connections(self):
        import write_circuitrf
        import write_kicad
        import write_qucs
        d, lay = self.drawing(taper=True)
        formulas, top, diel = {}, dict(substrate="sub", copper=0.018, rough=0.001), [(0.5, 3.0, 0.002)]
        read_genesys.assignments("w=1\nws=w/2\nlen=5", {}, formulas)      # in mm, as in older designs
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            _, e = write_qucs.write(read_drawing(d, lay, top, diel, formulas, {}, (1, 6)), t / "d.sch")
            self.agrees("Qucs-S", write_qucs.compare(t / "d.sch", e))
            q = main.qucs_model(t / "d.sch", t, 2)
            if write_qucs.compare(t / "d.sch", e) is not None:
                self.assertIsNotNone(q, "Qucs reads the schematic, but does not calculate it")
            _, e = write_kicad.write(read_drawing(d, lay, top, diel, formulas, {}, (1, 6)), t / "d.kicad_sch")
            text = (t / "d.kicad_sch").read_text()
            self.assertEqual(text.count("(no_connect"), 1)                 # the open end of the stub
            self.assertIn('"W=0.5 L=10"', text)
            self.agrees("KiCad", write_kicad.compare(t / "d.kicad_sch", e))
            sch, _, e = write_circuitrf.write(read_drawing(d, lay, top, diel, formulas, {}, (1, 6)), t / "room", "d")
            self.agrees("circuitRF", write_circuitrf.compare(sch, e))
            kinds = [c["Symbol"] for c in json.loads(sch.read_text())["Components"]]
            self.assertEqual((kinds.count("Mlin"), kinds.count("Mtaper"), kinds.count("TermG")), (2, 1, 2))

    def test_an_if_chooses_and_a_loop_leaves_nothing_behind(self):
        text = "a=mod(141,128);b=floor(a/8)\nif b==1\nr=1;\nelse\nr=1e4;\nend\nif a>99\ns=1\nelseif a>9\ns=2\nelse\ns=3\nend\nk=5\nfor i=1:3\nk=k+1\nend\nif odd(a)\nz=1\nend\ny=7"
        chosen = {}
        names = read_genesys.assignments(text, chosen=chosen)
        self.assertEqual(names, dict(a=13, b=1, r=1, s=2, y=7))
        self.assertEqual(list(chosen), ["r", "s"])

    @staticmethod
    def bank():
        """Port, line, capacitor, switched diode, cross with a via at its side and a via drawn backwards at its end: all next to each other in one row."""
        d = lambda k, v: "<%s><T>Double</T><D>%s</D></%s>" % (k, v, k)
        x, shapes = '<Item Type="Design" XName="d">', []
        for name, model, nets, at, par, s in (
                ("Port_1", "*INP", "1", (0, 0, 180), {}, None), ("TL1", "MLI", "1 2", (0, 0, 0), dict(W="1", L="4"), ("*Line", [1, 1, 1.0, 4.0], 0, 5, 0)),
                ("X1", "CAP_ANY_0402", "2 3", (1000, 0, 0), dict(C="c1", PADL="0.5", PADW="0.6", PADG="0.4"), ("SOME of LIB", [], 4, 5, 0)),
                ("TL2", "MLI", "3 4", (2000, 0, 0), dict(W="1", L="3"), ("*Line", [1, 1, 1.0, 3.0], 4.9, 5, 0)),
                ("D1", "PIN_ANY@Lib", "4 5", (3000, 0, 0), dict(Lp="1e-9", Rpack="0.1", Rpin="r", Cp="1e-13"), ("DIODE of LIB", [], 7.9, 5, 0)),
                ("CR1", "MCR", "5 6 7 8", (4000, 0, 0), {}, ("*Cross", [2, 2, 1.0, 2.0], 9, 5, 0)),
                ("VH1", "MVH", "8 9", (4000 + 1000 / 3, 1000 / 3, 90), {}, ("*Via", [1, 6, 0, 249, 0.3, 0.5], 10, 5.5, 0)), ("G1", "*GND", "9", (4000, 1000, 0), {}, None),
                ("VH2", "MVH", "10 6", (4000 + 4000 / 3, 0, 180), {}, ("*Via", [1, 6, 0, 249, 0.3, 0.5], 11, 5, 0)), ("G2", "*GND", "10", (6000, 0, 0), {}, None)):
            x += '<Item Type="Part" XName="%s"><Model>%s</Model><Netlist>%s</Netlist>' % (name, model, "|".join("p%d,%s?Part1" % (k + 1, n) for k, n in enumerate(nets.split())))
            x += "".join('<Item Type="PartParam" XName="%s"><DataEntry>%s</DataEntry></Item>' % q for q in par.items()) + "</Item>"
            x += '<Item Type="SchPart" XName="s%s"><Designator>%s</Designator>%s</Item>' % (name, name, d("PosX", at[0]) + d("PosY", at[1]) + d("Rotate", at[2]))
            if s:
                shapes.append(dict(shape=s[0], layer=0, size=s[1], x=s[2], y=s[3], angle=s[4], scale=1, part=name))
        layers = [dict(name="TOP", kind=3), dict(name="SUB", kind=4, h=0.5, er=3.0, tand=0.002)]
        return read_genesys.ET.fromstring(x + "</Item>"), dict(shapes=shapes, layers=layers)

    def test_vias_crosses_capacitors_and_diodes_come_along(self):
        import write_circuitrf
        import write_kicad
        import write_qucs
        d, lay = self.bank()
        names = dict(c1=2e-12, r=1)
        metal, _, vias, _, _, _ = read_genesys.copper(lay)
        self.assertEqual([tuple(round(q, 6) for q in v) for v in vias], [(10, -5.5, 0.3), (11, -5, 0.3)])
        self.assertAlmostEqual(metal.area, 4 + 3 + 2 + 0.0957 * 2, 2)       # half of each pad stands out
        lumps, notes = read_genesys.fitted(lay, d, names)
        self.assertEqual([(p[0], p[1], p[2]) for p in lumps], [("C_X1", 2e-12, "0402")])
        self.assertEqual([tuple(round(q, 6) for q in p) for p in lumps[0][3]], [(4, -5, 0.5, 0.6), (4.9, -5, 0.5, 0.6)])      # each at the end of its line
        self.assertEqual(len(notes), 1)
        self.assertRegex(notes[0], r"D1 \(PIN_ANY@Lib\): not on the board")
        formulas, top, diel = {}, dict(substrate="sub", copper=0.018, rough=0.001), [(0.5, 3.0, 0.002)]
        read_genesys.assignments("c1=2e-12\nr=1", {}, formulas)
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            notes, e = write_qucs.write(read_drawing(d, lay, top, diel, formulas, {}, (1, 6)), t / "d.sch")
            self.assertFalse([n for n in notes if "not complete" in n])
            self.assertEqual({"X1", "D1_Lp", "D1_Rpack", "D1_Rpin", "D1_Cp", "CR1", "VH1", "VH2"} - set(e), set())
            self.agrees("Qucs-S", write_qucs.compare(t / "d.sch", e))
            _, e = write_kicad.write(read_drawing(d, lay, top, diel, formulas, {}, (1, 6)), t / "d.kicad_sch")
            self.agrees("KiCad", write_kicad.compare(t / "d.kicad_sch", e))
            sch, _, e = write_circuitrf.write(read_drawing(d, lay, top, diel, formulas, {}, (1, 6)), t / "room", "d")
            self.agrees("circuitRF", write_circuitrf.compare(sch, e))

    def test_a_length_follows_its_unit_code_and_the_last_parameter_of_a_name(self):
        par = lambda name, entry, unit: '<Item Type="PartParam" XName="%s"><DataEntry>%s</DataEntry><Unit>%s</Unit></Item>' % (name, entry, unit)
        p = read_genesys.ET.fromstring('<Item Type="Part" XName="p">' + par("W", "9", 6001) + par("W", "w", 6001) + par("L", "len", 6004) + par("S", "0.01", 6001 + 32768)
                                       + par("LEN", "3e-3", 6000) + par("W1", "nobody", 6001) + "</Item>")
        got = {k: read_genesys.millimetres(p, k, dict(w=0.5, len=0.03)) for k in ("W", "L", "S", "LEN", "W1", "W2")}
        self.assertEqual({k: v and round(v, 9) for k, v in got.items()}, dict(W=0.5, L=30, S=0.01, LEN=None, W1=None, W2=None))      # LEN has no unit in the file: not guessed

    @staticmethod
    def one(model, par, entry, unit=None):
        """A workspace with one part, and that part."""
        x = '<Item><Item Type="Part" XName="X1"><Model>%s</Model><Item Type="PartParam" XName="%s"><DataEntry>%s</DataEntry>%s</Item></Item></Item>' % (
            model, par, entry, "<Unit>%d</Unit>" % unit if unit else "")
        root = read_genesys.ET.fromstring(x)
        return root, root[0]

    def test_values_come_in_the_unit_that_the_file_names(self):
        names = dict(c1=20e-12, l1=2.7)
        for model, par, entry, unit, letter, value in (
                ("CAP_ANY", "C", "2.2", 5001, "C", 2.2e-12), ("CAP_ANY", "C", "c1", 5006 + 32768, "C", 20e-12), ("CAP_ANY", "C", "1000", 5001, "C", 1e-9),
                ("IND", "L", "l1", 4001, "L", 2.7e-9), ("IND", "L", "10e-9", 4003, "L", 10e-9), ("RES", "R", "3.3", 2002, "R", 3300), ("RES", "R", "50", 2001, "R", 50)):
            root, p = self.one(model, par, entry, unit)
            self.assertEqual(read_genesys.to_si(root, dict(names)), [], entry)
            what = read_genesys.lumped(model, read_genesys.entries(p), names)
            self.assertEqual(what[0], letter)
            self.assertAlmostEqual(what[1] / value, 1, 9)
        for entry, unit, mm in (("1.1e-3", 6004, 1.1), ("1.1", 6001, 1.1), ("100", 6002, 2.54), ("0.1", 6003, 2.54)):
            root, p = self.one("MLI", "W", entry, unit)
            self.assertEqual(read_genesys.to_si(root, {}), [])
            self.assertAlmostEqual(read_genesys.millimetres(p, "W", {}), mm, 9)

    def test_a_unit_that_is_not_named_is_derived_from_the_rest_of_the_file(self):
        part = lambda name, model, par: '<Item Type="Part" XName="%s"><Model>%s</Model>%s</Item>' % (name, model, "".join(
            '<Item Type="PartParam" XName="%s"><DataEntry>%s</DataEntry><Unit>%d</Unit>%s</Item>' % (
                k, e, u, "<Data><T>Double</T><D>%s</D></Data>" % d if d else "") for k, e, u, d in par))
        tee = part("TE1", "MTE", [("W1", "w50", 6000, None)])
        for others, entry, v, how in (
                ("", part("X", "MLI", [("W", "1.1", 6000, "1.1e-3")]), 1.1, "stored beside it"),                    # its own SI value
                ("", part("X", "MLI", [("W", "0.0011", 6000, "0.0011")]), 1.1, "stored beside it"),
                (part("TL1", "MLI", [("W", "w50", 6004, None)]), tee, 1.1, "same equation"),
                (part("TL1", "MLI", [("W", "43", 6000, "1.0922e-3")]), part("X", "MLI", [("W", "20", 6000, None)]), 0.508, "same default unit")):
            root, names = read_genesys.ET.fromstring("<Item>%s</Item>" % (entry + others)), dict(w50=1.1e-3)
            notes = read_genesys.to_si(root, names, {})
            self.assertIn(how, " ".join(notes))
            self.assertFalse([k for k in names if k.startswith("scale")])          # no constant
            self.assertAlmostEqual(read_genesys.millimetres(root[0], "W1" if "TE1" in entry else "W", names) / v, 1, 6)

    def test_a_capacitor_with_no_unit_in_the_file_is_left_out_not_guessed(self):
        root, p = self.one("CAP_ANY", "C", "2.2", 5000)
        names, formulas = dict(w50=1.1), {}
        notes = read_genesys.to_si(root, names, formulas, {})
        self.assertTrue(any("NO UNIT" in n and "X1" in n for n in notes), notes)
        self.assertFalse([k for k in formulas if k.startswith("scale")])             # no constant is made from the size
        self.assertIsNone(read_genesys.number(read_genesys.entries(p)["C"], names))

    def test_a_unit_in_doubt_becomes_a_constant_that_can_be_changed(self):
        for model, par, entry, unit, constant, usual, other in (("MLI", "W", "w50", 6004, "scale_large", 1.1, 1.1e-3),):
            for scale, value in ({}, usual), ({constant: 1e-9 if unit == 5000 else 1e-3}, other):
                names, formulas = dict(w50=1.1), {}
                root, p = self.one(model, par, entry, unit)
                notes = read_genesys.to_si(root, names, formulas, scale)
                self.assertEqual(len(notes), 1)
                self.assertIn(constant, notes[0])
                self.assertIn(constant, formulas)                          # goes into the schematics as one more equation
                self.assertAlmostEqual(read_genesys.number(read_genesys.entries(p)[par], names) / value, 1, 9)

    def test_a_design_without_a_layout_gets_its_schematics_with_the_same_sizes(self):
        import write_qucs
        d, lay = self.drawing(taper=True)
        equations = "w=1e-3\nws=w/2\nlen=5e-3"
        x = read_genesys.ET.tostring(d, encoding="unicode").replace("</DataEntry>", "</DataEntry><Unit>6004</Unit>")
        sub = "".join('<Item Type="Param" XName="%s"><DataEntry>%s</DataEntry><Unit>%d</Unit></Item>' % q for q in (
            ("Er", 3, 0), ("Height", 0.5, 6001), ("Tand", 0.002, 0), ("Thick", 0.018, 6001), ("Sr", 0.001, 6001)))
        x = x.replace('<Item Type="PartParam" XName="W">', '<Item Type="PartParam" XName="SUBST"><DataEntry>sub</DataEntry></Item><Item Type="PartParam" XName="W">')
        file = lambda inside: ('<?xml version="1.0"?>\n<!DOCTYPE GENESYSV1.00>\n<Item Type="WorkspaceData"><Item Type="Equation" XName="Eq"><Text>%s</Text></Item>'
                               '<Item Type="Substrate" XName="sub">%s</Item>%s</Item>' % (equations, sub, inside))
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "a.wsg").write_text(file(x))
            text = read_genesys.extract(t / "a.wsg", t / "o", main.draw_board)
            self.assertIn("schematics only", text)
            self.assertIn("0.1 to 10 GHz, which is only a guess", text)       # there is no stored result
            self.assertEqual(read_genesys.failures(text), [])
            self.assertNotIn("not complete", text)
            self.assertFalse(list((t / "o").rglob("*.kicad_pcb")))
            formulas = {}
            read_genesys.assignments(equations, {}, formulas)
            (t / "l").mkdir()
            write_qucs.write(read_drawing(d, lay, dict(substrate="sub", copper=0.018, rough=0.001), [(0.5, 3.0, 0.002)], formulas, {}, (0.1, 10)), t / "l" / "d.sch")
            parts = lambda f: [line for line in f.read_text().splitlines() if re.match(r"\s*<(MLIN|MTEE|MOPEN|SUBST|Eqn) ", line)]
            self.assertEqual(parts(t / "o" / "d" / "d.sch"), parts(t / "l" / "d.sch"))
            read_genesys.by_type(t / "o", text)
            self.assertTrue((t / "o" / "qucs" / "d.sch").exists() and (t / "o" / "kicad" / "d" / "d.kicad_sch").exists())
            (t / "b.wsg").write_text(file(x.replace("*INP", "*NONE").replace("*OUT", "*NONE")))
            self.assertIn("not drawn, the design has no ports", read_genesys.extract(t / "b.wsg", t / "p", main.draw_board))

    def test_a_square_bend_stays_square_and_the_usual_one_is_mitred(self):
        import write_circuitrf
        import write_qucs
        d = lambda k, v: "<%s><T>Double</T><D>%s</D></%s>" % (k, v, k)
        for option, qucs, mitre in (("1", "<MCORN BN1 ", "0"), ("0", "<MMBEND BN1 ", "0.5")):
            x = '<Item Type="Design" XName="d">'
            for name, model, nets, at, par in (
                    ("Port_1", "*INP", "1", (0, 0, 180), {}), ("TL1", "MLI", "1 2", (0, 0, 0), dict(W="1", L="5")),
                    ("BN1", "MBN", "2 3", (1000, 0, 0), dict(OPTION=option)), ("TL2", "MLI", "3 4", (4000 / 3, 1000 / 3, 90), dict(W="1", L="5")),
                    ("Port_2", "*OUT", "4", (4000 / 3, 4000 / 3, 90), {})):
                x += '<Item Type="Part" XName="%s"><Model>%s</Model><Netlist>%s</Netlist>' % (name, model, "|".join("p%d,%s" % (k + 1, n) for k, n in enumerate(nets.split())))
                x += "".join('<Item Type="PartParam" XName="%s"><DataEntry>%s</DataEntry>%s</Item>' % (k, v, "<Unit>6001</Unit>" if k in ("W", "L") else "") for k, v in par.items()) + "</Item>"
                x += '<Item Type="SchPart" XName="s%s"><Designator>%s</Designator>%s</Item>' % (name, name, d("PosX", at[0]) + d("PosY", at[1]) + d("Rotate", at[2]))
            with tempfile.TemporaryDirectory() as t:
                t, x = Path(t), read_genesys.ET.fromstring(x + "</Item>")
                args = (x, dict(shapes=[]), dict(substrate="sub", copper=0.018, rough=0.001), [(0.5, 3.0, 0.002)], {})
                _, e = write_qucs.write(read_drawing(*args, {}, (1, 6)), t / "d.sch")
                self.assertIn(qucs, (t / "d.sch").read_text())
                self.agrees("Qucs-S", write_qucs.compare(t / "d.sch", e))
                sch, _, e = write_circuitrf.write(read_drawing(*args, {}, (1, 6)), t / "room", "d")
                self.agrees("circuitRF", write_circuitrf.compare(sch, e))
                bend = [c for c in json.loads(sch.read_text())["Components"] if c["Symbol"] == "MMiter"][0]
                self.assertEqual([q["Expression"] for q in bend["Parameters"] if q["Name"] == "M"], [mitre])

    def test_a_part_that_the_layout_lacks_has_the_size_of_the_schematic_or_is_left_out(self):
        from schematic import Drawing
        d, lay = self.drawing()
        lay["shapes"] = [s for s in lay["shapes"] if s["part"] != "TL2"]
        for values, there in (("w=1e-3\nws=w/2\nlen=5e-3", True), ("w=1e-3\nws=w/2", False)):
            formulas = {}
            read_genesys.assignments(values, {}, formulas)
            q = Drawing(read_drawing(d, lay, dict(substrate="s", copper=0.018, rough=0.001), [], formulas, {}, (1, 6)), 0.09, 10)
            sizes = {p.name: {k: s[3] for k, s in p.sizes.items()} for p in q.parts}
            self.assertEqual(sizes.get("TL2"), dict(W=0.5, L=10.0) if there else None)
            self.assertTrue([n for n in q.notes if re.search("TL2: not in the layout" if there else r"TL2 \(MLI\): left out, its size cannot be worked out", n)])

    def test_what_genesys_leaves_out_of_a_file_is_read_as_it_means_it(self):
        from genesys_drawing import every_pin
        part = lambda model, nets: read_genesys.ET.fromstring('<Item Type="Part" XName="X"><Model>%s</Model><Netlist>%s</Netlist></Item>' % (model, nets))
        self.assertEqual(every_pin("X", part("MTE", "Port_1,4?|Port_3,7?")), ["4", "open_X_2", "7"])      # a pin that nothing is joined to
        self.assertEqual(every_pin("X", part("MTE", "Term_0:1,4?")), ["4"])                              # not known which pin it is: not guessed
        q = '<Item Type="PartParam" XName="W"><DataEntry><T>Array_Dbl64</T><D>1;2;0.5;1.5</D></DataEntry><Data>3</Data></Item>'
        self.assertEqual(read_genesys.entries(read_genesys.ET.fromstring("<Item>%s</Item>" % q)), {"W": "3"})
        np.testing.assert_array_equal(read_genesys.array("Array_Dbl64", "1;3;999.5;;2"), [999.5, 0, 2])       # decimal numbers, in older files

    def test_width_steps_in_a_ring_do_not_hang_the_writer(self):
        import write_circuitrf
        from collections import Counter

        from formats.records import Board, Element, Schematic
        size = lambda n: {"W1": (n, "W1", None, 1.0), "W2": (n, "W2", None, 0.5)}
        steps = [Element(n, "MST", nets, 0, (x + 333, 0), [(x, 0), (x + 667, 0)], size(n)) for n, nets, x in (("S1", ["1", "2"], 0), ("S2", ["2", "1"], 667))]
        sch = Schematic("ring", steps, [], Counter("1122"), {}, Board("s", [(0.5, 3.0, 0.002)], 0.018, 0.001), (1, 6))
        with tempfile.TemporaryDirectory() as t:
            self.assertTrue(write_circuitrf.write(sch, Path(t), "ring")[0].exists())

    def test_a_check_sees_a_wrong_part_that_the_median_does_not(self):
        import check_genesys as c
        self.assertEqual(c.judge(0.05, 0.5, 0.65), "agrees")
        self.assertIn("NOT", c.judge(0.079, 1.3, 6.2))                    # a wrong capacitor in a narrow filter
        self.assertIn("similar", c.judge(0.14, 0.4, 0.1))
        self.assertEqual(c.reach(np.arange(4.0), np.array([0, 0.05, 0.2, 0.05])), 1.0)

    def test_the_newest_linear_result_of_a_design_is_found_and_compared(self):
        import check_genesys as c
        import write_qucs
        var = lambda name, a: '<Item Type="Variable" XName="%s"><Data>%s</Data></Item>' % (name, a)
        d, lay = self.drawing()
        formulas, top = {}, dict(substrate="sub", copper=0.018, rough=0.001)
        read_genesys.assignments("w=1e-3\nws=w/2\nlen=5e-3", {}, formulas)
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            write_qucs.write(read_drawing(d, lay, top, [(0.5, 3.0, 0.002)], formulas, {}, (1, 6)), t / "d.sch")
            q = main.qucs_model(t / "d.sch", t, 2)
            if q is None:
                self.skipTest("no Qucs-S here")
            f, s = q["f"], q["s"].transpose(0, 2, 1)
            flat = lambda s: self.array("Array_Cplx64", [4, 2, len(f)], np.stack([s.real, s.imag], -1).ravel())
            data = "".join('<Item Type="DataSet" XName="%s"><TimeStamp>%d</TimeStamp>%s</Item>' % (
                n, at, var("F", self.array("Array_Dbl64", [len(f)], f)) + var("S", flat(x))) for n, at, x in (("Lin_d_Data", 5, s * 0), ("Lin_d_Data2", 9, s), ("Lin_e_Data", 99, s * 0)))
            root = read_genesys.ET.fromstring('<Item><Item Type="Linear Analysis" XName="Lin"><NeedRun>1</NeedRun><Item Type="Param" XName="DesignName"><DataEntry>d</DataEntry>'
                                              '</Item></Item>%s</Item>' % data)
            self.assertIsNone(c.stored(root, "x"))
            ref = c.stored(root, "d")
            self.assertEqual((ref[0], ref[2]), ("Lin_d_Data2", True))
            text = "\n".join(c.check(ref, {"qucs": t / "d.sch"}, "t", t / "check" / "d.png"))
            self.assertRegex(text, r"Qucs circuit model .*\|dS\| median 0.000, largest 0.000: agrees")
            self.assertIn("out of date", text)
            self.assertTrue((t / "check" / "d.png").exists())

    @KICAD
    def test_a_folder_for_each_kind_of_file(self):
        with tempfile.TemporaryDirectory() as t:
            out = Path(t) / "o"
            text = read_genesys.by_type(out, read_genesys.extract(self.workspace(Path(t) / "a.wsg"), out, main.draw_board, True))
            self.assertEqual(sorted(p.name for p in out.iterdir() if p.name not in ("qucs", "circuitrf")), ["kicad", "numpy", "text", "touchstone"])
            self.assertTrue((out / "kicad" / "d" / "circuit.toml").exists() and (out / "text" / "summary.txt").read_text() == text)

    def test_the_symbol_library_is_the_one_that_the_program_writes(self):
        import write_kicad
        self.assertEqual((write_kicad.HOME / "RF_Microstrip.kicad_sym").read_text(), write_kicad.library())

    def test_an_old_copy_of_a_substrate_in_the_layout_is_renewed_and_told(self):
        layers = [dict(name="SUB", kind=4, copper=0.018, rough=0.001, er=2.0, h=0.5, tand=0.002, substrate="s"),
                  dict(name="AIR", kind=4, copper=0.018, rough=0.001, er=1.0, h=2.0, tand=0.0, substrate="not here")]
        notes = read_genesys.renew(layers, {"s": {"Er": "dk", "Height": "0.5e-3"}}, {"dk": 3.0})
        self.assertEqual((layers[0]["er"], layers[0]["h"], layers[1]["h"], len(notes)), (3.0, 0.5, 2.0, 1))

    def test_a_dielectric_above_the_copper_is_refused(self):
        lay = lambda er: dict(layers=[dict(name="COVER", kind=read_genesys.SUBSTRATE, er=er, h=0.2, tand=0), dict(name="TOP", kind=read_genesys.METAL),
                                      dict(name="SUB", kind=read_genesys.SUBSTRATE, er=3.0, h=0.5, tand=0), dict(name="BOT", kind=read_genesys.METAL)],
                              shapes=[dict(shape="*Line", size=[1, 1, 1.0, 5.0], x=2, y=6, angle=0, scale=1, layer=1, part="TL1")])
        with self.assertRaisesRegex(ValueError, "above its copper .COVER, er 3.5"):
            read_genesys.copper(lay(3.5))
        read_genesys.copper(lay(1.0))                                      # air may be there
        l = lay(3.5)
        l["layers"][0].update(h=0.02, tand=0.02)                           # thin enough for a solder mask: whoever writes it decides
        read_genesys.copper(l)
        self.assertEqual(l["mask"], [(0.02, 3.5, 0.02)])
        l = lay(3.5)
        l["layers"][0]["off"] = True                                       # Genesys calculates without it, however thick it is
        self.assertIn("switched off", " ".join(read_genesys.copper(l)[-1]))
        self.assertEqual(l["mask"], [])

    @KICAD
    def test_one_bad_design_does_not_lose_the_others_and_the_command_says_so(self):
        with tempfile.TemporaryDirectory() as t:
            f, out = self.workspace(Path(t) / "a.wsg"), Path(t) / "o"
            text = f.read_text()
            at = text.index('<Item Type="Design"')
            f.write_text(text[:at] + '<Item Type="Design" XName="bad"></Item>' + text[at:])
            real = read_genesys.design

            def some(d, *a):
                if d.get("XName") == "bad":
                    raise ZeroDivisionError("x")
                return real(d, *a)

            a = argparse.Namespace(workspace=str(f), out=str(out), list=False, force=False, by_type=False, arrays=False, scale=[])
            with mock.patch.object(read_genesys, "design", some), self.assertRaisesRegex(SystemExit, "(?s)NOT EVERYTHING.*bad: design: not translated, ZeroDivisionError"):
                main.cmd_from_genesys(a)
            self.assertTrue((out / "d" / "d.kicad_pcb").exists() and (out / "summary.txt").exists())
            a.force = True
            main.cmd_from_genesys(a)                                       # the same file without the fault: no complaint

    def test_what_was_assumed_or_changed_is_said(self):
        with tempfile.TemporaryDirectory() as t:
            f = self.workspace(Path(t) / "a.wsg")
            self.assertNotIn("changed to 50 ohm", read_genesys.extract(f))
            text = f.read_text().replace(self.array("Array_Cplx64", [4, 10], [50, 0] * 20), self.array("Array_Cplx64", [4, 10], [75, 0] * 20))
            f.write_text(text.replace('<Item Type="DataSet"', '<Item Type="Substrate" XName="gold"><Item Type="Param" XName="Rho"><DataEntry>1.42</DataEntry></Item></Item><Item Type="DataSet"'))
            text = read_genesys.extract(f)
            self.assertIn("stored with ports of 75, 75 ohm, changed to 50 ohm", text)
            self.assertIn("gold has Rho=1.42, where copper has 1", text)

    def test_another_file_gives_one_clear_line(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "old.wsg"
            f.write_bytes(b"\x00\x01binary")
            with self.assertRaisesRegex(SystemExit, "not a Genesys workspace in XML"):
                read_genesys.load(f)


class Agents(unittest.TestCase):
    def test_copilot_and_claude_get_the_same_rules_and_skills(self):
        repo = ROOT.parent
        self.assertIn("(../AGENTS.md)", (repo / ".github/copilot-instructions.md").read_text())
        self.assertIn("\n@AGENTS.md\n", (repo / "CLAUDE.md").read_text())
        skills = sorted(p.parent.name for p in (repo / ".github/skills").glob("*/SKILL.md"))
        self.assertEqual(sorted(p.name for p in (repo / ".claude/skills").iterdir()), skills)
        for n in skills:
            self.assertEqual((repo / ".claude/skills" / n).resolve(), (repo / ".github/skills" / n).resolve())
            self.assertIn(".github/skills/%s/SKILL.md" % n, (repo / "AGENTS.md").read_text())


class Formats(unittest.TestCase):
    """One record in the middle. What is written must read back as the same circuit."""
    CORE = ROOT / "core"

    def same(self, a, b, limit=0.001, vias=True, stackup=True, box=True):
        """b may count from another corner than a. Round pads of vias are polygons, each program with its own number of corners: 3 um."""
        dx, dy = a.ports[0].x - b.ports[0].x, a.ports[0].y - b.ports[0].y
        self.assertLess(geometry.edge_distance(a.top.copper, translate(b.top.copper, dx, dy)), limit + 0.003 * bool(a.vias))
        self.assertEqual(len(a.ports), len(b.ports))
        for p, q in zip(a.ports, b.ports):
            self.assertLess(max(abs(p.x - q.x - dx), abs(p.y - q.y - dy), abs(p.w - q.w) / 2), limit)
        if vias:
            self.assertEqual(len(a.vias), len(b.vias))
            for p, q in zip(a.vias, b.vias):
                self.assertLess(max(abs(p.x - q.x - dx), abs(p.y - q.y - dy)), limit)
        if stackup:
            self.assertEqual(len(a.top.under), len(b.top.under))
            for p, q in zip(a.top.under, b.top.under):
                np.testing.assert_allclose((p.t, p.er, p.tand), (q.t, q.er, q.tand), rtol=1e-5)
            self.assertAlmostEqual(a.top.thickness, b.top.thickness, 5)
        if box:
            self.assertEqual(bool(a.box), bool(b.box))
            if a.box:
                np.testing.assert_allclose(a.box.walls, np.add(b.box.walls, (dx, dy, dx, dy)), atol=limit)
                self.assertAlmostEqual(a.box.cover, b.box.cover, 5)
                self.assertAlmostEqual(a.top.rough, b.top.rough, 5)

    def there_and_back(self, layout, key):
        with tempfile.TemporaryDirectory() as t:
            files, messages = table.write(layout, key, Path(t))
            s, (read,) = layout.top, [table.read(Path(t) if key == "kicad" else files[0], dict(er=layout.top.under[0].er, height=layout.height, tand=layout.top.under[0].tand,
                                                                                               copper=layout.top.thickness) if key == "dxf" else {})]
        (b, _), = read
        return b, messages

    @KICAD
    def test_every_example_comes_back_the_same_from_each_format(self):
        for name in examples.EXAMPLES:
            (a, _), = table.read(ROOT.parent / "circuits" / name)
            for key in ("dxf", "sonnet", "circuitrf", "kicad"):
                with self.subTest("%s %s" % (name, key)):
                    if key == "circuitrf" and not shutil.which("circuitrf"):
                        self.skipTest("no circuitRF here")
                    b, messages = self.there_and_back(a, key)
                    move = sum(m.size for m in messages if m.code == "grid")
                    self.same(a, b, 0.0011 + 1.5 * move, box=table.FORMATS[key].holds >= {"box"})

    @KICAD
    def test_parts_keep_their_place_name_and_value_in_a_board(self):
        pieces = unary_union([box(4 * i, 0, 4 * i + 3, 1) for i in range(4)])
        parts = [records.Part(n, v, "0402", [(4 * i + 2.8, 0.5, 0.4, 0.5), (4 * i + 4.2, 0.5, 0.4, 0.5)]) for i, (n, v) in enumerate((("R1", 50.0), ("L1", 1.2e-9), ("C1", 0.8e-12)))]
        a = records.Layout("rlc", [records.Signal(pieces, 0.035, [records.Dielectric(0.5, 3.0, 0.002)])], [records.Port(0, 0.5, 1), records.Port(15, 0.5, 1)], parts=parts, band=(1, 3))
        b, _ = self.there_and_back(a, "kicad")
        self.same(a, b)
        dx, dy = a.ports[0].x - b.ports[0].x, a.ports[0].y - b.ports[0].y
        self.assertEqual(sorted(p.name for p in b.parts), ["C1", "L1", "R1"])
        for p in parts:
            q = next(q for q in b.parts if q.name == p.name)
            np.testing.assert_allclose(q.value, p.value, rtol=1e-6)
            np.testing.assert_allclose([(u[0] + dx, u[1] + dy) for u in q.pads], [u[:2] for u in p.pads], atol=0.001)

    def test_a_port_is_the_whole_end_of_a_line_although_a_pad_left_points_there(self):
        line = Polygon([(0, 0), (0, 1.28), (0, 1.78), (0, 3.06), (20, 3.06), (20, 0)])
        for y in (1.53, 0.2):
            self.assertEqual(tuple(round(v, 6) for v in geometry.port(line, 0, y)), (0, 1.53, 3.06))

    def test_a_port_of_sonnet_that_is_narrower_than_its_edge_becomes_the_whole_edge_and_says_so(self):
        from formats import sonnet
        patch = Polygon([(0, 0), (4, 0), (4, 3), (0, 3)])
        (p, q), (told,) = sonnet.whole(patch, [(0, 1.5, 0.4), (4, 1.5, 3)])
        self.assertEqual(((p.x, p.y, p.w), (q.x, q.y, q.w)), ((0, 1.5, 3), (4, 1.5, 3)))
        self.assertEqual((told.code, told.level, told.about, round(told.size, 6)), ("port-narrow", "approximated", "P1", 1.3))
        self.assertIn("0.4 mm of an edge of 3 mm", told.text)

    def test_sonnet_becomes_a_dxf_without_kicad(self):
        with mock.patch.object(subprocess, "run", side_effect=AssertionError("another program was started")):
            (a, _), = table.read(ROOT.parent / "circuits/diplexer-kband/native/sonnet.sonx")
            b, messages = self.there_and_back(a, "dxf")
        self.same(a, b, box=False)
        self.assertIn("0.254 mm of er 3.6, tan d 0.0015; copper 0.018 mm, roughness 1.9 um", "\n".join(map(str, messages)))
        self.assertEqual([m.code for m in messages if m.level == "lost"], ["no-box", "no-roughness"])

    def test_a_piece_with_a_hole_is_cut_and_stays_the_same_copper(self):
        ring = box(0, 0, 10, 10).difference(box(4, 4, 6, 6)).union(box(-5, 4.5, 0, 5.5)).union(box(10, 4.5, 15, 5.5))
        a = records.Layout("ring", [records.Signal(ring, 0.035, [records.Dielectric(0.5, 3.0, 0.002)])], [records.Port(-5, 5, 1), records.Port(15, 5, 1)], [records.Via(2, 2, 0.4)])
        b, messages = self.there_and_back(a, "dxf")
        self.assertLess(a.top.copper.symmetric_difference(b.top.copper).area, 1e-3)
        self.assertIn("holes-cut", [m.code for m in messages])
        self.assertEqual([(v.x, v.y, round(v.drill, 6)) for v in b.vias], [(2, 2, 0.4)])

    def test_what_makes_another_circuit_is_refused_unless_it_is_allowed_by_name(self):
        l = records.Layout("l", [records.Signal(box(0, 0, 10, 1), 0.035, [records.Dielectric(0.5, 3.0, 0.002)])], [records.Port(0, 0.5, 1), records.Port(10, 0.5, 1)],
                           [records.Via(5, 0.5, 0.3)], [records.Part("R1", 50.0, "0402", [(4, 0.5, 0.5, 0.5), (6, 0.5, 0.5, 0.5)])], band=(1, 2))
        for key, thing in (("dxf", "parts"), ("sonnet", "parts"), ("circuitrf", "parts"), ("hertzon", "vias")):
            with self.assertRaisesRegex(records.Refused, "another circuit. --allow %s" % thing):
                table.losses(l, key)
        with tempfile.TemporaryDirectory() as t:
            files, messages = table.write(l, "dxf", Path(t), ("parts",))
            self.assertTrue(files[0].exists())
            self.assertIn("lost: parts (R1): DXF cannot hold them", list(map(str, messages)))
            two = records.Layout("two", l.signals * 2, l.ports)
            with self.assertRaisesRegex(records.Refused, "2 signal layers"):
                table.write(two, "dxf", Path(t))
        self.assertEqual([k for k in table.FORMATS if set(table.THINGS) - table.FORMATS[k].holds <= {"mask"}], ["kicad", "genesys"])

    def test_a_format_knows_no_other_format_no_solver_and_no_command_line(self):
        below = {"records": 0, "geometry": 0, "gaps": 1, "settings_file": 0, "part_values": 0, "devices": 0, "design": 1, "read_dxf": 1, "read_clay": 2, "read_sonnet": 1, "write_sonnet": 2, "read_genesys": 2, "schematic": 1, "genesys_drawing": 3,
                 "qucs_drawing": 3, "circuitrf_drawing": 3, "kicad_drawing": 3, "write_qucs": 2, "write_circuitrf": 2, "write_kicad": 2, "write_genesys": 2, "ltspice_drawing": 3, "write_ltspice": 2, "netlist": 3, "elements": 1, "synthesis": 2, "freecad": 1}
        for f in (self.CORE / "formats").glob("*.py"):
            found = set()
            for n in ast.walk(ast.parse(f.read_text())):
                names = [x.name for x in n.names] if isinstance(n, ast.Import) else [n.module] if isinstance(n, ast.ImportFrom) else []
                found |= {x.split(".")[-1] if x.startswith("formats.") else x for x in names if x.startswith("formats.") or (self.CORE / (x + ".py")).exists()}
            with self.subTest(f.name):
                self.assertFalse(found - set(below))
        for name in set(below) - {"records", "geometry", "gaps", "read_genesys"}:
            text = (self.CORE / (name + ".py")).read_text()
            self.assertNotRegex(text, r"(?m)^\s*(import|from) (main|solve_|report|vary|keep|examples)", name)


@unittest.skipUnless((ROOT.parent / ".git").exists(), "not a clone")
class Private(unittest.TestCase):
    """Designs can be somebody's private work. Git takes them from circuits/ only, with their source and licence."""
    DESIGN = re.compile(r"\.(kicad_pcb|kicad_sch|sch|dxf|gds|gbr|gtl|gbl|drl|step|stp|fcstd|pcbdoc|csch|asc|rfnet|clay|hzn|sonx?|wsg|s\d+p)$", re.I)
    git = staticmethod(lambda *a: subprocess.run(["git", *a], cwd=ROOT.parent, capture_output=True, text=True))

    def test_every_design_in_git_has_a_source_and_a_licence(self):
        designs = [f for f in self.git("ls-files").stdout.splitlines() if self.DESIGN.search(f)]
        self.assertGreater(len(designs), 10)
        for f in designs:
            with self.subTest(f):
                self.assertRegex(f, r"^circuits/[^/]+/")
                toml = tomllib.loads((ROOT.parent / "/".join(f.split("/")[:2]) / "circuit.toml").read_text())
                self.assertTrue(toml.get("source") and toml.get("licence"))

    def test_git_does_not_take_a_design_from_elsewhere(self):
        ignored = lambda f: self.git("check-ignore", "-q", "--no-index", f).returncode == 0
        for kind in ("kicad_pcb", "kicad_sch", "sch", "dxf", "gds", "gbr", "GBR", "gtl", "GTL", "GBL", "drl", "step", "STP", "FCStd", "PcbDoc", "csch", "rfnet", "clay", "hzn", "son", "sonx", "wsg", "wsx", "wsp", "s2p", "s12p"):
            self.assertTrue(ignored("client." + kind) and ignored("docs/client." + kind), kind)
        self.assertTrue(ignored("converted/summary.txt") and ignored("circuits/new/client.wsg") and ignored("circuits/new/client.sonx"))
        self.assertFalse(any(ignored("circuits/new/new." + kind) for kind in ("kicad_pcb", "sch", "dxf", "gbr", "GTL", "gds", "s2p")))

    def test_the_files_of_other_programs_hold_nothing_private(self):
        files = [f for f in self.git("ls-files", "circuits/*/native").stdout.splitlines()]
        for f in files:
            text = (ROOT.parent / f).read_bytes().decode("utf-8", "replace")
            text += (ROOT.parent / f).read_bytes().replace(b"\0", b"").decode("utf-8", "replace")
            with self.subTest(f):
                self.assertNotRegex(text, r"/home/|/Users/|[A-Za-z]:\\|(?i:rlmhostid|hostname|username)")
                self.assertFalse(set(re.findall("<License>(.*?)</License>", text)) - {"removed"})


class Keep(unittest.TestCase):
    def test_kept_results_are_never_changed_and_working_files_stay_out(self):
        import keep
        with tempfile.TemporaryDirectory() as t:
            src, base = Path(t) / "x_results", Path(t) / "store"
            (src / "work").mkdir(parents=True)
            for n in ("a.s2p", "summary.txt", "solver.log", "a.sonx"):
                (src / n).write_text("1")
            first, new = keep.keep(src, "c", base, "commit")
            self.assertTrue(new)
            self.assertEqual(sorted(f.name for f in first.iterdir()), ["SOURCE.txt", "a.s2p", "summary.txt"])
            self.assertEqual(keep.keep(src, "c", base, "later"), (first, False))
            (src / "a.s2p").write_text("2")
            second, new = keep.keep(src, "c", base, "later")
            self.assertEqual((second.name, new, (first / "a.s2p").read_text()), ("x_results-2", True, "1"))


class Versions(unittest.TestCase):
    @MOM25D
    def test_every_solver_says_what_made_its_result_and_every_fixed_one_is_in_install_sh(self):
        import versions
        self.assertEqual(set(versions.MADE_BY), {*main.SOLVERS, "qucs"})
        self.assertEqual(set(versions.fixed()), set(versions.FIXED))
        text = (main.HERE.parent / "install.sh").read_text()
        for name in versions.COMMITS:                                                   # the whole number too: authors rewrite their history
            key = versions.FIXED[name]
            self.assertRegex(text, r"%s_ALL=%s[0-9a-f]{33}\b" % (key, versions.fixed()[name]))
            self.assertRegex(text, r"[@/\"]\$%s_ALL" % key)
        self.assertRegex(versions.of("mom25d"), r"^mom25d \d.* \([0-9a-f]{7}\)$")

    def test_a_missing_program_is_said_in_a_sentence(self):
        from formats import kicad
        with tempfile.TemporaryDirectory() as t:
            with mock.patch.object(kicad, "missing", return_value="KiCad 10 is not installed"), self.assertRaisesRegex(SystemExit, "KiCad 10 is not installed.*docs/install.md"):
                kicad.prepared(Path(t) / "x.kicad_pcb", Path(t), None)
            p = subprocess.run([sys.executable, str(main.HERE / "main.py"), "run", "x.kicad_pcb", "--band", "1:2", "--fleet"], env={**os.environ, "HOME": t}, capture_output=True, text=True)
            self.assertEqual((p.returncode, len(p.stderr.strip().splitlines())), (1, 1), p.stderr)
            self.assertIn("--fleet needs the command `fleet`", p.stderr)

    def test_a_newer_release_is_found_by_date_and_written_into_install_sh(self):
        import trial
        import versions
        commits = {"HEAD": ("b" * 40, "2026-12-30"), "c" * 40: ("c" * 40, "2026-12-31")}
        def fetch(url):
            if url.endswith("/tags"):
                return [{"name": "v9", "commit": {"sha": "c" * 40}}]
            sha, day = commits.get(url.rsplit("/", 1)[1], ("a" * 40, "2026-12-27"))
            return {"sha": sha, "commit": {"committer": {"date": day + "T00:00:00Z"}}}
        with mock.patch.object(versions, "fetch", side_effect=fetch):
            self.assertEqual(versions.newest("mom25d", "aaaaaaa"), ("ccccccc", "2026-12-31", "newer: v9"))
            self.assertEqual(versions.newest("Fieldforge", "aaaaaaa"), ("bbbbbbb", "2026-12-30", "newer commit"))
            commits["HEAD"] = ("b" * 40, "2026-12-01")
            self.assertEqual(versions.newest("Fieldforge", "aaaaaaa")[2], "")               # older than ours: a history that was rewritten
        text = (main.HERE.parent / "install.sh").read_text()
        new = trial.changed(text, {"CRF": "9.9.9", "CRF_SHA": "f" * 64, "MOM25D": "ccccccc"})
        self.assertIn("\nCRF=9.9.9;  CRF_SHA=" + "f" * 64, new)
        self.assertEqual(len([x for x, y in zip(text.splitlines(), new.splitlines()) if x != y]), 2)
        with self.assertRaises(RuntimeError):
            trial.changed(text, {"NOT_THERE": "1"})

    def test_a_trial_home_shares_all_but_the_new_program(self):
        import trial
        with tempfile.TemporaryDirectory() as t:
            real, home = Path(t) / "real", Path(t) / "home"
            for f in ("bin/circuitrf", "bin/fleet", "share/circuitRF/x", "share/rfsolve/main/x", "share/rfsolve/emerge/x"):
                (real / ".local" / f).parent.mkdir(parents=True, exist_ok=True)
                (real / ".local" / f).write_text("old")
            with mock.patch.object(trial.subprocess, "run") as run:
                run.return_value = types.SimpleNamespace(stdout="", stderr="", returncode=0)
                trial.new_home("circuitRF", {"CRF": "9.9.9"}, home, real)
            self.assertEqual(run.call_args.kwargs["env"]["HOME"], str(home))
            self.assertTrue((home / ".local/share/rfsolve/main").is_symlink() and (home / ".local/bin/fleet").is_symlink())
            self.assertFalse(os.path.lexists(home / ".local/share/circuitRF") or os.path.lexists(home / ".local/bin/circuitrf"))       # or the installer would write through a link

    def test_the_answer_of_a_trial(self):
        from trial import verdict
        row = lambda ds=0.001, fine=None, why=None, worked=True: ("c", "s", ds, fine, why, worked)
        self.assertEqual(verdict([row(), row(fine=True)]), "good")
        self.assertEqual([verdict([row(), r]) for r in (row(ds=0.006), row(fine=False), row(ds=None))], ["LOOK"] * 3)
        self.assertEqual([verdict(r) for r in ([row(), row(ds=None, why="timeout")], [row(ds=None, why="no", worked=False)])], ["BROKEN"] * 2)
        self.assertEqual(verdict([row(), row(ds=None, why="memory", worked=False)]), "good")           # the old one could not do it either

    def test_a_value_that_was_missed_before_too_does_not_count_against_the_new_version(self):
        from trial import no_further
        v = lambda off, inside=False: [("text", off, inside)]
        for before, now, want in ((v(1.8), v(1.8), True), (v(1.8), v(-1.2), True), (v(1.8), v(1.84), True), (v(1.8), v(1.9), False), (v(-1.8), v(2.5), False),
                                  (v(0.9, True), v(1.1), False), (None, v(1.8), False), (None, v(0.1, True), True),
                                  (v(None), v(None), True), (v(None), v(3.0), True), (v(1.8), v(None), False)):
            self.assertEqual(no_further(before, now), want, (before, now))
        self.assertFalse(no_further(v(1.8) + v(0.1, True), v(1.8) + v(1.1)))    # each value by itself

    def test_a_trial_names_the_values_that_both_versions_miss(self):
        import trial
        import truth
        net = types.SimpleNamespace(s=np.zeros((2, 2, 2)), f=np.arange(2))
        for now, want in ((1.8, "good"), (2.4, "LOOK")):
            off = iter((1.8, now))
            with tempfile.TemporaryDirectory() as t, mock.patch.object(trial, "PLACE", Path(t)), mock.patch.object(trial, "numbers", return_value={}), \
                    mock.patch.object(trial, "new_home", return_value=types.SimpleNamespace(stdout="", stderr="")), \
                    mock.patch.object(trial, "solve", side_effect=lambda home, *_: (net, "EMerge 1" if home == Path("real") else "EMerge 2", 3.0)), \
                    mock.patch.object(truth, "values", side_effect=lambda *_: [("S21 -3 dB: 5.6 GHz", next(off), False)]), contextlib.redirect_stdout(io.StringIO()):
                found, lines = trial.one("EMerge", "2", "", types.SimpleNamespace(circuits="patch-gerber", minutes=1), Path("real"))
            self.assertEqual(found, want)
            self.assertEqual("- patch-gerber, emerge: S21 -3 dB: 5.6 GHz" in lines, want == "good")

    def test_a_trial_stops_at_the_first_failure_of_the_new_one(self):
        import trial
        import versions
        net = types.SimpleNamespace(s=np.zeros((2, 2, 2)), f=np.arange(2))
        done = []
        def solve(home, circuit, *_):
            done.append(circuit)
            return (net, "EMerge 1", 3.0) if home == Path("real") else "TypeError"
        with tempfile.TemporaryDirectory() as t, mock.patch.object(trial, "PLACE", Path(t)), mock.patch.object(trial, "numbers", return_value={}), \
                mock.patch.object(trial, "new_home", return_value=types.SimpleNamespace(stdout="", stderr="")), mock.patch.object(trial, "solve", side_effect=solve), contextlib.redirect_stdout(io.StringIO()):
            found, lines = trial.one("EMerge", "2", "", types.SimpleNamespace(circuits=None, minutes=1), Path("real"))
        self.assertEqual((found, done), ("BROKEN", ["line-50ohm"] * 2))
        self.assertIn("The other circuits were not solved.", lines)

    def test_a_study_names_the_version_of_the_computer_that_solved(self):
        import study
        with tempfile.TemporaryDirectory() as t:
            files = {}
            for n, v in (("a", "mom25d 1"), ("b", "mom25d 1"), ("c", "mom25d 2")):
                (Path(t) / n).mkdir()
                files[n] = Path(t) / n / "mom25d.s2p"
                (Path(t) / n / "mom25d.json").write_text(json.dumps({"version": v}))
            self.assertEqual(study.made_by({k: files[k] for k in "ab"}, "mom25d", "here"), "mom25d 1")
            self.assertRegex(study.made_by(files, "mom25d", "here"), "mom25d 1 and mom25d 2 .*DIFFERENT VERSIONS")
            self.assertEqual(study.made_by({}, "sonnet", "Sonnet, by its owner"), "Sonnet, by its owner")

    @SHELL
    def test_the_mirror_finds_all_numbers_of_install_sh(self):
        text = (main.HERE.parent / "extra" / "mirror.sh").read_text()
        line = re.search(r"(?m)^eval .*$", text)[0]
        names = sorted(set(re.findall(r"\$\{?((?:CRF|HERTZON|EMERGE|[A-Z0-9]+_ALL)(?:_SHA)?)\b", text)))
        p = subprocess.run(["bash", "-c", "set -u; here=%s\n%s\necho %s" % (main.HERE.parent, line, " ".join("$" + n for n in names))], capture_output=True, text=True)
        self.assertEqual((p.returncode, len(p.stdout.split())), (0, len(names)), p.stderr)
        self.assertGreaterEqual(len(names), 9)
        for key in ("MOM25D", "FIELDFORGE", "RFSIM", "RFLAYOUT"):
            self.assertIn("$%s_ALL" % key, text)

    @SHELL
    def test_install_sh_keeps_a_newer_program(self):
        text = (main.HERE.parent / "install.sh").read_text()
        line = re.search(r"(?m)^newer\(\).*$", text)[0]
        ask = lambda a, b: subprocess.run(["bash", "-c", line + '\nnewer "$1" "$2"', "x", a, b]).returncode == 0
        self.assertEqual([ask(*x) for x in (("1.11.10", "1.11.8"), ("1.11.8", "1.11.10"), ("1.11.8", "1.11.8"), ("", "1.11.8"))], [True, False, False, False])

    @SHELL
    def test_install_sh_updates_a_program_of_the_user_only_with_a_yes(self):
        import pty
        text = (main.HERE.parent / "install.sh").read_text()
        code = re.search(r"(?m)^say\(\).*$", text)[0] + "\n" + re.search(r"(?ms)^may_update\(\) \{.*?^\}$", text)[0] + '\nmay_update circuitRF 1.0 2.0'
        quiet = lambda yes: subprocess.run(["bash", "-c", "yes=%s\n%s" % (yes, code)], stdin=subprocess.DEVNULL, capture_output=True, text=True)
        self.assertEqual(quiet("1").returncode, 0)
        p = quiet("")
        self.assertEqual(p.returncode, 1)
        self.assertIn("circuitRF 1.0 stays as it is", p.stdout)
        for answer, want in (("y", 0), ("yes", 0), ("", 1), ("n", 1)):         # somebody at a terminal
            ours, theirs = pty.openpty()
            os.write(ours, (answer + "\n").encode())
            p = subprocess.run(["bash", "-c", "yes=\n" + code], stdin=theirs, capture_output=True, text=True, timeout=20)
            os.close(ours), os.close(theirs)
            self.assertEqual(p.returncode, want, answer)
        self.assertEqual(len(re.findall(r"may_update (?:circuitRF|Hertzon) ", text)), 2)

    def test_a_fixed_number_or_commit_is_recognised(self):
        import versions
        self.assertTrue(versions.same("2a9d8aa", "0.2.0 (2a9d8aa)") and versions.same("1.11.8", "1.11.8"))
        self.assertFalse(versions.same("2a9d8aa", "0.2.0 (1111111)") or versions.same("1.11.8", "1.11.80"))

    def test_the_summary_names_the_versions_and_admits_when_one_was_not_written_down(self):
        import report
        s = np.zeros((3, 2, 2), complex)
        r = {"mom25d": dict(f=np.arange(1, 4) * 1e9, s=s, version="mom25d 1 (abc)"), "emerge": dict(f=np.arange(1, 4) * 1e9, s=s)}
        text, rows = report.text(r, "mom25d", "t", [], {})
        self.assertRegex(text.splitlines()[-1], r"^Made with mom25d 1 \(abc\); emerge: version not written down(; rfsolve \w+.*)?\.$")
        self.assertEqual([x["version"] for x in rows], ["mom25d 1 (abc)", None])


class Numbers(unittest.TestCase):
    def test_variations_are_every_combination_and_ranges_include_their_end(self):
        self.assertEqual(vary.values("h=0.24:0.27:0.01"), ("h", ["0.24", "0.25", "0.26", "0.27"]))
        self.assertEqual(vary.values("w=1:2:0.5mm"), ("w", ["1mm", "1.5mm", "2mm"]))
        self.assertEqual(vary.values("w=1mm, 2mm"), ("w", ["1mm", "2mm"]))
        self.assertEqual([vary.label(c) for c in vary.cases(["a=1,2", "b=3,4"])], ["a-1_b-3", "a-1_b-4", "a-2_b-3", "a-2_b-4"])
        for bad in ("h", "h=2:1:0.1", "h=1:2:0"):
            with self.assertRaises(SystemExit):
                vary.values(bad)

    def test_loss_tangent_is_constant_over_the_band(self):
        for er, tand, lo, hi in ((4.2, 0.035, 1e8, 5e9), (3.66, 0.0037, 5e7, 1e10), (4.7, 0.014, 2e9, 6e9)):
            e_inf, strength, tau = solve_rfsim.debye(er, tand, lo, hi)
            f = np.geomspace(lo, hi, 50)
            eps = e_inf + sum(s / (1 + 2j * np.pi * f * t) for s, t in zip(strength, tau))
            self.assertLess(np.abs(-eps.imag / eps.real / tand - 1).max(), 0.15)
            self.assertLess(np.abs(eps.real / er - 1).max(), 0.05)

    def test_moving_the_planes_of_a_matched_line_adds_its_length(self):
        f = np.linspace(1e9, 5e9, 5)
        k = 2 * np.pi * f * np.sqrt(3.0) / 299792458.0
        s = np.zeros((5, 2, 2), complex)
        s[:, 0, 1] = s[:, 1, 0] = np.exp(-1j * k * 0.020)
        out = solve_rfsim.shift_planes(f, s, np.full((5, 2), 50.0), np.full((5, 2), 3.0), [2.0, 3.0])
        self.assertTrue(np.allclose(out[:, 1, 0], np.exp(-1j * k * 0.025)))

    def test_the_quality_of_circuitrf_changes_its_mesh(self):
        """With its automatic mesh circuitRF takes no notice of the cells that are asked for."""
        d = types.SimpleNamespace(copper=box(0, 0, 10, 1), ports=[dict(x=0, y=.5, w=1, d=(1, 0)), dict(x=10, y=.5, w=1, d=(-1, 0))], vias=[], cu_t=0.035, diel=[dict(t=.5, er=3.66, tand=.004)])
        mesh = {}
        for q in ("fast", "normal", "fine"):
            with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, CIRCUITRF="false"):
                with self.assertRaises(SystemExit):
                    solve_circuitrf.solve(d, [1e9, 2e9], t, q)
                mesh[q] = json.loads((Path(t) / "workspace" / "board.cem").read_text())["PlanarMesh"]
        self.assertEqual([mesh[q]["Auto"] for q in ("fast", "normal", "fine")], [False, True, False])
        self.assertLess(mesh["fast"]["CellsPerWavelength"], mesh["fine"]["CellsPerWavelength"])

    def test_the_planes_of_circuitrf_come_from_its_log(self):
        t = "note: Port %d resolved to 10 basis function(s) across 3.062 mm of conductor; reference plane at x = %s mm, one cell in from the metal edge at %s mm."
        log = [t % (1, "33.29", "32.1"), "note: other", t % (2, "76.93", "78.11")]
        self.assertEqual(solve_circuitrf.planes(log, 2), [1.19, 1.18])
        with self.assertRaises(SystemExit):
            solve_circuitrf.planes(log[:1], 2)

    def test_the_baseline_is_not_the_odd_one_out(self):
        f = np.linspace(1e9, 2e9, 101)
        r = {k: dict(f=f, s=np.full((101, 2, 2), v, complex)) for k, v in (("openems", 0.7), ("mom25d", 0.51), ("circuitrf", 0.5), ("emerge", 0.49))}
        self.assertEqual(report.middle(r), "circuitrf")
        r["mom25d"]["s"], r["circuitrf"]["s"] = np.full((101, 2, 2), 0.5, complex), np.full((101, 2, 2), 0.72, complex)
        r["openems"]["s"], r["emerge"]["s"] = np.full((101, 2, 2), 0.73, complex), np.full((101, 2, 2), 0.74, complex)
        self.assertEqual(report.middle(r), "mom25d")                        # the others agree, but give more power out than in
        del r["mom25d"]
        self.assertIn(report.middle(r), r)                                  # none is sound: still one of them


class Commands(unittest.TestCase):
    @QUCS
    def test_redraw_of_a_circuit_folder_follows_the_schematic(self):
        with tempfile.TemporaryDirectory() as t:
            c = Path(t) / "open-stub"
            c.mkdir()
            for n in ("circuit.toml", "open_stub.sch", "open_stub.kicad_pcb", "open_stub.kicad_pro"):
                (c / n).write_bytes((ROOT.parent / "circuits/open-stub" / n).read_bytes())
            text = (c / "open_stub.sch").read_text()
            self.assertIn('"16.136 mm"', text)
            (c / "open_stub.sch").write_text(text.replace('"16.136 mm"', '"20.136 mm"'))
            size = lambda: np.ptp(main.read(c / "open_stub.kicad_pcb", Path(t) / "out", None).copper.bounds[1::2])
            before = size()
            p = subprocess.run([str(ROOT / "rfsolve"), "run", str(c), "--redraw", "--solvers", "mom25d", "--quality", "fast", "--points", "3"],
                               capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertAlmostEqual(size() - before, 4.0, 2)

    def test_mom25d_says_how_large_a_board_is_and_does_not_begin_a_giant(self):
        for n, asked, begins, note in ((5000, "", True, False), (50000, "", True, True), (478000, "", False, False), (478000, "1", True, True)):
            out = io.StringIO()
            with self.subTest(n=n, asked=asked), mock.patch.dict(os.environ, RFSOLVE_LARGE=asked), contextlib.redirect_stdout(out):
                with contextlib.nullcontext() if begins else self.assertRaisesRegex(SystemExit, "too large for a quick solve: 478,000 unknowns.*--large"):
                    solve_mom25d.sized(n, 0.083)
            self.assertIn("mesh: {:,} unknowns".format(n), out.getvalue())
            self.assertEqual("NOTE" in out.getvalue(), note)

    @KICAD
    def test_a_failed_solver_makes_the_command_fail_and_a_skipped_one_does_not(self):
        board = ROOT.parent / "circuits/line-50ohm/line_50ohm.kicad_pcb"
        for message, fails in (("skipped: the board has vias", False), ("SVD did not converge", True)):
            with self.subTest(message), tempfile.TemporaryDirectory() as t:
                a = argparse.Namespace(board=str(board), out=t, band="1:2", points=11, box=False, ports=None, roughness=None, metal=None, no_parts=False, close_gaps=0.0, allow_gaps=False, quality="fast",
                                       reference=None, baseline=None, redraw=False, fleet=False, solvers="mom25d", memory=None, minutes=None, threads=None)
                d = main.read(board, Path(t), None)
                with mock.patch.object(main, "read", return_value=d), mock.patch.object(main, "compare") as compare, mock.patch.object(
                        limits, "run", return_value=mock.Mock(returncode=1, stdout="", stderr=message)):
                    with self.assertRaisesRegex(SystemExit, "NOT EVERY SOLVER finished: mom25d") if fails else contextlib.nullcontext():
                        main.cmd_run(a)
                compare.assert_called_once()                               # what there is, is still compared

    @SHELL
    def test_a_missing_case_makes_vary_fail_after_it_has_shown_the_others(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "p.hzn").write_text("{}")
            cli = t / "cli"                                                # solves h=1 and fails at h=2
            cli.write_text('#!/bin/sh\ncase "$*" in version) echo stand-in;; *h=2*) exit 1;; *) for f; do case "$f" in *.s2p) out=$f;; esac; done\n'
                           'printf "# GHz S RI R 50\\n1 0 0 1 0 1 0 0 0\\n2 0 0 1 0 1 0 0 0\\n" > "$out";; esac\n')
            cli.chmod(0o755)
            designs = dict(designs=[dict(name="MoM", variables=[dict(name="h")], ports=[dict(modes=1), dict(modes=1)])])
            a = argparse.Namespace(project=str(t / "p.hzn"), vary=["h=1,2"], design=None, out=str(t / "o"), fleet=False, freq=None, cores=1, memory=None, minutes=None)
            (t / "o").mkdir()
            for f in ("measured.s2p", "h-2.s2p"):                          # somebody's own file, and one of an earlier run
                (t / "o" / f).write_text("keep")
            with mock.patch.object(vary, "CLI", str(cli)), self.assertRaisesRegex(SystemExit, "NOT EVERY CASE was solved: 1 of 2"):
                vary.run(a, lambda *x, **k: mock.Mock(returncode=0, stdout=json.dumps(designs), stderr=""))
            self.assertEqual([(t / "o" / f).read_text() for f in ("measured.s2p", "h-2.s2p")], ["keep"] * 2)
            self.assertNotIn("h=2", (t / "o" / "vary.csv").read_text())
            self.assertTrue((t / "o" / "vary.png").exists() and (t / "o" / "h-1.s2p").exists())

    @SHELL
    def test_a_wrong_band_and_a_missing_board_give_one_clear_line(self):
        for args in (["run", "x.kicad_pcb", "--band", "5:1"], ["check", "/nonexistent.kicad_pcb"]):
            p = subprocess.run([str(ROOT / "rfsolve"), *args], capture_output=True, text=True, cwd=tempfile.gettempdir())
            self.assertNotEqual(p.returncode, 0)
            self.assertNotIn("Traceback", p.stderr, args)


class Threads(unittest.TestCase):
    def test_a_thread_count_reaches_openems_and_nothing_else(self):
        """`--threads N` sets the engine's threads; without it openEMS gets 4, or less where there are less. EMerge gets no such key."""
        import solve_rfsim
        def got(threads, omp="", cpus=16, solver="openems"):
            with mock.patch.dict(os.environ, OMP_NUM_THREADS=omp), mock.patch("os.cpu_count", lambda: cpus):
                return solve_rfsim.with_threads({"settings": {}}, solver, threads)["settings"].get("threads")
        self.assertEqual([got(16), got(8, "2"), got(None), got(None, "12"), got(None, "2"), got(None, "2,1"), got(None, cpus=2)], [16, 8, 4, 4, 2, 2, 2])
        self.assertIsNone(got(16, solver="emerge"))


if __name__ == "__main__":
    unittest.main()
