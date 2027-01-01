"""A schematic from a layout: made shapes with known parts, what is refused, and the examples. All shapes are made up."""
import json
import math
import os
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
for k in ("DISPLAY", "WAYLAND_DISPLAY"):
    os.environ.pop(k, None)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import numpy as np  # noqa: E402
from shapely.affinity import rotate, scale  # noqa: E402
from shapely.geometry import LineString, Point, Polygon, box  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

import microstrip  # noqa: E402
from needs import KICAD  # noqa: E402
import qucs_drawing  # noqa: E402
import test_native_sonnet  # noqa: E402
import tidy  # noqa: E402
from formats import circuitrf, drawings, recognized, table  # noqa: E402
from formats.records import Dielectric, Element, Layout, Part, Port, Refused, Signal, Via  # noqa: E402
from schematic import EARTH  # noqa: E402

CIRCUITS = ROOT.parent / "circuits"
W, H, ER = 1.1, 0.508, 3.66
TWO = [(0, W / 2), (20, W / 2)]
LINE = (0, 0, 20, W)
UPPER = [(0, W / 2), (20, 1.5 * W + 0.2)]
BESIDE = [(0, 0, 15, W), (5, W + 0.2, 20, 2 * W + 0.2)]             # coupled from 5 to 15 mm
# name: copper, ports, vias, the parts that must come out
MADE = {
    "line": ([LINE], TWO, (), [("MLI", W, 20)]),
    "cross": ([LINE, (9.5, -6, 10.5, 7.1)], TWO, (), [("MCR", W, 1), ("MLI", 1, 6), ("MLI", 1, 6), ("MLI", W, 9.5), ("MLI", W, 9.5)]),
    "tee": ([LINE, (9.5, W, 10.5, 7.1)], TWO, (), [("MTE", W, W, 1), ("MLI", 1, 6), ("MLI", W, 9.5), ("MLI", W, 9.5)]),
    "square bend": ([(0, 0, 10, W), (10 - W, 0, 10, 12)], [(0, W / 2), (10 - W / 2, 12)], (), [("MBN", W, "square"), ("MLI", W, 8.9), ("MLI", W, 10.9)]),
    "cut bend": ([[(0, 0), (8.9, 0), (10, W), (10, 12), (8.9, 12), (8.9, W), (0, W)]], [(0, W / 2), (10 - W / 2, 12)], (), [("MBN", W), ("MLI", W, 8.9), ("MLI", W, 10.9)]),
    "step": ([(0, 0, 10, W), (10, 0.25, 20, 0.85)], [(0, W / 2), (20, 0.55)], (), [("MLI", 0.6, 10), ("MLI", W, 10), ("MST", W, 0.6)]),
    "plate": ([(0, 0, 10, W), (10, -2, 16, W + 2), (16, 0, 26, W)], [(0, W / 2), (26, W / 2)], (), [("MLI", W, 10), ("MLI", W, 10), ("MLI", W + 4, 6), ("MST", W, W + 4), ("MST", W + 4, W)]),
    "taper": ([(0, 0, 8, W), [(8, 0), (12, -1), (12, W + 1), (8, W)], (12, -1, 20, W + 1)], TWO, (), [("MLI", W, 8), ("MLI", W + 2, 8), ("MTAPER", W, W + 2, 4)]),
    "coupled": (BESIDE, UPPER, (), [("MCP", W, 10, 0.2), ("MLI", W, 5), ("MLI", W, 5)]),
    "hairpin": ([(0, 0, 12, W), (12 - W, 0, 12, 3.3), (0, 2.2, 12, 3.3)], [(0, W / 2), (0, 2.75)], (), [("MBN", W, "square"), ("MBN", W, "square"), ("MCP", W, 10.9, W), ("MLI", W, W)]),
    "via at the end": ([LINE, (9.4, W, 10.6, W + 4)], TWO, [(10, W + 4, 0.3)], [("MLI", 1.2, 4), ("MLI", W, 9.4), ("MLI", W, 9.4), ("MTE", W, W, 1.2), ("MVH", 0.3)]),
    "larger via": ([LINE, (9.4, W, 10.6, W + 4)], TWO, [(10, W + 4, 0.6)], [("MLI", 1.2, 4), ("MLI", W, 9.4), ("MLI", W, 9.4), ("MTE", W, W, 1.2), ("MVH", 0.6)]),
    "via on the way": ([LINE], TWO, [(7, W / 2, 0.3)], [("MLI", W, 7), ("MLI", W, 13), ("MVH", 0.3)]),
    "gap": ([(0, 0, 10, W), (10.2, 0, 20, W)], TWO, (), [("C",), ("C",), ("C",), ("MLI", W, 10), ("MLI", W, 9.8)]),
}


def layout(*copper, ports, vias=(), w=W, move=lambda g: g, **k):
    g = unary_union([Polygon(c) if isinstance(c, list) else box(*c) for c in copper])
    at = lambda p: move(Point(*p[:2])).coords[0]
    return Layout("made", [Signal(move(g), 0.035, [Dielectric(H, ER, 0.0037)], 1.5)], [Port(*at(p), w) for p in ports], [Via(*at(v), v[2]) for v in vias], **{"band": (1, 8), **k})


def parts_of(sch):
    return sorted((p.kind, *(round(v[3], 3) for v in p.sizes.values())) + (("square",) if p.square else ()) for p in sch.parts if isinstance(p, Element) and p.kind not in ("PORT", "GND"))


class Synthesis(unittest.TestCase):
    """Every shape that would come out as another circuit must be refused."""

    def recognize(self, l):
        """Our own way, as on a computer without circuitRF."""
        with mock.patch.object(circuitrf, "missing", return_value="not here"), mock.patch.object(recognized, "_circuitrf", side_effect=AssertionError("circuitRF was asked")):
            s, messages = recognized.recognize(l)
        self.assertEqual((messages[0].code, messages[0].level), ("recognized", "approximated"))
        return s

    def right(self, s, key):
        with tempfile.TemporaryDirectory() as t:
            files, said, expect = drawings.write(s, key, Path(t))
            self.assertEqual(drawings.compare(key, drawings.wanted(s, key), files[0], expect)[1], [])     # also with the program's own netlist, if it is here
            self.assertNotIn("laid out anew", " ".join(m.text for m in said))

    def test_each_shape_has_the_sizes_of_the_copper_however_it_lies(self):
        same = lambda x: sorted((q[0], *sorted(q[1:3]), *q[3:]) if q[0] in ("MST", "MTAPER", "MCR") else q for q in x)      # which one is the first depends on how it lies
        for name, (copper, ports, vias, expected) in MADE.items():
            for way, move in (("as drawn", lambda g: g), ("turned", lambda g: rotate(g, 90, (0, 0))), ("mirrored", lambda g: scale(g, -1, 1, origin=(0, 0)))):
                with self.subTest(name, way=way):
                    s = self.recognize(layout(*copper, ports=ports, vias=vias, move=move))
                    self.assertEqual(same(parts_of(s)), same([tuple(round(v, 3) if not isinstance(v, str) else v for v in x) for x in expected]))
                    self.assertEqual(sorted(p.num for p in s.parts if p.kind == "PORT"), [1, 2])
                    self.right(s, "netlist")

    def test_each_shape_is_right_in_every_program(self):
        for name, (copper, ports, vias, _) in MADE.items():
            s = self.recognize(layout(*copper, ports=ports, vias=vias))
            for key in drawings.PROGRAM:
                if key != "netlist":
                    with self.subTest(name, to=key):
                        self.right(s, key)

    def test_coupled_lines_have_their_nets_at_the_right_corners(self):
        p = {x.name: x for x in self.recognize(layout(*BESIDE, ports=UPPER)).parts}
        nets = {k: set(p[k].nets) for k in ("TL1", "TL2", "P1", "P2")}
        left, left2, right2, right = p["CL1"].nets                           # the first line is the upper one on the screen: the line of port 2
        self.assertEqual((left2 in nets["TL1"], right in nets["TL2"]), (True, True))
        self.assertEqual(len({left, left2, right2, right}), 4)
        self.assertTrue(nets["P1"] < nets["TL1"] and nets["P2"] < nets["TL2"])
        self.assertFalse({left, right2} & set().union(*nets.values()))       # the two open ends

    def test_a_gap_has_the_capacitances_of_its_formula(self):
        copper, ports, vias, _ = MADE["gap"]
        s = self.recognize(layout(*copper, ports=ports))
        p = {x.name: x for x in s.parts if x.kind == "C"}
        for name, v in zip(("Gap1", "Gap1a", "Gap1b"), microstrip.gap(W, W, 0.2, H, ER)):
            self.assertAlmostEqual(p[name].value[1] / v, 1, 3)
        self.assertEqual([p[k].nets[1] == EARTH for k in ("Gap1", "Gap1a", "Gap1b")], [False, True, True])
        self.assertEqual([p["Gap1a"].nets[0], p["Gap1b"].nets[0]], p["Gap1"].nets)
        self.assertIn("not real components", " ".join(s.notes))

    def test_parts_end_where_their_copper_ends(self):
        part = lambda name, value, a, b: Part(name, value, "0402", [(*a, .5, .5), (*b, .5, .5)])
        m, two = W / 2, [(0, 0, 9.7, W), (10.3, 0, 20, W)]
        down = [(0, 0, 20, W), (9.7, W + .5, 10.3, W + 2)]
        made = {"in line": (two, TWO, (), [part("C1", 1e-12, (9.5, m), (10.5, m))], {"C1": ("TL1", "TL2")}),
                "turned": ([(0, 0, W, 9.7), (0, 10.3, W, 20)], [(m, 0), (m, 20)], (), [part("R1", 50.0, (m, 10.5), (m, 9.5))], {"R1": ("TL1", "TL2")}),
                "narrow pads": ([(0, 0, 9, W), (9, .3, 9.7, .8), (10.3, .3, 11, .8), (11, 0, 20, W)], TWO, (), [part("L1", 2e-9, (9.4, m), (10.6, m))], {"L1": ("TL2", "TL3")}      # its pads are short lines, with the steps behind them
                               ),
                "to ground": (down, TWO, [(10, W + 1.7, .3)], [part("C1", 1e-12, (10, W - .2), (10, W + .8))], {"C1": ("TL1", "TL2", "TL3")}),
                "side by side": (two, TWO, (), [part("C1", 1e-12, (9.5, .3), (10.5, .3)), part("R1", 50.0, (9.5, .8), (10.5, .8))], {"C1": ("R1", "TL1", "TL2"), "R1": ("C1", "TL1", "TL2")})}
        for name, (copper, ports, vias, parts, expected) in made.items():
            with self.subTest(name):
                s = self.recognize(layout(*copper, ports=ports, vias=vias, parts=parts))
                self.assertFalse(any(p.name.startswith("Gap") for p in s.parts))      # the part takes the place of the gap
                at = {p.name: p for p in s.parts if isinstance(p, Element)}
                for p in parts:
                    self.assertAlmostEqual(at[p.name].value[1] / p.value, 1, 5)
                    self.assertEqual(len(set(at[p.name].nets)), 2)
                    beside = {n for n, q in at.items() if n != p.name and set(q.nets) & set(at[p.name].nets) - {EARTH}}
                    self.assertEqual(beside, set(expected[p.name]))
                for key in ("qucs", "netlist", "ltspice"):
                    self.right(s, key)
        wrong = lambda *a, **k: self.recognize(layout(*a, ports=TWO, **k))
        for why, copper, p in (("copper joins", [LINE], part("R1", 1.0, (9, m), (11, m))), ("no copper at its pad", two, part("R1", 1.0, (10, m), (10.5, m))), ("neither along", two, part("R1", 1.0, (9.5, .2), (10.5, .9)))):
            with self.subTest(why), self.assertRaisesRegex(Refused, "R1 .*" + why):
                wrong(*copper, parts=[p])

    def test_the_formula_of_the_gap(self):
        # what Qucsator-RF of Qucs-S 24.4 gives for its MGAP at 0.1 GHz, in fF: W1, W2, S, height in mm, er
        for *sizes, expected in ((.25, .25, .15, .254, 3.6, (3.393, 3.819, 3.819)), (.25, .5, .15, .254, 3.6, (4.473, 3.002, 7.752)), (1.1, .6, .3, .508, 3.66, (10.34, 16.7, 7.077)),
                                 (1, 1, .5, 1.6, 4.4, (25.65, 14.39, 14.39)), (.6, .6, .1, .635, 10.2, (34.34, 8.878, 8.878))):
            for got, v in zip(microstrip.gap(*sizes), expected):
                self.assertAlmostEqual(got * 1e15 / v, 1, 3)
        far = microstrip.gap(W, W, 20, H, ER)                               # far apart: two open ends
        self.assertLess(far[0], 1e-20)
        self.assertAlmostEqual(far[1] / microstrip.open_end(W, H, ER), 1, 3)
        near = [microstrip.gap(W, W, s, H, ER) for s in (0.05, 0.1, 0.2, 0.4)]
        self.assertEqual([c[0] for c in near], sorted((c[0] for c in near), reverse=True))
        self.assertEqual([c[1] for c in near], sorted(c[1] for c in near))
        longer = microstrip.open_end(W, H, ER) * microstrip.C0 * microstrip.er_eff_z0(W, H, ER)[1] / microstrip.er_eff_z0(W, H, ER)[0] ** 0.5 * 1e3 / H
        self.assertTrue(0.3 < longer < 0.6, longer)                         # an open end is about 0.4 board heights long

    def test_what_has_no_circuit_model_is_a_box_or_refused_with_its_reason(self):
        unlike = lambda s: [(0, 0, 15, W), (5, W + s, 20, W + s + 0.5)]
        m = W / 2
        for why, pins, l in (("3 coupled lines", 6, layout((0, 0, 12, W), (0, 1.3, 10, 2.4), (0, 2.6, 10, 3.7), ports=[(0, m), (10, 3.15)])),
                             ("2 coupled lines, 0.5, 1.1 mm wide, 0.2 mm apart", 4, layout(*unlike(0.2), ports=[(0, m), (20, W + 0.45)])),
                             ("one width for both", 2, layout((0, 0, 10, W), (8, 0, 10, 12), ports=[(0, m), (9, 12)])),
                             ("one width for both", 4, layout((0, 0, 10, W), (10, -5, 11, 7), (11, 0, 21, 0.8), ports=[(0, m), (21, 0.4)])),
                             ("with a via of 0.3 mm", 4, layout(LINE, (9.5, -6, 10.5, 7.1), ports=TWO, vias=[(10, 0.55, 0.3)])),
                             ("where 3 lines of", 3, layout((0, 0, 10, 3), (10, 0, 20, W), (10, 1.9, 20, 3), ports=[(0, 1.5), (20, m)]))):
            with self.subTest(why, pins=pins), tempfile.TemporaryDirectory() as t:
                s = self.recognize(l)
                (box_, note, _), = s.unknown
                self.assertEqual((box_.kind, len(box_.nets), len(box_.pins), len(box_.model[2])), ("BOX", pins, pins, pins))
                self.assertIn(why, note)
                self.assertTrue(all(s.count[n] > 1 or "Port" in n for n in box_.nets if n != EARTH) or why.startswith(("2", "3", "where", "with")))
                with self.assertRaisesRegex(Refused, "--allow placeholders draws a box"):
                    drawings.write(s, "netlist", Path(t))
                files, said, expect = drawings.write(s, "netlist", Path(t), ("placeholders",))
                self.assertIn("1 placeholders", str(said[0]))
                self.assertFalse(any("laid out anew" in str(x) for x in said), said)
                self.assertEqual(drawings.compare("netlist", drawings.wanted(s, "netlist", ("placeholders",)), files[0], expect)[1], [])
        for why, l in (("port P2 is not", layout(LINE, ports=[(0, m), (10, 0)])),
                       ("R1 has no two pads", layout(LINE, ports=TWO, parts=[Part("R1", 50.0, "0402", [])]))):
            with self.subTest(why), self.assertRaisesRegex(Refused, why):
                self.recognize(l)
        s = self.recognize(layout(*unlike(0.8), ports=[(0, W / 2), (20, W + 1.05)]))      # far apart: only a note
        self.assertRegex(" ".join(s.notes), "1.6 board heights apart, so their coupling is left out")

    def step(self, wide, narrow, up):
        s = Layout("made", [Signal(unary_union([box(0, 0, 10, wide), box(10, up, 20, up + narrow)]), 0.035, [Dielectric(H, ER, 0.0037)], 1.5)],
                   [Port(0, wide / 2, wide), Port(20, up + narrow / 2, narrow)], band=(1, 8))
        return s, self.recognize(s)

    def test_a_step_with_a_common_edge_gets_its_inductance_in_qucs_only(self):
        for wide, narrow, up, edge in ((1.112, 0.6, 0, True), (1.112, 0.6, 0.512, True), (3.0, 1.112, 0, True), (1.112, 0.6, 0.256, False), (1.112, 0.6, 0.1, False)):
            with self.subTest(wide=wide, up=up), tempfile.TemporaryDirectory() as t:
                _, s = self.step(wide, narrow, up)
                self.assertEqual([p.common_edge for p in s.parts if p.kind == "MST"], [edge])
                for p in s.parts:
                    if p.kind == "MLI":
                        self.assertAlmostEqual(p.sizes["L"][3], 10, 3)
                self.assertEqual(any("out of line" in n for n in s.notes), up == 0.1)
                files, said, expect = drawings.write(s, "qucs", Path(t))
                self.assertEqual(drawings.compare("qucs", drawings.wanted(s, "qucs"), files[0], expect)[1], [])
                extra = [p.value[1] for p in qucs_drawing.read(files[0]).parts if p.kind == "L"]
                self.assertEqual(any("share an edge" in m.text for m in said), edge)
                self.assertEqual(len(extra), edge)
                if edge:
                    more = microstrip.step_inductance(wide, narrow, H, ER, True) - microstrip.step_inductance(wide, narrow, H, ER, False)
                    self.assertAlmostEqual(extra[0] / more, 1, 3)
                self.assertFalse([p for p in drawings.wanted(s, "ltspice").parts if p.kind == "L"])

    def slanted(self, points, move=lambda g: g):
        l = layout(LINE, ports=[points[0], points[-1]], move=move)
        l.top.copper = move(LineString(points).buffer(W / 2, cap_style="flat", join_style="mitre"))
        return l

    def test_a_slanted_line_is_as_long_as_its_middle(self):
        arc = lambda a, b: [(8 + 5 * math.cos(math.radians(d)), 5 + 5 * math.sin(math.radians(d))) for d in np.linspace(a, b, 25)]
        made = {"to the side": [(0, 0), (8, 0), (14, 6), (22, 6)], "round a corner": [(0, 0), (8, 0), (12, 4), (12, 12)], "a short one": [(0, 0), (8, 0), (9, 1), (9, 9)],
                "30 degrees": [(0, 0), (8, 0), (18, 5.77), (26, 5.77)], "there and back": [(0, 0), (6, 0), (9, 3), (12, 3), (15, 0), (22, 0)],
                "an arc": [(0, 0), *arc(-90, 0), (13, 13)], "half a turn": [(0, 0), *arc(-90, 90), (0, 10)]}
        for name, points in made.items():
            for way, move in (("as drawn", lambda g: g), ("turned", lambda g: rotate(g, 90, (0, 0))), ("mirrored", lambda g: scale(g, -1, 1, origin=(0, 0)))):
                with self.subTest(name, way=way):
                    s = self.recognize(self.slanted(points, move))
                    self.assertEqual({q[0] for q in parts_of(s)}, {"MLI"})
                    self.assertFalse(s.unknown)
                    self.assertAlmostEqual(sum(q[2] for q in parts_of(s)) / LineString(points).length, 1, 2)
                    for key in drawings.PROGRAM if way == "as drawn" else ("netlist",):
                        self.right(s, key)

    def test_what_only_looks_like_a_slanted_line_is_none(self):
        side = [(0, 0), (8, 0), (14, 6), (22, 6)]
        near = self.slanted(side)                                           # a second one beside it: they couple
        near.top.copper = near.top.copper.union(LineString([(0, 1.4), (7.42, 1.4), (13.42, 7.4), (22, 7.4)]).buffer(W / 2, cap_style="flat", join_style="mitre"))
        via = self.slanted(side)
        via.vias.append(Via(11, 3, 0.3))
        wide = self.slanted(side)                                           # a bulge half way
        wide.top.copper = wide.top.copper.union(Point(11, 3).buffer(0.8))
        for name, l in (("near", near), ("via", via), ("wide", wide)):
            with self.subTest(name):
                self.assertTrue(self.recognize(l).unknown)
        far = self.slanted(side)                                            # two board heights away: a line, and a note
        far.top.copper = far.top.copper.union(box(12, -1, 20, 2.0))
        s = self.recognize(far)
        self.assertTrue(any("slanted" in n and "couple" in n for n in s.notes), s.notes)

    @unittest.skipIf(circuitrf.missing(True), "needs circuitRF")
    def test_circuitrf_finds_the_same_parts_and_is_asked_only_for_other_shapes(self):
        for name in ("line", "cross", "square bend", "cut bend", "step", "via at the end", "larger via"):
            copper, ports, vias, _ = MADE[name]
            with self.subTest(name):
                l = layout(*copper, ports=ports, vias=vias)
                self.assertEqual(Counter(parts_of(recognized.by_circuitrf(l)[0])), Counter(parts_of(self.recognize(l))))
        l = Layout("made", [Signal(LineString([(0, 0), (10, 10)]).buffer(W / 2, cap_style=2), 0.035, [Dielectric(H, ER, 0.0037)], 1.5)], [Port(0, 0, W), Port(10, 10, W)], band=(1, 8))
        with self.assertRaisesRegex(Refused, "copper of another shape.*circuitRF, which is not here, may know it"):
            self.recognize(l)
        s, messages = recognized.recognize(l)
        self.assertEqual([k[0] for k in parts_of(s)], ["MLI"])
        self.assertIn("by circuitRF", messages[0].text)

    def test_two_lines_at_one_edge_are_one_point_only_if_allowed(self):
        l = layout((0, 0, 2.5, -12), (0, 0, .5, 4), (2, 0, 2.5, 4), (-8, 3.5, .5, 4), (2, 3.5, 10, 4), ports=[(-8, 3.75), (10, 3.75)], w=.5)
        boxed, _ = recognized.recognize(l)
        self.assertEqual(len(boxed.unknown), 1)
        s, messages = recognized.recognize(l, joints=True)
        self.assertFalse(s.unknown)
        self.assertIn("joints", [m.code for m in messages])
        pins = {p.name: p.nets for p in s.parts if isinstance(p, Element)}
        self.assertEqual(max(Counter(n for nets in pins.values() for n in nets).values()), 3)          # the stub and both thin lines on one net

    @unittest.skipIf(table.missing("kicad", True), "needs KiCad")
    def test_the_examples_give_the_sizes_of_their_own_schematics(self):
        for name in ("open-stub", "shorted-stubs", "line-50ohm", "coupled-line-filter"):
            (l, _), = table.read(CIRCUITS / name)
            own = qucs_drawing.read(next((CIRCUITS / name).glob("*.sch")))
            sizes = lambda s: sorted((p.kind, *(v[3] for v in p.sizes.values())) for p in s.parts if isinstance(p, Element) and p.kind in ("MLI", "MTE", "MCP"))
            s = self.recognize(l)
            a, b = sizes(s), sizes(own)
            self.assertEqual([x[0] for x in a], [x[0] for x in b], name)
            for x, y in zip(a, b):
                for u, v in zip(x[1:], y[1:]):
                    self.assertAlmostEqual(u, v, delta=0.011, msg=name)
            for key in drawings.PROGRAM:
                with self.subTest(name, to=key):
                    self.right(s, key)

    @KICAD
    def test_a_series_chain_is_drawn_in_one_row(self):
        """The coupled-line filter is a line, four coupled sections in series and a line. A person draws that in one row, not as a staircase."""
        (l, _), = table.read(CIRCUITS / "coupled-line-filter")
        s = self.recognize(l)
        coupled = [p for p in s.parts if p.kind == "MCP"]
        self.assertEqual(len(coupled), 4)
        self.assertEqual(len({round(p.at[1], 3) for p in coupled}), 1, [(p.name, p.at) for p in coupled])
        rails = {round(q[1], 3) for p in coupled for q in p.pins}
        self.assertEqual(len(rails), 2)
        self.assertLessEqual({round(q[1], 3) for p in s.parts if p.kind in ("MLI", "MST", "PORT") for q in p.pins}, rails)
        for key in ("circuitrf-sch", "ltspice"):
            self.right(s, key)

    @KICAD
    def test_circuitrf_draws_it_close_together(self):
        """Parts keep their connections (right() asks circuitRF too) and stand apart by no more than their texts need."""
        for name, wide, high in (("coupled-line-filter", 60, 4), ("open-stub", 40, 10), ("branch-line", 65, 40)):
            with self.subTest(name), tempfile.TemporaryDirectory() as t:
                s = self.recognize(table.read(CIRCUITS / name)[0][0])
                self.right(s, "circuitrf-sch")
                c = json.loads(drawings.write(s, "circuitrf-sch", Path(t))[0][0].read_text())
                for k, most in ((0, wide), (1, high)):
                    v = [p[k] / c["GridSize"] for w in c["Wires"] for p in w["Points"]]
                    self.assertLessEqual(max(v) - min(v), most)

    def test_shorter_wires_touch_nothing_new(self):
        part = lambda x, y: tidy.Part((x, y), [(-2, 0), (2, 0)], (-2, -1, 2, 1), (0, 0, 0, 0))
        a, b, c = part(0, 0), part(40, 10), part(20, 10)                    # c, joined to nothing, is in the way of b
        wires = tidy.tidy([a, b, c], {((2, 0), (30, 0)): "", ((30, 0), (30, 10)): "", ((30, 10), (38, 10)): ""})
        self.assertEqual(len({p.at for p in (a, b, c)}), 3)
        self.assertFalse(any(abs(p.at[0] - q.at[0]) <= 4 and abs(p.at[1] - q.at[1]) <= 2 for p, q in ((a, b), (b, c), (a, c))))
        ends = [p for w in wires for p in w]
        self.assertTrue((a.at[0] + 2, a.at[1]) in ends and (b.at[0] - 2, b.at[1]) in ends)

    @unittest.skipIf(table.missing("kicad", True), "needs KiCad")
    def test_a_layout_that_goes_to_a_layout_format_too_only_says_why_it_has_no_schematic(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        f = test_native_sonnet.folded(Path(t.name) / "folded.sonx")
        (l, _), (s, _) = table.read(f, {}, ("layout", "schematic"))           # three coupled lines: a schematic with a place to finish
        self.assertEqual((type(l), len(s.unknown)), (Layout, 1))
        no = mock.patch.object(recognized, "recognize", side_effect=Refused("no schematic from this layout: because"))
        no.start()
        self.addCleanup(no.stop)
        (l, messages), = table.read(f, {}, ("layout", "schematic"))
        self.assertIsInstance(l, Layout)
        self.assertIn("no-schematic", [m.code for m in messages])
        (_, (m,)), = table.read(f, {}, ("schematic",))
        self.assertEqual(m.level, "refused")
        no.stop()
        kinds = [type(o).__name__ for o, _ in table.read(CIRCUITS / "open-stub", {}, ("layout", "schematic"))]
        self.assertEqual(kinds, ["Layout", "Schematic"])


if __name__ == "__main__":
    unittest.main()
