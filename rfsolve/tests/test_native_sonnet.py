"""Tolerances and sweeps of a Sonnet project in its own format. Sonnet is not needed: a small project is written here, and made-up results stand for what it would save."""
import difflib
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CORE = Path(__file__).resolve().parents[1] / "core"
sys.path.insert(0, str(CORE))
import native_sonnet as ns                                          # noqa: E402
from needs import SHELL  # noqa: E402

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
        for name, words in (("a.wsg", "from-genesys"), ("a.dxf", "from-dxf"), ("a.hzn", "vary")):
            (self.dir / name).write_text("")
            self.assertIn(words, self.rfsolve("study", self.dir / name, "--tolerance", "er=1", ok=False))
        file = self.project()
        self.assertIn("leave this option out", self.rfsolve("study", file, "--tolerance", "er=0.1", "--band", "1:2", ok=False))
        self.assertIn("from-sonnet", self.rfsolve("study", file, "--tolerance", "er=0.1", "--solver", "mom25d", ok=False))
        self.assertIn("holes are not moved", self.rfsolve("study", file, "--tolerance", "shift=0.1", ok=False))


if __name__ == "__main__":
    unittest.main()
