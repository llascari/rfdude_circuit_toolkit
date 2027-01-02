"""The solved copper as one block in a sheet of Qucs-S and circuitRF, with its parts."""
import shutil
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from needs import KICAD
import numpy as np
import skrf
from shapely.geometry import MultiPolygon, box

import block_sheet as sheet
import main
import part_values as pv
from test_part_values import BOARD, part, series, write

F = np.linspace(1e9, 3e9, 5)


def board(ports, parts, vias=(), copper=None):
    """A prepared board as far as the sheets look at it."""
    return types.SimpleNamespace(ports=[dict(name="P%d" % (i + 1), x=x, y=y) for i, (x, y) in enumerate(ports)], vias=[dict(x=x, y=y, drill=0.3) for x, y in vias],
                                 copper=copper or MultiPolygon([box(0, 0, 1, 1)]), model=dict(lumped_elements=parts))


def metal(n, seed=3):
    """S of a passive, reciprocal thing with n ports that changes with the frequency."""
    r = np.random.default_rng(seed)
    a, b = (x + x.T for x in r.normal(size=(2, n, n)))
    loss = a @ a.T * 2 + 5 * np.eye(n)
    z = np.array([loss + 1j * 20 * b * f / 1e9 for f in F])
    one = np.eye(n)
    return skrf.Network(f=F, s=np.array([np.linalg.solve(x / 50 + one, x / 50 - one) for x in z]), z0=50, f_unit="hz")


class DirectCurrent(unittest.TestCase):
    def test_what_touches_what(self):
        line, far = box(0, 0, 10, 1), box(12, 0, 20, 1)
        through = board([(0, 0.5), (10, 0.5)], [], copper=MultiPolygon([line]))
        np.testing.assert_allclose(sheet.at_dc(through), [[0, 1], [1, 0]], atol=1e-12)
        np.testing.assert_allclose(sheet.at_dc(board([(0, 0.5), (20, 0.5)], [], copper=MultiPolygon([line, far]))), np.eye(2), atol=1e-12)      # a gap: open
        np.testing.assert_allclose(sheet.at_dc(board([(0, 0.5), (10, 0.5)], [], [(5, 0.5)], MultiPolygon([line]))), -np.eye(2), atol=1e-12)       # a via: short
        e = part("R1", "R", 50.0)
        e["pads"] = [[9.5, 0.5], [12.5, 0.5]]
        s = sheet.at_dc(board([(0, 0.5), (20, 0.5)], [e], copper=MultiPolygon([line, far])))
        for g, want in ((1, [[1, 0], [0, 1]]), (-1, [[0, 1], [1, 0]]), (0, [[1 / 3, 2 / 3], [2 / 3, 1 / 3]])):              # the part is open, short, 50 ohm in series
            np.testing.assert_allclose(pv.join(s[None], [np.array([g])])[0], want, atol=1e-9)


@KICAD
class Sheets(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)

    def made(self, ports, parts, seed=3):
        d = board([(0, 0)] * ports, parts)
        net = metal(ports + len(parts), seed)
        with mock.patch.object(sheet, "normal", return_value=({}, [])):
            files, _ = sheet.write(d, "my-filter 1", net, self.dir / ("b%d_%d" % (ports, len(parts))))
        return files, sheet.check(files, net, d)

    def test_both_programs_calculate_what_rfsolve_does(self):
        """Every number of ports has its own places for the pins, so every one is tried."""
        kinds = [part("C1", "C", 1.5e-12), part("L1", "L", 2.7e-9), part("R1", "R", 33.0), part("R2", "R", 0.0), part("L2", "L", 10e-9), part("C2", "C", 0.3e-12), part("R-3", "R", 4700.0), part("C10", "C", 100e-12),
                 part("D1", None, None), part("L9", "L", 1e-9)]
        here = [p for p, x in (("qucs", "qucsator_rf"), ("circuitrf", "circuitrf")) if shutil.which(x) and (p != "qucs" or shutil.which("qucs-s"))]
        if not here:
            self.skipTest("needs Qucs-S or circuitRF")
        for ports, n in ((1, 1), (2, 1), (1, 3), (2, 3), (2, 4), (3, 4), (2, 6), (2, 7), (2, 10)):
            with self.subTest(ports=ports, parts=n):
                _, got = self.made(ports, [dict(e) for e in kinds[:n]])
                self.assertEqual(sorted(got), sorted(here))
                self.assertLess(max(got.values()), 2e-5, got)                   # linear, no unit

    def test_a_part_from_a_file_is_a_block_of_its_own_with_a_row_at_0_hz(self):
        e = dict(part("C1", "C", 2e-12), file=pv.touchstone(write(self.dir / "m.s2p", series(0.2, 0.3e-9, 2e-12), f=np.linspace(0.5e9, 5e9, 91)), "C1"))
        files, got = self.made(2, [e])
        self.assertTrue(all(v < 2e-4 for v in got.values()), got)               # each program draws its own line between the frequencies of the file
        text = [l for l in files["qucs"].with_name("C1.s1p").read_text().splitlines() if l[0] not in "!#"]
        self.assertEqual(text[0].split(), ["0", "1", "0"])
        self.assertIn('"C1.s1p"', files["qucs"].read_text())

    def test_the_file_of_the_copper_reads_back_and_says_what_is_not_from_the_solver(self):
        for n in (2, 3, 5, 9):
            net, f = metal(n), self.dir / ("x.s%dp" % n)
            sheet.touchstone(f, net.f, net.s, ["hello"])
            np.testing.assert_allclose(skrf.Network(str(f)).s, net.s, atol=1e-10, err_msg=str(n))
        files, _ = self.made(2, [part("C1", "C", 1e-12)])
        text = files["qucs"].with_name("copper.s3p").read_text()
        self.assertIn("0 Hz is not from the solver", text)
        self.assertIn("3 = C1", text)

    def test_a_later_run_renews_the_copper_and_leaves_the_work_of_a_person(self):
        out = self.dir / "r"
        out.mkdir()
        d, said = board([(0, 0)] * 2, [part("C1", "C", 1e-12)]), []
        run = lambda d, seed, wanted: (metal(3, seed).write_touchstone("copper", dir=str(out)), sheet.after_run(d, out, "f", wanted, said.append))
        with mock.patch.object(sheet, "normal", return_value=({}, [])), mock.patch.object(sheet, "check", return_value={}):
            run(d, 1, False)
            self.assertFalse((out / "block").exists())                          # nobody asked
            run(d, 1, True)
            work = out / "block/f_block.sch"
            work.write_text(work.read_text() + "tuned by hand\n")
            before = {p: p.read_text() for p in (out / "block").rglob("*") if p.is_file()}
            for wanted in (False, True):
                run(board([(0, 0)] * 2, [part("C1", "C", 2e-12)]), 2 + wanted, wanted)
                now = {p: p.read_text() for p in (out / "block").rglob("*") if p.is_file()}
                self.assertEqual({p.name for p in before if before[p] != now[p]}, {"copper.s3p"})
                self.assertEqual(len([p for p in before if before[p] != now[p]]), 2)        # for both programs
                self.assertIn("C1 1 pF, here 2 pF", said[-1])
            before = now
            metal(4).write_touchstone("copper", dir=str(out))
            (out / "copper.s3p").unlink()
            sheet.after_run(board([(0, 0)] * 2, [part("C1", "C", 1e-12), part("L1", "L", 1e-9)]), out, "f", True, said.append)      # another board
            self.assertIn("left as it is", said[-1])
            self.assertEqual({p: p.read_text() for p in (out / "block").rglob("*") if p.is_file()}, before)
            (out / "block/block.json").unlink()                                 # a folder of somebody else
            sheet.after_run(d, out, "f", True, said.append)
            self.assertIn("was not made by this program", said[-1])

    def test_without_parts_it_says_why_there_is_no_sheet(self):
        said = []
        sheet.after_run(board([(0, 0)], []), self.dir, "f", True, said.append)
        self.assertIn("needs a board with parts", said[0])

    def test_a_board_gets_the_block_and_beside_it_the_schematic_with_circuit_models(self):
        d = main.read(BOARD, self.dir / "out", None)
        net = metal(5)
        files, told = sheet.write(d, "lp", net, self.dir / "block")
        self.assertEqual({k: f.relative_to(self.dir / "block").as_posix() for k, f in files.items()}, {
            "qucs": "lp_block.sch", "circuitrf": "circuitrf/lp_block/schematic/lp_block.csch", "qucs normal": "lp.sch", "circuitrf normal": "circuitrf/lp/schematic/lp.csch"})
        self.assertTrue(all(f.is_file() for f in files.values()))
        self.assertIn("MLIN", files["qucs normal"].read_text())
        self.assertTrue(any("a proposal" in t for t in told))
        self.assertRegex(files["qucs normal"].read_text(), r'<L L1 .*"8.2 nH"')       # not 8.2e-09
        self.assertIn('"8.2nH"', files["circuitrf normal"].read_text())
        self.assertIn("so ground is its second pad", files["circuitrf"].read_text())
        pv.put(d.model, ["C1=open", "L1=short"])                               # also with these it is a whole circuit
        files, told = sheet.write(d, "lp", net, self.dir / "block2")
        self.assertIn("qucs normal", files, told)


if __name__ == "__main__":
    unittest.main()
