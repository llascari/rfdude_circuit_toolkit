"""FreeCAD: a model with named sizes, for `rfsolve sweep` and for drawing on. Written only; `rfsolve sweep` reads such models.

Every line of the copper is a box. It does not hang on its neighbour but on places: the middle of each line, and each end, is a number x1, x2 ... or y1, y2 ... with a formula.
Lines that meet share a place. So a ring stays closed: the length of one of its lines has no name there and follows from the others.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import elements
import freecad as program
from formats.geometry import edge_distance, polygons
from formats.records import APPROXIMATED, NOTE, Dielectric, Layout, Message, Port, Refused, Signal, Via
from shapely.geometry import Point, box
from shapely.ops import unary_union

SCRIPT = Path(__file__).resolve().parents[2] / "extra" / "freecad_from_plan.py"
SAME = elements.SAME
JOINTS = ("bend", "tee", "cross")


def missing(read=False):
    return "" if program.program() else program.missing_text()


def mm(v):
    return "%.9g mm" % round(v, 9)


class Sizes:
    """The names, each with its value and what it is. One name for all widths and drills that are equal."""

    def __init__(self):
        self.all, self.count = [], {}

    def new(self, letter, value, what):
        self.count[letter] = self.count.get(letter, 0) + 1
        self.all.append([letter + str(self.count[letter]), round(value, 9), what])
        return "Sizes." + self.all[-1][0]

    def shared(self, letter, value, what):
        for n, v, _ in self.all:
            if re.fullmatch(letter + r"\d+", n) and abs(v - value) < SAME:
                return "Sizes." + n
        return self.new(letter, value, what)


class Places:
    """The places along x or y, and what ties them to each other: [(from, to, what lies between, as a formula or as (letter, what it is) for a new size)]."""

    def __init__(self, axis):
        self.axis, self.at, self.ties = axis, [], []

    def new(self, value):
        self.at.append(value)
        return len(self.at) - 1

    def tie(self, order, a, b, formula):
        """order: 0 a formula, 1 a fixed distance, 2 a gap, 3 a length. If a tie closes a ring, the later one follows from the others."""
        self.ties.append((order, len(self.ties), a, b, formula))

    def formulas(self, first, sizes):
        """[formula of each place]. `first` stays where it is."""
        root = list(range(len(self.at)))

        def of(k):
            while root[k] != k:
                k = root[k]
            return k
        tree = [[] for _ in self.at]
        for _, _, a, b, f in sorted(self.ties, key=lambda t: t[:2]):
            if of(a) != of(b):
                root[of(b)] = of(a)
                if isinstance(f, tuple):                                        # a new size: always a positive number
                    letter, what, minus = f                                     # minus: what the size leaves out, such as half the widths beside a gap
                    d = self.at[b] - self.at[a]
                    f = "%s%s" % (sizes.new(letter, abs(d) - minus[1], what), minus[0])
                    f = "(%s)" % f if d >= 0 else "-(%s)" % f
                tree[a].append((b, "+ (%s)" % f))
                tree[b].append((a, "- (%s)" % f))
        out, name = [None] * len(self.at), lambda k: "Places.%s%d" % (self.axis, k + 1)
        for start in [first, *range(len(self.at))]:                             # what is tied to nothing keeps its distance from the first place
            if out[start] is None:
                out[start] = mm(self.at[start])
                todo = [start]
                while todo:
                    a = todo.pop()
                    for b, f in tree[a]:
                        if out[b] is None:
                            out[b] = "%s %s" % (name(a), f)
                            todo.append(b)
        return out


def beside(at, wide, name, to, w, other):
    """The way from the middle of a line, `at` with width `wide`, to that of another one: a formula if they share an edge or the middle, else a number."""
    d = to - at
    if abs(d) < SAME:
        return "0 mm"
    for sign, half in (("", 1), ("-", -1)):
        if abs(d - half * (wide - w) / 2) < SAME:
            return "%s(%s - %s) / 2" % (sign, name, other)
    return mm(d)


def plan(layout):
    """What FreeCAD is to build, and the messages."""
    copper, under = layout.top.copper, layout.top.under
    if len(under) > 1:
        raise Refused("It has %d dielectrics under the copper. A FreeCAD model for `rfsolve sweep` has one" % len(under))
    pieces = elements.find(copper, [(p.x, p.y) for p in layout.ports], [(v.x, v.y, v.drill) for v in layout.vias], layout.height)
    sizes, x, y = Sizes(), Places("x"), Places("y")
    lines = [p for p in pieces if p.kind == "line"]
    along, across = (lambda l: x if l.along == "x" else y), (lambda l: y if l.along == "x" else x)
    span = lambda l, axis: (l.shape.bounds[0], l.shape.bounds[2]) if axis is x else (l.shape.bounds[1], l.shape.bounds[3])
    wide = {id(l): elements._width(l) for l in lines}
    for w in sorted({round(v, 6) for v in wide.values()}):
        n = sum(abs(v - w) < SAME for v in wide.values())
        sizes.shared("w", w, "width of %d line%s" % (n, "s" * (n > 1)))
    width = {k: sizes.shared("w", w, "") for k, w in wide.items()}
    middle = {id(l): across(l).new(sum(span(l, across(l))) / 2) for l in lines}
    ends, boxes, shapes, fixed = {}, [], [], []
    whole = unary_union([p.shape.buffer(1e-6, join_style="mitre") for p in pieces if p.kind == "line" or p.kind in JOINTS])

    def shape_of(piece, name):
        """A piece that keeps its size: its two places are the middle of its frame."""
        g = piece.shape.intersection(copper)
        for q in polygons(g):
            if q.area > 1e-9:
                x0, y0, x1, y1 = q.bounds
                k = (x.new((x0 + x1) / 2), y.new((y0 + y1) / 2))
                fixed.append((q, k))
                shapes.append(["%s %d" % (name, len(shapes) + 1), q, k])

    for p in pieces:
        if p.kind in JOINTS:
            x0, y0, x1, y1 = p.shape.bounds
            up, flat = ([l for l in p.parts if l.along == a] for a in "yx")
            if not up or not flat or any(id(l) not in wide for l in p.parts) or abs(p.shape.area - (x1 - x0) * (y1 - y0)) > 1e-6:
                shape_of(p, "Corner")                                           # a mitred bend
                continue
            a, b = (max(ls, key=lambda l: wide[id(l)]) for ls in (up, flat))    # the widest line of each way makes the joint
            if abs(wide[id(a)] - (x1 - x0)) > SAME or abs(wide[id(b)] - (y1 - y0)) > SAME:
                shape_of(p, "Joint")
                continue
            for main, rest, axis in ((a, up, x), (b, flat, y)):
                for l in rest:
                    if l is not main:
                        axis.tie(0, middle[id(main)], middle[id(l)], beside(axis.at[middle[id(main)]], wide[id(main)], width[id(main)], axis.at[middle[id(l)]], wide[id(l)], width[id(l)]))
            boxes.append(["%s %d" % (p.kind.capitalize(), len(boxes) + 1), (middle[id(a)], width[id(a)]), (middle[id(b)], width[id(b)])])
            for l in p.parts:
                axis = along(l)
                k = min((0, 1), key=lambda k: abs(span(l, axis)[k] - sum(span(p, axis)) / 2))
                ends[id(l), k] = middle[id(a if axis is x else b)]
        elif p.kind in ("other", "taper", "slant") or p.kind == "via" and p.shape.intersection(copper).difference(whole).area > 1e-6:      # a hole in the middle of a line adds no copper
            shape_of(p, "Pad" if p.kind == "via" else "Shape")
    for p in pieces:
        if p.kind == "step":
            l, m = p.parts
            axis = along(l)
            i, k = min(((i, k) for i in (0, 1) for k in (0, 1)), key=lambda q: abs(span(l, axis)[q[0]] - span(m, axis)[q[1]]))
            here = ends.get((id(l), i), ends.get((id(m), k)))
            here = axis.new(span(l, axis)[i]) if here is None else here
            for q in ((id(l), i), (id(m), k)):
                if q in ends:
                    axis.tie(0, ends[q], here, "0 mm") if ends[q] != here else None
                ends[q] = here
            c = across(l)
            big, small = sorted((l, m), key=lambda q: -wide[id(q)])
            c.tie(0, middle[id(big)], middle[id(small)], beside(c.at[middle[id(big)]], wide[id(big)], width[id(big)], c.at[middle[id(small)]], wide[id(small)], width[id(small)]))
    for l in lines:
        for i, e in enumerate(elements._ends(l)):
            if (id(l), i) in ends:
                continue
            ends[id(l), i] = here = along(l).new(span(l, along(l))[i])
            touching = [(q.distance(e), k) for q, k in fixed if q.distance(e) < 2 * SAME and q.buffer(2 * SAME).intersection(e).length > 0.5 * min(e.length, 0.1)]
            if touching:
                k = min(touching)[1]
                for axis, place in ((along(l), here), (across(l), middle[id(l)])):
                    s = k[0 if axis is x else 1]
                    axis.tie(1, s, place, mm(axis.at[place] - axis.at[s]))
    # distances between lines, then the lengths
    of = lambda l, axis: middle[id(l)] if axis is across(l) else None
    for p in pieces:
        if p.kind in ("coupled", "many"):
            l, m = p.parts
            c = across(l)
            a, b = middle[id(l)], middle[id(m)]
            half = (" + (%s + %s) / 2" % (width[id(l)], width[id(m)]), (wide[id(l)] + wide[id(m)]) / 2)
            c.tie(2, *sorted((a, b), key=lambda k: c.at[k]), ("gap", "between two lines side by side at %.4g, %.4g mm" % p.shape.centroid.coords[0], half))
        elif p.kind == "gap" and p.parts[0].along == p.parts[1].along:
            l, m = p.parts
            c = along(l)
            a, b = min(((ends[id(l), i], ends[id(m), k]) for i in (0, 1) for k in (0, 1)), key=lambda q: abs(c.at[q[0]] - c.at[q[1]]))
            c.tie(2, *sorted((a, b), key=lambda k: c.at[k]), ("gap", "between the ends of two lines at %.4g, %.4g mm" % p.shape.centroid.coords[0], ("", 0)))
    for l in sorted(lines, key=lambda l: l.shape.centroid.coords[0]):
        c, a, b = along(l), ends[id(l), 0], ends[id(l), 1]
        c.tie(3, a, b, ("len", "length of the line along %s at %.4g, %.4g mm, %.4g mm wide; to the middle of a line that it joins" % (l.along, *l.shape.centroid.coords[0], wide[id(l)]), ("", 0)))

    def anchor(px, py):
        """The two places that a port or via goes with, and how far it is from them."""
        near = [(l.shape.distance(Point(px, py)), 0, l) for l in lines] + [(q.distance(Point(px, py)), 1, k) for q, k in fixed]
        if not near:
            return None
        _, kind, what = min(near, key=lambda n: n[:2])
        if kind:
            return what
        axis, v = along(what), px if along(what) is x else py
        end = min((ends[id(what), 0], ends[id(what), 1]), key=lambda k: abs(axis.at[k] - v))
        return (end, middle[id(what)]) if axis is x else (middle[id(what)], end)
    points = []
    for name, px, py, drill in [("P%d" % (i + 1), p.x, p.y, None) for i, p in enumerate(layout.ports)] + [("V%d" % (i + 1), v.x, v.y, v.drill) for i, v in enumerate(layout.vias)]:
        k = anchor(px, py)
        points.append([name, k, (px - x.at[k[0]], py - y.at[k[1]]), sizes.shared("drill", drill, "drill of vias") if drill else None])
    for q, k in fixed:                                                          # a pad goes with the line whose via it has; anything else that nothing holds goes with the nearest line
        if lines and not any(k[0] in t[2:4] for t in x.ties) and not any(k[1] in t[2:4] for t in y.ties):
            l = min(lines, key=lambda l: l.shape.distance(q))
            axis = along(l)
            end = min((ends[id(l), 0], ends[id(l), 1]), key=lambda e: abs(axis.at[e] - axis.at[k[0 if axis is x else 1]]))
            for c, place in ((axis, end), (across(l), middle[id(l)])):
                s = k[0 if c is x else 1]
                c.tie(1, place, s, mm(c.at[s] - c.at[place]))
    first = points[0][1] if points else (0, 0)
    fx, fy = x.formulas(first[0], sizes), y.formulas(first[1], sizes)
    X, Y = (lambda k: "Places.x%d" % (k + 1)), (lambda k: "Places.y%d" % (k + 1))
    out = [[n, "%s - %s / 2" % (X(a), w), "%s - %s / 2" % (Y(b), h), w, h] for n, (a, w), (b, h) in boxes]
    for i, l in enumerate(lines):
        P, Q = (X, Y) if l.along == "x" else (Y, X)
        a, b, m, w = ends[id(l), 0], ends[id(l), 1], middle[id(l)], width[id(l)]
        long, start, side = "%s - %s" % (P(b), P(a)), P(a), "%s - %s / 2" % (Q(m), w)
        out.append(["Line %d" % (i + 1), start, side, long, w] if l.along == "x" else ["Line %d" % (i + 1), side, start, w, long])
    t, er, tand = under[0].t, under[0].er, under[0].tand
    x0, y0, x1, y1 = copper.bounds
    values = [["height", round(t, 9), "thickness of the board"], ["cu", layout.top.thickness, "thickness of the copper"]]
    rings = lambda q, k: [[(a - x.at[k[0]], b - y.at[k[1]]) for a, b in r.coords[:-1]] for r in (q.exterior, *q.interiors)]
    said = []
    cut = edge_distance(unary_union([box(*l.shape.bounds) for l in lines] + [box(*p.shape.bounds) for p in pieces if p.kind in JOINTS] + [q for q, _ in fixed]).buffer(1e-6, join_style="mitre"), copper)
    if cut > 0.001:                                                             # a line ends with a cut corner, as the pads of some programs do
        said.append(Message("corners-filled", APPROXIMATED, "cut or round corners at the end of a line are square in the model: the edge moves by up to %.3g mm there" % cut, size=cut))
    if shapes:
        said.append(Message("fixed-shapes", NOTE, "%d pieces keep their size: mitred corners, pads, tapers, slanted lines and copper of other shapes. If you change the width of a line that joins one, look at the drawing" % len(shapes)))
    said.append(Message("names", NOTE, "named sizes: %s. What each one is, FreeCAD shows in the property view of Sizes" % ", ".join("%s=%.6g" % (n, v) for n, v, _ in sizes.all)))
    return dict(sizes=sizes.all + values, numbers=[["er", er, "dielectric constant"], ["tand", tand, "loss tangent"]], places=[["x%d" % (i + 1), f] for i, f in enumerate(fx)] + [["y%d" % (i + 1), f] for i, f in enumerate(fy)],
                boxes=out, shapes=[[n, rings(q, k), X(k[0]), Y(k[1])] for n, q, k in shapes],
                points=[[n, "%s + %s" % (X(k[0]), mm(dx)), "%s + %s" % (Y(k[1]), mm(dy)), d] for n, k, (dx, dy), d in points],
                board=[x0 - 5 * t, y0 - 5 * t, x1 - x0 + 10 * t, y1 - y0 + 10 * t]), said


def write(layout, folder):
    todo, messages = plan(layout)
    file = folder / (re.sub(r"[^\w.-]", "_", layout.name) + ".FCStd")
    with tempfile.TemporaryDirectory(prefix="rfsolve-freecad-", dir=Path.home()) as t:         # a snap sees only the home folder, and nothing hidden in it
        t = Path(t)
        shutil.copy(SCRIPT, t / "make.py")
        (t / "plan.json").write_text(json.dumps(todo), encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
        try:
            p = subprocess.run([*program.program(), "make.py", "--pass", "plan.json"], cwd=t, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=180)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise Refused("FreeCAD did not make the model: %s" % e)
        if not (t / "model.FCStd").exists():
            raise Refused("FreeCAD did not make the model: %s" % ((p.stdout + p.stderr).strip().splitlines() or ["no message"])[-1])
        shutil.copy(t / "model.FCStd", file)
    return [file], messages


def drawn(file):
    """The layout in a model: FreeCAD opens it again, as `rfsolve sweep` does. The check of `rfsolve convert`."""
    import read_dxf

    def take(t, got):
        made = got["cases"]["same"]
        if "error" in made:
            raise Refused("The FreeCAD model cannot be used: %s" % made["error"])
        return made, read_dxf.outlines(t / "0.dxf", "mm")[0]
    made, copper = program.Model(file).ask({"same": {}}, take)
    rows = lambda d: [v for _, v in sorted(d.items(), key=lambda v: int(v[0][1:]))]
    return Layout(Path(file).stem, [Signal(copper, made["copper"], [Dielectric(made["height"], made["er"], made["tand"])])],
                  [Port(*read_dxf.port(copper, *p)) for p in rows(made["ports"])], [Via(*v) for v in rows(made["vias"])], source="FreeCAD")
