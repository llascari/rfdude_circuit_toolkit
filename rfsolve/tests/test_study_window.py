"""The window for tolerances on a screen that nobody sees (Xvfb), used through its buttons and fields."""
import shutil
import time
import unittest
from unittest import mock

import test_window
from needs import KICAD, QUCS
from test_window import CIRCUITS

import study
import study_window


class Windows(test_window.Base):
    def open(self, design=None, mode="study"):
        w = study_window.Window(self.root, design, mode=mode)
        self.root.update()
        return w

    def circuit(self, name):
        shutil.copytree(CIRCUITS / name, self.dir / name, ignore=shutil.ignore_patterns("*.lck", "*_results", "*_study", "*_sweep", "native", "source"))
        return self.dir / name

    @KICAD
    def test_opening_a_circuit_takes_its_settings_and_draws_what_changes(self):
        w = self.open(self.circuit("diplexer-kband"))
        self.wait(w)
        self.assertEqual(w.wrong.cget("text"), "")
        self.assertEqual({n for n, v in w.on.items() if v.get()}, {"height", "er", "etch"})
        self.assertEqual((w.amount["height"].get(), w.text["band"].get(), w.option["box"].get()), ("0.0127 mm", "18:33", True))
        self.assertEqual((w.nominal["height"].cget("text"), w.nominal["er"].cget("text"), w.nominal["etch"].cget("text")), ("0.254 mm", "3.6 ", "as drawn"))
        self.assertIsNotNone(w.image, "no picture")
        self.assertEqual((w.nominal["shift"].cget("text"), str(w.boxes["shift"].cget("state"))), ("no holes", "disabled"))
        self.assertIn("8 cases", w.cost.cget("text"))
        self.assertFalse((self.dir / "diplexer-kband/diplexer_study/cases").exists())           # nothing was solved
        w.checks["corners"].invoke()
        self.assertIn("16 cases", w.cost.cget("text"))
        w.on["etch"].set(False), w.on["height"].set(False), w.edited()
        self.assertIn("4 cases", w.cost.cget("text"))                                            # one alone has no corners
        # with Sonnet: projects, and the words that say what to do
        w.text["solver"].set("sonnet")
        w.go.invoke()
        self.wait(w)
        self.assertEqual({f.stem for f in (self.dir / "diplexer-kband/diplexer_study/sonnet").glob("*.sonx")}, {"nominal", "er-low", "er-high"})
        self.assertIn("with a button to solve them", w.status.cget("text"))

    @KICAD
    def test_holes_are_there_when_the_board_has_some(self):
        w = self.open(self.circuit("shorted-stubs"))
        self.wait(w)
        self.assertEqual((w.nominal["drill"].cget("text"), w.nominal["shift"].cget("text"), str(w.boxes["shift"].cget("state"))), ("0.3 mm", "as drawn", "normal"))
        for n, v in w.on.items():
            v.set(n == "shift")
        w.edited()
        self.assertIn("6 cases", w.cost.cget("text"))                                             # nominal, four extremes, mesh check: the fastest choice is what one gets
        w.boxes["scatter"].invoke()
        self.assertIn("16 cases", w.cost.cget("text"))
        w.text["random"].set("20")
        self.assertIn("26 cases", w.cost.cget("text"))
        w.text["random"].set("many")
        self.assertIn("how many", w.wrong.cget("text"))
        w.text["random"].set("3")
        w.look.invoke()
        self.wait(w)
        self.assertIn("This is what changes", w.status.cget("text"), w.log.get("1.0", "end"))

    @QUCS
    def test_sizes_of_a_schematic_in_the_same_window(self):
        w = self.open(self.circuit("shorted-stubs"), "sweep")
        self.wait(w)
        self.assertEqual((list(w.size_on), w.size_values["Ls"].get(), w.wrong.cget("text")), (["Ws", "Ls", "D"], "8:8.4:0.1 mm", ""))
        self.assertEqual([n for n, v in w.size_on.items() if v.get()], ["Ls"])                    # as its sweep.toml says
        self.assertIn("7 cases", w.cost.cget("text"))
        self.assertIsNotNone(w.image, w.log.get("1.0", "end"))
        self.assertFalse(w.fields["random"][0].winfo_ismapped())
        w.size_values["Ls"].set("8, 8.4 mm"), w.size_on["Ws"].set(True)
        w.edited()
        self.assertIn("7 cases", w.cost.cget("text"))                                             # two of Ls, three of Ws, nominal, mesh check
        w.checks["grid"].invoke()
        self.assertIn("8 cases", w.cost.cget("text"))                                             # two times three, nominal, mesh check
        for bad, says in (("wide", "no sweep"), ("", "which values"), ("1:9:0.001 mm", "too many")):
            w.size_values["Ls"].set(bad)
            self.assertIn(says, w.wrong.cget("text"))
        w.size_values["Ls"].set("8, 8.4 mm"), w.size_on["Ws"].set(False), w.checks["grid"].invoke()
        w.option["mesh_check"].set(False), w.text["quality"].set("fast")
        w.go.invoke()
        self.wait(w)
        self.assertIn("Done", w.status.cget("text"), w.log.get("1.0", "end"))
        w.shown.set("results"), w.draw()
        self.assertEqual((w.picture(), w.over.get()), ("results_Ls.png", "Ls"))
        self.assertIsNotNone(w.image)
        w.switches["study"].invoke()                                                              # the other mode, and back: nothing typed is lost
        self.wait(w)
        self.assertTrue(w.fields["random"][0].winfo_ismapped())
        self.assertTrue(w.out.get().endswith("shorted_stubs_study"))
        w.switches["sweep"].invoke()
        self.wait(w)
        self.assertEqual((w.size_values["Ls"].get(), w.text["quality"].get(), w.option["mesh_check"].get()), ("8, 8.4 mm", "fast", False))
        self.assertIsNotNone(w.result())
        sch = self.dir / "shorted-stubs/shorted_stubs.sch"
        time.sleep(0.02), sch.write_text(sch.read_text())                                          # drawn anew: the old result is not shown for it
        self.assertIsNone(w.result())

    @KICAD
    def test_a_board_with_parts_opens_in_the_mode_that_was_asked_for(self):
        here = self.circuit("lc-lowpass")
        for mode in ("study", "sweep"):
            w = study_window.Window(self.root, here / "lc_lowpass.kicad_pcb", mode=mode)
            self.wait(w)
            self.assertEqual((w.mode, w.can), (mode, {"study", "sweep"}))
            for x in self.root.winfo_children():
                x.destroy()

    @KICAD
    def test_parts_of_a_board_in_both_modes(self):
        here = self.circuit("lc-lowpass")
        (here / "study.toml").write_text('[tolerance]\nheight = "5%"\n"C*" = "2%"\n')
        w = self.open(here)
        self.wait(w)
        self.assertEqual({n for n, v in w.on.items() if v.get()}, {"height", "C1"})
        self.assertEqual((w.nominal["C1"].cget("text"), w.amount["C1"].get(), w.amount["L1"].get(), w.wrong.cget("text")), ("3.6 pF", "2%", "5%", ""))
        self.assertIn("6 cases", w.cost.cget("text"))
        w.amount["C1"].set("2 nH")
        self.assertIn("no tolerance of a value in pF", w.wrong.cget("text"))
        w.amount["C1"].set("0.1pF")
        self.assertEqual(w.wrong.cget("text"), "")
        w.switches["sweep"].invoke()
        self.wait(w)
        self.assertEqual((w.mode, w.size_values["C1"].get(), w.wrong.cget("text")), ("sweep", "3.24, 3.96 pF", ""))
        self.assertIsNotNone(w.image, w.log.get("1.0", "end"))
        w.switches["study"].invoke()
        self.wait(w)
        self.assertEqual((w.amount["C1"].get(), w.on["C1"].get()), ("0.1pF", True))
        w.open(self.circuit("open-stub"))                                                         # a board without parts has no rows for them
        self.wait(w)
        self.assertNotIn("C1", w.on)

    def test_a_design_without_names_has_only_tolerances(self):
        w = self.open(self.circuit("open-stub"), "sweep")
        self.wait(w)
        self.assertEqual((w.mode, str(w.switches["sweep"].cget("state"))), ("study", "disabled"))
        w.open(self.dir / "open-stub/open_stub.sch")                                              # its board lies beside it
        self.wait(w)
        self.assertEqual(w.mode, "study")

    def test_what_is_wrong_is_said_and_nothing_starts(self):
        w = self.open()
        w.go.invoke()
        self.assertEqual(w.status.cget("text"), "Open a design first.")
        w.open(self.dir)
        self.assertIn("no circuit.toml", w.status.cget("text"))
        w.open(self.circuit("open-stub"))
        self.wait(w)
        self.assertIn("board maker", w.name.cget("text"))
        self.assertEqual(str(w.checks["box"].cget("state")), "disabled")
        for do, says in ((lambda: w.amount["height"].set("thin"), "is no tolerance"), (lambda: w.amount["height"].set(""), "how much"), (lambda: w.amount["height"].set("0"), "above 0"),
                         (lambda: (w.amount["height"].set("5%"), w.text["band"].set("5")), "Band"), (lambda: (w.text["band"].set("1:9"), w.text["levels"].set("three")), "numbers of dB")):
            do()
            self.assertIn(says, w.wrong.cget("text"))
            w.go.invoke()
            self.assertIsNone(w.process)
        w.text["levels"].set("3 10")
        self.assertEqual(w.wrong.cget("text"), "")
        for v in w.on.values():
            v.set(False)
        w.edited()
        self.assertIn("at least one", w.wrong.cget("text"))

    @KICAD
    def test_start_stop_go_on_and_the_report(self):
        w = self.open(self.circuit("open-stub"))
        self.wait(w)
        for n, v in w.on.items():
            v.set(n == "er")
        w.option["mesh_check"].set(False)
        w.text["quality"].set("fast")
        out = self.dir / "open-stub/open_stub_study"
        w.go.invoke()
        self.assertEqual(str(w.entries["er"].cget("state")), "disabled")
        end = time.time() + 80
        while not (out / "cases/nominal/key").exists() and time.time() < end:
            self.root.update()
            time.sleep(0.01)
        with mock.patch.object(study_window.guard, "ask", return_value="keep"):                 # a slip of the hand
            w.stop.invoke()
        self.assertIsNotNone(w.process)
        with mock.patch.object(study_window.guard, "ask", return_value="now"):
            w.stop.invoke()
        self.wait(w)
        self.assertIn("Stopped", w.status.cget("text"))
        self.assertEqual(study.reports(out), [])
        first = (out / "cases/nominal/key").stat().st_mtime
        w.go.invoke()
        self.wait(w)
        self.assertIn("Done", w.status.cget("text"), w.log.get("1.0", "end"))
        self.assertEqual((out / "cases/nominal/key").stat().st_mtime, first)                      # it went on
        self.assertEqual(w.shown.get(), "curves")
        self.assertIsNotNone(w.image)
        w.shown.set("yield")                                                                      # made with every report, without a solve
        w.draw()
        self.assertTrue((w.result() / w.picture()).exists())
        self.assertIsNotNone(w.image)
        w.shown.set("curves")
        self.assertIn("About", w.cost.cget("text"))
        self.assertEqual(study.settings(out / "study.toml")["tolerance"]["height"]["on"], False)
        w.amount["er"].set("0.1")                                                                 # other settings: the old curves are not shown for them
        self.root.update()
        self.assertIsNone(w.image)
        w.amount["er"].set("0.05")                                                                # and back
        self.root.update()
        self.assertIsNotNone(w.image)
        with mock.patch("convert.show") as show:
            w.report.invoke()
        self.assertRegex(show.call_args[0][0].name, r"^report_\d{14}\.(pdf|md)$")


for _name in [n for n in dir(test_window.Windows) if n.startswith("test_") and n not in Windows.__dict__]:
    setattr(Windows, _name, None)                                                                 # its screen is taken over, not its tests
load_tests = lambda loader, tests, pattern: loader.loadTestsFromTestCase(Windows)

if __name__ == "__main__":
    unittest.main()
