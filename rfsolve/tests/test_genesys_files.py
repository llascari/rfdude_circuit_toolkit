"""What many workspaces of Genesys have and the examples here do not: copper drawn by hand, other kinds of ports, mirrored parts, values that can be tuned.
All designs here are made up, with invented numbers."""
import dataclasses
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "core"), str(ROOT / "tests")]
import numpy as np  # noqa: E402
from shapely import set_precision  # noqa: E402
from shapely.geometry import box  # noqa: E402

import convert  # noqa: E402
import devices  # noqa: E402
import genesys_drawing  # noqa: E402
import ltspice  # noqa: E402
import read_dxf  # noqa: E402
import read_genesys  # noqa: E402
import test_rfsolve  # noqa: E402
import write_ltspice  # noqa: E402
import write_sonnet  # noqa: E402
from formats import drawings, table  # noqa: E402
from formats.geometry import edge_distance, union  # noqa: E402
from formats.records import Dielectric, Element, Layout, Part, Port, Refused, Signal  # noqa: E402

polygon = lambda *p, end=0: struct.pack("<BBHH", 5, 1, 2, len(p)) + b"".join(struct.pack("<2f", *q) for q in p) + struct.pack("<H", end)
em_port = lambda n, x, y, sort: struct.pack("<BBH6fI2H", 11, 1, 2, x, y, 0, 0, 0, 0.5, 0, n, sort)


class Layouts(unittest.TestCase):
    def read(self, shapes=test_rfsolve.Genesys.SHAPES[:1], change=lambda b: b, **k):
        lay = read_genesys.layout(test_rfsolve.Genesys.words(change(test_rfsolve.Genesys.block(shapes, **k))))
        return lay, read_genesys.copper(lay)

    def test_a_polygon_drawn_by_hand_on_copper_is_refused_and_said_so(self):
        """Not read yet: no own layout of the maintainer has one. It is refused, not taken as copper."""
        for more in ([polygon((7, 3), (10, 3), (10, 9), (7, 9), (7, 3)), em_port(0, 2, 6, 0)], [polygon((0, 0), (4, 0), (4, 4), (0, 4), (0, 0)), em_port(0, 0, 2, 0)]):
            with self.assertRaisesRegex(ValueError, "copper drawn as a polygon by hand, which rfsolve does not read yet"):
                self.read(more=more)

    def test_a_polygon_that_is_not_understood_is_refused(self):
        for bad in (polygon(), polygon((0, 0), (1, 1)), polygon((0, 0), (1, 0), (1, 1), end=7)):
            with self.assertRaisesRegex(ValueError, "its shapes were not found"):
                self.read(more=[bad])

    def test_holes_drawn_on_a_slot_layer_are_not_taken_for_copper(self):
        name = struct.pack("<H", 3) + b"TOP" + bytes([3, 255, 0, 0, 0])
        with self.assertRaisesRegex(ValueError, "TOP is marked as a slot layer"):
            self.read(change=lambda b: b.replace(name + b"\0", name + b"\x80"), more=[em_port(0, 2, 6, 0)])

    def test_ports_that_do_not_go_to_the_ground_below_are_refused(self):
        for sort in (0, 2):
            self.assertEqual(self.read(more=[em_port(0, 2, 6, sort)])[1][1], [(2, -6)])
        for sort, word in ((1, "without its line taken out"), (3, "differential"), (4, "common mode"), (5, "ground reference"), (6, "coplanar")):
            with self.assertRaisesRegex(ValueError, word):
                self.read(more=[em_port(0, 2, 6, 0), em_port(1, 7, 6, sort)])

    def test_copper_from_a_layout_is_not_bound_to_a_grid(self):
        small = set_precision(box(1.0271, 2.1021, 1.8771, 2.7421), 1e-4)
        self.assertAlmostEqual(union([small]).area, 0.85 * 0.64, 6)         # it was gone before, without a word
        _, (metal, *_) = self.read(more=[em_port(0, 2, 6, 0)])
        self.assertAlmostEqual(metal.buffer(1e-5).area, metal.area, 2)

    def test_a_crack_as_fine_as_a_hair_is_no_difference_and_a_real_gap_is(self):
        whole, left = box(0, 0, 4, 1), box(0, 0, 2, 1)
        self.assertLess(edge_distance(whole, left.union(box(2.0005, 0, 4, 1))), 1e-3)
        self.assertGreater(edge_distance(whole, left.union(box(2.1, 0, 4, 1))), 0.4)

    def test_a_solder_mask_is_left_out_only_if_that_is_allowed(self):
        lay = Layout("x", [Signal(box(0, 0, 5, 1), 0.018, [Dielectric(0.5, 3.5, 0.002)])], [Port(0, 0.5, 1), Port(5, 0.5, 1)], band=(1, 2), mask=[Dielectric(0.02, 4, 0.02)])
        for key in ("sonnet", "dxf"):
            with self.subTest(key), tempfile.TemporaryDirectory() as t:
                with self.assertRaisesRegex(Refused, r"mask \(0.02 mm of er 4\).*--allow mask"):
                    table.write(lay, key, Path(t))
                files, said = table.write(lay, key, Path(t), ("mask",))
                self.assertTrue(files[0].exists())
                self.assertEqual([m.level for m in said if "mask" in m.text and "lower in frequency" in m.text], ["lost"])

    def test_a_board_has_the_copper_of_the_pads_of_its_parts(self):
        lay = Layout("x", [Signal(box(0, 0, 2, 1).union(box(3, 0, 5, 1)), 0.018, [Dielectric(0.5, 3.5, 0.002)])], [Port(0, 0.5, 1), Port(5, 0.5, 1)],
                     parts=[Part("R1", 100.0, "", [(2, 0.5, 0.4, 0.4), (3, 0.5, 0.4, 0.4)])], band=(1, 2))
        self.assertAlmostEqual(table.module("kicad").with_pads(lay).area, 4 + 2 * 0.2 * 0.4, 4)
        if table.module("kicad").missing(True):
            self.skipTest("no KiCad here")
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "k").mkdir()
            files, messages = table.write(lay, "kicad", Path(t) / "k")[:2]
            self.assertIn("reach up to 0.2 mm beyond", " ".join(m.text for m in messages))
            _, d = convert._read_layout(lay, "kicad", dict(allow=[]), files[0], messages)
            self.assertEqual(d.wrong, [])

    def test_a_port_that_looks_at_other_copper_does_not_go_to_sonnet(self):
        from types import SimpleNamespace
        ring = box(0, 0, 20, 20).difference(box(1, 1, 19, 19)).difference(box(9, -1, 11, 1))          # open below; the line of port 1 would close it
        d = SimpleNamespace(parts=[], copper=ring, bounds=ring.bounds, box=None, h=1.0, ports=[dict(x=11, y=0.5, w=1.0, d=(1, 0))], vias=[], diel=[dict(t=1.0, er=2.0, tand=0)],
                            cu_t=0.018, rough=None)
        with self.assertRaisesRegex(SystemExit, "port 1 to the wall of the box would run over other copper"):
            write_sonnet.text(d, (1, 2))


def unit_of(model, par):
    """The unit code that Genesys writes with a parameter of a made-up part: lengths in m, R in ohm, L in H, C in F. A part with no unit code has none in the file."""
    lines = model in read_genesys.LINES or model in ("TLE", "TLP", "MVH", "MBN", "MCR", "MST", "MEN")
    if lines and par in ("W", "L", "S", "LEN", "W1", "W2", "WS", "WT", "WC", "R"):
        return "<Unit>6004</Unit>"
    return {"R": "<Unit>2001</Unit>", "L": "<Unit>4003</Unit>", "C": "<Unit>5006</Unit>", "Cm": "<Unit>5006</Unit>", "Co": "<Unit>5006</Unit>"}.get(par, "")


class Drawings(unittest.TestCase):
    @staticmethod
    def design(parts, wires=(), equations=""):
        """parts: (name, model, nets, (x, y, angle, mirror), {parameter: formula}). A pin 1 is at (x, y)."""
        d = lambda k, v: "<%s><T>Double</T><D>%s</D></%s>" % (k, v, k)
        x = '<Item Type="Design" XName="d">'
        for name, model, nets, (px, py, turn, mirror), par in parts:
            x += '<Item Type="Part" XName="%s"><Model>%s</Model><Netlist>%s</Netlist>' % (name, model, "|".join("Port_%d,%s" % (k + 1, n) for k, n in enumerate(nets.split())))
            x += "".join('<Item Type="PartParam" XName="%s"><DataEntry>%s</DataEntry>%s</Item>' % (k, v, unit_of(model, k)) for k, v in par.items()) + "</Item>"
            x += '<Item Type="SchPart" XName="s%s"><Designator>%s</Designator>%s</Item>' % (name, name, d("PosX", px) + d("PosY", py) + d("Rotate", turn) + d("Mirror", mirror))
        for i, (px, py, dx, dy) in enumerate(wires):
            x += '<Item Type="SchConnector" XName="c%d">%s<Coords>%s</Coords></Item>' % (i, d("PosX", px) + d("PosY", py), test_rfsolve.Genesys.array("Array_Dbl64", [4], [0, 0, dx, dy]))
        return read_genesys.ET.fromstring(x + "</Item>")

    def drawn(self, *a, values=()):
        s = genesys_drawing.read(self.design(*a), dict(shapes=[]), dict(substrate="sub", copper=0.018, rough=0.001), [(0.5, 3.0, 0.002)], dict(values), {}, (1, 6))
        return s, {p.name: p for p in s.parts if isinstance(p, Element)}

    def test_mirrored_parts_have_their_pins_where_genesys_has_them(self):
        r = lambda turn, mirror: self.drawn([("P1", "*INP", "1", (0, 0, 0, 0), {}), ("R1", "RES", "1 2", (0, 0, turn, mirror), dict(R="50"))])[1]["R1"]
        for turn, mirror, end in ((0, 0, (1000, 0)), (90, 0, (0, 1000)), (0, 1, (-1000, 0)), (90, 1, (0, -1000)), (270, 1, (0, 1000))):
            p = r(turn, mirror)
            self.assertEqual({n: tuple(map(round, q)) for n, q in zip(p.nets, p.pins)}, {"1": (0, 0), "2": end}, (turn, mirror))
        tee = lambda mirror: self.drawn([("P1", "*INP", "1", (0, 0, 0, 0), {}), ("TE1", "MTE", "1 2 3", (0, 0, 0, mirror), dict(W1="1e-3", W2="1e-3", WS="5e-4"))])[1]["TE1"]
        side = {m: {n: tuple(map(round, q)) for n, q in zip(tee(m).nets, tee(m).pins)}["3"] for m in (0, 1)}
        self.assertEqual((side[0][0], side[0][1] > 0), (333, True))
        self.assertEqual(side[1], (-333, side[0][1]))
        self.assertEqual({k: tee(m).sizes["WS"][3] for m in (0, 1) for k in "s"}, {"s": 0.5})

    def test_a_length_with_no_unit_in_the_file_is_left_out_and_not_guessed(self):
        """A line whose width and length have no unit in the file: the unit is not taken from the size of the number, the line is left out and named."""
        d = self.design([("P1", "*INP", "1", (0, 0, 180, 0), {}), ("TL1", "MLI", "1 2", (0, 0, 0, 0), dict(W="0.5", L="3")), ("P2", "*OUT", "2", (2000, 0, 0, 0), {})])
        for q in d.iter("Item"):
            for u in q.findall("Unit"):
                q.remove(u)                                                 # the file has no unit for these lengths
        s = genesys_drawing.read(d, dict(shapes=[]), dict(substrate="sub", copper=0.018, rough=0.001), [(0.5, 3.0, 0.002)], {}, {}, (1, 6))
        self.assertIn("TL1 (MLI): left out, its size cannot be worked out", " ".join(s.notes))
        self.assertNotIn("TL1", [p.name for p in s.parts if isinstance(p, Element) and p.kind == "MLI"])

    def test_a_part_flipped_upside_down_is_left_out_and_said_so(self):
        s, _ = self.drawn([("P1", "*INP", "1", (0, 0, 180, 0), {}), ("R1", "RES", "1 2", (0, 0, 0, 2), dict(R="50")), ("P2", "*OUT", "2", (2000, 0, 0, 0), {})])
        self.assertIn("R1 (RES): left out, it is flipped upside down", " ".join(s.notes))
        self.assertEqual([p.name for p in s.parts if getattr(p, "kind", "") == "RES"], [])

    def test_a_pin_one_unit_beside_a_wire_is_joined(self):
        s, p = self.drawn([("P1", "*INP", "1", (0, 0, 180, 0), {}), ("R1", "RES", "1 2", (501, 1, 0, 0), dict(R="50")), ("P2", "*OUT", "2", (2000, 0, 0, 0), {})], [(0, 0, 500, 0), (1500, 0, 500, 0)])
        self.assertEqual(genesys_drawing.drawn_apart(s), [])
        s, p = self.drawn([("P1", "*INP", "1", (0, 0, 180, 0), {}), ("R1", "RES", "1 2", (520, 0, 0, 0), dict(R="50"))], [(0, 0, 500, 0)])
        self.assertTrue(genesys_drawing.drawn_apart(s))                     # that far apart it is not joined

    def test_a_source_with_the_number_of_a_port_is_a_port(self):
        s, p = self.drawn([("V1", "INP_VPULSE", "1", (0, 0, 180, 0), dict(PORT="1", R="75")), ("R1", "RES", "1 2", (0, 0, 0, 0), dict(R="50")), ("P2", "*OUT", "2", (1000, 0, 0, 0), dict(PORT="2"))])
        self.assertEqual([(p[n].kind, p[n].num, p[n].ohm) for n in ("V1", "P2")], [("PORT", 1, 75.0), ("PORT", 2, 50)])
        self.assertIn("V1 (INP_VPULSE): a source with a number", "".join(s.notes))
        self.assertFalse(read_genesys.is_port("INP_VDC", {}))

    def test_the_impedance_of_a_port(self):
        d = self.design([("P1", "*INP", "1", (0, 0, 180, 0), dict(ZO="1000")), ("P2", "*OUT", "2", (1000, 0, 0, 0), dict(ZO="1000")), ("P3", "*OUT", "3", (0, 1000, 0, 0), dict(ZO="load.s1p")),
                         ("R1", "RES", "1 2", (0, 0, 0, 0), dict(R="50"))])
        q = next(q for q in read_genesys.items(d, "PartParam") if q.get("XName") == "ZO")
        read_genesys.ET.SubElement(q, "Default").text = "1"
        s = genesys_drawing.read(d, dict(shapes=[]), dict(substrate="sub", copper=0.018, rough=0.001), [(0.5, 3.0, 0.002)], {}, {}, (1, 6))
        self.assertEqual({p.name: p.ohm for p in s.parts if isinstance(p, Element) and p.kind == "PORT"}, {"P1": 50, "P2": 1000, "P3": 50})
        self.assertIn("P3 (*OUT): its impedance load.s1p is no plain number", "".join(s.notes))

    def test_names_that_other_programs_do_not_take_are_changed(self):
        s, _ = self.drawn([("P1", "*INP", "1", (0, 0, 180, 0), {}), ("X!1", "RES", "1 2", (0, 0, 0, 0), dict(R="50")), ("X_1", "RES", "2 3", (1000, 0, 0, 0), dict(R="60"))])
        genesys_drawing.rename(s)
        self.assertEqual({p.name: p.ohm for p in s.parts if isinstance(p, Element) and p.kind == "R"}, {"X_1_": 50, "X_1": 60})

    def test_a_part_that_is_not_known_is_said_to_be_so_and_not_blamed_on_the_other_program(self):
        s, _ = self.drawn([("P1", "*INP", "1", (0, 0, 180, 0), {}), ("R1", "RES", "1 2", (0, 0, 0, 0), dict(R="50")), ("Q1", "STRANGE", "2 1", (1000, 0, 0, 0), {})])
        with tempfile.TemporaryDirectory() as t, self.assertRaisesRegex(Refused, r"parts \(Q1 \(STRANGE\)\): rfsolve does not know them"):
            drawings.write(s, "qucs", Path(t))


class Placeholders(unittest.TestCase):
    """A made-up amplifier: a transistor between two lines, with its emitter on ground, a supply, and a part of a strange shape."""

    def amplifier(self, symbol="BIP_NPN", touch=True):
        d = Drawings.design([("Port_1", "*INP", "1", (0, 0, 180, 0), {}), ("R1", "RES", "1 2", (0, 0, 0, 0), dict(R="50")), ("Q!1", "MYNPN", "2 3 0", (1000, 0, 0, 0), dict(IS="1e-15", Value="7")),
                             ("G1", "*GND", "0", (5000 / 3, 1000 / 3, 0, 0), {}), ("R2", "RES", "3 4", (5000 / 3, -1000 / 3, 0, 0), dict(R="60")), ("Port_2", "*OUT", "4", (8000 / 3, -1000 / 3, 0, 0), {}),
                             ("V1", "VDC", "3", (2000, -1000, 0, 0), dict(VDC="3"))], [(5000 / 3, -1000 / 3, 1000 / 3, -2000 / 3)])
        for e in d.iter("Item"):
            if e.get("Type") == "Part" and e.get("XName") == "Q!1":
                e.find("Netlist").text = "b,2?sR1|c,3?c0|e,0?sG1" if touch else "b,2|c,3|e,0"
                next(q for q in e if q.get("XName") == "IS").append(read_genesys.ET.fromstring("<Unit>10001</Unit>"))
            if e.get("Type") == "Part" and e.get("XName") == "V1":
                e.find("Netlist").text = "1,3?c0"                        # it touches the end of the wire
            if e.get("Type") == "SchPart" and e.get("XName") == "sQ!1":
                read_genesys.ET.SubElement(e, "Symbol").text = symbol
        s = genesys_drawing.read(d, dict(shapes=[]), dict(substrate="sub", copper=0.018, rough=0.001), [(0.5, 3.0, 0.002)], {}, {}, (1, 6))
        genesys_drawing.rename(s)
        s.board = None
        return s

    def written(self, s, *allow, key="kicad-sch"):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        files, messages, expect = drawings.write(s, key, Path(t.name), allow)
        back, wrong, *_ = drawings.compare(key, drawings.wanted(s, key, allow), files[0], expect)
        self.assertEqual(wrong, [])
        return files[0], {p.name: p for p in back.parts}, " ".join(map(str, messages))

    def test_without_the_option_it_is_refused_and_the_option_is_named(self):
        with self.assertRaisesRegex(Refused, r"Q!1 \(MYNPN\).*--allow parts leaves them out, --allow placeholders draws a box for each"):
            self.written(self.amplifier())
        with tempfile.TemporaryDirectory() as t, self.assertRaises(Refused):
            drawings.write(self.amplifier(), "genesys", Path(t), ("placeholders",))    # Genesys has no placeholders

    def test_a_box_has_the_pins_nets_and_values_and_the_drawing_stays(self):
        for symbol, key in (("BIP_NPN", "kicad-sch"), ("A symbol that nobody knows", "kicad-sch"), ("BIP_NPN", "qucs"), ("BIP_NPN", "circuitrf-sch"), ("BIP_NPN", "ltspice")):      # not known: the wires and parts at its pins tell the places
            with self.subTest(symbol=symbol, key=key):
                file, p, said = self.written(self.amplifier(symbol), "placeholders", key=key)
                self.assertNotIn("laid out anew", said)
                self.assertIn("without a model: Q_1 (MYNPN)", said)
                self.assertEqual(p["Q_1"].model, ("MYNPN", {"IS": "1e-15 A", "Value": "7"}, ["b", "c", "e"]))
                self.assertEqual(p["Q_1"].nets[0], p["R1"].nets[1])
                self.assertEqual(p["Q_1"].nets[1], p["R2"].nets[0])
                self.assertEqual(p["Q_1"].nets[2], "ground")
                self.assertEqual(p["V1"].nets, [p["R2"].nets[0], "ground"])
                if key == "kicad-sch":
                    self.assertIn('(lib (name "Placeholders")', file.with_name("sym-lib-table").read_text())
                    self.assertIn("Not to be simulated", file.read_text())

    def test_every_simulator_stops_at_a_box_and_names_the_reason(self):
        run = lambda *a: subprocess.run(list(map(str, a)), env={**{k: v for k, v in os.environ.items() if "DISPLAY" not in k}, "QT_QPA_PLATFORM": "offscreen"}, capture_output=True, text=True, timeout=60)
        qucs, circuitrf = (self.written(self.amplifier(), "placeholders", key=k)[0] for k in ("qucs", "circuitrf-sch"))
        out, seen = qucs.parent / "out", 0
        for name, needs, steps in (("Qucs", ("qucs-s", "qucsator_rf"), [("qucs-s", "-n", "-i", qucs, "-o", "%s.net" % out), ("qucsator_rf", "-i", "%s.net" % out, "-o", "%s.dat" % out)]),
                                   ("ngspice", ("qucs-s", "ngspice"), [("qucs-s", "-n", "--ngspice", "-i", qucs, "-o", "%s.cir" % out), ("ngspice", "-b", "%s.cir" % out)]),
                                   ("circuitRF", ("circuitrf",), [("circuitrf", "simulate", circuitrf, "-o", "%s.npy" % out)])):
            if not all(map(shutil.which, needs)):
                continue
            with self.subTest(name):
                for step in steps:
                    done = run(*step)
                self.assertNotEqual(done.returncode, 0)
                self.assertIn("placeholder_without_a_model", (done.stdout + done.stderr).lower())
                seen += 1
        file = self.written(self.amplifier(), "placeholders", key="ltspice")[0]
        if ltspice.program():
            ltspice.run(file.parent, "-b", file.name)
            self.assertFalse(file.with_suffix(".raw").exists() and file.with_suffix(".raw").stat().st_size)
            self.assertIn("placeholder_mynpn_without_a_model", ltspice.text(file.with_suffix(".log")).lower())
            seen += 1
        if not seen:
            self.skipTest("no simulator is here")

    def test_odd_texts_come_back(self):
        s = self.amplifier()
        q = next(p for p, _, _ in s.unknown if p.name == "Q_1")
        says = {"File": 'C:\\models\\a "b", <50%> = x.s2p', "Note": "µ and Ω", "A": "=2*3", "Last": " 1 "}
        q.model = ("AM@P,L", says, ["in+", "a,b", ""])
        for key in ("qucs", "circuitrf-sch", "kicad-sch", "ltspice"):
            with self.subTest(key):
                self.assertEqual(self.written(s, "placeholders", key=key)[1]["Q_1"].model, q.model)

    def test_a_box_goes_on_from_one_program_to_the_next(self):
        s = self.amplifier()
        for key, to in (("qucs", "kicad-sch"), ("kicad-sch", "circuitrf-sch"), ("circuitrf-sch", "qucs")):
            with self.subTest(key):
                file = self.written(s, "placeholders", key=key)[0]
                (back, _), = drawings.read(key, file)
                with self.assertRaisesRegex(Refused, "MYNPN"):                  # a box is a part without a model, whatever file it comes from
                    self.written(back, key=to)
                p = self.written(back, "placeholders", key=to)[1]
                self.assertEqual(p["Q_1"].model, ("MYNPN", {"IS": "1e-15 A", "Value": "7"}, ["b", "c", "e"]))
                self.assertEqual(p["Q_1"].nets[1], p["R2"].nets[0])

    def test_the_file_of_a_box_is_no_schematic_until_it_gets_a_model(self):
        for key, name in (("qucs", "Placeholder_MYNPN.sch"), ("circuitrf-sch", "Placeholder_MYNPN/schematic/Placeholder_MYNPN.csch")):
            with self.subTest(key):
                file = self.written(self.amplifier(), "placeholders", key=key)[0]
                inside = (file.parent if key == "qucs" else file.parent.parent.parent) / name
                (_, (said,)), = drawings.read(key, inside)
                self.assertIn("a placeholder of another schematic", said.text)
                inside.write_text(inside.read_text().replace("placeholder_without_a_model", "50"))
                (back, _), = drawings.read(key, file)
                self.assertNotIn("Q_1", [p.name for p, _, _ in back.unknown])   # now it is a circuit of its own, which is not translated
                self.assertIn("Q_1", " ".join(back.notes))

    def test_a_box_that_somebody_turned_is_joined_as_the_program_has_it(self):
        import circuitrf_drawing
        import qucs_drawing
        import write_circuitrf
        import write_qucs
        for key, reader, writer in (("qucs", qucs_drawing, write_qucs), ("circuitrf-sch", circuitrf_drawing, write_circuitrf)):
            file = self.written(self.amplifier(), "placeholders", key=key)[0]
            as_written = file.read_text()
            for turns in range(4):
                for mirror in (0, 1):
                    with self.subTest(key=key, turns=turns, mirror=mirror):
                        if key == "qucs":
                            text, n = re.subn(r"(<Sub Q_1 1 (?:-?\d+ ){4})0 0", r"\g<1>%d %d" % (mirror, turns), as_written)
                            self.assertEqual(n, 1)
                            file.write_text(text)
                        else:
                            c = json.loads(as_written)
                            next(x for x in c["Components"] if x["InstanceName"] == "Q_1").update(Rotation="R%d" % (90 * turns), MirrorX=bool(mirror))
                            file.write_text(json.dumps(c))
                        self.assertIn(writer.compare(file, reader.expected(reader.read(file))), ([], None))

    def test_the_report_calls_a_part_left_out_only_where_it_is(self):
        s, t = self.amplifier(), tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        for to, allow, lost in ((["kicad-sch"], ["placeholders"], False), (["kicad-sch"], ["parts"], True), (["kicad-sch", "qucs"], ["placeholders"], False), (["kicad-sch", "genesys"], ["placeholders"], True)):
            with self.subTest(to=to, allow=allow), mock.patch.object(convert.table, "read", lambda *a: [(s, drawings.messages(s.notes))]):
                label = "-".join(to + allow)
                convert.work(dict(input="made-up.wsg", label=label, out=t.name, to=to, answers={}, unused=[], allow=allow, force=False, key="k"))
                d, = convert.remembered(Path(t.name), label)["designs"]
                self.assertEqual(any("Q!1 (MYNPN): left out" in m["text"] for m in d["messages"]), lost)
                self.assertTrue(d["targets"]["kicad-sch"]["main"], d["targets"])

    def test_pins_that_nothing_tells_get_the_names_of_their_nets(self):
        _, p, said = self.written(self.amplifier("Strange", touch=False), "placeholders")
        self.assertIn("does not tell where the pins of some placeholders are", said)
        self.assertEqual(p["Q_1"].nets[1], p["R2"].nets[0])

    def test_a_changed_box_is_seen(self):
        s = self.amplifier()
        file, _, _ = self.written(s, "placeholders")
        file.write_text(file.read_text().replace('"1e-15 A"', '"2e-15 A"'))
        with tempfile.TemporaryDirectory() as t:
            expect = drawings.write(s, "kicad-sch", Path(t), ("placeholders",))[2]
        self.assertIn("Q_1 has another model, other values", " ".join(drawings.compare("kicad-sch", drawings.wanted(s, "kicad-sch", ("placeholders",)), file, expect)[1]))

    def test_short_symbols_of_genesys(self):
        d = Drawings.design([("P1", "*INP", "1", (0, 0, 180, 0), {}), ("C1", "CAP", "1 2", (0, 0, 0, 0), dict(C="1e-12"))])
        next(read_genesys.ET.SubElement(e, "Symbol") for e in d.iter("Item") if e.get("XName") == "sC1").text = "SHORT_CAPACITOR"
        s = genesys_drawing.read(d, dict(shapes=[]), dict(substrate="sub", copper=0.018, rough=0.001), [(0.5, 3.0, 0.002)], {}, {}, (1, 6))
        self.assertEqual(next(p for p in s.parts if p.name == "C1").pins[1], (500, 0))



class Devices(unittest.TestCase):
    """Diodes, transistors and direct sources in made-up circuits. What each program works out is compared with the equations of the parts, not with another program."""
    VT = 1.380649e-23 * 300.15 / 1.602176634e-19

    def circuit(self, model="BIPNPN", values=None, turn=0, mirror=0, units=(), source="VDC", port=(), sign=1):
        """The base on 0.7 V, the collector on 3 V through 100 ohm; port 1 at the base and port 2 at the collector, each behind a capacitor."""
        pins = [(0, 0), (2000 / 3, -1000 / 3), (2000 / 3, 1000 / 3)]
        place = lambda q: tuple(genesys_drawing.turn((q[0], -q[1] if mirror else q[1]), (turn + 180 * (mirror == 1)) % 360))
        ends = [place(q) for q in pins]
        far = [(3 * x + 200, 3 * y) if i else (-3000, 0) for i, (x, y) in enumerate(ends)]
        parts = [("Q1", model, "1 2 0", (0, 0, turn, mirror), values or {}), ("VB", source, "1", (*far[0], 180, 0), {source: "%g" % (0.7 * sign)}),
                 ("C1", "CAP", "3 1", (-5000, 1000, 0, 0), dict(C="1e-9")), ("P1", *(port or ("*INP",)), "3", (-5000, 1000, 180, 0), {})]
        wires = [(0, 0, far[0][0], 0), (-4000, 1000, 0, -1000), (-4000, 0, 1000, 0)]
        parts += [("RC", "RES", "2 4", (6000, -4000, 0, 0), dict(R="100")), ("VC", "VDC", "4", (7000, -4000, 0, 0), dict(VDC="%g" % (3 * sign))), ("G1", "*GND", "0", (*ends[2], 0, 0), {}),
                  ("C2", "CAP", "2 5", (6000, -5000, 0, 0), dict(C="1e-9")), ("P2", "*OUT", "5", (7000, -5000, 0, 0), {})]
        wires += [(*ends[1], 0, -4000 - ends[1][1]), (ends[1][0], -4000, 6000 - ends[1][0], 0), (6000, -4000, 0, -1000)]
        d = Drawings.design([(n, m, k, at, par) for n, m, k, at, par in parts], wires)
        for e in d.iter("Item"):
            if e.get("Type") == "Part" and e.get("XName") == "Q1":
                e.find("Netlist").text = "b,1|c,2|e,0"
                for k, unit in units:
                    next(q for q in e if q.get("XName") == k).append(read_genesys.ET.fromstring("<Unit>%d</Unit>" % unit))
            if e.get("Type") == "SchPart" and e.get("XName") == "sQ1":
                read_genesys.ET.SubElement(e, "Symbol").text = "BIP_NPN"
        s = genesys_drawing.read(d, dict(shapes=[]), dict(substrate="sub", copper=0.018, rough=0.001), [(0.5, 3.0, 0.002)], {}, {}, (1, 6))
        genesys_drawing.rename(s)
        s.board = None
        return s

    written = Placeholders.written

    def everywhere(self, s):
        """{program: what gives the result of `written`}, all at the same time. It compares every connection, also with the program's own netlist."""
        with ThreadPoolExecutor(4) as pool:
            return {key: pool.submit(self.written, s, key=key).result for key in ("qucs", "circuitrf-sch", "kicad-sch", "ltspice")}

    def solve(self, s, key):
        """{part: the voltages at its pins}, at the operating point; None if the program is not here."""
        needs = {"qucs": ("qucs-s", "qucsator_rf"), "circuitrf-sch": ("circuitrf",), "kicad-sch": ("kicad-cli", "ngspice"), "ltspice": ()}[key]
        if not all(map(shutil.which, needs)) or key == "ltspice" and not ltspice.program():
            return None
        file, parts, _ = self.written(s, key=key)
        env = {**{k: v for k, v in os.environ.items() if "DISPLAY" not in k}, "QT_QPA_PLATFORM": "offscreen"}
        run = lambda *a: subprocess.run(list(map(str, a)), cwd=file.parent, env=env, capture_output=True, text=True, timeout=60)
        words = lambda text: {m[1]: m[2].split() for m in re.finditer(r"^\w+:(\w+)((?:[ \t]+[^\s=]+(?=\s|$))+)", text, re.M)}
        if key == "qucs":
            run("qucs-s", "-n", "-i", file, "-o", "a.net")
            run("qucsator_rf", "-i", "a.net", "-o", "a.dat")
            nets, volts = words((file.parent / "a.net").read_text()), dict(re.findall(r"<indep (\S+)\.V 1>\s*(\S+)", (file.parent / "a.dat").read_text()))
        elif key == "circuitrf-sch":
            text = run("circuitrf", "netlist", file).stdout
            (file.parents[2] / "a.cnl").write_text(re.sub(r"(?m)^(analysis|measure).*$", "", text) + "\nanalysis DC1 type=dc\n")
            run("circuitrf", "dc", file.parents[2] / "a.cnl", "-o", "a.txt")
            nets, volts = words(text), dict(re.findall(r"(?m)^(\w+)\t(\S+)$", (file.parent / "a.txt").read_text().split("# Converged")[0]))
        elif key == "ltspice":
            text = ltspice.netlist(file)
            (file.parent / "a.cir").write_text(re.sub(r"(?m)^\.ac .*$", ".op", text), encoding="utf-8")
            ltspice.run(file.parent, "-b", "a.cir")
            names, d = ltspice.results(file.parent / "a.raw")
            nets, volts = write_ltspice.connections(text), {k[2:-1]: str(d[0, i]) for k, i in names.items() if k.startswith("v(")}
        else:
            run("kicad-cli", "sch", "export", "netlist", "--format", "spice", "-o", "a.cir", file)
            text = (file.parent / "a.cir").read_text().replace("\n+", " ")
            (file.parent / "b.cir").write_text(re.sub(r"(?m)^\.end$", "", text) + ".option reltol=1e-6\n.control\nop\nprint all\nquit 0\n.endc\n.end\n")
            volts = dict(re.findall(r"(?m)^(\S+) = (\S+)\s*$", run("ngspice", "-b", "b.cir").stdout))
            nets = {w[0]: w[1:4] for w in map(str.split, text.splitlines()) if w}
        volts = {k.lower(): float(v) for k, v in volts.items() if re.match(r"[-+\d.]", v)}
        return {k: [volts.get(n.lower(), 0.0) for n in v] for k, v in nets.items()}

    def supply(self, seen, key):
        """The voltage behind the 100 ohm, at the collector."""
        return min(abs(v) for v in seen["RC" if "RC" in seen else "RC1"][:2])

    def test_the_transistor_has_the_current_of_its_equations_in_every_program(self):
        count = 0
        for model, sign in (("BIPNPN", 1),):
            want = 3 - 100 * 2e-15 * math.exp(0.7 / 1.2 / self.VT)
            s = self.circuit(model, dict(Is="2e-15", Bf="80", Nf="1.2"), sign=sign)
            for key in ("qucs", "circuitrf-sch", "kicad-sch", "ltspice"):
                with self.subTest(model=model, key=key):
                    seen = self.solve(s, key)
                    if seen:
                        count += 1
                        self.assertAlmostEqual(self.supply(seen, key), want, delta=2e-4 * 3)
        if not count:
            self.skipTest("no simulator is here")

    def test_turned_and_mirrored_the_pins_stay_on_their_nets(self):
        for model in ("BIPNPN",):
            for turn in (0, 90, 180, 270):
                for mirror in (0, 1):
                    s = self.circuit(model, turn=turn, mirror=mirror)
                    for key, p in self.everywhere(s).items():
                        with self.subTest(model=model, turn=turn, mirror=mirror, key=key):
                            p = p()[1]
                            q = next(x for x in p.values() if x.kind in ("NPN", "D"))
                            self.assertEqual(q.nets[-1], "ground")

    def test_what_is_not_stated_is_said_and_is_not_the_value_of_another_program(self):
        for key in ("qucs", "circuitrf-sch", "kicad-sch", "ltspice"):
            file, p, said = self.written(self.circuit(values=dict(Is="2e-15")), key=key)
            q = next(x for x in p.values() if x.kind == "NPN")
            self.assertEqual((q.device["Bf"][1], q.device["Vaf"][1], q.device["Is"][1]), (100, 0, 2e-15))
            text = file.read_text()
            self.assertIn("usual value is taken", text.replace("%20", " "))
            self.assertNotIn("Is = 1e-16", text)

    def test_a_value_that_cannot_be_worked_out_leaves_a_box_with_the_reason(self):
        s = self.circuit(values=dict(Is="nobody*2"))
        self.assertEqual([p.kind for p, _, _ in s.unknown if p.name == "Q1"], ["BOX"])
        with self.assertRaisesRegex(Refused, "Q1"):
            self.written(s)
        for key in ("qucs", "circuitrf-sch", "kicad-sch", "ltspice"):
            self.assertIn("its Is = nobody*2 cannot be worked out", self.written(s, "placeholders", key=key)[0].read_text().replace("%20", " "))

    def test_what_a_program_does_not_have_is_on_the_sheet(self):
        for key in ("qucs", "circuitrf-sch", "kicad-sch", "ltspice"):
            file, _, said = self.written(self.circuit(values=dict(Is="2e-15", Ns="3")), key=key)
            self.assertIn("without Ns, the part here has none", said)
            self.assertIn("the part here has no Ns = 3", file.read_text().replace("%20", " "))

    def test_leads_and_substrate_are_drawn_as_parts(self):
        s = self.circuit(values=dict(Is="2e-15", Lb="1e-9", Le="2e-10", Cjs="1e-13", Vjs="0.6", Mjs="0.4"))
        for key in ("qucs", "circuitrf-sch", "kicad-sch", "ltspice"):
            with self.subTest(key):
                p = self.written(s, key=key)[1]
                q, d = next(x for x in p.values() if x.kind == "NPN"), next(x for x in p.values() if x.kind == "D")
                coil = {round(x.value[1] * 1e12): x for x in p.values() if x.kind == "L"}
                self.assertEqual(sorted(coil), [200, 1000])
                self.assertIn(q.nets[0], coil[1000].nets)
                self.assertEqual(set(coil[200].nets), {q.nets[2], "ground"})
                self.assertEqual(d.nets, ["ground", q.nets[1]])
                self.assertEqual([round(d.device[k][1] / v, 6) for k, v in (("Cjo", 1e-13), ("Vj", 0.6), ("M", 0.4))], [1, 1, 1])

    def test_times_are_in_the_unit_of_the_file(self):
        for unit, want in ((7001, 5e-9), (7004, 5.0)):
            s = self.circuit(values=dict(Is="2e-15", Tf="5"), units=[("Tf", unit)])
            self.assertAlmostEqual(next(p for p in s.parts if getattr(p, "kind", "") == "NPN").device["Tf"][1] / want, 1)

    PINS = {"BIPNPN": "b c e", "BIPNPN4": "b c e s"}
    LOOKS = {"BIPNPN": "BIP_NPN", "TRF": "TRANSFORMER"}

    def workspace(self, **designs):
        """The schematics of a made-up workspace, by name. A design: (parts, wires) as in `Drawings.design`, or the parts only for one without a drawing, as in a library."""
        from unittest import mock
        root = read_genesys.ET.fromstring("<Item/>")
        for name, d in designs.items():
            parts, wires = d if isinstance(d, tuple) else (d, None)
            x = Drawings.design([(*p[:3], p[3] if len(p) > 4 else (0, 0, 0, 0), p[-1]) for p in parts], wires or ())
            x.set("XName", name)
            for e in list(x):
                model = {"s" + p[0]: p[1] for p in parts}.get(e.get("XName"))
                if wires is None and e.get("Type") == "SchPart":
                    x.remove(e)
                elif model in self.LOOKS:
                    read_genesys.ET.SubElement(e, "Symbol").text = self.LOOKS[model]
                if e.get("Type") == "Part" and e.find("Model").text in self.PINS:
                    e.find("Netlist").text = "|".join("%s,%s" % (k, n.split(",")[1]) for k, n in zip(self.PINS[e.find("Model").text].split(), e.find("Netlist").text.split("|")))
            root.append(x)
        with mock.patch.object(read_genesys, "load", lambda path: root):
            found = dict(genesys_drawing.load("x"))
        for s in found.values():
            if not isinstance(s, str):
                s.band = (1, 6)                                             # nothing in it asks for one
        return found

    def volts(self, s, part):
        """{program: the voltages at the pins of a part}, for the programs that are here."""
        seen = {key: self.solve(s, key) for key in ("qucs", "circuitrf-sch", "kicad-sch", "ltspice")}
        if not any(seen.values()):
            self.skipTest("no simulator is here")
        return {key: next(v for k, v in x.items() if k.lower().endswith(part.lower())) for key, x in seen.items() if x}

    HOLDER = [("P1", "*INP", "1", (0, 0, 180, 0), {}), ("X1", "inner", "1 2", (0, 0, 0, 0), dict(k="3")), ("R9", "RES", "2 0", (3000, 0, 0, 0), dict(R="100")), ("G1", "*GND", "0", (4000, 0, 0, 0), {})], [(1000, 0, 2000, 0)]

    def test_a_part_that_is_a_design_is_drawn_as_what_it_holds(self):
        drawing = [("Port_1", "*INP", "7", (0, 0, 180, 0), {}), ("R1", "RES", "7 8", (0, 0, 0, 0), dict(R="k*10")), ("C1", "CAP", "8 9", (1000, 0, 0, 0), dict(C="1e-12")), ("Port_2", "*OUT", "9", (2000, 0, 0, 0), {})]
        listed = [(*p[:3], p[-1]) for p in drawing]
        corner = [*drawing[:3], ("Port_2", "*OUT", "9", (3000, 1000, 0, 0), {})]
        for inner in ((drawing, []), (corner, [(2000, 0, 1000, 1000)]), listed):
            s = self.workspace(a=self.HOLDER, inner=inner)["a"]
            self.assertEqual(s.unknown, [])
            p = {x.name: x for x in s.parts if isinstance(x, Element)}
            self.assertAlmostEqual(p["X1_R1"].value[1], 30)                 # its k is the one of the part, not a value of the design inside
            self.assertEqual((p["X1_R1"].nets[0], p["X1_C1"].nets[1]), (p["P1"].nets[0], p["R9"].nets[0]))
            self.assertEqual(p["X1_R1"].nets[1], p["X1_C1"].nets[0])
            for key in ("qucs", "circuitrf-sch", "kicad-sch", "ltspice"):
                with self.subTest(drawn=inner is not listed, key=key):
                    self.written(s, key=key)                                # compares every connection, also with the program's own netlist

    def test_a_part_on_ground_and_a_name_with_a_space_inside(self):
        listed = [("Port_1", "*INP", "7", {}), ("Port_2", "*OUT", "9", {}), ("R1", "RES", "7 8", dict(R="10")), ("R2", "RES", "8 9", dict(R="20"))]
        parts = [("P1", "*INP", "1", (0, 0, 180, 0), {}), ("X 1", "inner@Some Library", "1 0", (0, 0, 0, 0), {}), ("G1", "*GND", "0", (1000, 0, 0, 0), {})]
        s = self.workspace(a=(parts, []), inner=listed)["a"]
        self.assertEqual(s.unknown, [])
        for key in ("qucs", "circuitrf-sch", "kicad-sch", "ltspice"):
            with self.subTest(key):
                p = self.written(s, key=key)[1]
                self.assertIn("ground", next(x for n, x in p.items() if x.kind == "R" and round(x.value[1]) == 20).nets)

    def test_what_cannot_be_drawn_inside_is_said(self):
        through = [("Port_1", "*INP", "7", {}), ("Port_2", "*OUT", "7", {})]
        itself = [("Port_1", "*INP", "7", {}), ("Port_2", "*OUT", "9", {}), ("X2", "inner", "7 9", {})]
        three = [("Port_%d" % (i + 1), "*INP", str(i), {}) for i in range(1)] + [("R1", "RES", "0 5", dict(R="1"))]
        for inner, why in ((through, "joins its ports"), (three, "are not the ports")):
            box = self.workspace(a=self.HOLDER, inner=inner)["a"].unknown[0][0]
            self.assertEqual((box.name, why in box.model[1]["Why it is only a box"]), ("X1", True))
        s = self.workspace(a=self.HOLDER, inner=itself)["a"]
        self.assertEqual([(p.name, p.model[1]["Why it is only a box"]) for p, _, _ in s.unknown], [("X1_X2", "it holds itself")])
        strange = [("Port_1", "*INP", "7", {}), ("Port_2", "*OUT", "9", {}), ("Q7", "NOBODY", "7 9", {}), ("R1", "RES", "7 9", dict(R="5"))]
        s = self.workspace(a=self.HOLDER, inner=strange)["a"]
        self.assertEqual([p.name for p, _, _ in s.unknown], ["X1_Q7"])      # what is known inside is drawn, the rest is a box
        for key in ("qucs", "circuitrf-sch", "kicad-sch", "ltspice"):
            with self.subTest(key), self.assertRaisesRegex(Refused, "X1_Q7"):
                self.written(s, key=key)
            self.written(s, "placeholders", key=key)
        lonely = [("Port_1", "*INP", "7", (0, 0, 180, 0), {}), ("Q7", "NOBODY", "7 0", (0, 0, 0, 0), {}), ("G7", "*GND", "0", (1000, 0, 0, 0), {}), ("R1", "RES", "7 9", (0, 0, 90, 0), dict(R="5")),
                  ("Port_2", "*OUT", "9", (0, 1000, 0, 0), {})]
        for kind in ("NOBODY", "BIPNPN4"):                                  # a ground sign that only the box stands on
            s = self.workspace(a=self.HOLDER, inner=([(n, kind if n == "Q7" else m, *x) for n, m, *x in lonely], []))["a"]
            self.assertIn("X1_Q7", [p.name for p, _, _ in s.unknown])
            for key in ("qucs", "circuitrf-sch", "kicad-sch", "ltspice"):
                self.written(s, "placeholders", key=key)

    def test_a_network_is_drawn_as_r_l_and_c(self):
        size, w = dict(R=20.0, L=3e-9, C=1e-12), 2 * math.pi * 3e9
        z = dict(R=20.0, L=1j * w * 3e-9, C=1 / (1j * w * 1e-12))
        for model, letters in genesys_drawing.NETWORKS.items():
            for turn in (0, 180):
                given = {k: "%g" % size[k] for k in letters}
                s = self.workspace(a=([("P1", "*INP", "1", (0, 0, 180, 0), {}), ("R0", "RES", "1 5", (0, 0, 90, 0), dict(R="7")), ("G0", "*GND", "0", (0, 1000, 0, 0), {}),
                                       ("Z1", model, "1 0", (0, 0, turn, 0), given), ("G1", "*GND", "0", (-1000 if turn else 1000, 0, 0, 0), {})], []))["a"]
                self.assertEqual(s.unknown, [], (model, turn))
                want = sum(z[k] for k in letters)
                inside = [p for p in s.parts if isinstance(p, Element) and p.name.startswith("Z1_")]
                nets = sorted({n for p in inside for n in p.nets} - {"ground"})
                y = [[0j] * len(nets) for _ in nets]                        # the impedance from pin 1 to ground, from the nets and values that were drawn
                for p in inside:
                    g, ends = 1 / {"R": p.value[1], "L": 1j * w * p.value[1], "C": 1 / (1j * w * p.value[1])}[p.kind], [nets.index(n) if n != "ground" else None for n in p.nets]
                    for i in ends:
                        for k in ends:
                            if i is not None and k is not None:
                                y[i][k] += g if i == k else -g
                import numpy as np
                self.assertAlmostEqual(np.linalg.inv(np.array(y))[nets.index("1"), nets.index("1")] / want, 1, 6, model)
                for key in ("qucs", "circuitrf-sch", "kicad-sch", "ltspice"):
                    with self.subTest(model=model, turn=turn, key=key):
                        self.written(s, key=key)

    def test_a_transformer_has_its_ratio_and_its_sign_in_every_program(self):
        for turn, mirror in ((0, 0), (90, 0), (180, 0), (270, 0), (0, 1), (90, 1)):
            place = lambda x, y: tuple(round(v) for v in genesys_drawing.turn((x, -y if mirror else y), (turn + 180 * (mirror == 1)) % 360))
            s = self.workspace(a=([("P1", "*INP", "1", (*place(-9000, 0), 180, 0), {}), ("V1", "VDC", "3", (0, -5000, 0, 0), dict(VDC="3")), ("R1", "RES", "3 1", (0, -7000, 0, 0), dict(R="100")),
                                   ("T1", "TRF", "1 2 0 0", (0, 0, turn, mirror), dict(P="2", S="1")), ("R2", "RES", "2 0", (0, -9000, 0, 0), dict(R="50")), ("G1", "*GND", "0", (1000, -9000, 0, 0), {}),
                                   ("G2", "*GND", "0", (*place(0, 1000), 0, 0), {}), ("G3", "*GND", "0", (*place(2000 / 3, 1000), 0, 0), {})], []))["a"]
            s = drawings.with_names(s)                                      # only the pins of the transformer are of interest here
            s.parts = [p for p in s.parts if getattr(p, "kind", "") != "PORT"] + [p for p in s.parts if getattr(p, "kind", "") == "PORT"]
            for key in ("qucs", "circuitrf-sch", "kicad-sch", "ltspice"):
                with self.subTest(turn=turn, mirror=mirror, key=key):
                    self.written(s, key=key)

    def test_the_voltages_of_transformers_also_with_a_centre_tap(self):
        """The port is a load of 50 ohm at direct current too, so the source sees 50 ohm beside what the transformer shows it."""
        one = [("T1", "TRF", "1 2 0 0", dict(P="2", S="1")), ("R2", "RES", "2 0", dict(R="50"))], 200, {"R2": 0.5}
        two = [("T1", "TRFCT", "1 2 0 4 0", dict(P="1", S1="1", S2="0.5")), ("R2", "RES", "2 0", dict(R="50")), ("R3", "RES", "4 0", dict(R="50"))], 40, {"R2": 1, "R3": -0.5}
        for parts, seen_there, want in (one, two):
            inner = [("Port_1", "*INP", "1", {}), ("G1", "*GND", "0", {}), *parts]
            s = self.workspace(a=([("P1", "*INP", "1", (0, 0, 180, 0), {}), ("X1", "inner", "1 0", (0, 0, 0, 0), {}), ("G1", "*GND", "0", (1000, 0, 0, 0), {}), ("R1", "RES", "1 3", (0, 0, 90, 0), dict(R="100")),
                                   ("V1", "VDC", "3", (0, 1000, 90, 0), dict(VDC="3"))], []), inner=inner)["a"]
            self.assertEqual(s.unknown, [])
            load = 1 / (1 / 50 + 1 / seen_there)
            for name, factor in want.items():
                for key, v in self.volts(s, name).items():
                    with self.subTest(part=name, key=key):
                        self.assertAlmostEqual(sum(v), 0 if key == "qucs" else 3 * load / (100 + load) * factor, delta=1e-3)      # windings are shorts there
                        self.assertIn("at direct current the windings", str(self.written(s, key=key)[2]))

    def test_the_s_parameters_of_a_transformer(self):
        import check_genesys
        s = self.workspace(a=([("P1", "*INP", "1", (0, 0, 180, 0), {}), ("T1", "TRF", "1 2 0 0", (0, 0, 0, 0), dict(P="2", S="1")), ("G1", "*GND", "0", (0, 1000, 0, 0), {}),
                               ("G2", "*GND", "0", (2000 / 3, 1000, 0, 0), {}), ("P2", "*OUT", "2", (2000 / 3, 0, 0, 0), {})], []))["a"]
        for key, solver, needs in (("qucs", check_genesys.qucs, "qucsator_rf"), ("circuitrf-sch", check_genesys.circuitrf, "circuitrf")):
            if shutil.which(needs):
                with self.subTest(key):
                    got = solver(self.written(s, key=key)[0], 2)["s"][0].round(6).tolist()
                    self.assertEqual(got, [[0.6, 0.8], [0.8, -0.6]])        # 50 ohm looks like 200 through it, and the voltage keeps its sign

    def test_what_a_transformer_cannot_have(self):
        for given, why in ((dict(P="0", S="1"), "makes no such part"), (dict(P="1", S="0"), "cannot be worked out"), (dict(P="1", S="nobody"), "cannot be worked out")):
            s = self.workspace(a=([("P1", "*INP", "1", (0, 0, 180, 0), {}), ("T1", "TRF", "1 2 0 0", (0, 0, 0, 0), given), ("R1", "RES", "2 0", (5000, 0, 0, 0), dict(R="1"))], []))["a"]
            self.assertIn(why, s.unknown[0][0].model[1]["Why it is only a box"], given)
        self.assertEqual(read_genesys.ET.tostring(self.scaled("TRF", "S", "2")).count(b">2<"), 1)      # turns are no length

    def scaled(self, model, par, text):
        root = read_genesys.ET.fromstring('<Item><Item Type="Part" XName="X1"><Model>%s</Model><Item Type="PartParam" XName="%s"><DataEntry>%s</DataEntry></Item></Item></Item>' % (model, par, text))
        read_genesys.to_si(root, {})
        return root

    def test_a_ring_of_shorts_is_said_for_circuitrf(self):
        for parts, names in (("L1 a b, L2 a b", ["L2"]), ("L1 a b, L2 b c", []), ("L1 a ground, L2 b ground, L3 a b", ["L3"]), ("L1 a b, R1 a b", [])):
            self.assertEqual(devices.rings([Element(n, n[0], [a, b], 0, (0, 0), [], {}) for n, a, b in map(str.split, parts.split(", "))]), names)
        parts = [("P1", "*INP", "1", (0, 0, 180, 0), {}), ("G1", "*GND", "0", (1000, 0, 0, 0), {}), ("L1", "IND", "1 2", (0, 0, 90, 0), dict(L="1e-9")),
                 ("L2", "IND", "1 2", (-3000, 0, 90, 0), dict(L="1e-9")), ("V1", "VDC", "2", (0, 1000, 90, 0), dict(VDC="0.6"))]
        for ring in (True, False):
            s = self.workspace(a=(parts if ring else [p for p in parts if p[0] != "L2"], [(0, 0, -3000, 0), (0, 1000, -3000, 0)] if ring else []))["a"]
            for key in ("qucs", "circuitrf-sch"):
                file, _, said = self.written(s, key=key)
                for text in (str(said), file.read_text()):
                    self.assertEqual("without resistance" in text, ring and key == "circuitrf-sch", key)

    def test_a_part_that_is_not_known_is_left_out_and_named(self):
        base = [("P1", "*INP", "1", (0, 0, 180, 0), {}), ("R1", "RES", "1 0", (0, 0, 90, 0), dict(R="7")), ("G1", "*GND", "0", (1000, 0, 0, 0), {})]
        s = self.workspace(a=(base + [("Z1", "NOBODY", "1 0", (0, 0, 0, 0), dict(R="5"))], []))["a"]
        self.assertEqual([(p.name, p.kind) for p, _, _ in s.unknown], [("Z1", "BOX")])
        self.assertEqual([p.name for p in s.parts if isinstance(p, Element) and p.name.startswith("Z1")], [])
        with self.assertRaisesRegex(Refused, r"Z1"):
            self.written(s)

    def test_a_transistor_with_a_substrate_pin(self):
        for net, want in (("0", {"ground"}), ("6", None)):
            values = dict(Is="2e-15", Cjs="1e-13")
            parts = [("P1", "*INP", "1", (0, 0, 180, 0), {}), ("Q1", "BIPNPN4", "1 2 0 " + net, (0, 0, 0, 0), values), ("R1", "RES", "2 0", (5000, 5000, 0, 0), dict(R="50"))]
            inner = [(*p[:3], p[-1]) for p in parts if p[0] != "P1"] + [("Port_1", "*INP", "1", {}), ("Port_2", "*OUT", "2", {}), ("G1", "*GND", "0", {})]
            s = self.workspace(a=self.HOLDER, inner=inner)["a"]
            p = {x.name: x for x in s.parts if isinstance(x, Element)}
            diode = [x for x in p.values() if x.kind == "D"]
            self.assertEqual(sum(x.kind == "NPN" for x in p.values()), 1, s.notes)
            for d in diode:
                self.assertEqual("ground" in d.nets, net == "0")
            self.assertEqual(bool(diode) or net == "6", True)
            for key in ("qucs", "circuitrf-sch", "kicad-sch", "ltspice"):
                with self.subTest(net=net, key=key):
                    self.written(s, key=key)

    def test_a_formula_with_the_name_of_a_setting_of_qucs(self):
        import write_qucs
        self.assertLessEqual({"lin", "log", "list", "const", "no", "yes", "npn", "pnp"}, write_qucs.TAKEN)     # with a formula `lin`, Type="lin" crashes qucsator

    def test_the_outer_base_collector_capacitance_is_said_for_qucs_only(self):
        for key in ("qucs", "circuitrf-sch", "kicad-sch", "ltspice"):
            for part, want in (("0.4", key == "qucs"), ("1", False)):
                _, _, said = self.written(self.circuit(values=dict(Is="2e-15", Cjc="1e-12", Xcjc=part)), key=key)
                self.assertEqual("at 0 V" in str(said), want, (key, part))

    def test_genesys_does_not_get_them_yet(self):
        with tempfile.TemporaryDirectory() as t, self.assertRaisesRegex(Refused, "Q1.*cannot write them for Genesys yet"):
            drawings.write(self.circuit(), "genesys", Path(t))

class Values(unittest.TestCase):
    def test_a_value_that_can_be_tuned_and_pi_and_an_if_of_genesys(self):
        formulas = {}
        names = read_genesys.assignments("c=?0.55\nl = ? 2.5\nw=2*PI*3\nif ( l>c) then\na=1\nelse\na=2\nendif", {}, formulas)
        self.assertEqual({k: round(v, 6) for k, v in names.items()}, {"c": 0.55, "l": 2.5, "w": 18.849556, "a": 1})
        self.assertEqual(formulas["c"][0], "0.55")                          # no other program knows the mark
        self.assertNotIn("PI", formulas["w"][0])
        self.assertEqual(read_genesys.number("(?0.5)*1e-12", {}), 0.5e-12)

    def test_a_name_with_a_new_value_that_is_not_understood_has_no_value(self):
        formulas = {}
        self.assertEqual(read_genesys.assignments("w=1\nw=strange(3)", {}, formulas), {})
        self.assertEqual(formulas, {})

    def test_units_that_were_guessed_before(self):
        x = '<Item><Item Type="Part" XName="X1"><Model>%s</Model><Item Type="PartParam" XName="%s"><DataEntry>%s</DataEntry><Unit>%d</Unit></Item></Item>%s</Item>'
        own = '<Item Type="Variable" XName="Cx"><Creator>Eq</Creator><Data>2e-12</Data><Unit>5001</Unit></Item>'
        for model, par, typed, code, more, value in (("CAP", "C", "10", 5004, "", 10e-9),
                                                     ("CAP", "C", "Cx", 5001, "", 2e-24), ("CAP", "C", "Cx", 5001, own, 2e-12), ("CAP", "C", "2*Cx", 5001, own, 4e-24)):
            root, names = read_genesys.ET.fromstring(x % (model, par, typed, code, more)), dict(cx=2e-12)
            read_genesys.to_si(root, names)
            self.assertAlmostEqual(read_genesys.number(read_genesys.entries(root[0])[par], names) / value, 1, 6, (typed, code, more))

    def test_a_unit_that_is_not_known_is_left_out_and_named(self):
        x = '<Item><Item Type="Part" XName="X1"><Model>%s</Model><Item Type="PartParam" XName="%s"><DataEntry>%s</DataEntry><Unit>%d</Unit></Item></Item></Item>'
        for model, par, typed, code in (("IND", "L", "3", 4999), ("CAP", "C", "2", 5999), ("RES", "R", "2", 2999), ("IND", "L", "7", 6999)):
            root, names = read_genesys.ET.fromstring(x % (model, par, typed, code)), {}
            notes = read_genesys.to_si(root, names)
            entry = read_genesys.entries(root[0])
            self.assertEqual(entry[par], "%s in unit %d" % (typed, code))
            self.assertIsNone(read_genesys.lumped(model, entry, names))
            self.assertIn("NOT READ: X1 %s=%s: its unit, number %d of Genesys, is not known here" % (par, typed, code), " ".join(notes))
            self.assertIn("its value %s=%s in unit %d cannot be worked out" % (par, typed, code), read_genesys.valueless(model, entry))

    def test_circuitrf_names_the_impedances_of_its_ports_in_a_comment(self):
        from unittest import mock

        import check_genesys
        import write_circuitrf
        text = "!   Port 1: Z0 = <50; 0>\n!   Port 2: Z0 = <25; 0>\n# MHz S RI R 50\n" + "".join("%d 0 0 0.5 0 0.5 0 0 0\n" % f for f in (100, 200))
        with mock.patch.object(write_circuitrf, "_circuitrf", lambda *a: Path(a[-1]).write_text(text)):
            s = check_genesys.circuitrf("x", 2)["s"]
        self.assertAlmostEqual(abs(s[0, 0, 0]), 0.25 / 3, 6)                # half goes through, a third comes back from 50 ohm behind a port of 25 ohm

    def test_equations_are_in_si_or_in_the_unit_of_the_field(self):
        """A width typed as w50 in a field with mm: `UnitUse` of the equations tells if w50 is in mm (2) or in metres (1, or not there). Plain numbers are always in mm."""
        for use, equation, want in (("<UnitUse>2</UnitUse>", "w50=0.5", 0.5e-3), ("<UnitUse>1</UnitUse>", "w50=0.5e-3", 0.5e-3), ("", "w50=0.5e-3", 0.5e-3)):
            part = "".join('<Item Type="PartParam" XName="%s"><DataEntry>%s</DataEntry><Unit>6001</Unit></Item>' % x for x in (("W", "w50"), ("L", "7"), ("S", "2*w50")))
            root = read_genesys.ET.fromstring('<Item><Item Type="Equation" XName="E"><Text>%s</Text>%s</Item><Item Type="Design" XName="a"><Item Type="Part" XName="P1">'
                                              '<Model>MCP</Model>%s</Item></Item></Item>' % (equation, use, part))
            names, _ = read_genesys.values(root)
            got = [read_genesys.number(read_genesys.entries(read_genesys.items(root, "Part")[0])[k], names) for k in "WLS"]
            np.testing.assert_allclose(got, [want, 7e-3, 2 * want], rtol=1e-9, err_msg=use)

    def test_equations_inside_a_design_hold_there_only(self):
        block = lambda text: '<Item Type="Equation" XName="Equations"><Text>%s</Text></Item>' % text
        root = read_genesys.ET.fromstring('<Item>%s<Item Type="Design" XName="a">%s</Item><Item Type="Design" XName="b">%s</Item><Item Type="Design" XName="c"/></Item>' % (
            block("h=5"), block("w=1\nx=h*2"), block("w=2\ny=3")))
        _, everywhere = read_genesys.values(root)
        a, b, c = (read_genesys.own_values(d, root, everywhere)[0] for d in read_genesys.items(root, "Design"))
        self.assertEqual((a, b, c), (dict(h=5, w=1, x=10), dict(h=5, w=2, y=3), dict(h=5)))


class Reports(unittest.TestCase):
    def test_the_unit_of_a_drawing_is_its_own_or_asked_for(self):
        import ezdxf
        with tempfile.TemporaryDirectory() as t:
            f = str(Path(t) / "a.dxf")
            for code, size in ((9, 0.0254), (4, 1.0), (13, 0.001)):
                doc = ezdxf.new()
                doc.modelspace().add_lwpolyline([(0, 0), (100, 0), (100, 10), (0, 10)], close=True)
                doc.header["$INSUNITS"] = code
                doc.saveas(f)
                self.assertAlmostEqual(read_dxf.outlines(f)[0].bounds[2], 100 * size, 6)
            doc.header["$INSUNITS"] = 18                                    # astronomical units
            doc.saveas(f)
            with self.assertRaisesRegex(Refused, "does not say its unit"):
                table.read(f, {})

    def test_one_reason_for_several_formats_is_one_line(self):
        row = lambda folder, key, text: dict(folder=folder, format=key, state="refused", text=text, messages=[])
        found = convert.grouped([row("a", "qucs", "parts (Q1): no"), row("a", "genesys", "parts (Q1): no"), row("b", "qucs", "parts (Q2): no")])
        self.assertEqual([(n, f, w) for n, f, _, _, w in found], [(2, "qucs, genesys", ["a", "b"])])

    def test_a_path_far_away_is_written_in_full(self):
        self.assertEqual(convert.near("/a/b/c/d.wsg", "/a/b"), "c/d.wsg")
        self.assertEqual(convert.near("/x/y/d.wsg", "/a/b/c/d"), Path(os.path.abspath("/x/y/d.wsg")).as_posix())        # with its drive on Windows
        with mock.patch.object(convert.system.os.path, "relpath", side_effect=ValueError("path is on mount 'D:', start on mount 'C:'")):
            self.assertEqual(convert.near("/x/y/d.wsg", "/x/y"), Path(os.path.abspath("/x/y/d.wsg")).as_posix())


if __name__ == "__main__":
    unittest.main()
