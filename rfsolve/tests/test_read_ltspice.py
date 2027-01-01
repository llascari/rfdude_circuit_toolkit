"""LTspice drawings that somebody made, as a way in. All sheets here are made up."""
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
for k in ("DISPLAY", "WAYLAND_DISPLAY"):
    os.environ.pop(k, None)
import check_genesys  # noqa: E402
import ltspice  # noqa: E402
import read_ltspice  # noqa: E402
from formats import drawings, table  # noqa: E402
from formats.records import Element, Refused  # noqa: E402
from schematic import EARTH  # noqa: E402
from wiring import plain_names  # noqa: E402

NONE = "not complete without it"
# a source with its resistor, a shunt capacitor, an inductor, a line, a load
MATCH = """Version 4
SHEET 1 1400 680
WIRE 64 96 64 160
WIRE 64 96 128 96
WIRE 208 96 400 96
WIRE 320 96 320 160
WIRE 480 96 592 96
WIRE 688 96 800 96
WIRE 800 96 800 160
WIRE 592 128 592 176
WIRE 688 128 688 176
FLAG 64 240 0
FLAG 320 224 0
FLAG 800 240 0
FLAG 592 176 0
FLAG 688 176 0
SYMBOL voltage 64 144 R0
SYMATTR InstName V1
SYMATTR Value AC 1
SYMBOL res 112 112 R270
SYMATTR InstName Rs
SYMATTR Value 50
SYMBOL cap 304 160 R0
SYMATTR InstName C1
SYMATTR Value {2*cx}
SYMBOL ind 384 112 R270
SYMATTR InstName L1
SYMATTR Value 2.2n
SYMATTR SpiceLine Rser=0
SYMBOL tline 640 112 R0
SYMATTR InstName T1
SYMATTR Value Z0=70 TD=50p
SYMBOL res 784 144 R0
SYMATTR InstName Rload
SYMATTR Value 25ohm
TEXT 64 300 Left 2 !.ac lin 101 1g 3g\\n.param cx = 0.5p
TEXT 64 340 Left 2 ;an ordinary note
"""


class ReadLtspice(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)

    def read(self, text, encoding="utf-8", name="made"):
        f = self.dir / (name + ".asc")
        f.write_bytes(text.replace("\n", "\r\n").encode(encoding))
        return read_ltspice.read(f)

    def test_a_matching_network_with_source_and_load_goes_to_every_program(self):
        s = self.read(MATCH)
        p = {x.name: x for x in s.parts if isinstance(x, Element) and x.kind != "GND"}
        self.assertEqual({k: x.kind for k, x in p.items()}, dict(P1="PORT", P2="PORT", C1="C", L1="L", T1="TLP"))
        self.assertEqual((p["P1"].ohm, p["P2"].ohm, s.band, p["C1"].value), (50, 25, (1, 3), ("2*cx", 1e-12)))
        self.assertIn("port 1 is the source V1 with Rs, port 2 is the load Rload of 25 ohm", " ".join(s.notes))

        def theory(f):                                                      # S21 between 50 and 25 ohm, from the chain matrix
            w = 2 * math.pi * f
            mul = lambda a, b: (a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3])
            t = w * 50e-12
            a, b, c, d = mul(mul((1, 0, 1j * w * 1e-12, 1), (1, 1j * w * 2.2e-9, 0, 1)), (math.cos(t), 70j * math.sin(t), 1j * math.sin(t) / 70, math.cos(t)))
            return 2 * math.sqrt(50 * 25) / (a * 25 + b + c * 50 * 25 + d * 50)
        run = {"qucs": check_genesys.qucs, "circuitrf-sch": check_genesys.circuitrf, "ltspice": lambda f, n: ltspice.sparameters(f)}
        for key in drawings.PROGRAM:
            with self.subTest(key):
                (self.dir / key).mkdir()
                files, notes, expect = drawings.write(s, key, self.dir / key)
                self.assertFalse([n for n in notes if "laid out anew" in n.text])
                self.assertEqual(drawings.compare(key, s, files[0], expect)[1], [])
                r = run[key](files[0], 2) if key == "ltspice" else None       # its S-parameters are those of the ports themselves
                if r:
                    self.assertLess(max(abs(x[1, 0] - theory(f)) for f, x in zip(r["f"], r["s"])), 1e-4)

    def test_values_as_people_type_them(self):
        for text, want in (("10k", 1e4), ("4.7Meg", 4.7e6), ("2M", 2e-3), ("1F", 1e-15), ("10pF", 1e-11), ("3µ", 3e-6), (".5u", 5e-7), ("1e-9", 1e-9), ("50ohm", 50), ("{2*1k+x}", 2003.0), ("{2*pi}", 2 * math.pi), ("25mil", 25 * 25.4e-6)):
            with self.subTest(text):
                self.assertAlmostEqual(read_ltspice.number(read_ltspice.formula(text), {"x": 3.0}) / want, 1, 9)

    def test_the_direct_value_of_a_source(self):
        for text, want in (("5", 5), ("AC 1 5", 0), ("5 AC 1", 5), ("DC 2.5 AC 1 90", 2.5), ("SINE(1.5 1 1k) AC 1", 1.5), ("PULSE(0 5 1n)", 0), ("", 0), ("{2*v}", 6), ("-12 Rser=0.1", -12), ("AC {a} Rser=50", 0)):
            with self.subTest(text):
                got, _, why = read_ltspice.device("VSRC", text, "", {}, {"v": 3.0, "a": 1.0})
                self.assertEqual((got["V"][1], why), (want, []))
        self.assertTrue(read_ltspice.device("VSRC", "PWL file=x.txt", "", {}, {})[2])

    def test_other_ways_to_say_the_ports(self):
        inside = MATCH.replace("AC 1", "AC 1 Rser=75")
        p = {x.name: x for x in self.read(inside).parts}
        self.assertEqual((p["P1"].ohm, "Rs" in p), (75, True))
        net = MATCH.replace("SYMATTR InstName Rload", "SYMATTR InstName R9")
        self.assertIn("no second port", " ".join(self.read(net).notes))
        for line, ohm, gone in ((".net I(R9) V1 Rin=50", 25, True), (".net V(b) V1 Rin=50 Rout=100", 100, False)):
            s = self.read(net.replace("FLAG 64 240 0", "FLAG 64 240 0\nFLAG 800 96 B").replace("!.ac", "!%s\\n.ac" % line))
            p = {x.name: x for x in s.parts}
            self.assertEqual((p["P2"].ohm, "R9" not in p), (ohm, gone))
        self.assertIn("P2", {x.name for x in self.read(net.replace("FLAG 64 240 0", "FLAG 64 240 0\nFLAG 800 96 OUT")).parts})

    def test_what_cannot_be_a_port_is_refused_with_the_way_out(self):
        for old, new, why in (("AC 1", "SINE(0 1 1k)", "no source with an AC value"), ("SYMATTR InstName Rs\nSYMATTR Value 50", "SYMATTR InstName Rs\nSYMATTR Value 0", "Give it Rser=50"),
                              ("!.ac", "!.net I(Rload) V1\\n.net I(Rload) V1\\n.ac", "2 .net lines"), ("!.ac", "!.net I(Rx) V1 Rin=50\\n.ac", "Rx of its .net line"), ("!.ac", "!.net I(Rload) V7\\n.ac", "source V7"),
                              ("Version 4", "Version 3", "no schematic of LTspice")):
            with self.subTest(why), self.assertRaisesRegex(Refused, why):
                self.read(MATCH.replace(old, new))

    def test_what_changes_the_circuit_is_never_skipped(self):
        for old, new, name in (("Rser=0", "Rser=2", "L1"), ("!.ac", "!K1 L1 L2 0.9\\n.ac", "K1"), ("{2*cx}", "{2*nobody}", "C1"), ("TD=50p", "", "T1"), ("AC 1", "3 AC 1", "V1"), ("SYMBOL cap 304", "SYMBOL Misc\\\\strange 304", "C1"),
                               ("InstName C1", "InstName C1[1:4]", "C1"), ("FLAG 592 176 0", "FLAG 592 176 x", "T1")):
            with self.subTest(new):
                s = self.read(MATCH.replace(old, new))
                self.assertTrue([n for n in s.notes if n.startswith(name) and NONE in n], s.notes)
                with self.assertRaises(Refused):
                    drawings.write(s, "qucs", self.dir)

    def test_a_part_with_a_symbol_beside_the_sheet_is_drawn_as_a_box(self):
        (self.dir / "strange.asy").write_text("Version 4\nSymbolType CELL\nPIN 16 64 NONE 8\nPINATTR PinName down\nPINATTR SpiceOrder 2\nPIN 16 0 NONE 8\nPINATTR PinName up\nPINATTR SpiceOrder 1\n")
        s = self.read(MATCH.replace("SYMBOL cap 304", "SYMBOL strange 304"))
        box = s.unknown[0][0]
        self.assertEqual((box.name, box.nets[1], box.model[2]), ("C1", EARTH, ["up", "down"]))
        files, _, expect = drawings.write(s, "kicad-sch", self.dir, ("placeholders",))
        self.assertEqual(drawings.compare("kicad-sch", drawings.wanted(s, "kicad-sch", ("placeholders",)), files[0], expect)[1], [])

    AMPLIFIER = """Version 4
SHEET 1 1400 680
FLAG 0 96 0
FLAG 64 %d 0
FLAG 0 16 in
FLAG 400 16 in
FLAG 600 200 +V
FLAG 600 280 0
FLAG 700 200 -v
FLAG 700 280 0
FLAG 800 0 +v
FLAG 900 0 -V
FLAG 800 80 c
FLAG 900 80 e
SYMBOL voltage 0 0 R0
SYMATTR InstName V1
SYMATTR Value2 AC 1
SYMATTR SpiceLine Rser=50
SYMBOL voltage 600 184 R0
SYMATTR InstName V2
SYMATTR Value 5
SYMBOL voltage 700 184 R0
SYMATTR InstName V3
SYMATTR Value -5
SYMBOL res 784 -16 R0
SYMATTR InstName Rc
SYMATTR Value 1k
SYMBOL res 884 -16 R0
SYMATTR InstName Re
SYMATTR Value 1k
SYMBOL %s 400 -32 R0
SYMATTR InstName Q1
SYMATTR Value MINE
SYMATTR Value2 %s
FLAG 464 -32 c
FLAG 464 64 e
TEXT 64 300 Left 2 !.model MINE %s
TEXT 64 340 Left 2 !.ac dec 10 1k 1g
"""

    def test_transistors_and_two_supplies_that_differ_by_their_sign(self):
        for symbol, model, extra, want in (("npn", "NPN(Is=2e-15 Bf=80\\n+ VA=50 Cjc=1p Vceo=30 mfg=me)", "", dict(Is=2e-15, Bf=80, Vaf=50, Cjc=1e-12, Area=1)), ("npn", "ako:X NPN", "", None), ("npn", "PNP(Bf=80)", "", None), ("pnp", "PNP Is=1e-15", "2", dict(Is=1e-15, Area=2))):
            s = self.read(self.AMPLIFIER.replace("FLAG 64 %d 0\n", "") % (symbol, extra, model))
            q = next((p for p in s.parts if p.name == "Q1"), None)
            with self.subTest(model):
                self.assertEqual(q is None, want is None, s.notes)
                supplies = {p.name: p.nets[0] for p in s.parts if p.name in ("V2", "V3")}
                self.assertEqual(len(set(supplies.values())), 2)            # +V and -V are two nets, +V and +v are one
                self.assertIn(supplies["V2"], next(p for p in s.parts if p.name == "Rc").nets)
                if q:
                    self.assertEqual({k: q.device[k][1] for k in want}, want)
                    self.assertNotIn("Vceo", " ".join(q.model[1]))
                    for key in ("qucs", "circuitrf-sch", "kicad-sch", "ltspice"):
                        (self.dir / key).mkdir(exist_ok=True)
                        files, _, expect = drawings.write(s, key, self.dir / key)
                        self.assertEqual(drawings.compare(key, s, files[0], expect)[1], [])

    @unittest.skipUnless(ltspice.program(), "LTspice is not here")
    def test_turned_and_mirrored_symbols_have_their_pins_where_ltspice_has_them(self):
        names, sheet = [], ["Version 4", "SHEET 1 9000 9000"]
        for i, (symbol, letter) in enumerate((("npn", "Q"), ("njf", "J"), ("nmos", "M"), ("nmos4", "M"), ("res", "R"), ("cap", "C"), ("ind", "L"), ("diode", "D"), ("voltage", "V"), ("current", "I"))):
            for k, way in enumerate(("R0", "R90", "R180", "R270", "M0", "M90", "M180", "M270")):
                at = (400 * k, 400 * i)
                names.append("%s%d%d" % (letter, i, k))
                sheet += ["SYMBOL %s %d %d %s" % (symbol, *at, way), "SYMATTR InstName " + names[-1]] + (["SYMATTR Value 1"] if letter in "RCLVI" else [])
                turns, mirror = int(way[1:]) // 90, way[0] == "M"
                for j, q in enumerate(read_ltspice.KNOWN[symbol][1][:3]):
                    x, y = read_ltspice.turned(q, turns, mirror)
                    sheet.append("FLAG %d %d n%d_%d_%d" % (round(at[0] + x), round(at[1] + y), i, k, j))
        f = self.dir / "all.asc"
        f.write_text("\n".join(sheet) + "\n")
        got = {w[0]: w[1:] for w in map(str.split, ltspice.netlist(f).splitlines()) if w and w[0] in names}
        self.assertEqual(sorted(got), sorted(names))
        order = {"Q": (1, 0, 2), "J": (1, 0, 2), "M": (1, 0, 2)}
        for n in names:
            pins = order.get(n[0], (0, 1))
            self.assertEqual([x.lower() for x in got[n][:len(pins)]], ["n%s_%s_%d" % (n[1:-1], n[-1], j) for j in pins], n)

    def test_encodings_and_names(self):
        self.assertEqual(plain_names(["+V", "-V", "a b", "a_b", "V"]), {"+V": "pV", "-V": "mV", "a b": "a_b_2", "a_b": "a_b", "V": "V"})
        for code in ("utf-16", "cp1252", "utf-8"):
            s = self.read(MATCH.replace("2.2n", "0.0022µ"), code)
            self.assertAlmostEqual(next(p for p in s.parts if p.name == "L1").value[1], 2.2e-9)

    def test_the_command_reads_it(self):
        f = self.dir / "made.asc"
        f.write_text(MATCH)
        (s, _), = table.read(f, {}, ("schematic",))
        self.assertEqual(sum(p.kind == "PORT" for p in s.parts if isinstance(p, Element)), 2)


if __name__ == "__main__":
    unittest.main()
