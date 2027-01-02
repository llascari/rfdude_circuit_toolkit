"""The settings files and their versions: circuit.toml, study.toml, sweep.toml and job files. The rules are in docs/releases.md."""
import json
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import convert  # noqa: E402
import settings_file  # noqa: E402
import study  # noqa: E402
import sweep  # noqa: E402

SAMPLES = ROOT / "tests" / "samples"
KINDS = tuple(settings_file.VERSIONS)


class Settings(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)

    def load(self, kind, text):
        """(entries, notes)"""
        f, notes = self.dir / (kind + ".toml"), []
        f.write_text(text, encoding="utf-8")
        return settings_file.load(f, kind, notes.append), notes

    def test_the_samples_of_version_1_are_read_for_ever(self):
        read = {k: self.load(k, (SAMPLES / (k + "-1.toml")).read_text()) for k in KINDS}
        self.assertEqual([n for _, n in read.values()], [[]] * 4)
        self.assertEqual((read["circuit"][0]["roughness"], read["circuit"][0]["box"]["cover"]), (1.5, 5))
        s = study.settings(SAMPLES / "study-1.toml")
        self.assertEqual((s["points"], s["corners"], s["tolerance"]), (101, True, {"er": {"plus_minus": 0.05, "on": True}, "height": {"plus_minus": "5%", "on": False}}))
        s = sweep.settings(SAMPLES / "sweep-1.toml")
        self.assertEqual((s["grid"], s["limits"][0]["below"], sorted(s["sweep"])), (True, -15, ["Ls", "Ws"]))
        self.assertEqual((convert.load(SAMPLES / "convert-1.toml")["minutes"], convert.load(SAMPLES / "convert-1.toml")["answer"][0]["er"]), (3, 3.66))

    def test_what_the_program_writes_names_its_format_and_is_read_again(self):
        s = study.settings(SAMPLES / "study-1.toml")
        (self.dir / "a.toml").write_text(study.as_toml(s), encoding="utf-8")
        self.assertEqual(study.settings(self.dir / "a.toml"), s)
        s = sweep.settings(SAMPLES / "sweep-1.toml")
        (self.dir / "b.toml").write_text(sweep.as_toml(s), encoding="utf-8")
        self.assertEqual(sweep.settings(self.dir / "b.toml"), s)
        convert.save(self.dir / "c.toml", dict(dict(answer=[]), **convert.load(SAMPLES / "convert-1.toml")), self.dir)
        self.assertEqual(convert.load(self.dir / "c.toml"), convert.load(SAMPLES / "convert-1.toml"))
        for f, kind in (("a", "study"), ("b", "sweep"), ("c", "convert")):
            t = tomllib.loads((self.dir / (f + ".toml")).read_text())
            self.assertEqual((t["format"], t["made_by"]), ("rfsolve %s 1" % kind, "rfsolve " + settings_file.update.NOW))

    def test_a_file_without_a_format_line_is_version_1(self):
        for kind in KINDS:
            text = (SAMPLES / (kind + "-1.toml")).read_text()
            bare = "\n".join(l for l in text.splitlines() if not l.startswith(("format", "made_by")))
            self.assertEqual(self.load(kind, bare), self.load(kind, text), kind)
        for f in sorted((ROOT.parent / "circuits").glob("*/*.toml")):
            with self.subTest(f):
                self.assertEqual(self.load(f.stem, f.read_text(encoding="utf-8"))[1], [])

    def test_what_cannot_be_used_is_refused_with_the_reason(self):
        for kind, text, why in (("study", 'format = "rfsolve study 2"\nmade_by = "rfsolve 9.0.0"', r"version 2 of the format \(rfsolve 9.0.0\).*up to version 1.*rfsolve update"),
                                ("study", 'format = "rfsolve sweep 1"', "holds the settings of sweep, not of study"), ("sweep", 'format = "2"', 'Here it is "rfsolve sweep 1"'),
                                ("study", 'format = 2', "is not known"), ("circuit", 'needs = ["noise"]', "needs noise.*rfsolve update"), ("circuit", 'needs = "noise"', "list of words"),
                                ("study", "[study]\npoint = 3", r"unknown: study\.point\. Known: allow_gaps"), ("sweep", "[study]\ncolour = 3", "unknown: study.colour"),
                                ("study", "[tolerance.er]\nplus_minus = 1\noff = 2", r"unknown: tolerance\.er\.off"), ("study", '[[limits]]\npath = "S21"\nfrm = 1', "unknown: limits.frm"),
                                ("circuit", 'board = "a"\nroughnes = 2', "unknown: roughnes"), ("circuit", "[box]\ncovr = 2", "unknown: box.covr"), ("convert", "inputs = [", "not readable")):
            with self.subTest(text), self.assertRaisesRegex(SystemExit, why):
                self.load(kind, text)

    def test_a_circuit_may_say_more_than_the_program_knows(self):
        t, notes = self.load("circuit", 'board = "a.kicad_pcb"\ncustomer_part = 7')
        self.assertEqual(t, {"board": "a.kicad_pcb"})
        self.assertRegex(notes[0], "customer_part is not known here and was not used$")

    def test_an_entry_of_a_newer_program_is_a_note_and_not_the_end(self):
        text = 'made_by = "rfsolve %s"\n[study]\npoints = 11\nwarp = 3\n'
        t, notes = self.load("study", text % "99.0.0")
        self.assertEqual(t, {"study": {"points": 11}})
        self.assertRegex(notes[0], r"study\.warp is not known.*newer rfsolve \(rfsolve 99\.0\.0\)")
        for same in (settings_file.update.NOW, "0.0.1", "nonsense"):
            with self.assertRaisesRegex(SystemExit, "unknown: study.warp"):
                self.load("study", text % same)
        with mock.patch.object(settings_file.update, "NOW", "99.0.0"), self.assertRaises(SystemExit):
            self.load("study", text % "99.0.0")

    def test_the_entries_are_those_of_the_program(self):
        known = lambda kind, *way: set(settings_file.ENTRIES[kind]["properties"][way[0]].get("items", settings_file.ENTRIES[kind]["properties"][way[0]])["properties"])
        self.assertEqual(known("study", "study"), set(study.KEYS))
        self.assertEqual(known("sweep", "study"), set(study.KEYS) | {"grid", "goal"})
        self.assertEqual(known("convert", "answer"), set(convert.ANSWERS) | {"files"})

    def test_the_schemas_are_those_of_the_reader(self):
        for kind in KINDS:
            file = ROOT.parent / "docs" / "schemas" / ("%s-%d.schema.json" % (kind, settings_file.VERSIONS[kind]))
            self.assertEqual(json.loads(file.read_text()), settings_file.schema(kind), "python3 rfsolve/core/settings_file.py %s > %s" % (kind, file.name))
        python = next((p for p in (sys.executable, "/usr/bin/python3") if Path(p).exists() and not subprocess.run([p, "-c", "import jsonschema"], capture_output=True).returncode), None)
        if not python:
            self.skipTest("no jsonschema")
        code = "import json,sys,jsonschema\nfor s,d in json.load(sys.stdin):\n v=jsonschema.Draft202012Validator; v.check_schema(s); print([e.message for e in v(s).iter_errors(d)])"
        files = [(k, SAMPLES / (k + "-1.toml")) for k in KINDS] + [(f.stem, f) for f in sorted((ROOT.parent / "circuits").glob("*/*.toml"))]
        r = subprocess.run([python, "-c", code], input=json.dumps([(settings_file.schema(k), tomllib.loads(f.read_text(encoding="utf-8"))) for k, f in files]), capture_output=True, text=True)
        self.assertEqual(r.stdout.split("\n")[:-1], ["[]"] * len(files), r.stderr)
        bad = [("study", {"study": {"point": 3}}), ("circuit", {}), ("sweep", {"format": "rfsolve sweep 2"}), ("convert", {"inputs": "a"})]
        r = subprocess.run([python, "-c", code], input=json.dumps([(settings_file.schema(k), d) for k, d in bad]), capture_output=True, text=True)
        self.assertNotIn("[]", r.stdout.split("\n"), r.stderr)


if __name__ == "__main__":
    unittest.main()
