"""Tolerances and sweeps of a Sonnet project in its own format: `rfsolve study x.sonx` and `rfsolve sweep x.sonx`.

A case is a copy of the project in which only the chosen values differ. Box, cells, mesh, ports, reference planes and everything that rfsolve does not know stay as they were, byte for byte.
The owner solves the copies with Sonnet; what it saved beside a copy is read. Measuring and reports are those of `study` and `sweep`.

Dimension parameters (variables with a GeoVar) are only given their new value: em moves the points itself, tried with em 19.54 on 2027-01-01. `_moved` repeats that for our pictures alone.
"""
import hashlib
import io
import math
import os
import re
import shlex
from pathlib import Path
from types import SimpleNamespace
from xml.parsers import expat

from shapely.geometry import LineString, MultiPolygon, Polygon, box
from shapely.ops import unary_union

import goal
import read_sonnet
from read_sonnet import children, deep, first, local, points

TAG = re.compile(rb"""<[^\s>/]+(?:\s+[^\s=>/]+\s*=\s*(?:"[^"]*"|'[^']*'))*\s*/?>""")
BOARD = ("height", "er", "tand", "copper", "etch")                          # the tolerances of a study that a project can have here
FILE = ('<File Type="TOUCH" Name="$BASENAME.s%dp" UseInterpolatedData="TRUE" IncludeComments="FALSE" Precision="15" Parameter="S" Format="RI">'
        '<Terminations Type="STD" Single="TRUE"><Port Rp="50" Xp="0" Lp="0" Cp="0"/></Terminations></File>')
RUN = """#!/bin/sh
# Solves each project here that has no result yet, one after the other, with your own Sonnet licence. rfsolve does the same with --solve.
cd "$(dirname "$0")" || exit 1
for f in %s; do
    d=${f%%/*}
    [ -n "$(find "$d" -maxdepth 1 -name '*.s[0-9]*p' -newer "$f")" ] && continue
    echo "$d"
    (cd "$d" && { soncmd -clean "${f##*/}" 2>/dev/null; em "${f##*/}"; }) || echo "FAILED: $f"
done
"""


def is_project(path):
    return Path(path).suffix.lower() == ".sonx"


def _number(v):
    return "%.12g" % v


def polygons_of(g):
    return [p for p in getattr(g, "geoms", [g]) if p.geom_type == "Polygon" and p.area > 1e-9]


class Native:
    word, program, words, coarse = "project", "Sonnet", goal.SONNET, None      # the last two: for a search

    def __init__(self, path):
        self.path = Path(path)
        self.data = self.path.read_bytes()
        self.p = read_sonnet.Project(self.path)
        starts, parser = [], expat.ParserCreate()
        parser.StartElementHandler = lambda *_: starts.append(parser.CurrentByteIndex)
        parser.Parse(self.data, True)
        self.at = dict(zip(self.p.root.iter(), starts))                     # where each element begins in the file
        p, self.notes, self.lengths = self.p, [], set()                     # lengths: variables without a unit that somebody gave one
        b = first(p.geo, "Box")
        self.size = [p.value(first(b, "Size").get(k), "The size of the box") * p.mm for k in "XY"]
        self.cells = [p.value(first(b, "NumCells").get(k), "The number of cells") for k in "XY"]
        self.cell = [s / n for s, n in zip(self.size, self.cells)]
        sym = first(b, "Symmetry")
        self.symmetric = sym is not None and sym.get("On") == "TRUE"
        self.levels = sorted(children(p.geo, "Level"), key=lambda l: int(l.get("Number")))
        self.variables = {v.get("Name"): v for v in children(p.geo, "Variable") if (v.get("Name") or "").lower() in p.names}
        ports = {abs(int(q.get("Number"))) for q in deep(p.geo, "Port")}
        if not ports:
            raise SystemExit("%s has no ports." % self.path.name)
        self.nports = len(ports)
        self.level = next((i for i, l in enumerate(self.levels) if any(deep(q, "Port") for q in deep(l, "PlanarPolygon"))), None)
        self.stack, self.why = self._stack()
        self.off, sweeps = [], first(p.root, "Sweeps")
        if sweeps is not None and sweeps.get("SweepVariables") == "TRUE":
            on = sorted({v.get("Name") or "?" for s in children(sweeps, "Set") if s.get("On") != "FALSE" for v in deep(s, "SweptVar") if v.get("On") == "TRUE"})
            if on:
                self.notes.append("the project sweeps %s itself. That is switched off in the copies, so that each gives one result" % ", ".join(on))
                self.off = [v for v in deep(sweeps, "SweptVar") if v.get("On") == "TRUE"]
        if "OPT" in ((first(p.root, "Control", "SweepType").text or "") if first(p.root, "Control", "SweepType") is not None else ""):
            raise SystemExit("%s is set to optimize. Choose an analysis of frequencies in Sonnet and save." % self.path.name)
        self.output = self._output()

    # ---- what there is

    def _metal(self, project, i):
        g = unary_union([s for s, _, _ in project.polygons(self.levels_of(project)[i], self.size)])
        return read_sonnet.mirrored(g, self.size[1] / 2) if self.symmetric else g

    @staticmethod
    def levels_of(project):
        return sorted(children(project.geo, "Level"), key=lambda l: int(l.get("Number")))

    def thick(self, i, project=None):
        p = project or self.p
        return p.value(first(self.levels_of(p)[i], "DielectricMaterialModel").get("Thickness"), "The thickness of level %d" % i) * p.mm

    def _stack(self):
        """The levels whose dielectric is the board: from the ports down to the next metal or the bottom of the box, or up, if there is only air below."""
        if self.level is None:
            return [], "its ports are not on a metal level"
        metal = [bool(deep(l, "PlanarPolygon")) for l in self.levels]
        n, f = len(metal), sum(self.p.band()) / 2 if self.p.band() else 1.0
        down = range(self.level + 1, next((i for i in range(self.level + 1, n) if metal[i]), n - 1) + 1)
        above = next((i for i in range(self.level - 1, -1, -1) if metal[i]), None)
        up = range(above + 1, self.level + 1) if above is not None else []
        for way in (down, up):
            way = [i for i in way if self.thick(i) > 0]
            try:
                if any(self.p.material(self.levels[i].get("MaterialName"), f)[0] > read_sonnet.AIR for i in way):
                    return way, None
            except SystemExit as e:
                return [], str(e)
        return [], "there is no dielectric other than air between its ports and the next metal"

    def _dielectric(self, i):
        name = self.levels[i].get("MaterialName")
        return next(d for d in children(self.p.geo, "Dielectric") if name in (d.get("Name"), d.get("MacroID")))

    def _copper(self):
        """[(element with the thickness, mm)] of the metal at the ports."""
        out = [(m, self.p.value(m.get("Thickness"), "The thickness of the metal") * self.p.mm) for t in deep(self.levels[self.level], "PlanarTechLayer") if deep(t, "PlanarPolygon")
               for m in [first(t, "PlanarMaterialModel")] if m is not None and m.get("Thickness")]
        return [x for x in out if x[1] > 0]

    def _output(self):
        """What has to be added so that Sonnet writes a Touchstone file beside the project: [(from, to, text)]."""
        o = first(self.p.root, "OutputFiles")
        good = [f for f in deep(o, "File") if f.get("Type") in ("TOUCH", "TS") and f.get("Parameter") == "S"] if o is not None else []
        if good:
            if (o.get("Folder") or ".") not in (".", "./") or any("/" in (f.get("Name") or "") or "\\" in (f.get("Name") or "") for f in good):
                raise SystemExit("%s writes its results to a folder of its own, so the copies would overwrite each other. Set the output folder to the folder of the project in Sonnet and save." % self.path.name)
            return []
        self.notes.append("the project writes no Touchstone file of S-parameters. The copies get that one entry more: $BASENAME.s%dp" % self.nports)
        new = (FILE % self.nports).encode()
        if o is None:
            end = self.data.rindex(b"</")
            return [(end, end, b'<OutputFiles Folder="."><Files>' + new + b"</Files></OutputFiles>\n")]
        files = first(o, "Files")
        e = files if files is not None else o
        a, z = self._tag(e)
        if files is None:
            new = b"<Files>" + new + b"</Files>"
        if not self.data[a:z].endswith(b"/>"):
            return [(z, z, new)]
        name = re.match(rb"<([^\s/>]+)", self.data[a:z])[1]
        return [(a, z, self.data[a:z - 2].rstrip() + b">" + new + b"</" + name + b">")]

    # ---- changing the file

    def _tag(self, e):
        m = TAG.match(self.data, self.at[e])
        if not m:
            raise SystemExit("%s: <%s> is written in a way that is not understood." % (self.path.name, local(e)))
        return m.start(), m.end()

    def _set(self, e, name, value):
        a, z = self._tag(e)
        m = re.search(rb"\s" + name.encode() + rb"""\s*=\s*(["'])(.*?)\1""", self.data[a:z], re.S)
        return a + m.start(2), a + m.end(2), (value if isinstance(value, str) else _number(value)).encode()

    def sizes(self):
        """{name: (formula, value in SI, is it a length)} of the variables that the project uses."""
        p = self.p
        used = [(v, e, k) for e in p.root.iter() if local(e) not in ("SweptVar", "Variable") for k, v in e.attrib.items() if k not in ("Name", "MacroID", "MaterialName", "Description")]
        uses = lambda text, n: re.search(r"(?<![\w.])%s(?![\w.])" % re.escape(n), text or "", re.I)
        length = {n for n, v in self.variables.items() if v.get("Units") == "LENGTH" or first(v, "GeoVar") is not None and "DIR" in (first(v, "GeoVar").get("Direction") or "")}
        length |= self.lengths | {n for n in self.variables for t, e, k in used if k in ("Thickness", "RefLength") and uses(t, n) or local(e) == "Size" and uses(t, n)}
        live = {n for n, v in self.variables.items() if first(v, "GeoVar") is not None or any(uses(t, n) for t, _, _ in used)}
        for _ in self.variables:                                            # a name that only feeds another name
            live |= {n for n in self.variables for m in live if m != n and uses(self.variables[m].get("Value"), n)}
        return {n: (v.get("Value"), p.names[n.lower()] * (p.mm * 1e-3 if n in length else 1), n in length) for n, v in self.variables.items() if n in live}

    def _edits(self, change):
        """change: {parameter of a study: difference, or ("=", value in SI) for a variable}. Lengths of a parameter in mm."""
        p, out = self.p, []
        names = self.sizes()
        for n, v in change.items():
            if isinstance(v, tuple):
                out.append(self._set(self.variables[n], "Value", v[1] / (p.mm * 1e-3 if names[n][2] else 1)))
        board = {n: v for n, v in change.items() if not isinstance(v, tuple)}
        if set(board) & {"height", "er", "tand"} and not self.stack:
            raise SystemExit("%s: height, er and tand are not clear, because %s. Give the variable of the project that holds the value instead." % (self.path.name, self.why))
        base = self.nominal()
        if board.get("height"):
            k = 1 + board["height"] / base["height"]
            out += [self._set(first(self.levels[i], "DielectricMaterialModel"), "Thickness", self.thick(i) * k / p.mm) for i in self.stack]
            size, total = first(p.geo, "Box", "Size"), sum(self.thick(i) for i in range(len(self.levels)))
            if size.get("Z") and abs(p.value(size.get("Z"), "The height of the box") * p.mm - total) < 1e-6 * total:       # some projects say 0 there
                out.append(self._set(size, "Z", (total + board["height"]) / p.mm))
        for d in {id(x): x for x in map(self._dielectric, self.stack)}.values() if board.get("er") or board.get("tand") else ():
            for what, n in (("Eps", "er"), ("Tan", "tand")):
                if not board.get(n):
                    continue
                e = first(d, what)
                holds = [q for q in (e.iter() if e is not None else ()) if q.get("Value")]
                if not holds or deep(e, "Table") or any(re.search(r"\bfreq\b", q.get("Value"), re.I) or q.get("Value").lower() in [x.lower() for x in p.at] for q in holds):
                    raise SystemExit("%s: the %s of %s is missing or changes with the frequency, so it has no tolerance here. Give a variable of the project instead." % (self.path.name, n, d.get("Name")))
                for q in holds:
                    v = p.value(q.get("Value"), what)
                    out.append(self._set(q, "Value", v * (1 + board["er"] / base["er"]) if n == "er" else max(0.0, v + board["tand"])))
        if board.get("copper"):
            if not self._copper():
                raise SystemExit("%s: the metal at the ports has no thickness, so copper has no tolerance." % self.path.name)
            out += [self._set(m, "Thickness", (t + board["copper"]) / p.mm) for m, t in self._copper()]
        if board.get("etch"):
            out += self._etch(board["etch"] / 2)
        return out

    def text(self, change, finer=1):
        edits = self._edits(change) + self.output + [self._set(v, "On", "FALSE") for v in self.off]
        if finer != 1:
            n = first(self.p.geo, "Box", "NumCells")
            edits += [self._set(n, k, v * finer) for k, v in zip("XY", self.cells)]
        data = self.data
        edits.sort(key=lambda e: e[0])
        if any(a[1] > b[0] for a, b in zip(edits, edits[1:])):
            raise SystemExit("%s: two of the changes are at the same place of the project. Vary only one of them." % self.path.name)
        for a, z, new in reversed(edits):
            data = data[:a] + new + data[z:]
        return data

    def _etch(self, e):
        """Every edge of the metal at the ports moves out by e mm (in, below 0). The corners keep their number and order, so ports and reference planes stay on theirs."""
        p, (X, Y) = self.p, self.size
        shapes = [x for x in p.polygons(self.levels[self.level], self.size)]
        ids = {q.get("Id") for _, q, _ in shapes}
        for n, v in self.variables.items():
            if any(r.get("Id") in ids for r in deep(v, "Reference")):
                raise SystemExit("%s: the metal at the ports has dimension parameters, which move its corners themselves. Give a tolerance for them in place of etch, for example --tolerance %s=0.02mm" % (self.path.name, n))
        if len({id(t) for _, _, t in shapes}) > 1:
            self.notes.append("the metal at the ports is on %d technology layers. All of them are etched the same" % len({id(t) for _, _, t in shapes}))
        tol, far = 1e-6 * max(X, Y), 2.5 * abs(e)
        walls = [0.0, X], [0.0, Y] + ([Y / 2] if self.symmetric else [])
        out, new, ends = [], [], []
        for g, q, _ in shapes:
            c = [(x * p.mm, y * p.mm) for x, y in points(q)]
            closed = math.dist(c[0], c[-1]) < tol
            c = c[:-1] if closed else c
            turn = 1 if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(c, c[1:] + c[:1])) > 0 else -1
            beside = unary_union([o for o, r, _ in shapes if r is not q]).buffer(tol, join_style=2)
            port = {int(t.get("Vertex")) % len(c) for t in deep(q, "Port")}
            lines = []
            for i, (a, b) in enumerate(zip(c, c[1:] + c[:1])):
                l = math.dist(a, b)
                if l < tol:
                    lines.append(None)
                    continue
                n = (turn * (b[1] - a[1]) / l, turn * (a[0] - b[0]) / l)
                wall = any(abs(a[k] - w) < tol and abs(b[k] - w) < tol for k in (0, 1) for w in walls[k])
                out_ = LineString([(a[0] + 2 * tol * n[0], a[1] + 2 * tol * n[1]), (b[0] + 2 * tol * n[0], b[1] + 2 * tol * n[1])])
                move = 0.0 if wall or i in port else far if out_.within(beside) else e      # an edge inside other metal is none: it goes deeper, so that no slit opens
                if wall or i in port:
                    ends.append(Polygon([a, b, (b[0] + far * n[0], b[1] + far * n[1]), (a[0] + far * n[0], a[1] + far * n[1])]))
                lines.append(((a[0] + move * n[0], a[1] + move * n[1]), ((b[0] - a[0]) / l, (b[1] - a[1]) / l), n, move))
            moved = []
            for i, v in enumerate(c):
                one = next(l for l in (lines[(i - k) % len(c)] for k in range(1, len(c) + 1)) if l)
                two = next(l for l in (lines[(i + k) % len(c)] for k in range(len(c))) if l)
                cross = one[1][0] * two[1][1] - one[1][1] * two[1][0]
                if abs(cross) < 1e-6:
                    far_ = max(one[3], two[3], key=abs)                     # one straight edge in two pieces. The check below finds it when they differ
                    moved.append((v[0] + far_ * two[2][0], v[1] + far_ * two[2][1]))
                else:
                    t = ((two[0][0] - one[0][0]) * two[1][1] - (two[0][1] - one[0][1]) * two[1][0]) / cross
                    moved.append((one[0][0] + t * one[1][0], one[0][1] + t * one[1][1]))
            new.append(Polygon(moved))
            out += self._points(q, c, moved, closed)
        # the same with shapely, which does not keep the corners: the line goes on through walls and ports
        metal, sheet = unary_union([g for g, _, _ in shapes]), box(0, 0, X, Y / 2 if self.symmetric else Y)
        stay = unary_union([o.buffer(abs(e) + tol, cap_style=2, join_style=2) if e > 0 else o for o in ends]) if ends else Polygon()
        want = unary_union([metal, *ends]).buffer(tol, join_style=2).buffer(e - tol, join_style=2)
        got = unary_union([n.buffer(0) for n in new])
        wrong = got.symmetric_difference(want).intersection(sheet).difference(stay).buffer(-0.1 * abs(e))
        folded = next((n for n in new if not n.is_valid), None)
        if folded is not None or wrong.area > 0:
            x, y = (wrong.representative_point() if wrong.area > 0 else folded.centroid).coords[0]
            raise SystemExit("%s: its edges cannot be etched by %.4g mm without other corners, near x = %.4g, y = %.4g mm (y down from the top). A gap closes, or pieces of metal meet in the middle of an edge. "
                             "Join the pieces in Sonnet, or use the board: rfsolve from-sonnet" % (self.path.name, abs(e), x, y))
        pieces = lambda g: (len(polygons_of(g)), sum(len(q.interiors) for q in polygons_of(g)))
        if pieces(got) != pieces(metal.buffer(tol, join_style=2)):
            raise SystemExit("%s: with lines %+.4g mm wider a gap closes, or a line breaks or vanishes. That is another circuit." % (self.path.name, 2 * e))
        return out

    def _points(self, q, old, new, closed):
        """The moved corners in place of the old ones, each in its own <Points>; a number that does not change stays as it is written."""
        out, i = [], 0
        for e in children(q, "Points"):
            a = self._tag(e)[1]
            for m in re.finditer(rb"\(\s*([-+.\deE]+)\s*,\s*([-+.\deE]+)\s*\)", self.data[a:self.data.index(b"</", a)]):
                k = i % len(new)
                out += [(a + m.start(j + 1), a + m.end(j + 1), _number(round(new[k][j] / self.p.mm, 9)).encode()) for j in (0, 1) if abs(new[k][j] - old[k][j]) > 1e-9]
                i += 1
        return out

    # ---- what a case looks like

    def nominal(self):
        if not hasattr(self, "_nominal"):
            f = sum(self.p.band()) / 2 if self.p.band() else 1.0
            m = [(self.thick(i), *self.p.material(self.levels[i].get("MaterialName"), f)[:2]) for i in self.stack]
            h, cu = sum(t for t, _, _ in m), self._copper() if self.level is not None else []
            self._nominal = {"height": h, "er": h / sum(t / e for t, e, _ in m) if m else 0.0, "etch": 0.0, "tand": max([t for _, _, t in m], default=0.0), "copper": max([t for _, t in cu], default=0.0),
                             "shift_x": 0.0, "shift_y": 0.0, "drill": 0.0, **{n: v * (1e3 if l else 1) for n, (_, v, l) in self.sizes().items() if n not in BOARD}}
        return self._nominal

    def _moved(self, project):
        """The corners that the dimension parameters of a changed copy move, for our pictures: {(polygon, corner): [x, y] in mm}."""
        out = {}
        for n, v in self.variables.items():
            by = (project.names[n.lower()] - self.p.names[n.lower()]) * self.p.mm
            for g in children(v, "GeoVar") if by else ():
                k = {"XDIR": 0, "YDIR": 1}.get(g.get("Direction"))
                refs = {r.get("Point"): (r.get("Id"), int(first(r, "Index").get("Vertex"))) for r in children(g, "Reference")}
                where = {q.get("Id"): points(q) for q in deep(self.p.geo, "PlanarPolygon")}
                if k is None or set(refs) != {"1", "2"} or any(i not in where or j >= len(where[i]) for i, j in refs.values()):
                    self.notes.append("how %s moves the metal is not drawn here" % n)
                    continue
                one, two = (where[i][j][k] for i, j in (refs["1"], refs["2"]))
                by_ = by if two >= one else -by
                for s, part in (("1", -by_ / 2), ("2", by_ / 2)) if g.get("Type") == "SYMMETRIC" else (("2", by_),):
                    more = [(r.get("Id"), int(x.get("Vertex"))) for t in children(g, "PointSet") if t.get("Set") == s for r in children(t, "Reference") for x in children(r, "Index")]
                    for c in {refs[s], *more}:
                        out.setdefault(c, [0.0, 0.0])[k] += part
        return out

    def design(self, change):
        """What the pictures and the reports need of a case."""
        q = read_sonnet.Project(io.BytesIO(self.text(change))) if change else self.p
        level = self.level if self.level is not None else next(i for i, l in enumerate(self.levels) if deep(l, "PlanarPolygon"))
        move = self._moved(q) if change else {}
        shapes = []
        for e in deep(self.levels_of(q)[level], "PlanarPolygon"):
            c = [(x * q.mm + move.get((e.get("Id"), i), (0, 0))[0], y * q.mm + move.get((e.get("Id"), i), (0, 0))[1]) for i, (x, y) in enumerate(points(e))]
            if len(c) > 2:
                shapes.append(Polygon(c).buffer(0))
        g = unary_union(shapes)
        g = read_sonnet.mirrored(g, self.size[1] / 2) if self.symmetric else g
        up = MultiPolygon([Polygon([(x, self.size[1] - y) for x, y in s.exterior.coords], [[(x, self.size[1] - y) for x, y in r.coords] for r in s.interiors]) for s in polygons_of(g)])
        return SimpleNamespace(copper=up, ports=[dict(name="origin", x=0.0, y=0.0)], vias=[], parts=[], box=None, model={}, warnings=[], nominal=self.nominal(), native=True)

    def grid(self, moved):
        """A warning, if an edge moves by less than a few cells. moved: {what: mm that one edge moves}."""
        small = {n: v for n, v in moved.items() if 0 < v < 3 * max(self.cell) and max(abs(v / c - round(v / c)) for c in self.cell) > 0.02 or 0 < v < 0.98 * max(self.cell)}
        if not small:
            return None
        return ("Sonnet fills whole cells, here %.4g x %.4g mm, and an edge moves by only %s. Between two cells the change can be lost or look too large. Make the cells of the original smaller, or the change a multiple of them"
                % (*self.cell, ", ".join("%.4g mm (%s)" % (v, n) for n, v in small.items())))

    def edge(self, name, change):
        """How far a variable with a dimension parameter moves one edge, mm."""
        g = first(self.variables[name], "GeoVar")
        return 0.0 if g is None else abs(change) / (2 if g.get("Type") == "SYMMETRIC" else 1)

    def step(self, name):
        """The change of a dimension parameter that moves each edge by one whole cell, m. None for other variables. Sonnet fills whole cells, so a smaller change says nothing."""
        g = first(self.variables[name], "GeoVar")
        if g is None:
            return None
        way = g.get("Direction") or ""
        return 1e-3 * (2 if g.get("Type") == "SYMMETRIC" else 1) * (self.cell["XY".index(way[0])] if way in ("XDIR", "YDIR") else max(self.cell))


# ---- the copies and their results

def beside(native):
    """{name: content} of the files that components of the project read, such as the S-parameters of a capacitor. A copy needs them too."""
    out = {}
    for e in (f for c in deep(native.p.geo, "Component") for f in children(c, "File")):
        name = (e.text or "").strip()
        if not name or Path(name).is_absolute():                            # that one is found from everywhere
            continue
        f = native.path.parent / name
        if ".." in Path(name).parts or not f.is_file():
            raise SystemExit("%s: a component reads %s, and %s. Put the file beside the project" % (native.path.name, name, "there is no such file" if not f.is_file() else "that is outside of the folder of the project"))
        out[name] = f.read_bytes()
    return out


def collect(native, texts, out):
    """Write the copies, each in a folder of its own with the name of the original, and take the results that are there: {case: Touchstone file}."""
    folder, files = out / "sonnet", {}
    folder.mkdir(parents=True, exist_ok=True)
    more = beside(native)
    for case, data in texts.items():
        here = folder / case
        here.mkdir(exist_ok=True)
        file, key, mark = here / native.path.name, here / "key", hashlib.sha256(data + b"".join(more[n] for n in sorted(more))).hexdigest()
        if not file.exists() or (key.read_text() if key.exists() else hashlib.sha256(file.read_bytes()).hexdigest()) != mark:
            file.write_bytes(data)
        key.write_text(mark)
        for n, content in more.items():                                     # older than the project, so that nobody takes one for a result
            (here / n).parent.mkdir(parents=True, exist_ok=True)
            (here / n).write_bytes(content)
            os.utime(here / n, ns=(file.stat().st_mtime_ns - 10 ** 9,) * 2)
        got = [f for f in here.glob("*.s%dp" % native.nports) if f.stat().st_mtime_ns >= file.stat().st_mtime_ns]
        if len(got) > 1:
            raise SystemExit("%s holds more than one result: %s. Keep the one that counts." % (here, ", ".join(sorted(f.name for f in got))))
        files.update({case: got[0]} if got else {})
    (folder / "run_all.sh").write_text(RUN % " ".join(shlex.quote("%s/%s" % (c, native.path.name)) for c in texts), encoding="utf-8")
    (folder / "run_all.sh").chmod(0o755)
    return files


def solved(a, native, texts, out, s, todo, tell, later=0):
    """({case: Touchstone file}, {case: why there is none}), or None: somebody has to solve them in Sonnet first. Solves them here if that is wanted. later: a search can ask for so many more."""
    import sonnet_run
    files, folder = collect(native, texts, out), out / "sonnet"
    open_ = [c for c in texts if c not in files]
    if not open_ or getattr(a, "so_far", False):
        return files, {c: "not solved yet" for c in open_}
    tell("%d copies of %s are in %s. To solve: %s" % (len(texts), native.path.name, folder, ", ".join(open_)))
    if sonnet_run.wanted(a, len(open_), later):
        a.solve = True                                                      # a search asks once
        new, failed = sonnet_run.solve({c: folder / c / native.path.name for c in open_}, True, out, s, todo, files, a, tell)
        return dict(files, **new), failed
    tell("Solve them with your own licence: run_all.sh there does all, one after the other. Or open each in Sonnet; its .s%dp belongs beside it. Then the same command again makes the report." % native.nports)
    sonnet_run.by_hand(a, out, s, todo)
    return None


def start(native, s, tell):
    """What the settings of a study say about a project that has its own."""
    b = native.p.band()
    s.update(solver="sonnet", band="%.6g:%.6g" % b if b else None)
    s["native"] = "changed copies of %s, with its own box, cells and settings" % native.path.name
    for n in native.notes:
        tell("NOTE: %s" % n)
    if native.stack:
        v = native.nominal()
        tell("%s: cells %.4g x %.4g mm. Board: level %s, %.4g mm, er %.4g, tan d %.3g; metal %.4g mm" % (
            native.path.name, *native.cell, ", ".join(map(str, native.stack)), v["height"], v["er"], v["tand"], v["copper"]))


def as_change(native, change):
    """The change of a study, a difference, as `text` wants it."""
    names = native.sizes()
    return {n: ("=", (native.nominal()[n] + v) * (1e-3 if names[n][2] else 1)) if n in names and n not in BOARD else v for n, v in change.items()}


def study_of(a, native, s, out, tell=print):
    import study
    names = {n: v for n, v in native.sizes().items() if n not in BOARD}
    for n in BOARD:
        if n in native.variables and n in s["tolerance"]:
            tell("NOTE: %s is the tolerance of the board here, not the variable of that name in the project" % n)
    bad = [n for n, t in s["tolerance"].items() if t["on"] and n in study.HOLES]
    if bad:
        raise SystemExit("%s: holes are not moved in a Sonnet project. Use the board: rfsolve from-sonnet %s, then rfsolve study on the result." % (", ".join(bad), native.path.name))
    for n, t in s["tolerance"].items():
        if t["on"] and n in names and names[n][2] and not re.search(r"[a-zµ%]\s*$", str(t["plus_minus"]), re.I):
            raise SystemExit("%s is a length: give its unit, for example %s=%smm" % (n, n, t["plus_minus"]))
    start(native, s, tell)
    d = native.design({})
    d.texts = lambda name, change: native.text(as_change(native, change), 2 if name == "mesh" else 1)
    d.case = lambda change: native.design(as_change(native, change))
    d.solved = lambda texts, todo: solved(a, native, texts, out, s, todo, tell)
    on, _ = study.amounts(s, d)
    for n in on:
        if n in ("height", "er", "tand", "copper") and not native.nominal()[n] and n != "tand":
            native._edits({n: 1e-3})                                        # says what is missing
    warn = native.grid({**({"etch": on["etch"] / 2} if "etch" in on else {}), **{n: native.edge(n, v) for n, v in on.items() if n in names}})
    if warn:
        d.warnings.append(warn)
        tell("WARNING: " + warn)
    d.warnings += native.notes
    return study.run(a, s, d, out, native.path.stem, "Sonnet, by its owner", tell)


def check_sweep(native, s, names):
    """Units of the sweep, and the cells."""
    import sweep
    moved = {}
    for n, v in s["sweep"].items():
        if not v["on"] or n not in names:
            continue
        x, unit = sweep.values(v["values"], n)
        if unit and not names[n][2]:
            native.lengths.add(n)
            names[n] = native.sizes()[n]
        if names[n][2] and not unit:
            raise SystemExit("%s is a length: give its unit, for example --vary %s=%smm" % (n, n, v["values"]))
        far = [abs(q - names[n][1]) * 1e3 for q in x if not math.isclose(q, names[n][1], rel_tol=1e-6)]
        moved[n] = native.edge(n, min(far, default=0))
    return native.grid(moved)
