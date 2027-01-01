"""A layout as a FreeCAD model with named sizes. The formulas are worked out here too, so most of this needs no FreeCAD."""
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import freecad as program  # noqa: E402
import readback  # noqa: E402
from needs import KICAD  # noqa: E402
from formats import freecad, table  # noqa: E402
from formats.records import Dielectric, Layout, Port, Refused, Signal, Via  # noqa: E402
from shapely.geometry import Polygon, box  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

CIRCUITS = ROOT.parent / "circuits"


def layout(name):
    return next(l for l, _ in table.read(CIRCUITS / name) if isinstance(l, Layout))


def built(plan, **changes):
    """(copper, {point: (x, y)}) as FreeCAD would build them."""
    sizes, formulas, known = {n: changes.get(n, v) for n, v, _ in plan["sizes"]}, dict(plan["places"]), {}

    def value(f):
        f = re.sub(r"Sizes\.(\w+)", lambda m: "(%r)" % sizes[m[1]], f.replace(" mm", ""))
        return eval(re.sub(r"Places\.(\w+)", lambda m: "(%r)" % place(m[1]), f), {"__builtins__": {}})

    def place(n):
        if n not in known:
            known[n] = value(formulas[n])
        return known[n]
    shapes = []
    for _, x, y, w, h in plan["boxes"]:
        x, y = value(x), value(y)
        shapes.append(box(x, y, x + value(w), y + value(h)))
    for _, rings, x, y in plan["shapes"]:
        x, y = value(x), value(y)
        moved = [[(a + x, b + y) for a, b in r] for r in rings]
        shapes.append(Polygon(moved[0], moved[1:]))
    return unary_union([s.buffer(1e-6, join_style="mitre") for s in shapes]), {n: (value(x), value(y)) for n, x, y, _ in plan["points"]}


class Plan(unittest.TestCase):
    @KICAD
    def test_the_copper_is_that_of_the_board(self):
        for name in ("open-stub", "branch-line", "coupled-line-filter", "shorted-stubs", "lowpass-gds", "diplexer-kband", "patch-inset"):
            with self.subTest(name):
                l = layout(name)
                copper, points = built(freecad.plan(l)[0])
                self.assertTrue(copper.symmetric_difference(l.top.copper).buffer(-0.001).is_empty)
                for i, p in enumerate(l.ports):
                    self.assertAlmostEqual(points["P%d" % (i + 1)][0], p.x, 3)

    @KICAD
    def test_a_ring_stays_closed_whatever_changes(self):
        plan, _ = freecad.plan(layout("branch-line"))
        for n, v, _ in plan["sizes"]:
            with self.subTest(n):
                copper, _ = built(plan, **{n: 1.1 * v})
                self.assertEqual((copper.geom_type, len(copper.interiors)), ("Polygon", 1))

    @KICAD
    def test_a_port_goes_with_its_line_and_equal_widths_have_one_name(self):
        l = layout("open-stub")
        plan, _ = freecad.plan(l)
        self.assertEqual([n for n, *_ in plan["sizes"] if n[0] == "w"], ["w1"])
        copper, points = built(plan, len2=dict((n, v) for n, v, _ in plan["sizes"])["len2"] + 5)
        self.assertAlmostEqual(points["P2"][0], l.ports[1].x + 5, 5)
        self.assertAlmostEqual(copper.bounds[2], l.top.copper.bounds[2] + 5, 5)

    def test_a_via_inside_a_line_adds_no_copper(self):
        """Its circle came out as a hole."""
        l = Layout("x", [Signal(box(0, 0, 10, 2), 0.035, [Dielectric(0.5, 4, 0)])], [Port(0, 1, 2)], [Via(9, 1, 0.3)])
        plan, _ = freecad.plan(l)
        self.assertEqual((plan["shapes"], plan["points"][-1][0]), ([], "V1"))

    def test_two_dielectrics_are_refused(self):
        l = Layout("x", [Signal(box(0, 0, 10, 1), 0.035, [Dielectric(0.2, 4, 0), Dielectric(0.3, 3, 0)])], [Port(0, .5, 1), Port(10, .5, 1)])
        with self.assertRaisesRegex(Refused, "2 dielectrics"):
            freecad.plan(l)

    @unittest.skipUnless(program.program(), "FreeCAD is not here")
    def test_freecad_builds_it_and_reads_it_again(self):
        l = layout("shorted-stubs")
        with tempfile.TemporaryDirectory() as t:
            (file,), said = table.write(l, "freecad", Path(t))
            d = readback.compare(l, readback.read("freecad", file, l), table.FORMATS["freecad"].holds)
        self.assertEqual(d.wrong, [])
        self.assertTrue({"ports", "vias", "stackup"} <= set(d.same))
        self.assertIn("len1=", " ".join(m.text for m in said))


if __name__ == "__main__":
    unittest.main()
