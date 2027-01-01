"""The report of a run: its numbers and words, with results that are made up, and the pictures of the schematics."""
import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "core")]
import keep  # noqa: E402
import main  # noqa: E402
from needs import KICAD  # noqa: E402
import report  # noqa: E402
import run_report  # noqa: E402

CIRCUITS = ROOT.parent / "circuits"


def lowpass(corner, n=201):
    """A low-pass of first order without loss, whose |S21| is 3.01 dB down at the corner in GHz."""
    f = np.linspace(0.01, 10, n)
    a = 1 / (1 + 1j * f / corner)
    s = np.zeros((n, 2, 2), complex)
    s[:, 1, 0] = s[:, 0, 1] = a
    s[:, 0, 0] = s[:, 1, 1] = 1 - a
    return dict(f=f * 1e9, s=s, seconds=3.0, memory_gb=0.5, version="x 1", info={"unknowns": 7})


name = lambda k: report.STYLE.get(k, (k,))[0]


class RunReport(unittest.TestCase):
    def test_a_failed_run_does_not_tell_the_home_folder(self):
        import main
        self.assertEqual(main.nameless("error (log: /%s/somebody/fleet/runs/a.log), /%s/some.body/b" % ("home", "Users")), "error (log: ~/fleet/runs/a.log), ~/b")

    def test_every_pass_of_a_level_is_found(self):
        f = np.linspace(0, 4, 401)
        np.testing.assert_allclose(run_report.crossings(f, np.cos(np.pi * f), 0.0), [0.5, 1.5, 2.5, 3.5], atol=1e-3)
        self.assertEqual(run_report.crossings(f, f, 9), [])

    def test_the_words_give_the_distance_between_the_solvers_and_to_the_measurement(self):
        r = {"mom25d": lowpass(2.0), "openems": lowpass(2.1), "reference": lowpass(2.0)}
        text = "\n".join(run_report.result(r, ["mom25d", "openems"], name))
        self.assertIn("agree within 5 % in frequency", text)
        self.assertRegex(text, r"Against the reference data: [+-]0\.0 to \+5\.0 %")
        self.assertNotIn("Only one solver", text)

    def test_each_number_has_its_unit_and_the_report_says_how_it_is_computed(self):
        a = lowpass(2.0)
        b = dict(a, s=a["s"] + 0.25)                                                    # each S-parameter off by 0.25 at each frequency
        text = "\n".join(run_report.distance({"mom25d": a, "openems": b}, "mom25d", name))
        self.assertIn("linear, no unit", text)
        self.assertRegex(text, r"\| openEMS \(FDTD, 3D\) \| 0\.250 \| 0\.250 \|")
        how = "\n".join(run_report.computed("mom25d", [1], True, 2))
        for words in ("S_baseline", "without a unit", "not in S21", "too high in frequency", "20 · log10"):
            self.assertIn(words, how)
        self.assertNotIn("dS", "\n".join(run_report.computed("", [], False, 1)))          # nothing about a number that is not there

    def test_one_solver_alone_is_not_called_right(self):
        text = "\n".join(run_report.result({"mom25d": lowpass(2.0)}, ["mom25d"], name))
        self.assertIn("Only one solver has a result", text)
        self.assertNotIn("agree", text)

    def test_solvers_of_another_shape_and_impossible_ones_are_not_averaged(self):
        r = {"mom25d": lowpass(2.0), "openems": lowpass(50.0)}                        # the second never falls by 3 dB
        self.assertIn("do not pass it at the same points", "\n".join(run_report.result(r, list(r), name)))
        r["openems"] = dict(lowpass(2.5), s=2 * lowpass(2.5)["s"])
        text = "\n".join(run_report.result(r, list(r), name))
        self.assertIn("openEMS (FDTD, 3D) is not physical", text)
        self.assertNotIn("agree within", text)

    def test_values_of_others_stand_first_with_the_distance_of_each_solver(self):
        r = {"mom25d": lowpass(2.0), "openems": lowpass(2.1)}
        p = [dict(path="S21", level=-3.0103, ghz=2.0, within=1, kind="theory"), dict(path="S21", level=-90, ghz=5.0, within=1, kind="measured")]
        text = "\n".join(run_report.outside(r, list(r), p, name))
        self.assertRegex(text, r"Against the calculated and measured values of others: [+-]0\.0 to \+5\.0 %")
        self.assertRegex(text, r"\| S21 at -90 dB, measured \| 5 \| never \| never \|")

    @KICAD
    def test_values_for_a_metal_box_are_not_used_for_the_open_board(self):
        c = dict(truth=dict(box=True, point=[dict(path="S21", level=-3, ghz=2.0, within=1, kind="published")]))
        with tempfile.TemporaryDirectory() as t, mock.patch.object(run_report.shutil, "which", return_value=None):
            d = main.read(CIRCUITS / "open-stub/open_stub.kicad_pcb", Path(t), None)
            write = lambda about: run_report.write(d, Path(t), "x", {"mom25d": lowpass(2.0)}, "mom25d", {}, {}, [], about).with_suffix(".md").read_text(encoding="utf-8")
            self.assertNotIn("published", write(c))
            c["truth"]["box"] = False
            self.assertIn("Against the published value of others", write(c))

    def test_one_port(self):
        r = lowpass(2.0)
        text = "\n".join(run_report.result({"mom25d": dict(r, s=r["s"][:, :1, :1])}, ["mom25d"], name))
        self.assertIn("| S11 | Deepest, dB | Passes -10 dB, GHz |", text)

    def test_the_close_up_goes_to_the_wires_and_not_to_the_text(self):
        ink = np.zeros((600, 900), bool)
        ink[20:200:2, 20:300] = np.random.default_rng(1).random((90, 280)) > 0.3       # text: much ink, no long line
        ink[500, 600:850] = ink[400:560, 700] = True
        kept = run_report.wires(ink)
        self.assertFalse(kept[:300].any())
        self.assertTrue(kept[500, 600:850].all() and kept[400:560, 700].all())
        x, y = run_report.crowded(kept, 300, 200)
        self.assertTrue(x <= 600 and x + 300 >= 850 and y <= 400 and y + 200 >= 560)

    def test_a_circuit_names_its_sheets(self):
        for c, want in (("open-stub", ["open_stub.sch"]), ("bandpass-kicad", ["rf915.kicad_sch"]), ("lowpass-gerber", []),
                        ("uhf-pin-filter", ["uhf_pin_filter.csch", "uhf_pin_filter_cosim.csch"])):
            a = types.SimpleNamespace(board=str(CIRCUITS / c), ports=None)
            main.circuit(a)
            self.assertEqual([f.name for f in a.sheets], want)
            self.assertTrue(all(f.exists() for f in a.sheets) and a.about["title"])

    def test_each_program_draws_its_own_schematic(self):
        for file, need in (("open-stub/open_stub.sch", "qucs-s"), ("bandpass-kicad/source/rf915.kicad_sch", "kicad-cli"), ("diplexer-kband/diplexer.csch", "circuitrf")):
            with self.subTest(file), tempfile.TemporaryDirectory() as t:
                if not shutil.which(need) or not shutil.which("pdftoppm"):
                    self.skipTest(need + " or pdftoppm is not here")
                from PIL import Image
                got = run_report.pictures(CIRCUITS / file, Path(t), 1)
                self.assertEqual(len(got), 2 if need == "circuitrf" else 1)            # only the diplexer is too large for one page
                im = np.asarray(Image.open(got[0][0]).convert("L"))
                self.assertGreater(np.median(im), 200)                                  # dark lines on a light ground
                self.assertLess(im.min(), 150)

    @KICAD
    def test_the_whole_report_names_what_failed_and_what_could_not_be_drawn(self):
        with tempfile.TemporaryDirectory() as t:
            out = Path(t)
            d = main.read(CIRCUITS / "open-stub/open_stub.kicad_pcb", out, None)
            sheet = out / "a.sch"
            sheet.write_text("x")
            failed = {"emerge": "memory on lab-a: | killed", "hertzon": "skipped: the board has vias"}
            how = dict(band="0.1:10", points=201, quality="fast", known=list(main.SOLVERS))
            with mock.patch.object(run_report.shutil, "which", return_value=None):       # no program to draw, and none for the PDF
                got = run_report.write(d, out, "A stub", {"mom25d": lowpass(2.0)}, "mom25d", failed, how, [sheet])
            self.assertEqual(got.name, "report.pdf")                                     # drawn by rfsolve itself
            text = (out / "report.md").read_text(encoding="utf-8")
            for words in ("# A stub", "`a.sch` could not be drawn: qucs-s is not installed here", "EMerge (FEM, 3D): **failed**. memory on lab-a: \\| killed", "not suited. the board has vias",
                          "| mom25d (open MoM) | x 1 | 7 unknowns | 3 s | 0.5 GB |", "Not asked for: openEMS"):
                self.assertIn(words, text)
            self.assertTrue((out / "copper.png").exists())
            self.assertIn(got, keep.wanted(out))

    def test_the_built_in_pdf_holds_every_word_and_all_pictures(self):
        import simple_pdf
        from PIL import Image
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            Image.new("RGB", (900, 500), "red").save(t / "a b.png")
            long = "x" * 300                                                            # wider than the page
            (t / "r.md").write_text("# Title with `code`\n\nA **bold $5 word** and [a link](https://example.org) and [a file](<designs/a>).\ngoes on\n\n- one\n- two\n\n"
                                    "## Picture\n\n![x](<a b.png>)\n\n![y](gone.png)\n\n| A | B |\n| --- | --- |\n" + "".join("| row%d | a \\| b |\n" % i for i in range(90)) + "\n" + long + "\n", encoding="utf-8")
            simple_pdf.make(t / "r.md", t / "r.pdf")
            self.assertTrue((t / "r.pdf").read_bytes().startswith(b"%PDF"))
            if not shutil.which("pdftotext"):
                self.skipTest("pdftotext is not here to read it again")
            text = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", str(t / "r.pdf"), "-"], capture_output=True, encoding="utf-8").stdout
            for w in ("Title", "code", "bold", "$5", "a file", "goes on", "two", "gone.png is not there", "row0", "row89", "a|b"):
                self.assertIn(w, " ".join(text.split()))
            self.assertEqual(text.count("x"), 300)
            self.assertGreaterEqual(text.count("\f"), 3)
            self.assertNotIn("designs/a", text)

    def test_without_report_pdf_there_is_a_pdf_and_a_fault_in_it_does_not_stop_the_run(self):
        import simple_pdf
        import study_report
        which = shutil.which
        with tempfile.TemporaryDirectory() as t, mock.patch.object(study_report.shutil, "which", side_effect=lambda n: None if n == "report-pdf" else which(n)):
            self.assertEqual(study_report.finish(["# x", "", "text"], Path(t), "report").name, "report.pdf")
            with mock.patch.object(simple_pdf, "make", side_effect=ValueError("no")), contextlib.redirect_stdout(io.StringIO()) as said:
                self.assertEqual(study_report.finish(["# x"], Path(t), "report").name, "report.md")
            self.assertIn("NOTE: no PDF of the report: ValueError: no", said.getvalue())
            self.assertFalse((Path(t) / "report.pdf").exists())

    def test_the_pdf_goes_into_a_repository_only_where_git_ignores_it(self):
        import study_report
        if not shutil.which("report-pdf") or not shutil.which("git"):
            self.skipTest("report-pdf or git is not here")
        with tempfile.TemporaryDirectory() as t:
            subprocess.run(["git", "init", "-q", t], check=True)
            (Path(t) / ".gitignore").write_text("*_results/\n")
            for folder, kind in (("a_results", ".pdf"), ("other", ".md")):
                (Path(t) / folder).mkdir()
                self.assertEqual(study_report.finish(["# x", "", "text"], Path(t) / folder, "report").suffix, kind)
                self.assertEqual((Path(t) / folder / "report.pdf").exists(), kind == ".pdf")

    @KICAD
    def test_compare_later_still_knows_what_failed(self):
        with tempfile.TemporaryDirectory() as t:
            out = Path(t) / "a_results"
            out.mkdir()
            shutil.copy(CIRCUITS / "open-stub/open_stub.kicad_pcb", Path(t) / "a.kicad_pcb")
            (out / "run.json").write_text(json.dumps(dict(band="1:2", points=3, quality="fast", known=[], failed={"openems": "timeout"})))
            a = types.SimpleNamespace(board=str(Path(t) / "a.kicad_pcb"), ports=None, roughness=None, metal=None, box=False, baseline=None, reference=None)
            with mock.patch.object(main, "compare") as compare:
                main.cmd_compare(a)
            self.assertEqual(compare.call_args.args[5], {"openems": "timeout"})


if __name__ == "__main__":
    unittest.main()
