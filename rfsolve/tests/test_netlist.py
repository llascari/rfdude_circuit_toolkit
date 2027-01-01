"""The neutral netlist, `.rfnet`: what other programs may write and read. All circuits are made up."""
import copy
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import devices  # noqa: E402
import main  # noqa: E402
import netlist  # noqa: E402
from formats import drawings, table  # noqa: E402
from formats.records import Element, Refused  # noqa: E402
from schematic import SHAPE  # noqa: E402

PAGE = ROOT.parent / "docs" / "rfnet.md"
P1, P2 = ({"name": "P%d" % i, "kind": "port", "number": i, "nets": [n], "values": {"R": 50}} for i, n in ((1, "in"), (2, "out")))
MATCH = {"rfnet": 1, "name": "match", "band": [1e9, 3e9], "parts": [
    P1, {"name": "C1", "kind": "C", "nets": ["0", "in"], "values": {"C": 1.5e-12}}, {"name": "L1", "kind": "L", "nets": ["mid", "in"], "values": {"L": 2.2e-9}},
    {"name": "TL1", "kind": "ideal-line", "nets": ["mid", "stub"], "values": {"Z": 70, "E": 40, "F": 2e9}}, {"name": "TL2", "kind": "ideal-line", "nets": ["mid", "out"], "values": {"Z": 50, "L": 0.01, "K": 2.2}}, P2]}


class Netlist(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)

    def read(self, d):
        f = self.dir / "a.rfnet"
        f.write_text(d if isinstance(d, str) else json.dumps(d))
        (s, _), = table.read(f, {}, ("schematic",))
        return s

    def everywhere(self, s):
        for key in drawings.PROGRAM:
            with self.subTest(s.name, to=key):
                (self.dir / key).mkdir(exist_ok=True)
                files, _, expect = drawings.write(s, key, self.dir / key)
                back, wrong, _, _, _ = drawings.compare(key, drawings.wanted(s, key), files[0], expect)      # also with the program's own netlist, if it is here
                self.assertEqual(wrong, [])

    def test_a_matching_network_goes_to_every_program_as_a_ladder(self):
        s = self.read(MATCH)
        self.assertTrue(s.wires and not any(n for _, n in s.wires))         # wires, no names of nets
        p = {x.name: x for x in s.parts}
        self.assertEqual([p[k].pins[0][1] == p[k].pins[1][1] for k in ("L1", "TL2", "C1", "TL1")], [True, True, False, False])
        self.assertLess(p["C1"].pins[1][1], p["C1"].pins[0][1])              # its first pin is on ground, below
        self.everywhere(s)

    def test_other_ladders_and_what_is_none(self):
        x = lambda n, kind, a, b, v=1e-12: {"name": n, "kind": kind, "nets": [a, b], "values": {kind: v}}
        inside = [[x("L1", "L", "in", "out"), x("C1", "C", "in", "out"), x("R1", "R", "in", "out")],                                   # parallel, in series
                  [x("L1", "L", "in", "out"), x("L2", "L", "out", "a"), x("C2", "C", "a", "0"), x("C3", "C", "0", "out"), x("C4", "C", "in", "0")],    # a series resonator to ground
                  [x("R1", "R", "in", "0")] + [x("L%d" % i, "L", a, b) for i, (a, b) in enumerate((("in", "a"), ("a", "b"), ("b", "out")))]]
        for parts in inside:
            s = self.read(dict(MATCH, parts=[P1, *parts, P2]))
            self.assertFalse(any(n for _, n in s.wires))
            self.everywhere(s)
        one = self.read(dict(MATCH, parts=[P1, x("L1", "L", "in", "a"), x("R1", "R", "a", "0", 20)]))      # a load at the end
        self.assertFalse(any(n for _, n in one.wires))
        self.everywhere(one)
        bridge = [x("R1", "R", "in", "a"), x("R2", "R", "a", "out"), x("C1", "C", "in", "b"), x("C2", "C", "b", "out"), x("R3", "R", "a", "b")]
        s = self.read(dict(MATCH, parts=[P1, *bridge, P2]))
        self.assertTrue(any(n for _, n in s.wires))                         # in rows, joined by names
        self.everywhere(s)

    def test_microstrip_names_and_formulas(self):
        d = {"rfnet": 1, "names": {"w": 1.1e-3, "Len": "2*w+3e-3"}, "board": {"dielectrics": [{"height": 5e-4, "er": 3.55, "tand": 0.0027}], "copper": 35e-6}, "parts": [
            P1, {"name": "TL1", "kind": "microstrip", "nets": ["in", "out"], "values": {"W": 1.1e-3, "L": 5.2e-3}, "formulas": {"W": "w", "L": "Len"}}, P2]}
        s = self.read(d)
        self.assertEqual(s.formulas["len"], ("2*w+3e-3", 5.2e-3))
        file = drawings.write(s, "qucs", self.dir)[0][0]
        self.assertRegex(file.read_text(), r'"w" 1 "len" 1')                # the names, not the numbers
        self.everywhere(s)

    def test_back_and_forth_nothing_is_lost(self):
        d = copy.deepcopy(MATCH)
        d["parts"][2:2] = [{"name": "Q1", "kind": "npn", "nets": ["in", "c", "0"], "values": {"Is": 2e-16, "Rb": 5}, "says": {"Part": "none"}, "model": "made up"},
                           {"name": "X1", "kind": "placeholder", "nets": ["c", "mid", "0"], "model": "strange", "says": {"k": "3 mm"}, "pins": ["a", "b", "gnd"]}]
        s = self.read(d)
        self.assertEqual(next(p for p in s.parts if p.name == "Q1").device["Rbm"][1], 5)
        with self.assertRaisesRegex(Refused, "X1"):
            drawings.write(s, "netlist", self.dir)
        allow = ("placeholders",)
        file = drawings.write(s, "netlist", self.dir, allow)[0][0]
        s = drawings.wanted(s, "netlist", allow)
        again = netlist.read(file)
        key = lambda s: [(p.name, p.kind, p.nets, p.at, p.deg, p.pins, p.model, p.ohm, p.num, {k: v for k, (_, v) in netlist.of(p).items()}) for p in s.parts]
        kinds = lambda s: sorted((x for x in key(s)), key=lambda x: (x[1] == "GND", x[3] if x[1] == "GND" else x[0]))
        self.assertEqual([x[1:] if x[1] == "GND" else x for x in kinds(s)], [x[1:] if x[1] == "GND" else x for x in kinds(again)])
        self.assertEqual((s.band, s.wires), (again.band, again.wires))

    def test_what_a_newer_program_adds_is_a_note_and_not_the_end(self):
        d = copy.deepcopy(MATCH)
        d.update(simulator={"points": 5}, made_by="something 9", rfnet=1.0)
        d["parts"][1]["colour"] = "red"
        s = self.read(d)
        self.assertEqual(len(s.notes), 2)
        self.assertIn('"simulator" is not known here', " ".join(s.notes))
        self.assertIn('C1: its entry "colour"', " ".join(s.notes))
        self.assertEqual([p.name for p in s.parts if p.kind == "C"], ["C1"])
        d["parts"][1]["formulas"] = {"colour": "2*3"}
        with self.assertRaisesRegex(Refused, "C1 has a formula for colour"):
            self.read(d)
        for change, why in ((dict(needs=["noise"]), "needs noise.*rfsolve update"), (dict(needs="noise"), "list of words"), (dict(rfnet=2, made_by="something 9"), r"version 2 .*something 9.*up to version 1"),
                            (dict(rfnet=True), "must be in it"), (dict(rfnet=1.5), "must be in it"), (dict(part=[]), 'the entry "part".*Is parts meant')):
            with self.subTest(change), self.assertRaisesRegex(Refused, why):
                self.read(dict(MATCH, **change))

    def test_a_file_of_every_released_version_is_still_read(self):
        for n in range(1, netlist.VERSION + 1):                             # these samples are never changed
            s = self.read((ROOT / "tests" / "samples" / ("rfnet-%d.json" % n)).read_text())
            self.assertEqual((s.notes, sorted(p.name for p in s.parts if p.kind != "GND")), ([], ["C1", "L1", "P1", "P2", "Q1", "TL1", "TL2", "TL3"]))

    def test_the_schema_is_the_one_of_the_reader(self):
        file = ROOT.parent / "docs" / "schemas" / ("rfnet-%d.schema.json" % netlist.VERSION)
        self.assertEqual(json.loads(file.read_text()), json.loads(json.dumps(netlist.schema())), "python3 rfsolve/core/netlist.py > " + file.name)
        python = next((p for p in (sys.executable, "/usr/bin/python3") if Path(p).exists() and not subprocess.run([p, "-c", "import jsonschema"], capture_output=True).returncode), None)
        if not python:
            self.skipTest("no jsonschema")
        good = [MATCH, json.loads((ROOT / "tests" / "samples" / "rfnet-1.json").read_text()), *map(json.loads, re.findall(r"```json\n(.*?)```", PAGE.read_text(), re.S))]
        good.append(json.loads(drawings.write(self.read(good[1]), "netlist", self.dir)[0][0].read_text()))
        part = lambda **c: dict(MATCH, parts=[dict(MATCH["parts"][1], **c)])
        line = lambda **v: part(kind="ideal-line", nets=["a", "b"], values=v)
        bad = [line(Z=50), line(Z=50, E=1, F=1e9, K=2), line(Z=50, L=-1, K=2), part(kind="microstrip", values={"W": 1e-3, "L": 1e-3}), part(kind="dc-voltage", values={}), dict(MATCH, needs=["noise"]), dict(MATCH, rfnet=2), part(kind="cap"), part(values={"X": 1}), part(values={}), part(nets=["in"]), dict(MATCH, parts=[])]
        for d in good:
            self.read(d)
        for d in bad:
            with self.assertRaises(Refused):
                self.read(d)
        code = "import json,sys,jsonschema; s,*d=json.load(sys.stdin); jsonschema.Draft202012Validator.check_schema(s); print([jsonschema.Draft202012Validator(s).is_valid(x) for x in d])"
        r = subprocess.run([python, "-c", code], input=json.dumps([netlist.schema(), *good, *bad]), capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), str([True] * len(good) + [False] * len(bad)), r.stderr)

    def test_what_is_wrong_is_said_with_the_name_of_the_part(self):
        def bad(**change):
            d = copy.deepcopy(MATCH)
            d["parts"][1].update(change)
            return d
        for d, why in ((bad(kind="cap"), "C1: kind .cap. is not known"), (bad(values={"C": "1p"}), "C1.C = .1p. must be a number"), (bad(values={}), "C1: a C has the values C, not none"), (bad(nets=["in"]), "C1: a C has 2 nets, not 1"),
                       (bad(name="P1"), "is there twice"), (bad(name="+a"), "must begin with a letter"), (bad(formulas={"C": "2e-12"}), "the formula 2e-12 gives 2e-12"), (bad(value=3), 'C1 has the entry "value".*Is values meant'), (bad(values={"C": float("nan")}), "must be a number"),
                       (dict(MATCH, rfnet=2), "rfnet"), (dict(MATCH, band=[3e9, 1e9]), "band is"), (dict(MATCH, parts=[]), "at least one part"), ("{", "cannot be read"), ("[]", "rfnet"),
                       (dict(MATCH, parts=[P1, {"name": "T1", "kind": "via", "nets": ["in"], "values": {"D": 3e-4}}]), "need a .board"), (dict(MATCH, names={"a": "b", "b": "a"}), "names: a, b cannot"), (dict(MATCH, names={"W": 1, "w": 2}), "differ only in upper"),
                       (dict(MATCH, parts=[P1, {"name": "T1", "kind": "ideal-line", "nets": ["in", "x"], "values": {"Z": 50, "E": -5, "F": 1e9}}]), "T1: its E must be 0 or more"),
                       (dict(MATCH, drawing={"parts": {}}), "drawing: P1 needs at"), (dict(MATCH, names={"a.b": 1}), "a.b. must be letters"), (dict(MATCH, names={"w": {"value": 1}}), "names.w = .*must be a number"),
                       (dict(MATCH, names={"w": None}), "names.w = null"), (bad(nets="ab"), "C1: nets must be a list"), (bad(nets=5), "C1: nets must be a list"), (bad(nets=["in", None]), "C1: a net must be"), (bad(nets=["in", True]), "C1: a net must be"),
                       (bad(nets=["in", 1.5]), "C1: a net must be"), (bad(kind=["C"]), "C1: kind"), (bad(name=5), "part 2: its name must be a text"), (bad(square="false"), "C1: square must be true or false"), (dict(MATCH, parts=5), "at least one part"),
                       (dict(MATCH, parts=[5]), "part 1 must be an object"), (bad(values={"C": 10 ** 400}), "not built as"), (bad(kind="placeholder", values={}, pins=5), "not built as"), (dict(MATCH, parts=[P1, {"name": "V1", "kind": "dc-voltage", "nets": ["in", "0"]}]), "V1: a dc-voltage has the values V, not none"),
                       (dict(MATCH, parts=[P1, {"name": "I1", "kind": "dc-current", "nets": ["in", "0"]}]), "I1: a dc-current has the values I"), ('{"rfnet": 1, "rfnet": 1}', "the entry .rfnet. twice"),
                       (dict(MATCH, parts=[P1, {"name": "U1", "kind": "placeholder", "nets": ["in", "0"], "pins": ["a"]}]), "U1: it has 2 nets, but 1 names of pins")):
            with self.subTest(why), self.assertRaisesRegex(Refused, why):
                self.read(d)

    @unittest.skipUnless(PAGE.exists(), "without the documents")
    def test_the_examples_and_the_list_of_the_page_are_right(self):
        text = PAGE.read_text()
        examples = re.findall(r"```json\n(.*?)```", text, re.S)
        self.assertTrue(examples)
        for t in examples:
            self.assertTrue([p for p in self.read(t).parts if isinstance(p, Element)])
        section = lambda title: re.search(r"^## %s\n(.*?)(?=^## |\Z)" % re.escape(title), text, re.M | re.S)[1]
        rows = lambda title: [[c.strip() for c in l.strip("|").split(" | ")] for l in section(title).splitlines() if l.startswith("| `")]
        marked = lambda cell: re.findall(r"`([^`]+)`", cell)
        self.assertEqual({r[0].strip("`") for r in rows("The file")}, netlist.TOP)
        self.assertEqual({w for r in rows("A part") for w in marked(r[0])}, netlist.PART)
        table = {r[0].strip("`"): r for r in rows("All kinds of parts")}
        self.assertEqual(set(table), set(netlist.KINDS))
        for kind, (_, nets, values) in table.items():
            count, need, can = netlist.must(kind)
            words = {"one": 1, "two": 2, "any number": None}
            self.assertEqual(next((n for w, n in words.items() if nets.startswith(w)), nets.count(",") + 1), count, kind)
            if netlist.KINDS[kind] not in devices.ACTIVE[:5]:
                self.assertEqual(set(marked(values)) - {'"number"', '"square"', '"common_edge"'}, set(can), kind)
        block = re.search(r"```text\n(.*?)```", section("Diodes and transistors"), re.S)[1]
        for kinds, body in re.findall(r"^(\w[\w, -]*):(.*?)(?=^\w|\Z)", block, re.M | re.S):
            for kind in kinds.split(", "):
                self.assertEqual({k: float(v) for k, v in re.findall(r"(\w+)=(\S+)", body)}, devices.USUAL[netlist.KINDS[kind]], kind)
        drawn = {}
        for cells in rows("Drawing"):
            for kind in marked(cells[0]):
                drawn[kind] = [tuple(map(float, q)) for q in re.findall(r"\((-?\d+), (-?\d+)\)", cells[1])]
        self.assertEqual(set(drawn), set(netlist.KINDS) - {"port", "placeholder"})
        for kind, pins in drawn.items():
            places, (x, y) = SHAPE[netlist.KINDS[kind]]
            self.assertEqual(pins, [(round(a - x), round(b - y)) for a, b in places], kind)

    @unittest.skipUnless(PAGE.exists(), "without the documents")
    def test_the_programs_on_the_page_work(self):
        write, read = re.findall(r"```python\n(.*?)```", PAGE.read_text(encoding="utf-8"), re.S)
        subprocess.run([sys.executable, "-c", write], cwd=self.dir, check=True)
        s, notes = table.read(self.dir / "lowpass.rfnet", {}, ("schematic",))[0]
        self.assertEqual((notes, [p.name for p in s.parts if p.kind in "RLC"]), ([], ["C1", "L1", "C2"]))
        self.everywhere(s)
        there = {}
        exec(read, there)
        for f in (self.dir / "lowpass.rfnet", drawings.write(s, "netlist", self.dir)[0][0]):      # one of the page, one of ours
            parts, nets = there["read"](f)
            self.assertEqual({k: sorted(v) for k, v in nets.items()}, {"in": [("C1", 1), ("L1", 1), ("P1", 1)], "out": [("C2", 1), ("L1", 2), ("P2", 1)], "ground": [("C1", 2), ("C2", 2)]})

    def test_a_step(self):
        line = lambda n, a, b, w: {"name": n, "kind": "microstrip", "nets": [a, b], "values": {"W": w, "L": 5e-3}}
        step = {"name": "S1", "kind": "step", "nets": ["a", "b"], "common_edge": True}
        d = {"rfnet": 1, "band": [1e9, 3e9], "board": {"dielectrics": [{"height": 5e-4, "er": 3.5}]}, "parts": [P1, line("TL1", "in", "a", 2e-3), step, line("TL2", "b", "out", 1e-3), P2]}
        s = self.read(d)
        self.assertEqual([round(v[3], 9) for v in next(p for p in s.parts if p.kind == "MST").sizes.values()], [2, 1])      # from its neighbours
        self.everywhere(s)
        again = self.read(drawings.write(s, "netlist", self.dir)[0][0].read_text())
        self.assertEqual([p.common_edge for p in again.parts if p.kind == "MST"], [True])
        self.assertIn("share an edge", " ".join(m.text for m in drawings.write(again, "qucs", self.dir)[1]))
        d["parts"][3] = dict(P1, name="P9", number=3, nets=["b"])
        with self.assertRaisesRegex(Refused, "S1: its W2 is not given"):
            self.read(d)

    def test_entries_of_others_and_numbers_as_nets(self):
        d = copy.deepcopy(MATCH)
        d.update(x_name="mine", x_part=[1])
        d["parts"][1].update(x_kind=3, nets=[1.0, 0.0])
        d["parts"][0]["nets"], d["parts"][2]["nets"] = [1], ["mid", "1"]
        s = self.read(d)
        self.assertEqual((s.notes, {p.name: p.nets for p in s.parts}["C1"]), ([], ["1", "ground"]))
        self.assertFalse([k for k in netlist.TOP | netlist.PART | set(netlist.KINDS) if k.startswith(netlist.OWN)])

    def test_the_defaults_of_version_1_never_change(self):
        said = json.loads((ROOT / "tests" / "samples" / "rfnet-1-defaults.json").read_text())
        for kind, values in said["kinds"].items():
            count, need, _ = netlist.must(kind)
            s = self.read(dict(MATCH, parts=[P1, {"name": "X1", "kind": kind, "nets": ["in", "a", "b", "0"][:count], **({"values": dict.fromkeys(need, 1)} if need else {})}]))
            got = {k: v for k, (_, v) in next(p for p in s.parts if p.name == "X1").device.items() if k not in need}
            self.assertEqual({k: got[k] for k in values}, values, kind)     # a later one may be there too
        d = {"rfnet": 1, "board": {"dielectrics": [{"height": 1e-3, "er": 2}]}, "parts": [P1, {"name": "V1", "kind": "via", "nets": ["in"], "values": {"D": 3e-4}}]}
        b = self.read(d).board
        self.assertEqual((round(b.copper / 1e3, 12), b.rough, b.under), (said["board"]["copper"], said["board"]["roughness"], [(1, 2, said["board"]["tand"])]))
        self.assertEqual([1e9 * v for v in self.read(d).band], said["band"])

    def test_the_transformer_is_the_one_of_the_page(self):
        if not shutil.which("qucsator_rf"):
            self.skipTest("no qucsator_rf")
        s = self.read(dict(MATCH, parts=[P1, {"name": "T1", "kind": "transformer", "nets": ["in", "out", "0", "0"], "values": {"N": 2}}, P2]))
        r = main.qucs_model(drawings.write(s, "qucs", self.dir)[0][0], self.dir, 2)
        self.assertAlmostEqual(r["s"][0, 1, 0], 2 * 2 / (2 * 2 + 1), 6)      # above 0: the same polarity
        self.assertAlmostEqual(r["s"][0, 0, 0], (4 - 1) / (4 + 1), 6)

    def test_a_file_from_windows_and_plain_numbers(self):
        f = self.dir / "w.rfnet"
        f.write_text(json.dumps(MATCH), encoding="utf-8-sig")
        s = netlist.read(f)
        self.assertEqual(s.name, "match")
        d = json.loads(drawings.write(self.read(dict(MATCH, parts=[P1, {"name": "D1", "kind": "diode", "nets": ["in", "0"]}])), "netlist", self.dir)[0][0].read_text())
        self.assertFalse([p for p in d["parts"] if "formulas" in p])

    def test_the_command_says_by_its_exit_status_if_it_worked(self):
        f, out = self.dir / "m.rfnet", self.dir / "o"
        for d, status in ((MATCH, 0), (dict(MATCH, band=[2, 1]), None)):
            f.write_text(json.dumps(d))
            r = subprocess.run([sys.executable, str(ROOT / "core" / "main.py"), "convert", str(f), "--to", "ltspice,kicad-sch", "--out", str(out)], capture_output=True, text=True)
            self.assertEqual(r.returncode == 0, status == 0, r.stdout + r.stderr)
        self.assertTrue((out / "m" / "ltspice" / "match.asc").exists() or list(out.rglob("*.asc")))


if __name__ == "__main__":
    unittest.main()
