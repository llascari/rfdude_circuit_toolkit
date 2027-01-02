"""The command that the windows show: what somebody copies into a terminal gives the same settings as the window."""
import shlex
import shutil
import unittest
from unittest import mock

import test_window
from needs import KICAD
from test_window import CIRCUITS

import command_line
import convert
import main
import study
import study_window
import sweep


def understood(text):
    """The options, as rfsolve itself reads them."""
    words = shlex.split(text)
    assert words[0] == "rfsolve", text
    return main.parser()[0].parse_args(words[1:])


def listed(text):
    return [x.strip() for x in text.split(",")] if text else None


def study_settings(a, file):
    return study.settings(a.settings or file, tolerance=a.tolerance, only=listed(a.only), solver=a.solver, quality=a.quality, band=a.band, points=a.points, box=a.box, corners=a.corners, mesh_check=a.mesh_check,
                          levels=[float(x) for x in listed(a.levels)] if a.levels else None, paths=listed(a.paths), random=a.random, distribution=a.distribution, seed=a.seed, close_gaps=a.close_gaps, allow_gaps=a.allow_gaps)


def sweep_settings(a, file):
    return sweep.settings(a.settings or file, vary=a.vary, only=listed(a.only), grid=a.grid, solver=a.solver, quality=a.quality, band=a.band, points=a.points, mesh_check=a.mesh_check,
                          levels=[float(x) for x in listed(a.levels)] if a.levels else None, paths=listed(a.paths))


class Words(test_window.Base):
    """Without a window, but for the files of Base."""
    def words(self, kind, s, file="", band="5:7", out=None):
        folder = self.dir / "a board"                                                           # a space, which a terminal would split
        folder.mkdir(exist_ok=True)
        (folder / (kind + ".toml")).write_text(file) if file else None
        usual = folder / "a_x"
        w = command_line.of_study(kind, folder, s, out or usual, usual, band)
        a = understood(command_line.recipes.shown([str(x) for x in w]))
        return w, a, folder / (kind + ".toml") if file else None

    def test_a_study_is_said_with_options(self):
        s = study.settings(None, band="5:7", tolerance=["er=0.05", "etch=0.025 mm"], levels=[3.0, 10.5], corners=True, mesh_check=False, random=20, distribution="uniform", paths=["S21", "S31"])
        w, a, file = self.words("study", s)
        self.assertNotIn("--settings", w)
        self.assertNotIn("--band", w)                                                           # of circuit.toml
        self.assertNotIn("--out", w)
        again = study_settings(a, file)
        again["band"] = again["band"] or "5:7"
        self.assertTrue(command_line.same(again, s, "study"))

    def test_only_what_differs_from_the_file_of_the_circuit(self):
        file = '[study]\nband = "5:6"\n\n[tolerance.er]\nplus_minus = 0.05\n\n[tolerance.height]\nplus_minus = "5%"\n'
        s = study.settings(None, band="5:6", tolerance=["er=0.05"])
        w, a, at = self.words("study", s, file)
        self.assertEqual(w[2:], ["--only", "er"])
        self.assertTrue(command_line.same(study_settings(a, at), s, "study"))

    def test_what_no_option_can_say_names_the_settings_file(self):
        s = study.settings(None, band="5:7", tolerance=["er=0.05"])
        s["limits"] = [{"path": "S21", "from": 5, "to": 6, "above": -3}]
        w = self.words("study", s, out=self.dir / "here")[0]
        self.assertEqual(w[2:], ["--settings", self.dir / "here/study.toml", "--out", self.dir / "here"])

    def test_sizes(self):
        s = sweep.settings(None, vary=["Ls=7.8:8.6:0.2 mm", "Ws=0.8, 1 mm"], grid=True, band="5:8", quality="fast")
        w, a, file = self.words("sweep", s)
        self.assertEqual(w[2:], ["--band", "5:8", "--vary", "Ls=7.8:8.6:0.2mm", "--vary", "Ws=0.8,1mm", "--quality", "fast", "--grid"])
        self.assertTrue(command_line.same(sweep_settings(a, file), s, "sweep"))

    def test_translating(self):
        job = dict(inputs=["/a b/x.dxf"], to=["kicad", "sonnet"], out="/out", allow=["vias"], minutes=5, answer=[dict(files=["/a b/x.dxf"], height="0.508 mm", er="3.66", port=["-1,2", "20,0"])])
        a = understood(command_line.recipes.shown(command_line.of_convert(job, ["/a b/x.dxf"], "/out/job.toml")))
        self.assertEqual((a.files if hasattr(a, "files") else a.file, a.to, a.out, a.allow, a.height, a.er, a.port), (["/a b/x.dxf"], "kicad,sonnet", "/out", "vias", "0.508mm", "3.66", ["-1,2", "20,0"]))
        two = ["/a b/x.dxf", "/a b/y.dxf"]                                                       # the answer is for one of them
        self.assertEqual(command_line.of_convert(dict(job, inputs=two), two, "/out/job.toml"), ["convert", "/out/job.toml"])
        self.assertEqual(command_line.of_convert(dict(job, to=[]), two, ""), [])


class Shown(test_window.Base):
    def test_the_window_for_translating(self):
        shutil.copy(CIRCUITS / "coupled-line-filter/native/kicad.dxf", self.dir / "filter.dxf")
        w = self.open()
        self.assertEqual((w.command.text.get(), str(w.command.copy.cget("state"))), ("", "disabled"))
        w.add([str(self.dir / "filter.dxf")])
        self.choose(w, "kicad", "sonnet")
        for k, v in dict(er="3.66", height="0.508 mm", tand="0.0037", port="10.02,-10.5  30,-12").items():
            w.fields[k].set(v)
        self.root.update()
        text = w.command.text.get()
        a = understood(text)
        self.assertEqual((a.to, a.er, a.height, a.port), ("kicad,sonnet", "3.66", "0.508mm", ["10.02,-10.5", "30,-12"]))
        job = self.dir / "typed.toml"
        main_args = shlex.split(text)[1:] + ["--list", "--save", str(job)]
        with mock.patch("sys.argv", ["rfsolve", *main_args]), mock.patch("sys.stdout"):           # what convert makes of it
            main.main()
        said, mine = convert.load(job), w.job()
        rule = lambda j: convert.answers({k: v for k, v in j["answer"][0].items() if k != "files"}, "here", 1.0)
        self.assertEqual((said["to"], rule(said)), (mine["to"], rule(mine)))
        w.command.copy.invoke()
        self.assertEqual(self.root.clipboard_get(), text)
        w.fields["er"].set("three")                                                             # not right yet
        self.assertEqual(w.command.text.get(), "")

    @KICAD
    def test_the_window_for_tolerances_and_sizes(self):
        shutil.copytree(CIRCUITS / "shorted-stubs", self.dir / "stubs", ignore=shutil.ignore_patterns("*.lck", "*_results", "*_study", "*_sweep", "native", "source"))
        for kind, read in (("study", study_settings), ("sweep", sweep_settings)):
            w = study_window.Window(self.root, self.dir / "stubs", mode=kind)
            self.wait(w)
            file = self.dir / "stubs" / (kind + ".toml")
            for quality in ("normal", "fine"):
                w.text["quality"].set(quality), w.edited()
                text = w.command.text.get()
                a = understood(text)
                self.assertEqual(a.cmd, kind)
                self.assertNotIn("--settings", text)
                s, again = w.settings(), read(a, file if file.exists() else None)
                again["band"] = again["band"] or w.circuit["band"]
                self.assertTrue(command_line.same(again, s, kind), text)
            for x in self.root.winfo_children():
                x.destroy()


if __name__ == "__main__":
    unittest.main()
