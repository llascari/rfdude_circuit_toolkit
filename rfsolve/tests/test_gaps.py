"""Copper that should touch and does not: what is found, what is closed, and what is left alone."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from shapely.geometry import box
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import main  # noqa: E402
from formats import gaps, kicad  # noqa: E402

# a board as somebody draws it in KiCad: P1 - track - gap - R1 - track - P2, each piece with its net
BOARD = """
import sys, pcbnew
sys.path.insert(0, sys.argv[1])
import kicad_parts as k
out, split, one_net = sys.argv[2], float(sys.argv[3]), sys.argv[4] == "1"
b = pcbnew.NewBoard(out)
nets = {n: pcbnew.NETINFO_ITEM(b, n) for n in ("GND", "A", "B")}
for n in nets.values():
    b.Add(n)
net = lambda n: nets["A" if one_net else n]
def track(x0, x1, y, n):
    t = pcbnew.PCB_TRACK(b)
    t.SetStart(k.at(x0, y)), t.SetEnd(k.at(x1, y)), t.SetWidth(pcbnew.FromMM(1.0)), t.SetLayer(pcbnew.F_Cu), t.SetNetCode(net(n).GetNetCode())
    b.Add(t)
k.port(b, 1, 5, 10, 0.5, net("A")), k.port(b, 2, 25, 10, 0.5, net("B"))
track(5, 9, 10, "A"), track(10 + split, 14, 10, "A"), track(16, 25, 10, "B")
k.part(b, "R1", 50, "0603", [(14.2, 10, 0.8, 0.9, net("A")), (15.8, 10, 0.8, 0.9, net("B"))])
k.outline_and_ground(b, 0, 0, 30, 20, nets["GND"])
pcbnew.SaveBoard(out, b)
k.write_stackup(out, [(0.5, 3.66, 0.0037)], 0.035)
"""


def pad(ref, number, shape, net="", port=False):
    return dict(ref=ref, number=number, net=net, shape=shape, port=port)


class Gaps(unittest.TestCase):
    LINE, PAD1, PAD2 = box(0, 0, 10, 1), box(10.03, 0.1, 10.5, 0.9), box(11, 0.1, 11.5, 0.9)
    TAIL = box(11.4, 0, 20, 1)

    def find(self, copper, pads, limit=0.0, nets=None, vias=()):
        return gaps.find(unary_union(copper), pads, nets or {}, vias, limit)

    def test_a_pad_without_a_line_is_found_and_closed_up_to_the_limit(self):
        pads = [pad("L1", "1", self.PAD1), pad("L1", "2", self.PAD2)]
        all_ = [self.LINE, self.PAD1, self.PAD2, self.TAIL]
        open_, closed, added = self.find(all_, pads)
        self.assertEqual((len(open_), closed, added), (1, [], []))
        self.assertIn("L1 pad 1 and the nearest copper, 0.03 mm apart", open_[0])
        self.assertEqual(len(self.find(all_, pads, 0.02)[0]), 1)
        open_, closed, added = self.find(all_, pads, 0.05)
        self.assertEqual((open_, len(closed)), ([], 1))
        self.assertAlmostEqual(sum(a.area for a in added), 0.03 * 0.8, delta=0.002)      # as wide as the pad, as long as the gap

    def test_never_across_the_part_itself(self):
        open_, _, added = self.find([self.PAD1, self.PAD2, self.TAIL], [pad("L1", "1", self.PAD1), pad("L1", "2", self.PAD2)], 1.0)
        self.assertEqual((open_, added), (["L1 pad 1 touches no copper"], []))

    def test_the_resistor_of_a_divider_has_both_ends_on_one_piece(self):
        ring = unary_union([self.LINE, box(0, 0, 1, 5), box(0, 4, 20, 5), box(19, 0, 20, 5), self.TAIL])
        pads = [pad("R1", "1", self.PAD1), pad("R1", "2", self.PAD2)]
        open_, _, _ = self.find([ring, self.PAD1, self.PAD2], pads)
        self.assertEqual((len(open_), "0.03 mm apart" in open_[0]), (1, True))
        open_, closed, added = self.find([ring, self.PAD1, self.PAD2], pads, 0.05)
        self.assertEqual((open_, len(closed)), ([], 1))
        self.assertAlmostEqual(sum(a.area for a in added), 0.03 * 0.8, delta=0.002)
        self.assertEqual(self.find([ring, self.PAD1, self.PAD2], pads, 5)[1], closed)      # a large limit does not bridge the part

    def test_lines_without_nets_are_left_alone(self):
        self.assertEqual(self.find([self.LINE, box(0, 1.02, 10, 2)], [pad("P1", "1", box(0, 0.3, 0.4, 0.7), port=True)], 0.05), ([], [], []))

    def test_a_tiny_gap_at_the_end_of_a_line_is_suspicious(self):
        end = lambda g: [self.LINE, box(10 + g, 0, 20, 1)]
        look = lambda copper, h=0.5, nets=None: gaps.suspicious(unary_union(copper), [], nets or {}, h)
        self.assertRegex(look(end(0.02))[0], r"^only 0.02 mm between two lines at \(10.000, .*over a width of 1 mm")
        for name, copper in dict(wide=end(0.07), coupled=[self.LINE, box(0, 1.02, 10, 2)], corners=[self.LINE, box(10.02, 1.02, 20, 2)], one=[self.LINE]).items():
            self.assertEqual(look(copper), [], name)
        self.assertEqual(look(end(0.03), 0.1), [])                          # a thin board has narrower gaps on purpose
        self.assertEqual(look(end(0.02), 0.5, {"a": [(5, 0.5)], "b": [(15, 0.5)]}), [])

    def test_two_lines_near_a_pad_are_not_guessed(self):
        open_, _, added = self.find([self.LINE, self.PAD1, box(10.1, 0.93, 10.4, 5)], [pad("C1", "1", self.PAD1)], 0.05)
        self.assertEqual(added, [])
        self.assertIn("more than one line", open_[0])

    def test_never_to_another_net(self):
        nets = {"a": [(5, 0.5)], "b": [(10.2, 0.5), (15, 0.5)]}
        open_, _, added = self.find([self.LINE, self.PAD1, box(14, 0, 20, 1)], [pad("C1", "1", self.PAD1, "b")], 0.05, nets)
        self.assertEqual((len(open_), added), (1, []))
        self.assertIn("3.5 mm apart", open_[0])

    def test_a_via_in_a_pad_and_a_loose_port(self):
        self.assertEqual(self.find([self.PAD1], [pad("C1", "1", self.PAD1)], vias=[(10.2, 0.5)])[0], [])
        self.assertIn("port P1", self.find([self.LINE, self.PAD1], [pad("P1", "1", self.PAD1, port=True)])[0][0])

    @unittest.skipIf(kicad.missing(True), "KiCad is not here")
    def test_a_board_with_nets(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "make.py").write_text(BOARD)

            def board(split, one_net=False):
                p = subprocess.run(["/usr/bin/python3", str(t / "make.py"), str(ROOT / "core"), str(t / "b.kicad_pcb"), str(split), str(int(one_net))], capture_output=True, text=True)
                self.assertEqual(p.returncode, 0, p.stderr)
                return t / "b.kicad_pcb"
            read = lambda f, **k: main.read(f, t / "out", None, **k).model
            self.assertNotIn("gaps", read(board(-1)))                       # the round ends of the tracks overlap
            m = read(board(0.04))                                           # round ends, 0.04 mm apart
            self.assertRegex(m["gaps"][0], r"^two pieces of the net A, 0.04\d* mm apart at \(9.5\d*, (9.9|10.0)\d*\)")
            self.assertNotIn("touch", m)
            self.assertEqual(len(m["gaps"]), 1)
            d = main.read(board(0.04), t / "out", None, close=0.05)
            self.assertEqual((len(d.copper.geoms), "gaps" in d.model), (2, False))
            m = read(board(0.04, True))                                     # all on one net: it says nothing
            self.assertNotIn("gaps", m)
            self.assertEqual(len(m["near"]), 1)
            main.gaps.stop(main.read(t / "b.kicad_pcb", t / "out", None), False)      # only a warning


if __name__ == "__main__":
    unittest.main()
