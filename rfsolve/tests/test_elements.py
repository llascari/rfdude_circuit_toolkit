"""rfsolve elements: made shapes with known elements, turned and mirrored, and the examples."""
import contextlib
import io
import re
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
from shapely.affinity import rotate, scale  # noqa: E402
from shapely.geometry import Point, Polygon, box  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

import elements  # noqa: E402
import test_native_sonnet  # noqa: E402
from formats import kicad, table  # noqa: E402

CIRCUITS = ROOT.parent / "circuits"
H = 0.5


class Elements(unittest.TestCase):
    def kinds(self, *copper, ports=(), vias=()):
        """The same answer for the shape as drawn, turned by 90 degrees and mirrored."""
        g, answers = unary_union([Polygon(c) if isinstance(c, list) else c if hasattr(c, "area") else box(*c) for c in copper]), []
        for move in (lambda s: s, lambda s: rotate(s, 90, (0, 0)), lambda s: scale(s, -1, 1, origin=(0, 0))):
            at = lambda p: move(Point(*p[:2])).coords[0]
            pieces = elements.find(move(g), [at(p) for p in ports], [(*at(v), v[2]) for v in vias], H)
            answers.append((dict(Counter(p.kind for p in pieces)), sorted(p.text for p in pieces if p.kind != "line")))
        self.assertEqual(answers[0], answers[1])
        self.assertEqual(answers[0], answers[2])
        self.assertAlmostEqual(elements.share(pieces) + sum(p.shape.area for p in pieces if p.kind == "other") / g.area, 1, 1)
        return answers[0]

    def test_each_joint(self):
        two = [(0, .5), (20, .5)]
        line = (0, 0, 20, 1)
        for copper, ports, vias, expected in (
                ([line], two, [], {"line": 1}),
                ([line], two[:1], [], {"line": 1, "open": 1}),
                ([line, (9, 0, 10, 8)], two, [], {"line": 3, "tee": 1, "open": 1}),
                ([line, (9, -7, 10, 8)], two, [], {"line": 4, "cross": 1, "open": 2}),
                ([line, (19, 0, 20, 12)], [(0, .5), (19.5, 12)], [], {"line": 2, "bend": 1}),
                ([line, (9, 0, 10, 8)], two, [(9.5, 8, 0.3)], {"line": 3, "tee": 1, "via": 1}),
                ([(0, 0, 10, 1), [(10, 0), (13, -1), (13, 2), (10, 1)], (13, -1, 20, 2)], two, [], {"line": 2, "taper": 1}),
                ([(0, 0, 10, 1), (11, 0, 21, 1)], [(0, .5), (21, .5)], [], {"line": 2, "open": 2, "gap": 1}),
                ([(0, 0, 10, 1), (5, 1.3, 15, 2.3)], [(0, .5), (15, 1.8)], [], {"line": 2, "open": 2, "coupled": 1}),
                ([(0, 0, 10, 1), (0, 1.3, 10, 2.3), (0, 2.6, 10, 3.6)], [(0, .5), (0, 1.8), (0, 3.1), (10, .5), (10, 1.8), (10, 3.1)], [], {"line": 3, "many": 2}),
                ([line, (9, 1.3, 10, 8)], two, [], {"line": 2, "open": 2, "near": 1}),
                ([line, Point(10, 0).buffer(4)], two, [], None)):
            with self.subTest(expected):
                pad = [Point(x, y).buffer((d + 0.3) / 2) for x, y, d in vias]
                found, _ = self.kinds(*copper, *pad, ports=ports, vias=vias)
                if expected:
                    self.assertEqual(found, expected)
                else:
                    self.assertIn("other", found)

    def test_steps_say_if_they_are_centred(self):
        for low, says in ((-1, "centred"), (0, "with a common edge"), (-0.5, "0.5 mm off centre")):
            with self.subTest(low):
                found, texts = self.kinds((0, 0, 10, 1), (10, low, 20, low + 3), ports=[(0, .5), (20, low + 1.5)])
                self.assertEqual((found, texts), ({"line": 2, "step": 1}, ["1 to 3 mm, " + says]))

    def test_a_mitred_bend_is_one_and_a_square_one_too(self):
        cut = [(0, 0), (8.9, 0), (10, 1.1), (10, 12), (8.9, 12), (8.9, 1.1), (0, 1.1)]
        self.assertEqual(self.kinds(cut, ports=[(0, .55), (9.45, 12)]), ({"line": 2, "bend": 1}, ["mitred"]))
        self.assertEqual(self.kinds((0, 0, 10, 1.1), (8.9, 0, 10, 12), ports=[(0, .55), (9.45, 12)]), ({"line": 2, "bend": 1}, ["square"]))

    @unittest.skipIf(kicad.missing(True), "KiCad is not here")
    def test_the_examples(self):
        for name, expected in (("open-stub", {"line": 3, "tee": 1, "open": 1}), ("coupled-line-filter", {"line": 9, "step": 4, "open": 8, "coupled": 4}),
                               ("diplexer-kband", {"line": 17, "bend": 2, "tee": 5, "taper": 4, "open": 12, "gap": 1, "coupled": 6}), ("shorted-stubs", {"line": 5, "tee": 2, "via": 2})):
            with self.subTest(name):
                (l, _), = table.read(CIRCUITS / name)
                found = elements.find(l.top.copper, [(p.x, p.y) for p in l.ports], [(v.x, v.y, v.drill) for v in l.vias], l.height)
                self.assertEqual(Counter(p.kind for p in found), expected)

    def test_a_plate_and_a_short_line_are_named(self):
        f = lambda *b, ports: elements.text("x", elements.find(unary_union([box(*c) for c in b]), ports, [], H), H)
        self.assertIn("1 line is wide and short: a plate", f((0, 0, 10, 1), (10, -4, 16, 5), (16, 0, 26, 1), ports=[(0, .5), (26, .5)]))
        self.assertIn("1 line between two joints is shorter than the board height", f((0, 0, 20, 1), (9, 0, 9.5, 8), (9.9, 0, 10.4, 8), ports=[(0, .5), (20, .5)]))

    def test_two_lines_at_one_edge_of_a_wide_one_are_named(self):
        f = lambda *b: elements.text("x", elements.find(unary_union([box(*c) for c in b]), [(.25, 9), (2.25, 9)], [], H), H)
        two = f((0, -10, 2.5, 0), (0, 0, .5, 9), (2, 0, 2.5, 9))                  # `convert` leaves a box there, so this must not say "all of it"
        self.assertIn("At (1.250, 0.000) mm several lines end at one edge", two)
        self.assertIn("can calculate the rest", two)
        self.assertNotIn("several lines end", elements.text("x", elements.find(unary_union([box(0, 0, 10, 1), box(10, 0, 20, 3)]), [(0, .5), (20, 1.5)], [], H), H))

    def test_the_command_writes_words_and_a_picture(self):
        with tempfile.TemporaryDirectory() as t, contextlib.redirect_stdout(io.StringIO()) as said:
            self.assertEqual(elements.run([test_native_sonnet.folded(Path(t) / "sonnet.sonx")], {}, Path(t)), 0)
            self.assertEqual(elements.run([CIRCUITS / "coupled-line-filter/native/genesys.wsg"], {}, Path(t)), 1)      # a schematic only
            self.assertTrue((Path(t) / "sonnet_elements.png").read_bytes().startswith(b"\x89PNG"))
        for w in ("100.0 % of the copper", "2 bends, 2 tees", "1. three or more coupled lines at", "Leave the 2 numbered places", "it has no layout"):
            self.assertIn(w, said.getvalue())


class Glossary(unittest.TestCase):
    def test_every_format_is_in_the_list(self):
        rows = [l for l in (ROOT.parent / "GLOSSARY.md").read_text(encoding="utf-8").splitlines() if l.startswith("| **")]
        for key, f in table.FORMATS.items():
            with self.subTest(key):
                row = next((r for r in rows if "| `%s` |" % key in r), "")
                self.assertTrue(row)
                for end in re.findall(r"\.[a-z_]+", f.files.replace("circuit.toml", "")):
                    self.assertIn("`%s`" % end, row)


if __name__ == "__main__":
    unittest.main()
