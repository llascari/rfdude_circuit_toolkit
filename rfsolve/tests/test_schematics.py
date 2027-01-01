"""Schematics between Genesys, Qucs-S, circuitRF and KiCad. All schematics here are made up or are the examples of this repository."""
import contextlib
import io
import json
import math
import os
import re
import shutil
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

import check_genesys  # noqa: E402
import circuitrf_drawing  # noqa: E402
import write_genesys  # noqa: E402
import convert  # noqa: E402
from needs import KICAD  # noqa: E402
import qucs_drawing  # noqa: E402
import read_genesys  # noqa: E402
import write_circuitrf  # noqa: E402
from formats import drawings, table  # noqa: E402
from formats.records import Element, Refused, Schematic  # noqa: E402
from schematic import EARTH, Values, in_air, same_nets, turn, upright, with_names  # noqa: E402
from wiring import Wiring, unused  # noqa: E402

CIRCUITS = ROOT.parent / "circuits"
SUBST = '<SUBST sub 1 0 900 -30 24 0 0 "3.5" 1 "0.5 mm" 1 "18 um" 1 "0.002" 1 "1.72e-08" 1 "1e-6" 1>'
SPAN = '<.SP SP1 1 0 600 0 61 0 0 "lin" 1 "1 GHz" 1 "3 GHz" 1 "11" 1>'
LINE = '"Hammerstad" 0 "Kirschning" 0 "26.85" 0'


def sheet(parts, wires, folder, name="made"):
    """A Qucs-S schematic with a port 1 at (0, 0) and what is given."""
    f = Path(folder) / (name + ".sch")
    f.write_text("<Qucs Schematic 24.4.1>\n<Components>\n%s\n</Components>\n<Wires>\n%s\n</Wires>\n" % ("\n".join(parts), "\n".join('<%d %d %d %d "%s" 0 0 0 "">' % w for w in wires)))
    return f


def port(n, x, y):
    """A port with its upper end at (x, y)."""
    return ['<Pac P%d 1 %d %d 18 -26 0 1 "%d" 1 "50 Ohm" 1 "0 dBm" 0 "1 GHz" 0 "26.85" 0>' % (n, x, y + 30, n), "<GND * 1 %d %d 0 0 0 0>" % (x, y + 60)]


def cell(folder, comps, wires, labels=(), name="made"):
    f = Path(folder) / name / "schematic" / (name + ".csch")
    f.parent.mkdir(parents=True)
    (Path(folder) / "tech").mkdir(exist_ok=True)
    from formats.records import Board
    (Path(folder) / "tech" / "t.ctech").write_text(json.dumps(write_circuitrf.technology("t", Board("t", [(0.5, 3.5, 0.002)], 0.018, 0.001))))
    f.write_text(json.dumps(dict(CellName=name, TechRef="../../tech/t.ctech", Analyses=[], NetLabels=[dict(X=x, Y=y, Name=n) for x, y, n in labels], Wires=[dict(Points=w) for w in wires], Components=[
        dict(InstanceName=n, Symbol=s, X=x, Y=y, Rotation="R%d" % r, MirrorX=m, Disable=off, Parameters=[dict(Name=k, Expression=e, Unit=u) for k, (e, u) in par.items()])
        for n, s, x, y, r, m, off, par in comps])))
    return f


class Schematics(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)

    def by_name(self, sch):
        return {p.name: p for p in sch.parts}

    def there(self, sch, key, allow=()):
        """Written, read again and compared, also with the program itself if it is here."""
        folder = self.dir / ("%s_%d" % (key, len(list(self.dir.iterdir()))))
        folder.mkdir()
        sch.band = sch.band or drawings.BAND
        files, messages, expect = drawings.write(sch, key, folder, allow)
        back, wrong, same, _, unseen = drawings.compare(key, sch, files[0], expect)
        self.assertEqual(wrong, [], key)
        return files[0], back, messages, expect

    def test_wires_join_at_their_ends_and_on_the_middle_of_another_but_not_where_they_cross(self):
        w = Wiring([((0, 0), (100, 0)), ((50, 0), (50, 40)), ((80, -30), (80, 30)), ((300, 0), (400, 0))], [((100, 0), "a"), ((300, 0), "a")], [(50, 40), (80, 30), (400, 0)])
        self.assertEqual(w.root((0, 0)), w.root((50, 40)))
        self.assertNotEqual(w.root((0, 0)), w.root((80, 30)))
        self.assertEqual(w.root((0, 0)), w.root((400, 0)))                  # by the name
        self.assertNotEqual(w.piece((0, 0)), w.piece((400, 0)))             # but not on the sheet

    def test_a_mirrored_part_is_the_same_part_with_other_pins(self):
        pins = {"MTE": [(-3, 0), (3, 0), (0, 3)], "MBN": [(-2, 0), (0, 2)], "MCP": [(-2, -1), (-2, 1), (2, 1), (2, -1)], "MCR": [(-2, 0), (2, 0), (0, -2), (0, 2)]}
        for kind, own in pins.items():
            for deg in (0, 90, 180, 270):                                   # upside down first, then turned, as Qucs does it
                seen = [turn((x, -y), deg) for x, y in own]
                nets, places, _, new = upright(kind, list("abcd")[:len(own)], seen, dict(W1=1, W2=2, WS=3), deg, True)
                with self.subTest(kind, deg=deg):
                    self.assertEqual([tuple(p) for p in places], [turn(p, new) for p in own])
                    self.assertEqual(dict(zip(nets, places)), dict(zip("abcd", seen)))

    def test_names_units_and_results_beside_the_circuit_in_qucs(self):
        parts = [*port(1, 0, 0), *port(2, 300, 0), SUBST, '<MLIN TL1 1 90 0 -26 15 0 0 "sub" 0 "w" 1 "2*len" 1 %s>' % LINE, '<C C1 1 210 0 -26 15 0 0 "1.5 pF" 1 "" 0 "neutral" 0>',
                 '<Eqn Eqn1 1 0 700 -31 16 0 0 "w=1.1e-3" 1 "len=w*4" 1 "yes" 0>', '<.SP SP1 1 0 600 0 61 0 0 "lin" 1 "100 MHz" 1 "3 GHz" 1 "11" 1>',
                 '<Pac P3 1 900 30 18 -26 0 1 "3" 1 "50 Ohm" 1 "0 dBm" 0 "1 GHz" 0>', "<GND * 1 900 60 0 0 0 0>", '<SPfile X1 1 900 0 -26 -51 0 0 "x.s1p" 1>']
        s = qucs_drawing.read(sheet(parts, [(0, 0, 60, 0, ""), (120, 0, 180, 0, ""), (240, 0, 300, 0, "")], self.dir))
        p = self.by_name(s)
        self.assertEqual([round(p["TL1"].sizes[k][3], 9) for k in "WL"], [1.1, 8.8])
        self.assertAlmostEqual(p["C1"].value[1], 1.5e-12)
        self.assertEqual(s.band, (0.1, 3.0))
        self.assertEqual(s.board.under, [(0.5, 3.5, 0.002)])
        self.assertNotIn("P3", p)
        self.assertRegex(" ".join(s.notes), "results from files beside the circuit")
        for key in drawings.PROGRAM:
            file, back, _, _ = self.there(s, key)
        file, *_ = self.there(s, "qucs")
        self.assertIn('"len=w*4"', file.read_text())                        # a formula stays a formula

    def test_a_mirrored_tee_of_qucs_is_joined_as_qucs_says(self):
        import write_qucs
        f = sheet([*port(1, 0, 0), *port(2, 300, 0), SPAN, SUBST, '<MTEE T1 1 60 0 -26 15 1 1 "sub" 0 "1 mm" 1 "2 mm" 1 "0.5 mm" 1 %s "showNumbers" 0>' % LINE, '<R R1 1 200 -60 15 -26 0 1 "9 Ohm" 1>', '<R R2 1 200 60 15 -26 0 1 "8 Ohm" 1>'],
                  [(60, -30, 200, -30, ""), (60, 30, 200, 30, ""), (0, 0, 30, 0, ""), (200, -90, 260, -90, ""), (260, -90, 260, 0, ""), (260, 0, 260, 90, ""), (260, 90, 200, 90, ""), (260, 0, 300, 0, "")], self.dir)
        s = qucs_drawing.read(f)
        self.assertTrue(self.by_name(s)["T1"].mirrored)
        self.assertIn(write_qucs.compare(f, qucs_drawing.expected(s)), ([], None))
        for key in drawings.PROGRAM:
            self.there(s, key)

    def test_a_circuitrf_schematic_gives_its_turned_and_mirrored_parts_and_the_steps_that_it_does_not_draw(self):
        z = {"Num": ("1", ""), "Z": ("50", "")}
        f = cell(self.dir, [("P1", "TermG", 0, 200, 0, False, "None", z), ("TL1", "Mlin", 400, 0, 0, False, "None", dict(W=("1", "mm"), L=("a", ""))), ("V", "Var", 0, 900, 0, False, "None", dict(a=("5mm", ""))),
                            ("TL2", "Mlin", 1200, 0, 0, False, "None", dict(W=("2", "mm"), L=("3", "mm"))), ("T", "MTee", 1800, 0, 0, True, "None", dict(W1=("1", "mm"), W2=("2", "mm"), W3=("0.5", "mm"),
                             L1=("0.25", "mm"), L2=("0.25", "mm"), L3=("1", "mm"))), ("P2", "TermG", 2400, 200, 0, False, "None", dict(z, Num=("2", ""))), ("R1", "Resistor", 1800, 600, 0, False, "None", dict(R=("75", ""))),
                            ("G", "Ground", 1800, 1000, 0, False, "None", {})],
                 [[[0, 0], [200, 0]], [[600, 0], [1000, 0]], [[1400, 0], [1600, 0]], [[2000, 0], [2400, 0]], [[1800, 200], [1800, 400]], [[1800, 800], [1800, 1000]]])
        s = circuitrf_drawing.read(f)
        p = self.by_name(s)
        self.assertAlmostEqual(p["TL1"].sizes["L"][3], 5)
        self.assertEqual(p["T"].nets[0], p["TL2"].nets[1])                  # W2 is on the left now
        self.assertAlmostEqual(p["T"].sizes["W1"][3], 2)
        self.assertEqual(p["R1"].nets[1], EARTH)
        self.assertEqual(p["Step1"].nets, [p["TL1"].nets[1], p["TL2"].nets[0]])
        wrong = write_circuitrf.compare(f, circuitrf_drawing.expected(s))
        self.assertIn(wrong, ([], None))
        for key in drawings.PROGRAM:
            self.there(s, key)

    def test_circuitrf_gets_a_tee_and_a_cross_with_its_model_of_the_junction(self):
        """Arms that stop at the edge of the junction make them plain lines there. Widths as numbers and as names are the same circuit."""
        results = []
        for w, ws, eqn in (("1 mm", "0.6 mm", ""), ("w", "ws", '<Eqn Eqn1 1 560 730 -31 16 0 0 "w=1e-3" 1 "ws=0.6e-3" 1 "yes" 0>')):
            end = LINE + ' "showNumbers" 0>'
            parts = [*port(1, 0, 0), *port(2, 300, 0), SPAN, SUBST, '<MTEE T1 1 60 0 -26 15 0 0 "sub" 0 "%s" 1 "%s" 1 "%s" 1 ' % (w, w, ws) + end, '<MCROSS X1 1 180 0 -26 15 0 0 "sub" 0 "%s" 1 "%s" 1 "%s" 1 "%s" 1 ' % (w, ws, w, ws) + end.replace('"26.85" 0 ', ""),
                     '<R R1 1 60 90 15 -26 0 1 "90 Ohm" 1>', '<GND * 1 60 120 0 0 0 0>', '<R R2 1 180 90 15 -26 0 1 "70 Ohm" 1>', '<GND * 1 180 120 0 0 0 0>', '<R R3 1 180 -90 15 -26 0 1 "80 Ohm" 1>', '<GND * 1 180 -120 0 0 0 2>'] + [eqn] * bool(eqn)
            s = qucs_drawing.read(sheet(parts, [(0, 0, 30, 0, ""), (90, 0, 150, 0, ""), (210, 0, 300, 0, ""), (60, 30, 60, 60, ""), (180, 30, 180, 60, ""), (180, -30, 180, -60, "")], self.dir))
            file, back, *_ = self.there(s, "circuitrf-sch")
            self.assertNotRegex(" ".join(back.notes), "arms")               # 0.1 um is no line of its own
            arms = {c["InstanceName"]: {q["Name"]: q["Expression"] for q in c["Parameters"]} for c in json.loads(file.read_text())["Components"] if c["Symbol"] in ("MTee", "MCross")}
            if not eqn:
                self.assertEqual([arms["T1"][k] for k in ("L1", "L2", "L3")], ["0.3mm", "0.3mm", "0.5001mm"])
                self.assertEqual([arms["X1"][k] for k in ("L1", "L2", "L3", "L4")], ["0.3001mm", "0.3001mm", "0.5001mm", "0.5001mm"])
            results.append(check_genesys.circuitrf(file, 2))
        if all(results):
            self.assertLess(abs(results[0]["s"] - results[1]["s"]).max(), 1e-5)

    def test_a_unit_behind_a_name_of_circuitrf_counts_only_if_the_name_has_none(self):
        z = {"Num": ("1", ""), "Z": ("50", "")}
        ways = [("5", "mm", {}), ("5mm", "", {}), ("a", "mm", dict(a=("5mm", ""))), ("a", "mm", dict(a=("5", ""))), ("a", "mm", dict(a=("5", "mm"))), ("a", "", dict(a=("5", "mm"))), ("a/2", "mm", dict(a=("10", "")))]
        for i, (e, u, names) in enumerate(ways):
            f = cell(self.dir, [("P1", "TermG", 0, 200, 0, False, "None", z), ("TL1", "Mlin", 200, 0, 0, False, "None", dict(W=("40", "mil"), L=(e, u))), ("V", "Var", 0, 900, 0, False, "None", names)], [], name="c%d" % i)
            with self.subTest(e, unit=u, names=names):
                size = self.by_name(circuitrf_drawing.read(f))["TL1"].sizes
                self.assertAlmostEqual(size["L"][3], 5)
                self.assertAlmostEqual(size["W"][3], 1.016)

    def test_ground_is_the_ground_of_the_program(self):
        s = qucs_drawing.read(sheet([*port(1, 0, 0), '<R R1 1 90 0 -26 15 0 0 "33 Ohm" 1 "26.85" 0>', "<GND * 1 120 0 0 0 0 0>"], [(0, 0, 60, 0, "")], self.dir))
        for key in drawings.PROGRAM:
            self.there(s, key)
        self.assertTrue(same_nets({"R1": ("a", EARTH)}, {"R1": ["n1", "n2"]}, "x", "0"))       # one ground that floats looks right without its name
        self.assertFalse(same_nets({"R1": ("a", EARTH)}, {"R1": ["n1", "0"]}, "x", "0"))

    def test_a_name_never_defines_itself(self):
        formulas = {}
        read_genesys.assignments("k=2\nw=0.001\nw=w*k/k\na=w*3", {}, formulas)
        v = Values(formulas)
        v.text("a")
        self.assertNotRegex(v.used["w"], r"\bw\b")
        self.assertEqual(v.used["a"], "w*3")

    def test_the_same_circuit_with_named_nets_in_place_of_wires(self):
        s = drawings.read("genesys", CIRCUITS / "coupled-line-filter" / "native" / "genesys.wsg")[0][0]
        for key in drawings.PROGRAM:
            self.there(with_names(s), key)
        for w in s.wires:                                                   # a drawing whose wires miss their parts
            w[0][:] = [(x + 7000, y) for x, y in w[0]]
        for p in s.parts:
            p.pins = [(x + 300, y + 170) for x, y in p.pins]
        _, _, messages, _ = self.there(s, "circuitrf-sch")
        self.assertTrue(any("laid out anew" in m.text for m in messages))

    def test_an_unknown_part_is_refused_or_left_out_by_name(self):
        s = qucs_drawing.read(sheet([*port(1, 0, 0), '<R R1 1 90 0 -26 15 0 0 "33 Ohm" 1>', '<BJT T1 1 200 0 8 -26 0 0 "npn" 1>', "<GND * 1 120 0 0 0 0 0>"], [(0, 0, 60, 0, "")], self.dir))
        s.band = drawings.BAND
        with self.assertRaisesRegex(Refused, r"T1.*another circuit.*--allow parts"):
            drawings.write(s, "qucs", self.dir)
        _, _, messages, _ = self.there(s, "qucs", ("parts",))
        self.assertTrue(any(m.level == "lost" and "T1" in m.text for m in messages))

    def test_a_changed_file_is_seen(self):
        s = drawings.read("qucs", CIRCUITS / "impedance-step" / "impedance_step.sch")[0][0]
        file, _, _, expect = self.there(s, "kicad-sch")
        text = file.read_text()
        m = re.search(r'\(property "W" "([\d.]+) mm"', text)
        file.write_text(text.replace(m[0], '(property "W" "9.9 mm"', 1))
        _, wrong, _, bad, _ = drawings.compare("kicad-sch", s, file, expect)
        self.assertRegex(wrong[0], "9.9 mm instead of")
        self.assertEqual(len(bad), 1)

    def test_discontinuities_in_genesys_take_the_width_that_they_do_not_have_from_their_neighbours(self):
        part = lambda n, model, nets, **par: '<Item Type="Part" XName="%s"><Model>%s</Model><Netlist>%s</Netlist>%s</Item>' % (
            n, model, "|".join(nets), "".join('<Item Type="PartParam" XName="%s"><DataEntry>%s</DataEntry><Unit>6001</Unit></Item>' % x for x in par.items()))
        d = read_genesys.ET.fromstring('<Item Type="Design" XName="d">%s</Item>' % "".join((
            part("TL1", "MLI", "ab", W=1.5, L=3), part("BN1", "MBN", "bc", W=""), part("TE1", "MTE", "cde", W1="", W2="", WS=0.7), part("TL2", "MLI", "df", W=2, L=3), part("BN2", "MBN", "fg", W=0.4))))
        nets = {"TL1": "ab", "BN1": "bc", "TE1": "cde", "TL2": "df", "BN2": "fg"}
        old = read_genesys.pins
        read_genesys.pins = lambda p: list(nets[p.get("XName")])
        try:
            size = {s["part"]: s["size"] for s in read_genesys.sized(d, {})["shapes"]}
        finally:
            read_genesys.pins = old
        self.assertEqual(size["BN1"][6], 1.5)                               # automatic
        self.assertEqual(size["TE1"][2:5], [1.5, 2, 0.7])                   # through the bend; the typed one stays
        self.assertEqual(size["BN2"][6], 0.4)                               # typed

    def test_numbers_of_genesys_go_there_and_back(self):
        for v in (0, 1, 1000, 1250, -1 / 3, 1e-12, 16641.5, 4e9):
            self.assertEqual(read_genesys.double(write_genesys.digits(v)), v)

    def test_our_way_of_writing_gives_a_file_of_genesys_back_to_the_byte(self):
        f = CIRCUITS / "coupled-line-filter" / "native" / "genesys.wsg"
        self.assertTrue(write_genesys.file(read_genesys.load(f)) == f.read_bytes())

    def test_a_genesys_workspace_is_complete(self):
        parts = port(1, 0, 0) + port(2, 600, 0) + [SUBST, SPAN, '<Eqn Eqn1 1 0 700 -30 16 0 0 "W=1.1e-3" 1 "L=W*4" 1 "yes" 0>',
                                                   '<MLIN MS1 1 90 0 -26 15 0 0 "sub" 1 "W" 1 "L" 1 %s>' % LINE, '<R R1 1 300 0 15 -26 0 0 "75 Ohm" 1 "26.85" 0 "0.0" 0 "0.0" 0 "26.85" 0 "US" 0>']
        s = qucs_drawing.read(sheet(parts, [(0, 0, 60, 0, ""), (120, 0, 270, 0, ""), (330, 0, 600, 0, "")], self.dir))
        f = self.dir / "a.wsg"
        write_genesys.write(s, f)
        root = read_genesys.load(f)
        text = f.read_text()
        for word in ("DESIGN", "SUBSTRATE", "Linear1<"):                    # the placeholders of the frame
            self.assertNotIn(">%s<" % word, text)
        equations = next(e.findtext("Text") for e in root.iter("Item") if e.get("Type") == "Equation" and e.get("XName") == "Equation").split()
        self.assertEqual([e.split("=")[0].lower() for e in equations], ["w", "l"])      # a name comes before what is made of it
        for line in f.read_bytes().split(b"\r\n"):                          # as Genesys writes it: a field in one line, no bare line end
            self.assertNotIn(b"\n", line)
        listed = {e.get("XName") for e in root.iter("Item") if e.get("Type") == "Part"}
        drawn = {e.findtext("Designator") for e in root.iter("Item") if e.get("Type") == "SchPart"}
        self.assertEqual(listed, drawn)
        objects = {e.get("XName") for e in root.iter("Item") if e.get("Type") in ("SchPart", "SchConnector")}
        joined = {e.findtext(k) for e in root.iter("Item") for k in ("SchObject", "MappedSchObject")} - {None}
        self.assertEqual(joined, objects)

    def test_a_genesys_drawing_that_is_joined_in_another_way_than_its_list_is_seen(self):
        from formats import genesys  # noqa: F401
        import genesys_drawing
        (_, s), = genesys_drawing.load(CIRCUITS / "coupled-line-filter" / "native" / "genesys.wsg")
        self.assertEqual(genesys_drawing.drawn_apart(s), [])
        p = next(p for p in s.parts if p.kind == "MCP")
        p.pins[2] = (p.pins[2][0], p.pins[2][1] + 50)
        self.assertTrue(genesys_drawing.drawn_apart(s))

    def test_a_schematic_with_nothing_to_translate_is_refused(self):
        s = qucs_drawing.read(sheet(port(1, 0, 0) + [SUBST, SPAN], [], self.dir))
        with self.assertRaisesRegex(Refused, "nothing is left"):
            table.write(s, "genesys", self.dir)

    @KICAD
    def test_convert_takes_the_layout_and_the_schematic_of_one_file(self):
        out = self.dir / "o"
        a = dict(files=[str(CIRCUITS / "impedance-step" / "impedance_step.sch"), str(CIRCUITS / "open-stub")], to="qucs,circuitrf-sch,kicad-sch,ltspice", out=str(out), allow=None, minutes=None, jobs=2, list=False,
                 save=None, show=False, force=False, **{k: None for k in convert.ANSWERS})
        import argparse
        with contextlib.redirect_stdout(io.StringIO()) as said:
            convert.command(argparse.Namespace(**a))
        if shutil.which("circuitrf"):                                       # the board comes with its master schematic beside it
            r = convert.remembered(out, "open-stub")["designs"][0]
            self.assertEqual({k: t["state"] for k, t in r["targets"].items()}, dict.fromkeys(("qucs", "circuitrf-sch", "kicad-sch", "ltspice"), "ok"))
            texts = [m["text"] for m in r["messages"]]
            self.assertFalse(any("a proposal" in x for x in texts), texts)          # its master schematic is read, not guessed from the copper
            self.assertTrue(any("open_stub" in x or "open-stub" in x for x in texts + [r["name"]]), r["name"])
        r = convert.remembered(out, "impedance_step")["designs"][0]
        self.assertEqual({k: t["state"] for k, t in r["targets"].items()}, dict.fromkeys(("qucs", "circuitrf-sch", "kicad-sch", "ltspice"), "ok"))
        self.assertTrue((out / "impedance_step" / "schematic.png").exists())
        self.assertIn("impedance_step (schematic)", (out / "report.md").read_text())
        with contextlib.redirect_stdout(io.StringIO()) as said:
            convert.command(argparse.Namespace(**a))
        self.assertEqual(said.getvalue().count("there already"), 2)

    def test_a_file_with_a_schematic_needs_no_program_for_its_layout(self):
        for f in (CIRCUITS / "open-stub/open_stub.sch", CIRCUITS / "diplexer-kband/diplexer.csch"):
            with self.subTest(f.name), mock.patch.object(table, "_layouts", side_effect=AssertionError("the layout was read")):
                (sch, _), = table.read(f, want=("schematic",))
                self.assertIsInstance(sch, Schematic)

    def test_every_example_goes_to_every_program_and_comes_back(self):
        for f in sorted(CIRCUITS.glob("*/*.sch")) + sorted(CIRCUITS.glob("*/native/circuitrf/*/schematic/*.csch")):
            for s, _ in table.read(f, {}, ("schematic",)):
                for key in drawings.PROGRAM:
                    with self.subTest(f.name, to=key):
                        self.there(s, key)



@unittest.skipUnless(shutil.which("circuitrf"), "circuitRF is not installed")
class IdealLines(unittest.TestCase):
    """A line of 70 ohm with a shorted stub at port 1 and an open one at port 2: small enough to calculate it by hand."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)

    def circuit(self):
        line = lambda n, kind, a, b, **v: Element(n, kind, [a, b], 0, (500, 0), [(0, 0), (1000, 0)], {}, line=v)
        parts = [Element("P%d" % i, "PORT", [n], 0, (0, 0), [(0, 0)], {}, 50, i) for i, n in ((1, "a"), (2, "b"))] + [
            line("TL1", "TLE", "a", "b", Z=("z1", 70.0), E=("ang", 60.0), F=("f0", 3e9)), line("TL2", "TLP", "b", "o", Z=("50", 50.0), L=("len/2", 0.006), K=("er", 2.2)),
            line("TL3", "TLE", "a", EARTH, Z=("35", 35.0), E=("90", 90.0), F=("4e9", 4e9))]
        names = {"z1": ("70", 70.0), "ang": ("60", 60.0), "f0": ("3e9", 3e9), "len": ("0.012", 0.012), "er": ("2.2", 2.2)}
        return with_names(Schematic("ideal", parts, [], drawings_count(parts), names, None, (1, 10), [], "a test"))

    @staticmethod
    def by_hand(f):
        import numpy as np
        out = []
        for x in f:
            a = math.radians(60) * x / 3e9
            line = np.array([[math.cos(a), 70j * math.sin(a)], [1j * math.sin(a) / 70, math.cos(a)]])
            shorted, opened = 1 / (35j * math.tan(math.pi / 2 * x / 4e9)), 1j * math.tan(2 * math.pi * x * 0.006 * math.sqrt(2.2) / 299792458) / 50
            A, B, C, D = (np.array([[1, 0], [shorted, 1]]) @ line @ np.array([[1, 0], [opened, 1]])).ravel()
            d = A + B / 50 + C * 50 + D
            out.append([[(A + B / 50 - C * 50 - D) / d, 2 / d], [2 / d, (-A + B / 50 - C * 50 + D) / d]])
        return np.array(out)

    def pair(self, ke=("2.4", 2.4), ko=("er", 2.0)):
        """Two coupled lines, each end joined to something else: a port, an open end, a port, and a resistor to ground."""
        parts = [Element("P%d" % i, "PORT", [n], 0, (0, 0), [(0, 0)], {}, 50, i) for i, n in ((1, "a"), (2, "b"))] + [
            Element("R1", "R", ["r", EARTH], 0, (500, 0), [(0, 0), (1000, 0)], {}, 20.0, 0, ("20", 20.0)),
            Element("TL1", "CPL", ["a", "o", "b", "r"], 0, (500, 167), [(0, 0), (0, 333), (1000, 333), (1000, 0)], {}, line=dict(
                ZE=("ze", 90.0), ZO=("40", 40.0), L=("len/2", 0.009), KE=ke, KO=ko))]
        return with_names(Schematic("pair", parts, [], drawings_count(parts), {"ze": ("90", 90.0), "len": ("0.018", 0.018), "er": ("2", 2.0)}, None, (1, 10), [], "a test"))

    @staticmethod
    def pair_by_hand(ke, ko):
        """From the admittances of the two modes: the current into one line is half their sum, into the other half their difference."""
        import numpy as np

        def s(f):
            out = []
            for x in f:
                def line(z, k):
                    a = 2 * math.pi * x * 0.009 * math.sqrt(k) / 299792458
                    return np.array([[math.cos(a), -1], [-1, math.cos(a)]]) / (1j * z * math.sin(a))
                even, odd = line(90, ke), line(40, ko)
                own, other = (even + odd) / 2, (even - odd) / 2             # each: [near, far] by [near, far]
                y = np.block([[own, other], [other, own]])                  # order: a and r are one line, o and b the other
                y[1, 1] += 1 / 20
                keep, gone = [0, 3], [1, 2]
                y = y[np.ix_(keep, keep)] - y[np.ix_(keep, gone)] @ np.linalg.inv(y[np.ix_(gone, gone)]) @ y[np.ix_(gone, keep)]
                out.append(np.linalg.solve(np.eye(2) + 50 * y, np.eye(2) - 50 * y))
            return np.array(out)
        return s

    def test_every_program_gets_the_line_and_calculates_what_theory_says(self):
        self.everywhere(self.circuit(), self.by_hand)

    def test_two_coupled_lines_too(self):
        self.everywhere(self.pair(), self.pair_by_hand(2.4, 2.0))

    def test_two_coupled_lines_whose_even_mode_is_the_faster_one_or_as_fast(self):
        self.everywhere(self.pair(("1.5", 1.5)), self.pair_by_hand(1.5, 2.0))

    def test_two_coupled_lines_of_one_speed(self):
        self.everywhere(self.pair(("1", 1.0), ("1", 1.0)), self.pair_by_hand(1, 1))

    def test_circuitrf_cannot_have_an_even_mode_below_the_odd_one(self):
        s = self.pair()
        next(p for p in s.parts if isinstance(p, Element) and p.kind == "CPL").line["ZE"] = ("30", 30.0)
        with self.assertRaisesRegex(Refused, "TL1 .*circuitRF cannot hold them"):
            drawings.write(s, "circuitrf-sch", self.dir)
        self.assertTrue(drawings.write(s, "qucs", self.dir)[0])

    def everywhere(self, made, theory):
        import check_genesys
        import ltspice
        run = {"qucs": check_genesys.qucs, "circuitrf-sch": check_genesys.circuitrf, "ltspice": lambda f, n: ltspice.sparameters(f)}
        sources, calculated = {"made": made}, 0
        coupled = any(isinstance(p, Element) and p.kind == "CPL" for p in made.parts)
        if coupled:
            with self.assertRaisesRegex(Refused, "TL1 .*cannot write them for Genesys"):
                drawings.write(made, "genesys", self.dir)
        for key in ("genesys", "qucs", "circuitrf-sch", "netlist", "kicad-sch", "ltspice")[coupled:]:       # each is a source for the next ones
            for name, s in list(sources.items()):
                folder = self.dir / (name + "_" + key)
                folder.mkdir()
                files, _, expect = drawings.write(s, key, folder)
                back, wrong, _, _, _ = drawings.compare(key, s, files[0], expect)
                with self.subTest(name + " to " + key):
                    self.assertEqual(wrong, [])
                    r = run[key](files[0], 2) if key in run else None
                    if r:
                        calculated += 1
                        self.assertLess(abs(r["s"] - theory(r["f"])).max(), 1e-5)
                if name == "made" and key not in ("kicad-sch", "ltspice"):
                    back.band = (1, 10)
                    sources[key] = back
        if not calculated:
            self.skipTest("none of Qucs-S, circuitRF and LTspice is here: only the files were compared")

    def test_a_changed_line_is_seen(self):
        s = self.circuit()
        for key, old, new in (("qucs", '"35 Ohm"', '"36 Ohm"'), ("kicad-sch", '"90 deg"', '"91 deg"')):
            files, _, expect = drawings.write(s, key, self.dir)
            text = files[0].read_text()
            self.assertIn(old, text)
            files[0].write_text(text.replace(old, new, 1))
            self.assertTrue(any(w.startswith("TL3 has") for w in drawings.compare(key, s, files[0], expect)[1]), key)

    def test_an_angle_of_circuitrf_without_a_unit_is_in_radians(self):
        for i, (angle, unit, degrees) in enumerate((("60", "deg", 60), ("60 deg", "", 60), ("1", "", 57.29578), ("1", "rad", 57.29578), ("a", "deg", 40), ("a", "", 40 * 57.29578), ("b", "", 30), ("b", "deg", 30), ("2*b", "", 60))):
            comps = [("P1", "TermG", 0, 200, 0, False, "None", dict(Num=("1", ""), Z=("50", ""))), ("V", "Var", 0, 900, 0, False, "None", dict(a=("40", ""), b=("30 deg", ""))),
                     ("T1", "Tline", 200, 0, 0, False, "None", dict(Z=("50", "Ohm"), E=(angle, unit), F=("3", "GHz")))]
            p = {p.name: p for p in circuitrf_drawing.read(cell(self.dir / str(i), comps, [])).parts}["T1"]
            self.assertAlmostEqual(p.line["E"][1], degrees, 3, (angle, unit))
            self.assertEqual(p.line["F"][1], 3e9)

    def test_a_line_with_loss_is_left_out_with_its_reason(self):
        comps = lambda **more: [("P1", "TermG", 0, 200, 0, False, "None", dict(Num=("1", ""), Z=("50", ""))), ("T1", "Tline", 200, 0, 0, False, "None", dict(Z=("50", "Ohm"), L=("5", "mm"), **more))]
        self.assertAlmostEqual(in_air(circuitrf_drawing.read(cell(self.dir / "a", comps(Eeff=("4", "")), [])).parts[1].line)[1], 0.01)
        self.assertIn("T1 (Tline): left out, it has loss", "".join(circuitrf_drawing.read(cell(self.dir / "b", comps(Ac=("4", ""), F=("1", "GHz")), [])).notes))
        self.assertIn("its K = 0.5 makes no line", "".join(circuitrf_drawing.read(cell(self.dir / "c", comps(Eeff=("0.5", "")), [])).notes))
        lossy = lambda a: qucs_drawing.read(sheet(port(1, 0, 0) + ['<TLIN Line1 1 30 0 -26 20 0 0 "50 Ohm" 1 "10 mm" 1 "%s" 0 "26.85" 0>' % a], [], self.dir)).notes
        self.assertEqual([lossy("0 dB"), "it has loss" in "".join(lossy("0.3 dB"))], [[], True])

    def test_the_units_of_genesys(self):
        def line(model, **par):
            """par: (text or None, number of Genesys or None, code of the unit)"""
            x = lambda k, v: "" if v is None else "<%s>%s</%s>" % (k, v, k)
            number = lambda v: "" if v is None else "<Data><T>Double</T><D>%r</D></Data>" % v
            root = read_genesys.ET.fromstring('<Item Type="Design" XName="d"><Item Type="Part" XName="TL1"><Model>%s</Model>%s</Item></Item>' % (
                model, "".join('<Item Type="PartParam" XName="%s">%s%s%s</Item>' % (k, x("DataEntry", t), number(d), x("Unit", u)) for k, (t, d, u) in par.items())))
            names = {"w": 0.5}
            read_genesys.to_si(root, names)
            got = read_genesys.ideal(next(read_genesys.ET.ElementTree(root).iter("Item")).find("Item"), names)
            return got if isinstance(got, str) else {k: round(v, 6) for k, (_, v) in got.items()}
        z = ("70", None, 34769)                                             # 32768 more than ohm
        self.assertEqual(line("TLE", Z=z, L=("90", None, 40769), F=("875", None, 33771)), dict(Z=70, E=90, F=875e6))
        self.assertEqual(line("TLE", Z=z, L=("w", None, 8002), F=("2", None, 1004)), dict(Z=70, E=round(math.degrees(0.5), 6), F=2e9))
        self.assertEqual(line("TLE", Z=("", 50.0, 2000), L=("", math.pi / 2, 8000), F=("", 1.5e9, 1000)), dict(Z=50, E=90, F=1.5e9))      # radians, without a formula
        self.assertEqual(line("TLP", Z=z, L=("12", None, 6001), K=("2.2", None, 0), A=("", None, 0)), dict(Z=70, L=0.012, K=2.2))
        self.assertIn("loss", line("TLE", Z=z, L=("90", None, 8001), F=("1", None, 1004), A=("0.9", None, 0)))
        self.assertIn("E cannot be worked out", line("TLE", Z=z, L=("strange", None, 8001), F=("1", None, 1004)))
        self.assertIn("E cannot be worked out", line("TLE", Z=z, L=("90", None, 8000), F=("1", None, 1004)))        # a unit that nothing tells

    def test_a_made_up_name_is_never_one_that_the_source_has(self):
        v = Values({"r1_value": ("20", 20.0), "x": ("10", 10.0)})
        name = v.lumped("R1", ("r1_value+x", 30.0))
        self.assertEqual((name, v.used[name], v.used["r1_value"]), ("r1_value_", "r1_value+x", "20"))


def drawings_count(parts):
    return Counter(n for p in parts for n in p.nets)


class Names(unittest.TestCase):
    def test_a_net_without_a_label_never_gets_the_name_of_another_one(self):
        self.assertEqual([unused(x) % 1 for x in ([], ["out", "net"], ["n1"], ["n12", "_n3"])], ["n1", "n1", "_n1", "__n1"])
        with tempfile.TemporaryDirectory() as t:
            line = lambda n, x: '<MLIN %s 1 %d 0 -26 15 0 0 "sub" 0 "1 mm" 1 "5 mm" 1 %s>' % (n, x, LINE)
            s = qucs_drawing.read(sheet(port(1, 0, 0) + [SUBST, SPAN, line("TL1", 100), line("TL2", 300)], [(0, 0, 70, 0, ""), (130, 0, 270, 0, "n2"), (0, 0, 0, 0, "")][:2], t))
            nets = {p.name: p.nets for p in s.parts if isinstance(p, Element) and p.kind == "MLI"}
            self.assertEqual(nets["TL1"][1], nets["TL2"][0])
            self.assertEqual(len({*nets["TL1"], *nets["TL2"]}), 3)               # the open end of TL2 was called n2 as well

if __name__ == "__main__":
    unittest.main()
