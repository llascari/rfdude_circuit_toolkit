"""The library of microstrip parts for LTspice, and LTspice as the program that calculates with it. How a schematic is written and read again is in test_schematics.py."""
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "core")]
import ltspice  # noqa: E402
import write_ltspice  # noqa: E402
from needs import SHELL  # noqa: E402
from formats import drawings  # noqa: E402

CIRCUITS = ROOT.parent / "circuits"


class Start(unittest.TestCase):
    @SHELL
    def test_a_run_that_got_no_window_is_repeated(self):
        """Wine ends without an error then, and LTspice has written nothing."""
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "bin").mkdir(), (t / "room/drive_c/users").mkdir(parents=True), (t / "room/ready").touch()
            fake = t / "bin/xvfb-run"
            fake.write_text('#!/bin/sh\necho run >> runs\n[ $(wc -l < runs) -ge "$NEEDED" ] && echo net > a.net || echo "err:winediag:nodrv_CreateWindow no driver" >&2\n')
            fake.chmod(0o755)
            for needed, runs in (("1", 1), ("2", 2), ("9", 3)):                 # it does not try for ever
                with self.subTest(needed), mock.patch.dict(os.environ, PATH="%s:%s" % (t / "bin", os.environ["PATH"]), NEEDED=needed), mock.patch.object(ltspice, "ROOM", t / "room"), \
                        mock.patch.object(ltspice, "program", lambda: "LTspice.exe"), mock.patch.object(ltspice.time, "sleep"):
                    self.assertEqual(ltspice.netlist(t / "a.asc"), "net\n" if runs < 3 else "")
                    self.assertEqual(len((t / "runs").read_text().splitlines()), runs)
                    (t / "runs").unlink(), (t / "a.net").unlink(missing_ok=True)


    @SHELL
    def test_the_first_run_is_not_in_the_folder_of_wine_itself(self):
        """LTspice XVII says that this folder "no longer exists", and waits for ever behind a window that nobody sees."""
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "bin").mkdir(), (t / "room/drive_c/users").mkdir(parents=True)
            fake = t / "bin/xvfb-run"
            fake.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$SAID"\n')
            fake.chmod(0o755)
            with mock.patch.dict(os.environ, PATH="%s:%s" % (t / "bin", os.environ["PATH"]), SAID=str(t / "said")), mock.patch.object(ltspice, "ROOM", t / "room"), \
                    mock.patch.object(ltspice, "program", lambda: "LTspice.exe"):
                ltspice.run(t, "-netlist", "a.asc")
            first = next(x for x in (t / "said").read_text().splitlines() if x.endswith("first.cir")).split("Z:")[1].replace("\\", "/")
            self.assertTrue(Path(first).exists())
            self.assertNotEqual(Path(first).parent, t / "room")

    def test_both_spellings_of_a_part_in_a_netlist(self):
        """LTspice XVII writes XT1, newer ones X§T1."""
        expect = {"T1": ["a", "b"], "X2": ["b", "c"], "R1": ["c", "0"]}
        for text in ("XT1 a b rf_ideal\nX2 b c rf_ideal\nR1 c 0 50\n", "X§T1 a b rf_ideal\nX2 b c rf_ideal\nR1 c 0 50\n"):
            self.assertEqual(set(write_ltspice.named(write_ltspice.connections(text), expect)), set(expect))
        self.assertEqual(set(write_ltspice.named({"XT9": [], "T1": [], "XT1": []}, expect)), {"XT9", "T1", "XT1"})     # a part that should not be there stays visible


class Library(unittest.TestCase):
    def test_the_symbols_in_the_repository_are_those_that_are_written(self):
        there = {f.stem: f.read_text() for f in write_ltspice.HOME.glob("*.asy")}
        self.assertEqual(there, {k: write_ltspice.symbol(k, *v) for k, v in write_ltspice.SYMBOLS.items()})

    def test_every_symbol_has_its_subcircuit(self):
        pins = {m[1]: len(m[2].split()) for m in re.finditer(r"(?mi)^\.subckt (\S+)((?: (?!params:)[^\s=]+(?=\s|$))+)", (write_ltspice.HOME / write_ltspice.MIL).read_text())}
        for name, (places, *_) in write_ltspice.SYMBOLS.items():
            if name != "rf_ammeter":                                        # a source of LTspice
                self.assertEqual(pins.get(name), len(places), name)

    def test_texts_do_not_stand_on_the_part_and_read_from_left_to_right(self):
        for name, (pins, *_) in write_ltspice.SYMBOLS.items():
            for turns in range(4):
                for mirror in (False, True):
                    for line in write_ltspice.labels(pins, turns, mirror, (0, 39)).splitlines():
                        _, _, x, y, just, _ = line.split()
                        self.assertEqual(just[0] == "V", turns % 2 == 1, name)
                        x, y = write_ltspice.turned((int(x), int(y)), turns, mirror)
                        self.assertTrue(abs(x) >= 32 or abs(y) >= 32, (name, turns, line))


@unittest.skipUnless(ltspice.program(), "LTspice is not here")
class Calculated(unittest.TestCase):
    def solved(self, circuit):
        (s, _), = drawings.read("qucs", next((CIRCUITS / circuit).glob("*.sch")))
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        files, _, _ = drawings.write(s, "ltspice", Path(t.name))
        r = ltspice.sparameters(files[0])
        self.assertIsNotNone(r, circuit)
        return r["f"], r["s"]

    def test_the_circuits_give_and_take_no_power_that_is_not_there(self):
        for circuit in ("format-test", "coupled-line-filter", "shorted-stubs"):
            with self.subTest(circuit):
                f, s = self.solved(circuit)
                self.assertLess(abs(s - s.transpose(0, 2, 1)).max(), 1e-4)
                self.assertLess(np.linalg.norm(s, 2, axis=(1, 2)).max(), 1.0005)

    def test_an_open_stub_has_its_notch_where_a_field_solver_has_it(self):
        f, s = self.solved("open-stub")
        k = abs(s[:, 1, 0]).argmin()
        self.assertAlmostEqual(f[k] / 1e9, 2.51, delta=0.05)       # mom25d, in the README of the circuit


if __name__ == "__main__":
    unittest.main()
