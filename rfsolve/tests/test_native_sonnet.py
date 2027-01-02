"""Tolerances and sweeps of a Sonnet project in its own format. Sonnet is not needed: a small project is written here, and made-up results stand for what it would save."""
import difflib
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

CORE = Path(__file__).resolve().parents[1] / "core"
sys.path.insert(0, str(CORE))
import native_sonnet as ns                                          # noqa: E402
from needs import KICAD, QUCS, SHELL  # noqa: E402

SAMPLE = CORE.parents[1] / "circuits/coupled-line-filter/native/sonnet.sonx"
PROJECT = """<?xml version="1.0" encoding="UTF-8"?>
<!-- Größe: a comment with more bytes than letters -->
<SonnetProject Version="21" Type="GEO" xmlns="https://www.sonnetsoftware.com/schema/project">
  <Units><Frequency>GHZ</Frequency><Length>MM</Length><Roughness>UM</Roughness></Units>
  <Control><SweepType>VARSWP</SweepType></Control>
  <Geometry YDirection="Negative">
    <Variable Name="h_sub" Units="LENGTH" Value="0.5" Description="laminate"/>
    <Variable Name="extra" Units="NONE" Value="0.1" Description=""/>
    <Variable Name="w_all" Units="LENGTH" Value="1+extra" Description="width"/>
    <Variable Name="unused" Units="LENGTH" Value="3" Description=""/>%s
    <Dielectric Name="Air"><Eps Value="1.0"/><Tan Value="0.0"/></Dielectric>
    <Dielectric Name="Lam"><Eps><X Value="3.2"/><Y Value="3.2"/><Z Value="3.0"/></Eps><Tan Value="0.001"/></Dielectric>
    <Box><Size X="20" Y='10' Z="0"/><NumCells X="200" Y="100"/><Symmetry On="FALSE"/>
      <RefPlane Type="LINKED" Side="LEFT"><Reference Id="2"><Index Vertex="0"/></Reference></RefPlane></Box>
    <Level MaterialName="Air" Number="0"><DielectricMaterialModel Thickness="5"/><Objects>
      <PlanarTechLayer Name="M" MaterialName="Cu"><PlanarMaterialModel Thickness="0.018"/><Objects>
        <PlanarPolygon Id="1"><Points>(0,4.5) (20,4.5)</Points>
          <Points>(20, 5.5) (0,5.5)</Points><Objects><Port Number="1" Vertex="3"><Type Type="BOX"/></Port><Port Number="2" Vertex="1"><Type Type="BOX"/></Port></Objects></PlanarPolygon>
        <PlanarPolygon Id="2"><Points>(9,5.5) (11,5.5) (11,8) (9,8)</Points></PlanarPolygon>
      </Objects></PlanarTechLayer></Objects></Level>
    <Level MaterialName="Lam" Number="1"><DielectricMaterialModel Thickness="h_sub"/></Level>
  </Geometry>
  <Sweeps SweepVariables="TRUE"><Set On="TRUE"><Frequencies><Sweep Type="ABS_ENTRY" On="TRUE" Start="1" Stop="11"/></Frequencies>
    <Variables><SweptVar Name="h_sub" On="%s" Start="0.1" Stop="0.2"/></Variables></Set></Sweeps>
  <OutputFiles Folder="."/>
</SonnetProject>
"""
DIMENSION = """
    <Variable Name="stub" Units="NONE" Value="2.5" Description="Dim. Param."><GeoVar Type="ANCHORED" Direction="YDIR" Sign="1" Scale="NORMAL">
      <Reference Type="POLY" Point="1" Id="2"><Index Vertex="0"/></Reference><Reference Type="POLY" Point="2" Id="2"><Index Vertex="3"/></Reference>
      <PointSet Set="1"/><PointSet Set="2"><Reference Type="POLY" Id="2"><Index Vertex="2"/></Reference></PointSet></GeoVar></Variable>"""

# a line with two stubs folded beside it, with made-up sizes: nobody has a model for three coupled lines
FOLDED = "(0,5.5) (0,4.5) (11,4.5) (11,3.9) (6,3.9) (6,2.9) (12,2.9) (12,4.5) (20,4.5) (20,5.5) (9,5.5) (9,6.1) (14,6.1) (14,7.1) (8,7.1) (8,5.5)"


def folded(path):
    """A Sonnet project with these stubs."""
    t = PROJECT % ("", "FALSE")
    a, b = t.index("<PlanarPolygon Id=\"1\">"), t.index("      </Objects></PlanarTechLayer>")
    path.write_text(t[:a] + '<PlanarPolygon Id="2"><Points>%s</Points><Objects><Port Number="1" Vertex="0"><Type Type="BOX"/></Port><Port Number="2" Vertex="8"><Type Type="BOX"/></Port></Objects></PlanarPolygon>' % FOLDED
                    + t[b:], encoding="utf-8")
    return path


def changes(a, b):
    return [l[1:].strip() for l in difflib.unified_diff(a.decode().splitlines(), b.decode().splitlines(), lineterm="", n=0) if re.match(r"\+(?!\+\+ )", l)]


class Case(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)

    def project(self, dimension="", swept="FALSE", edit=lambda t: t):
        f = self.dir / "filter.sonx"
        f.write_text(edit(PROJECT % (dimension, swept)), encoding="utf-8")
        return f

    def rfsolve(self, *a, ok=True):
        env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
        p = subprocess.run([sys.executable, str(CORE / "main.py"), *map(str, a)], capture_output=True, text=True, env=env, timeout=120)
        if ok is not None:
            self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return p.stdout + p.stderr


class Text(Case):
    def test_only_the_chosen_values_change(self):
        n = ns.Native(SAMPLE)
        self.assertEqual(n.text({}), n.data)
        self.assertEqual(changes(n.data, n.text({"height": 0.01})), ['<Size X="50129.9" Y="17561.5" Z="10678"/>', '<DielectricMaterialModel Thickness="518"/>'])
        self.assertEqual(changes(n.data, n.text({"er": -0.1, "tand": 0.001})), ['<Eps Value="3.56"/>', '<Tan Value="0.0047"/>'])
        self.assertEqual(len(changes(n.data, n.text({"copper": 0.001}))), 1)
        self.assertEqual(changes(n.data, n.text({}, 2)), ['<NumCells X="2324" Y="818"/>'])

    def test_values_behind_names_directions_and_other_letters(self):
        n = ns.Native(self.project())
        t = n.text({"height": 0.05, "er": 0.3}).decode()
        self.assertIn('Number="1"><DielectricMaterialModel Thickness="0.55"/>', t)                 # the level, not the variable: others may use that
        self.assertIn('<Variable Name="h_sub" Units="LENGTH" Value="0.5"', t)
        self.assertIn('<X Value="3.52"/><Y Value="3.52"/><Z Value="3.3"/>', t)                      # by the same part in all directions
        self.assertIn('Z="0"/>', t)                                                                 # some projects do not use it
        self.assertEqual({k: v[1:] for k, v in n.sizes().items()}, {"h_sub": (0.0005, True)})       # the others move nothing here

    def test_etching_keeps_corners_and_closes_no_joint(self):
        n = ns.Native(SAMPLE)
        old, new = (ns.read_sonnet.Project(ns.io.BytesIO(d)) for d in (n.data, n.text({"etch": 0.0302})))
        a, b = (ns.points(ns.deep(p.geo, "PlanarPolygon")[0]) for p in (old, new))
        self.assertEqual(len(a), len(b))
        self.assertAlmostEqual(b[1][1] - b[0][1], a[1][1] - a[0][1] + 30.2)                          # the line at the port is wider, and still at the wall
        self.assertEqual((b[0][0], b[1][0]), (50129.9, 50129.9))
        n = ns.Native(self.project())
        for e, width, end in ((0.1, 2.1, 8.05), (-0.1, 1.9, 7.95)):                                  # a stub that is a piece of its own
            g = n.design({"etch": e}).copper
            self.assertEqual(len(g.geoms), 1)
            self.assertAlmostEqual(g.bounds[1], 10 - end)
            self.assertAlmostEqual(g.area, 20 * (1 + e) + width * (end - 5.5 - e / 2), 6)
        with self.assertRaisesRegex(SystemExit, "another circuit|cannot be etched"):
            n.text({"etch": -1.2})

    def test_a_dimension_parameter_gets_its_value_and_the_picture_moves(self):
        n = ns.Native(self.project(DIMENSION))
        change = {"stub": ("=", 0.003)}
        self.assertEqual([re.search('Value="[^"]*"', l)[0] for l in changes(n.text({}), n.text(change))], ['Value="3"'])
        self.assertAlmostEqual(n.design({}).copper.bounds[1] - n.design(change).copper.bounds[1], 0.5)
        with self.assertRaisesRegex(SystemExit, "--tolerance stub="):
            n.text({"etch": 0.1})

    def test_one_result_from_each_copy(self):
        n = ns.Native(self.project(swept="TRUE"))
        t = n.text({}).decode()
        self.assertIn('<SweptVar Name="h_sub" On="FALSE"', t)
        self.assertIn('Name="$BASENAME.s2p"', t)
        self.assertEqual(len(n.notes), 2)
        with self.assertRaisesRegex(SystemExit, "folder of its own"):
            ns.Native(self.project(edit=lambda t: t.replace('<OutputFiles Folder="."/>', '<OutputFiles Folder="/x"><Files><File Type="TOUCH" Name="a.s2p" Parameter="S"/></Files></OutputFiles>')))

    def test_what_is_not_clear_is_refused(self):
        table = ns.Native(self.project(edit=lambda t: t.replace('<Tan Value="0.001"/>', '<Tan><Table>1e9 0.001 2e9 0.002</Table></Tan>')))
        with self.assertRaisesRegex(SystemExit, "changes with the frequency"):
            table.text({"tand": 0.001})
        air = ns.Native(self.project(edit=lambda t: t.replace('MaterialName="Lam"', 'MaterialName="Air"')))
        with self.assertRaisesRegex(SystemExit, "other than air"):
            air.text({"height": 0.01})


class Private(unittest.TestCase):
    @unittest.skipUnless(shutil.which("pdftotext"), "needs pdftotext")
    def test_no_report_in_the_repository_has_results_of_commercial_programs(self):
        for f in (CORE.parents[1] / "circuits").glob("*/report.pdf"):
            self.assertNotIn("this report holds results of", " ".join(subprocess.run(["pdftotext", "-enc", "UTF-8", f, "-"], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.split()), f)


class Commands(Case):
    def solved(self, folder, value):
        """A made-up low-pass: its edge moves with the value."""
        import numpy as np
        import skrf
        f = np.linspace(1, 11, 201)
        s = np.zeros((201, 2, 2), complex)
        s[:, 1, 0] = s[:, 0, 1] = 1 / np.sqrt(1 + (f / value) ** 10)
        skrf.Network(f=f, f_unit="GHz", s=s).write_touchstone("filter", dir=str(folder))

    def test_study_writes_copies_and_then_the_report(self):
        file = self.project()
        before, go = file.read_bytes(), ("study", file, "--tolerance", "height=5%", "--tolerance", "etch=0.2mm", "--tolerance", "h_sub=0.01mm")
        said = self.rfsolve(*go)
        self.assertIn("8 copies", said)
        here = self.dir / "filter_study/sonnet"
        for i, d in enumerate(sorted(p for p in here.iterdir() if p.is_dir())):
            self.solved(d, 5 + 0.1 * i)
        (here / "nominal/filter.s2p").unlink()
        self.assertIn("To solve: nominal\n", self.rfsolve(*go))
        self.solved(here / "nominal", 5)
        self.assertIn("Report: ", self.rfsolve(*go))
        self.assertEqual(file.read_bytes(), before)
        text = next((self.dir / "filter_study").glob("report_*/*.md")).read_text(encoding="utf-8")
        for words in ("changed copies of filter.sonx", "h_sub", "line width (etching)", "cells half as large"):
            self.assertIn(words, text)
        self.assertTrue((self.dir / "filter_study/geometry.png").stat().st_size > 5000)

    def test_sweep_of_a_dimension_parameter(self):
        go = ("sweep", self.project(DIMENSION), "--vary", "stub=2:3:0.5mm", "--no-mesh-check")
        self.rfsolve(*go)
        for v in ("nominal", "stub-2", "stub-3"):
            self.solved(self.dir / "filter_sweep/sonnet" / v, {"nominal": 5}.get(v, 7 - 0.5 * float(v[-1]) if v != "nominal" else 0))
        self.assertIn("Report: ", self.rfsolve(*go))
        self.assertIn("give its unit", self.rfsolve("sweep", self.project(DIMENSION), "--vary", "stub=2,3", ok=False))

    def em(self):
        """A stand-in for em: a low-pass whose edge falls with the longest copper, in whole cells of 0.1 mm, or with the value of `stub`."""
        (self.dir / "bin").mkdir(exist_ok=True)
        (self.dir / "bin/sonnet").write_text("")
        (self.dir / "bin/em").write_text("#!%s\n" % sys.executable + r"""
import pathlib, re, sys
if sys.argv[1] == "-version":
    print("Version: 19.0.1"); sys.exit()
file = pathlib.Path(sys.argv[-1]); t = file.read_text()
saved = file.parent / "sondata" / file.stem
if saved.exists():
    sys.exit("Project must be cleaned before it can be analyzed.")
saved.mkdir(parents=True)
if "<Value>13</Value>" in t:
    print("Project File Warning.\nLine 7: Component: Value elment is missing.\n")
for name in re.findall("<File>(.*?)</File>", t):
    (file.parent / name).read_text()
stub = re.search(r'Name="stub"[^>]*Value="([\d.]+)"', t)
y = [float(v) for p in re.findall(r"<PlanarPolygon.*?</PlanarPolygon>", t, re.S) for v in re.findall(r"\([-\d.]+,([-\d.]+)\)", p)]
edge = 7.5 - round(float(stub[1]), 1) if stub else 1e4 / (max(y) - min(y)) ** 0.75
a, b = (float(v) for v in re.search(r'Start="([\d.]+)" Stop="([\d.]+)"', t[t.rindex("<Sweeps"):]).groups())
f = [a + (b - a) * i / 200 for i in range(201)]
m = [1 / (1 + (x / edge) ** 10) ** 0.5 for x in f]
file.with_suffix(".s2p").write_text("# GHz S MA R 50\n" + "\n".join("%.9g 0 0 %.9g 0 %.9g 0 0 0" % (x, v, v) for x, v in zip(f, m)))
""", encoding="utf-8")
        (self.dir / "bin/em").chmod(0o755)
        (self.dir / "bin/soncmd").write_text("#!%s\n" % sys.executable + "import pathlib, shutil, sys\nassert sys.argv[1] == '-clean'\nshutil.rmtree(pathlib.Path('sondata') / pathlib.Path(sys.argv[2]).stem)\n", encoding="utf-8")
        (self.dir / "bin/soncmd").chmod(0o755)
        p = mock.patch.dict(os.environ, PATH="%s%s%s" % (self.dir / "bin", os.pathsep, os.environ["PATH"]), SONNET_DIR="")
        p.start(), self.addCleanup(p.stop)

    @SHELL
    def test_a_goal_is_searched_in_whole_cells(self):
        self.em()
        file = self.project(DIMENSION)
        said = self.rfsolve("sweep", file, "--vary", "stub=2:3mm", "--no-mesh-check", "--goal", "S21 -3 falling = 4.8", "--solve")
        self.assertRegex(said, r"stub = 2\.7 mm puts .* at 4\.79")
        text = next((self.dir / "filter_sweep").glob("report_*/*.md")).read_text(encoding="utf-8")
        self.assertIn("## The answer", text)
        self.assertIn("The project with these values: `sonnet/stub-2.7/filter.sonx`", text)
        self.assertIn("For your own use: this report holds results of Sonnet", text)
        said = self.rfsolve("sweep", file, "--vary", "stub=2:3mm", "--no-mesh-check", "--goal", "S21 -3 falling = 4.75", "--solve", ok=False)
        self.assertIn("stub in steps of 0.1 mm", said)
        said = self.rfsolve("sweep", file, "--vary", "stub=2:3mm", "--vary", "h_sub=0.4:0.6mm", "--no-mesh-check", "--goal", "S21 -3 falling = 4.8", "--solve")
        self.assertIn("meets the goal", said)

    def test_a_goal_without_sonnet_here_goes_on_step_by_step(self):
        go = ("sweep", self.project(DIMENSION), "--vary", "stub=2:3mm", "--no-mesh-check", "--goal", "S21 -3 falling = 4.8")
        here, edge, steps = self.dir / "filter_sweep/sonnet", lambda c: 7.5 - float(c.split("-")[1]) if "-" in c else 5, 0
        with mock.patch.dict(os.environ, SONNET_DIR="", PATH="/usr/bin:/bin"):
            while "Report: " not in (said := self.rfsolve(*go)):
                steps += 1
                self.assertLess(steps, 6, said)
                for c in re.findall(r"To solve: (.*)", said)[-1].split(", "):
                    self.solved(here / c, edge(c))
        self.assertGreater(steps, 1)
        self.assertRegex(said, r"stub = 2\.7 mm puts")

    @SHELL
    @KICAD
    def test_sonnet_is_a_solver_like_the_others(self):
        self.em()
        board = self.dir / "b.kicad_pcb"
        board.write_bytes((CORE.parents[1] / "circuits/open-stub/open_stub.kicad_pcb").read_bytes())
        said = self.rfsolve("run", board, "--solvers", "sonnet", "--quality", "fast", "--band", "0.5:6", "--points", "101")
        self.assertRegex(said, r"Sonnet \(MoM in a box\)[\s\S]*Sonnet 19\.0\.1")
        self.assertTrue((self.dir / "b_results/sonnet/board.sonx").exists())
        self.assertIn("results of Sonnet", (self.dir / "b_results/report.md").read_text(encoding="utf-8"))
        with mock.patch.dict(os.environ, PATH="/usr/bin:/bin"):
            said = self.rfsolve("run", board, "--solvers", "sonnet", "--quality", "fast", "--band", "0.5:6", ok=False)
        self.assertIn("no Sonnet on this computer", said)

    @SHELL
    @KICAD
    def test_run_gives_sonnet_the_project_itself(self):
        """Named as the design, a project is solved with its own cells and box, unless an option changes the board."""
        self.em()
        f = self.project()
        before = f.read_bytes()
        said = self.rfsolve("run", f, "--solvers", "sonnet", "--points", "21")
        self.assertIn("Sonnet solves a copy of your project", said)
        copy = self.dir / "filter_sonx_results/sonnet/filter.sonx"
        self.assertEqual(changes(before, copy.read_bytes()), ['<OutputFiles Folder="."><Files>' + ns.FILE % 2 + "</Files></OutputFiles>"])
        self.assertIn("your own project, 200 x 100 cells of 0.1 x 0.1 mm", (self.dir / "filter_sonx_results/report.md").read_text(encoding="utf-8"))
        said = self.rfsolve("run", f, "--solvers", "sonnet", "--points", "21", "--quality", "fine")
        self.assertIn('<NumCells X="400" Y="200"/>', copy.read_text(encoding="utf-8"))
        said = self.rfsolve("run", f, "--solvers", "sonnet", "--points", "21", "--band", "1:12")
        self.assertRegex(said, "new project, made from the board.*1 to 12 GHz, which is not in its own of 1 to 11 GHz")
        self.assertTrue(copy.with_name("board.sonx").exists())
        said = self.rfsolve("run", f, "--solvers", "sonnet", "--points", "21", "--close-gaps", "0.05")
        self.assertRegex(said, "Not your project itself, because of --close-gaps")
        self.assertEqual(f.read_bytes(), before)

    def low_pass(self):
        """The low-pass with three parts, in the folder of the test."""
        (self.dir / "lc.kicad_pcb").write_bytes((CORE.parents[1] / "circuits/lc-lowpass/lc_lowpass.kicad_pcb").read_bytes())
        return self.dir / "lc.kicad_pcb"

    @SHELL
    @KICAD
    def test_parts_are_components_of_sonnet(self):
        import skrf
        self.em()
        board, more = self.low_pass(), ("--solvers", "sonnet", "--quality", "fast", "--band", "0.5:4", "--points", "21")
        self.assertRegex(self.rfsolve("run", board, *more), r"Sonnet \(MoM in a box\)")
        here = self.dir / "lc_results/sonnet"
        text = (here / "board.sonx").read_text(encoding="utf-8")
        self.assertEqual(sorted(re.findall(r'<Component Type="DATAFILE" Name="(\w+)"', text)), ["C1", "L1", "L2"])
        self.assertEqual(sorted(int(n) for n in re.findall(r'PortNum="(\d+)"', text)), [3, 4, 5, 6, 7, 8])
        self.assertEqual(text.count('Orientation="BOTTOM"'), 1)                      # only C1 stands across the line
        n = skrf.Network(str(here / "board_C1.s2p"))                                # 3.6 pF, its loss and 0.25 nH in series, between two ports of 50 ohm
        w = 2 * math.pi * n.f
        z = 100 * n.s[:, 0, 0] / n.s[:, 1, 0]
        self.assertLess(max(abs(z.imag - (w * 0.25e-9 - 1 / (w * 3.6e-12)))), 0.01)
        said = self.rfsolve("run", board, *more, "--part", "C1=" + str(here / "board_C1.s2p"), "--out", self.dir / "b")
        self.assertNotIn("skipped: ", said)
        again = skrf.Network(str(self.dir / "b/sonnet/board_C1.s2p"))
        self.assertLess(abs(again.s - n.s).max(), 1e-4)                             # the file of a maker comes through as it was

    @KICAD
    def test_to_sonnet_does_not_replace_the_file_of_a_maker(self):
        go = ("to-sonnet", self.low_pass(), "--band", "0.5:4", "--out", self.dir / "lc.sonx")
        self.rfsolve(*go), self.rfsolve(*go, "--force")                              # its own files may be replaced
        (self.dir / "lc_C1.s2p").write_text("# GHz S RI R 50\n")
        self.assertIn("was not written by rfsolve", self.rfsolve(*go, "--force", ok=False))
        self.assertEqual((self.dir / "lc_C1.s2p").read_text(), "# GHz S RI R 50\n")

    @SHELL
    @KICAD
    def test_values_of_parts_are_swept_with_sonnet(self):
        self.em()
        go = ("sweep", self.low_pass(), "--band", "0.5:4", "--solver", "sonnet", "--quality", "fast", "--vary", "C1=3,4.2pF", "--no-mesh-check", "--solve")
        self.assertIn("Report: ", self.rfsolve(*go))
        here = self.dir / "lc_sweep/sonnet"
        self.assertNotEqual((here / "C1-3pF_C1.s2p").read_text(), (here / "C1-4.2pF_C1.s2p").read_text())
        self.assertNotIn("1/3", self.rfsolve(*go))                                  # all are solved
        (here / "nominal_C1.s2p").unlink(), (here / "nominal.sonx").unlink()
        self.assertRegex(self.rfsolve(*go), r"1/1  nominal +\d+ s")                  # solved again in the same folder

    @KICAD
    def test_an_ideal_part_keeps_its_value_in_the_project(self):
        import write_sonnet
        from shapely.geometry import box
        str_ = lambda *p: str(p)
        e = dict(ref="R1", ny="x", type="R", value=47.0, pads=[[1.0, 0.5], [3.0, 0.5]], start=[1.0, 0.2], stop=[3.0, 0.8])
        text, files = write_sonnet.component(e, 1, box(0, 0, 1.5, 1).union(box(2.5, 0, 4, 1)), (0.1, 0.1), (1, 2), lambda x, y: "(%g,%g)" % (1000 * x, 1000 * y), "board")
        self.assertIn('Type="RES"', text), self.assertIn("<Value>47</Value>", text), self.assertEqual(files, {})
        self.assertIn("<Center>(1500,500)</Center>", text), self.assertIn("<Center>(2500,500)</Center>", text)
        for other in (dict(e, open=True), dict(e, value=0.0)):                       # the old value of a part that is open does not come back
            text, files = write_sonnet.component(other, 1, box(0, 0, 1.5, 1).union(box(2.5, 0, 4, 1)), (0.1, 0.1), (1, 2), str_, "board")
            self.assertNotIn("<Value>", text)
            self.assertEqual(files["board_R1.s2p"].splitlines()[2].split()[1:4], ["1", "0", "0"] if other.get("open") else ["0", "0", "1"])
        for metal, words in ((box(0, 0, 4, 1), "joined"), (box(0, 0, 1.5, 1), "none under a pad")):
            with self.assertRaisesRegex(SystemExit, words):
                write_sonnet.component(e, 1, metal, (0.1, 0.1), (1, 2), str_, "board")

    @SHELL
    def test_a_warning_about_a_component_is_a_failure(self):
        import sonnet_run
        self.em()
        file = self.project()
        t = file.read_text(encoding="utf-8")
        file.write_text(t.replace("</Objects>", "<Component><Value>13</Value></Component></Objects>", 1), encoding="utf-8")
        self.assertIn("<Value>13", file.read_text(encoding="utf-8"))
        self.assertIn("did not understand a component", self.rfsolve("study", file, "--tolerance", "er=0.1", "--solve", ok=False))

    @SHELL
    def test_the_files_of_components_go_along_with_the_copies(self):
        self.em()
        file, part = self.project(), self.dir / "cap.s2p"
        t = file.read_text(encoding="utf-8")
        file.write_text(t.replace("</Objects>", '<Component Type="DATAFILE" Name="C9"><File>cap.s2p</File></Component></Objects>', 1), encoding="utf-8")
        go = ("study", file, "--tolerance", "er=0.1", "--solve")
        self.assertIn("there is no such file", self.rfsolve(*go, ok=False))
        part.write_text("# GHz S RI R 50\n1 0 0 1 0 1 0 0 0\n9 0 0 1 0 1 0 0 0\n")
        self.assertIn("Report: ", self.rfsolve(*go))
        self.assertNotIn("To solve", self.rfsolve(*go))
        part.write_text("# GHz S RI R 50\n1 0 0 1 0 1 0 0 0\n8 0 0 1 0 1 0 0 0\n")
        self.assertIn("To solve: nominal, er-low, er-high", self.rfsolve(*go))       # another part: all once more, in the same folders

    @SHELL
    @QUCS
    def test_a_schematic_is_swept_and_searched_with_sonnet(self):
        self.em()
        (self.dir / "s.sch").write_bytes((CORE.parents[1] / "circuits/shorted-stubs/shorted_stubs.sch").read_bytes())
        go = ("sweep", self.dir / "s.sch", "--band", "1:12", "--solver", "sonnet", "--quality", "fast", "--vary", "Ls=7,9mm")
        self.assertIn("Report: ", self.rfsolve(*go, "--solve"))
        first = (self.dir / "s_sweep/sonnet/nominal.sonx").stat().st_mtime_ns
        edge = lambda said: [float(x) for x in re.findall(r"Ls = [\d.]+ mm: ([\d.]+) GHz", said)]
        said = self.rfsolve(*go, "--goal", "S21 -3 falling = 7", "--solve", ok=None)
        self.assertGreater(len(edge(said)), 3, said)
        self.assertEqual((self.dir / "s_sweep/sonnet/nominal.sonx").stat().st_mtime_ns, first)        # one more case changes no other

    @SHELL
    def test_run_all_skips_what_is_solved(self):
        self.rfsolve("study", self.project(), "--tolerance", "er=0.1")
        here = self.dir / "filter_study/sonnet"
        (self.dir / "em").write_text("#!/bin/sh\necho solved > ${1%.sonx}.s2p\n")
        (self.dir / "em").chmod(0o755)
        os.utime(here / "nominal/filter.sonx", (1, 1))
        (here / "nominal/filter.s2p").write_text("")
        run = lambda: subprocess.run([here / "run_all.sh"], env=dict(os.environ, PATH="%s:%s" % (self.dir, os.environ["PATH"])), capture_output=True, text=True).stdout.split()
        self.assertEqual(run(), ["er-low", "er-high", "mesh"])
        self.assertEqual(run(), [])

    def test_other_formats_and_options_say_what_to_do(self):
        for name, words in (("a.gds", "gds_and_dxf"), ("a.hzn", "vary")):
            (self.dir / name).write_text("")
            self.assertIn(words, self.rfsolve("study", self.dir / name, "--tolerance", "er=1", ok=False))
        file = self.project()
        self.assertIn("leave this option out", self.rfsolve("study", file, "--tolerance", "er=0.1", "--band", "1:2", ok=False))
        self.assertIn("holes are not moved", self.rfsolve("study", file, "--tolerance", "shift=0.1", ok=False))


if __name__ == "__main__":
    unittest.main()
