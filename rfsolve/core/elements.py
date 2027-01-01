"""Which copper is a standard element that has a nodal model, and what is left for a field solver. Only geometry: no other program, and no sizes are changed.

How it works, for one piece of copper:
1. A corner that is cut off between two straight edges is filled again and remembered: a mitred bend.
2. The x and y of all corners make a grid. In each cell the copper reaches up and down to its two edges, and left and right to two others. Cells beside each other with the same
   two edges are a strip with parallel sides: a line, along x or along y.
3. A cell belongs to the strip that is longer for its width. If other cells of that strip belong to a crossing one, the cell is where they meet: a bend, tee or cross.
4. Two strips that meet end to end with different edges make a step.
5. Copper with slanting or round edges that has one width all the way from one line to another is a slanted line: at 45 degrees, or an arc.
What else has slanting or round edges, and is no mitred bend or taper, stays without an element.
"""
import math
import re
from collections import Counter
from dataclasses import dataclass, field

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from formats.geometry import PAD, inwards, polygons

SAME = 0.002                # mm: corners closer than this are one
NEAR = 3                    # board heights: lines closer than this couple. The same limit as in formats/recognized.py
MOST = 1500                 # corners in x or y. More are round shapes, not elements
TURN = 1.16                 # the outer corner of a slanted line may be so many widths from its inner side: up to 60 degrees at one corner. A square one has 1.41
NAMES = {"line": "line", "slant": "slanted line", "bend": "bend", "tee": "tee", "cross": "cross", "step": "step", "taper": "taper", "open": "open end", "gap": "gap", "via": "via",
         "coupled": "pair of coupled lines", "many": "pair in a group of three or more coupled lines",
         "near": "place too close", "other": "piece of another shape"}
COLORS = {"line": ("#c3cbd6", None), "slant": ("#8fa3bf", None), "bend": ("#f47230", None), "tee": ("#257de0", None), "cross": ("#6a4ce2", None), "taper": ("#00b894", None), "via": ("#f2a600", None),
          "coupled": ("#fbe3ee", "//"), "many": ("#ee7fac", "//"), "gap": ("#d9efd9", ".."), "near": ("#fbd5d5", "xx"), "other": ("#d3222a", None)}
MARKS = {"step": dict(lw=2.5), "open": dict(lw=2.5, ls=(0, (1, 0.8)))}


@dataclass(eq=False)
class Piece:
    kind: str                                   # of NAMES, or "other"
    shape: object                               # its copper; for step, open and gap where it is: a line, or the space between
    text: str = ""                              # its sizes in words
    along: str = ""                             # of a line: x or y
    parts: list = field(default_factory=list)   # the lines that it joins
    beside: bool = False                        # a strip that has a slanting piece along a side: part of a taper or of another shape, but no line
    mm: tuple = ()                              # of a slanted line: its width, and its length along the middle


def _merged(values):
    """Sorted, and one for each group closer than SAME."""
    out = []
    for v in sorted(values):
        if not out or v - out[-1] > SAME:
            out.append(v)
    return np.array(out)


def _square(p):
    """(the polygon with its cut corners filled, [the square that each one belongs to])."""
    c = [q[:2] for q in p.exterior.coords[:-1]]
    c = [q for i, q in enumerate(c) if math.dist(q, c[i - 1]) > 1e-6]
    straight = lambda a, b: abs(a[0] - b[0]) < SAME / 2 or abs(a[1] - b[1]) < SAME / 2
    cuts, n = [], len(c)
    ccw = shapely.is_ccw(p.exterior)
    hollow = lambda o, a, b: ((a[0] - o[0]) * (b[1] - a[1]) - (a[1] - o[1]) * (b[0] - a[0]) > 0) != ccw
    inner = [LineString([a, c[(i + 1) % n]]) for i, a in enumerate(c) if not straight(a, c[(i + 1) % n]) and hollow(c[i - 1], a, c[(i + 1) % n]) and hollow(a, c[(i + 1) % n], c[(i + 2) % n])]

    def of_a_line(a, b):
        """Is this edge the outer side of a slanted line? Then its inner side runs along it, with copper between. The inside of a mitred bend is a square corner."""
        m = Point((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        for e in inner:
            (x0, y0), (x1, y1) = e.coords
            if abs((b[0] - a[0]) * (y1 - y0) - (b[1] - a[1]) * (x1 - x0)) < 0.02 * math.dist(a, b) * e.length:
                way = LineString([m, e.interpolate(e.project(m))])
                if abs(way.length - e.distance(m)) < SAME and way.length < math.dist(a, b) and way.intersection(p).length > 0.99 * way.length:
                    return True
        return False
    for i in range(n):
        o, a, b, e = c[i - 1], c[i], c[(i + 1) % n], c[(i + 2) % n]
        if straight(a, b) or not straight(o, a) or not straight(b, e):
            continue
        upright = abs(o[0] - a[0]) < SAME / 2                                    # the edge before it runs along y
        if upright == (abs(b[0] - e[0]) < SAME / 2):
            continue
        corner = (a[0], b[1]) if upright else (b[0], a[1])
        onward = (corner[0] - a[0]) * (a[0] - o[0]) + (corner[1] - a[1]) * (a[1] - o[1]) > 0 and (b[0] - corner[0]) * (e[0] - b[0]) + (b[1] - corner[1]) * (e[1] - b[1]) > 0
        t = Polygon([a, corner, b])
        if onward and t.intersection(p).area < 0.01 * t.area and not of_a_line(a, b):
            cuts.append(t)
    return (unary_union([p.buffer(0), *(t.buffer(1e-6) for t in cuts)]) if cuts else p), cuts


def _runs(full):
    """For each cell the first and last index of the copper that it is in, along the last axis."""
    first, last = np.full(full.shape, -1), np.full(full.shape, -1)
    for i, row in enumerate(full):
        k = 0
        while k < len(row):
            if row[k]:
                e = k
                while e + 1 < len(row) and row[e + 1]:
                    e += 1
                first[i, k:e + 1], last[i, k:e + 1] = k, e
                k = e
            k += 1
    return first, last


def _strips(full, below, above):
    """Strips along the first axis: {cell: (first index, last index, low edge, high edge, whether a slanting piece joins it along a side)}.
    below, above: cells with slanting copper that reaches their own low or high edge."""
    first, last = _runs(full)
    beside = lambda i, j: bool(first[i, j] > 0 and above[i, first[i, j] - 1] or last[i, j] + 1 < full.shape[1] and below[i, last[i, j] + 1])
    of = {}
    for j in range(full.shape[1]):
        i = 0
        while i < full.shape[0]:
            if full[i, j]:
                e = i
                while e + 1 < full.shape[0] and full[e + 1, j] and (first[e + 1, j], last[e + 1, j], beside(e + 1, j)) == (first[i, j], last[i, j], beside(i, j)):
                    e += 1
                for k in range(i, e + 1):
                    of[k, j] = (i, e, first[i, j], last[i, j], beside(i, j))
                i = e
            i += 1
    return of


def _groups(cells):
    """Cells that touch along an edge."""
    left, out = set(cells), []
    while left:
        group, todo = set(), [left.pop()]
        while todo:
            i, j = c = todo.pop()
            group.add(c)
            for n in ((i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1)):
                if n in left:
                    left.remove(n)
                    todo.append(n)
        out.append(group)
    return out


def _piece(p, cuts):
    """The lines, junctions and other shapes of one polygon."""
    corners = shapely.get_coordinates(p)
    xs, ys = _merged(corners[:, 0]), _merged(corners[:, 1])
    if max(len(xs), len(ys)) > MOST:
        return [Piece("other", p, "a shape with round edges")]
    cell = lambda i, j: box(xs[i], ys[j], xs[i + 1], ys[j + 1])
    gx, gy = np.meshgrid(np.arange(len(xs) - 1), np.arange(len(ys) - 1), indexing="ij")
    boxes = shapely.box(xs[gx], ys[gy], xs[gx + 1], ys[gy + 1])
    share = shapely.area(shapely.intersection(boxes, p)) / shapely.area(boxes)
    full = share > 0.97
    slanting = (share > 0.001) & ~full
    some = shapely.buffer(shapely.intersection(boxes, p), 0)                      # without the bare edge of a neighbour
    reach = lambda x0, y0, x1, y1: slanting & (shapely.length(shapely.intersection(some, shapely.linestrings(np.stack([np.stack([x0, y0], -1), np.stack([x1, y1], -1)], -2)))) > SAME)
    w, s, e, n = xs[gx], ys[gy], xs[gx + 1], ys[gy + 1]
    ways = {"x": _strips(full, reach(w, s, e, s), reach(w, n, e, n)), "y": {(i, j): v for (j, i), v in _strips(full.T, reach(w, s, w, n).T, reach(e, s, e, n).T).items()}}
    span = {"x": (xs, ys), "y": (ys, xs)}
    size = lambda w, s: (span[w][0][s[1] + 1] - span[w][0][s[0]], span[w][1][s[3] + 1] - span[w][1][s[2]])             # length, width
    best = {}
    for c in ways["x"]:
        best[c] = max("xy", key=lambda w: (lambda l, b: l / b)(*size(w, ways[w][c])))
    cells = lambda w, s: [(i, j) if w == "x" else (j, i) for i in range(s[0], s[1] + 1) for j in range(s[2], s[3] + 1)]
    strips = {(w, ways[w][c]) for c, w in best.items()}
    good = {(w, s) for w, s in strips if all(best[c] == w for c in cells(w, s))}
    owned, out = {}, []
    for w, s in good:
        l, b = size(w, s)
        a = [xs[s[0]], ys[s[2]], xs[s[1] + 1], ys[s[3] + 1]] if w == "x" else [xs[s[2]], ys[s[0]], xs[s[3] + 1], ys[s[1] + 1]]
        line = Piece("line", box(*a), "%.4g mm wide, %.4g mm long" % (b, l), w)
        line.beside = s[4]
        out.append(line)
        for c in cells(w, s):
            owned[c] = line
    # where strips cross, and what has slanting edges
    for group in _groups([c for c in best if c not in owned]):
        shape = unary_union([cell(*c) for c in group])
        joins = _around(group, owned)
        whole = shape.area > 0.97 * shape.envelope.area                           # the arms may differ a little in width
        sides = {side for _, side in joins}
        lines = [l for l, _ in joins]
        kind = {2: "bend" if len({s in "ud" for s in sides}) == 2 else "other", 3: "tee", 4: "cross"}.get(len(sides), "other") if whole and len(joins) == len(sides) else "other"
        cut = [t for t in cuts if t.representative_point().within(shape.buffer(SAME))]
        if kind == "bend":
            text = "mitred" if cut else "square"
        else:
            text = "" if kind != "other" else "where lines meet in no simple way" if joins else "copper that leads nowhere"
        out.append(Piece(kind, shape, text, parts=lines))
    out += _slanted([(i, j) for i, j in zip(*np.nonzero(slanting))], cell, p, out)
    return _together(out)


def _slanted(cells, cell, p, found):
    """Pieces with slanting or round edges. A strip with such pieces along its sides that makes a trapezoid with them is a taper, and no line any more."""
    left = [s for s in (unary_union([cell(*c) for c in g]).intersection(p) for g in _groups(cells)) if s.area > 10 * SAME ** 2]
    out = []
    for l in [l for l in found if l.kind == "line"]:
        x0, y0, x1, y1 = l.shape.bounds
        side = [s for s in left if (abs(s.bounds[0] - x0) < SAME and abs(s.bounds[2] - x1) < SAME if l.along == "x" else abs(s.bounds[1] - y0) < SAME and abs(s.bounds[3] - y1) < SAME)
                and s.distance(l.shape) < SAME]
        shape = _trapezoid(unary_union([l.shape, *side]).buffer(SAME / 4, join_style="mitre").buffer(-SAME / 4, join_style="mitre"), l.along) if side else None
        if shape:
            found.remove(l)
            left = [s for s in left if not any(s is k for k in side)]
            out.append(shape)
    for s in left:
        out.append(_trapezoid(s, "x") or _trapezoid(s, "y") or Piece("other", s, "with slanting or round edges"))
    return out


def _trapezoid(shape, along):
    """A taper along x or y, or None."""
    if shape.geom_type != "Polygon" or shape.interiors:
        return None
    c = shapely.get_coordinates(shape.simplify(SAME))[:-1]
    k = 0 if along == "x" else 1
    low, high = shape.bounds[k], shape.bounds[k + 2]
    ends = [[q[1 - k] for q in c if abs(q[k] - v) < SAME] for v in (low, high)]
    if len(c) != 4 or [len(e) for e in ends] != [2, 2]:
        return None
    a, b = (max(e) - min(e) for e in ends)
    return Piece("taper", shape, "%.4g to %.4g mm wide, %.4g mm long" % (*sorted((a, b)), high - low), along) if abs(a - b) > SAME < min(a, b) else None


def _together(pieces):
    """A round shape falls into many slices. Slices that touch are one piece again, and so are tapers that follow each other: such a shape has no element."""
    odd = [e for e in pieces if e.kind in ("taper", "other") or e.beside]
    touch = lambda a, b: a.shape.buffer(SAME).intersection(b.shape).area > SAME ** 2
    out, left = [e for e in pieces if not any(e is o for o in odd)], list(odd)
    while left:
        group, todo = [], [left.pop()]
        while todo:
            e = todo.pop()
            group.append(e)
            near = [k for k in left if touch(e, k)]
            left = [k for k in left if not any(k is n for n in near)]
            todo += near
        out.append(group[0] if len(group) == 1 and not group[0].beside else Piece("other", unary_union([e.shape.buffer(SAME / 4) for e in group]), "with slanting or round edges"))
    return out


def _slanted_lines(pieces, height):
    """Copper of another shape that has one width all the way between two lines becomes a slanted line."""
    out = []
    for p in pieces:
        out.append((_slanted_line(p, pieces, height) if p.kind == "other" else None) or p)
    return out


def _slanted_line(p, pieces, height):
    s = p.shape.buffer(SAME / 4, join_style="mitre").buffer(-SAME / 4, join_style="mitre").simplify(SAME / 4)
    if s.geom_type != "Polygon" or s.interiors:
        return None
    ends = [(l, e) for l in pieces if l.kind == "line" for e in _ends(l) if e.intersection(s.buffer(SAME)).length > 0.9 * e.length]
    if len(ends) != 2 or ends[0][0] is ends[1][0]:
        return None
    lines, w = [l for l, _ in ends], (ends[0][1].length + ends[1][1].length) / 2
    if abs(ends[0][1].length - ends[1][1].length) > 0.03 * w:
        return None
    sides = s.exterior.difference(unary_union([e.buffer(2 * SAME, cap_style="square") for _, e in ends]))
    sides = shapely.line_merge(sides)
    sides = [g for g in getattr(sides, "geoms", [sides]) if g.length > 10 * SAME]
    if len(sides) != 2:
        return None
    for a, b in (sides, sides[::-1]):                                       # one width everywhere, but for the outer corners
        d = shapely.distance(shapely.points(shapely.get_coordinates(a.segmentize(w / 20))), b)
        if d.min() < 0.97 * w or d.max() > TURN * w:
            return None
    long = (sides[0].length + sides[1].length) / 2 + 4 * SAME               # what was cut off beside the ends is back
    if abs(long - s.area / w) > 0.03 * long:
        return None
    # other copper beside it, that is not joined to its two lines
    joined = [k for k in pieces if any(k is l or k.shape.distance(l.shape) < SAME for l in lines)]
    apart = min((k.shape.distance(s) for k in pieces if k is not p and k.kind in ("line", "bend", "tee", "cross", "taper", "other", "slant") and not k.shape.is_empty and not any(k is j for j in joined)), default=math.inf)
    if any(k.shape.distance(s) < SAME for k in pieces if k is not p and not any(k is l for l in lines) and k.kind in ("line", "bend", "tee", "cross", "taper", "other", "via")):
        return None
    if apart < height:
        p.text = "a slanted line %.4g mm wide, only %.3g mm from other copper: they couple" % (w, apart)
        return None
    out = Piece("slant", p.shape, "%.4g mm wide, %.4g mm long along its middle" % (w, long), parts=lines, mm=(w, long))
    if apart < NEAR * height:
        out.text += ", %.3g mm from other copper" % apart
    return out


def _around(group, owned):
    """[(line, side)] of the lines that end at a group of cells."""
    out = []
    for i, j in group:
        for n, side in (((i - 1, j), "l"), ((i + 1, j), "r"), ((i, j - 1), "d"), ((i, j + 1), "u")):
            l = owned.get(n)
            if l is not None and n not in group and (l.along == "x") == (side in "lr") and not any(l is k and side == s for k, s in out):
                out.append((l, side))
    return out


def _ends(line):
    x0, y0, x1, y1 = line.shape.bounds
    return [shapely.LineString(e) for e in ((((x0, y0), (x0, y1)), ((x1, y0), (x1, y1))) if line.along == "x" else (((x0, y0), (x1, y0)), ((x0, y1), (x1, y1))))]


def _between(a, b):
    """How two rectangles face each other: (distance, length of the common side, "x" or "y": the direction of the distance, the space between) or None."""
    p, q = a.bounds, b.bounds
    for way, (i, k) in (("x", (0, 1)), ("y", (1, 0))):
        far = max(p[i] - q[i + 2], q[i] - p[i + 2])
        low, high = max(p[k], q[k]), min(p[k + 2], q[k + 2])
        if far > SAME and high - low > SAME:
            s, e = sorted((p[i], p[i + 2], q[i], q[i + 2]))[1:3]
            return far, high - low, way, box(s, low, e, high) if way == "x" else box(low, s, high, e)
    return None


def find(copper, ports, vias, height):
    """[Piece] for all copper, in mm. ports: (x, y); vias: (x, y, drill)."""
    out = []
    pads = [shapely.Point(x, y).buffer((drill + PAD) / 2 + SAME) for x, y, drill in vias]
    around = [[] for _ in vias]
    for p in polygons(copper):
        square, cuts = _square(p)
        for e in _piece(square, cuts):
            k = next((k for k, d in enumerate(pads) if e.shape.intersection(d).area > 0.9 * e.shape.area), None)         # a round pad would be many small lines and steps
            e.shape = e.shape.intersection(p) if e.kind == "bend" else e.shape
            if k is None:
                out.append(e)
            else:
                around[k].append(e.shape)
    out = _slanted_lines([e for e in out if not e.shape.is_empty], height)
    lines = [e for e in out if e.kind == "line"]
    at = [shapely.Point(p[0], p[1]) for p in ports]
    joints = [e for e in out if e.kind != "line"]
    holes = [shapely.Point(v[0], v[1]) for v in vias]
    for l in lines:
        for end in _ends(l):
            if any(end.distance(p) < 0.05 for p in at) or any(j.shape.intersection(end.buffer(SAME)).area > SAME * end.length / 2 for j in joints):
                continue
            other = next((k for k in lines if k is not l and k.shape.intersection(end.buffer(SAME)).area > SAME * min(end.length, 0.01) / 2), None)
            width = end.length
            if other is None:
                if not any(end.distance(h) < max(1.0, width) and h.distance(l.shape) < SAME for h in holes):
                    out.append(Piece("open", end, "%.4g mm wide" % width, parts=[l]))
            elif other.along == l.along and not any(e.kind == "step" and any(l is q for q in e.parts) and any(other is q for q in e.parts) for e in out):
                two = min(_ends(other), key=end.distance)
                if abs(two.length - width) > SAME or end.centroid.distance(two.centroid) > SAME:
                    side = end.centroid.distance(two.centroid)
                    how = "centred" if side < SAME else "with a common edge" if abs(side - abs(two.length - width) / 2) < SAME else "%.3g mm off centre" % side
                    out.append(Piece("step", end if width > two.length else two, "%.4g to %.4g mm, %s" % (*sorted((width, two.length)), how), parts=[l, other]))
    for h, (_, _, drill), pad in zip(holes, vias, around):
        out.append(Piece("via", unary_union(pad) if pad else h.buffer(drill / 2), "drill %.3g mm" % drill))
    return out + _coupled(lines, NEAR * height, copper)


def _coupled(lines, limit, copper):
    """Lines side by side, gaps between two ends, and ends close to something that they do not belong to."""
    out, pairs = [], []
    for i, a in enumerate(lines):
        for b in lines[:i]:
            f = _between(a.shape, b.shape)
            if not f or f[0] >= limit or copper.intersection(f[3]).area > 0.01 * f[3].area:
                continue
            far, common, way, space = f
            if a.along == b.along != way:
                if common > far:
                    pairs.append(Piece("coupled", space, "%.3g mm apart over %.4g mm" % (far, common), parts=[a, b]))
            elif a.along == b.along and common > 0.5 * min(_width(a), _width(b)):
                out.append(Piece("gap", space, "%.3g mm" % far, parts=[a, b]))
            else:
                out.append(Piece("near", space, "%.3g mm between the end of a line and %s" % (far, "another one beside it" if a.along == b.along else "the side of another one"), parts=[a, b]))
    # three or more side by side over the same length
    seen = set()
    for i, p in enumerate(pairs):
        for q in pairs[:i]:
            mid = next((l for l in p.parts if any(l is k for k in q.parts)), None)
            k = 0 if mid is not None and mid.along == "x" else 1
            if mid is not None:
                a, b = p.shape.bounds, q.shape.bounds
                other_side = (a[1 - k] < mid.shape.bounds[1 - k] + SAME) != (b[1 - k] < mid.shape.bounds[1 - k] + SAME)
                if other_side and min(a[k + 2], b[k + 2]) - max(a[k], b[k]) > SAME:
                    seen |= {id(p), id(q)}
    for p in pairs:
        if id(p) in seen:
            p.kind = "many"
    return out + pairs


def plural(w):
    return re.sub(r"^(\w+)", r"\1s", w) if w.split()[0] in ("pair", "place", "piece") else w + ("es" if w == "cross" else "s")


def words(pieces):
    n = Counter(p.kind for p in pieces)
    return ", ".join("%d %s" % (n[k], w if n[k] == 1 else plural(w)) for k, w in NAMES.items() if n[k])


def left(pieces):
    """What no nodal model of a pair of ends or lines describes: for a field solver."""
    return [p for p in pieces if p.kind in ("other", "many", "near")]


def share(pieces):
    """How much of the copper has an element, 0 to 1."""
    flat = lambda ks: sum(p.shape.area for p in pieces if p.kind in ks)
    known = flat(("line", "slant", "bend", "tee", "cross", "taper", "via"))
    return known / max(known + flat(("other",)), 1e-12)


def shared(pieces):
    """Edges where several lines end at one line: each step alone has a model, all together have none. [(x, y, how many lines)]"""
    out, steps = [], [p for p in pieces if p.kind == "step"]
    for line in (p for p in pieces if p.kind == "line"):
        at = 0 if line.along == "x" else 1
        for side in (line.shape.bounds[at], line.shape.bounds[at + 2]):
            here = [s for s in steps if any(line is q for q in s.parts) and abs(s.shape.centroid.coords[0][at] - side) < SAME]
            if len(here) > 1:
                c = line.shape.centroid
                out.append((side, c.y, len(here)) if at == 0 else (c.x, side, len(here)))
    return out


def text(name, pieces, height):
    """What a person reads about one layout."""
    out = ["%s: %.1f %% of the copper are standard elements" % (name, math.floor(1000 * share(pieces)) / 10), "  " + words([p for p in pieces if p not in left(pieces)])]
    for i, p in enumerate(left(pieces), 1):
        c = p.shape.centroid
        out.append("  %d. %s at (%.3f, %.3f) mm: %s" % (i, {"other": "no element", "many": "three or more coupled lines", "near": "too close"}[p.kind], c.x, c.y, p.text))
    short = [p for p in pieces if p.kind == "line" and _length(p) < height and len(set(map(id, _joints(p, pieces)))) > 1]
    if short:
        out.append("  %d line%s between two joints %s shorter than the board height, %.4g mm. The models do not know that such joints act on each other" % (len(short), "s" * (len(short) > 1), "are" if len(short) > 1 else "is", height))
    plates = [p for p in pieces if p.kind == "line" and _width(p) > _length(p) and _width(p) > 10 * height]
    if plates:
        out.append("  %d line%s wide and short: a plate. Waves run across it too, and it can radiate; a line model knows neither" % (len(plates), " is" if len(plates) == 1 else "s are"))
    edges = shared(pieces)
    if edges:
        out.append("  At %s several lines end at one edge of another line: each step has a model, all of them together have none. `rfsolve convert` leaves a box there"
                   % " and ".join("(%.3f, %.3f) mm" % e[:2] for e in edges[:4]) + (" and at %d more" % (len(edges) - 4) if len(edges) > 4 else ""))
    out.append("  A circuit simulator can calculate %s" % ("the rest" if plates or edges else "all of it") + (", if you believe its models" if not short else ", with less accuracy at the short lines") if not left(pieces) else "  Leave the %d numbered place%s to a field solver" % (len(left(pieces)), "s" * (len(left(pieces)) > 1)))
    return "\n".join(out)


def _length(line):
    x0, y0, x1, y1 = line.shape.bounds
    return x1 - x0 if line.along == "x" else y1 - y0


def _width(line):
    x0, y0, x1, y1 = line.shape.bounds
    return y1 - y0 if line.along == "x" else x1 - x0


def _joints(line, pieces):
    return [p for p in pieces if p.kind in ("bend", "tee", "cross", "step", "taper", "open") and (any(line is q for q in p.parts) or p.kind == "taper" and p.shape.distance(line.shape) < SAME)]



def show(name, layout, pieces, out):
    """The picture: each element in its colour, and a number at each place of the text."""
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    import picture
    frame = picture._frame(layout)
    ratio = min(1.4, max(0.3, (frame[3] - frame[1]) / (frame[2] - frame[0])))
    f = picture._figure(11, 9 * ratio + 2.2)
    a, handles = f.subplots(), []
    for kind, (color, hatch) in COLORS.items():
        some = [p for p in pieces if p.kind == kind]
        style = dict(fc=color, ec="white", lw=0.8, hatch=hatch)
        for p in some:
            for g in polygons(p.shape):
                a.add_patch(picture.patch(g, **style))
        if some:
            handles.append(Patch(label=words(some), **style))
    for kind, look in MARKS.items():
        some = [p for p in pieces if p.kind == kind]
        for p in some:
            a.plot(*p.shape.xy, color=picture.INK, solid_capstyle="butt", **look)
        if some:
            handles.append(Line2D([], [], color=picture.INK, label=words(some), **look))
    for i, p in enumerate(left(pieces), 1):
        a.annotate("%d" % i, p.shape.centroid.coords[0], ha="center", va="center", fontsize=9, weight="bold", color=picture.INK,
                   bbox=dict(boxstyle="circle,pad=0.25", fc="white", ec=picture.RED, lw=1.2))
    for i, p in enumerate(layout.ports):
        way = inwards(layout.top.copper, p)
        a.annotate("P%d" % (i + 1), (p.x, p.y), (-13 * way[0], -12 * way[1]), textcoords="offset points", ha="center", va="center", fontsize=9, weight="bold", color=picture.INK)
    picture._ready(a, frame, ticks=True)
    f.suptitle("%s: %.1f %% of the copper are standard elements" % (name, math.floor(1000 * share(pieces)) / 10), x=0.01, ha="left", weight="bold")
    f.legend(handles=handles, loc="outside lower center", ncols=3, frameon=False, fontsize=9)
    f.savefig(out)


def run(files, given, out):
    """`rfsolve elements`: words for each layout, and a picture. Returns how many could not be read."""
    from formats import table
    from formats.records import Layout
    bad = 0
    out.mkdir(parents=True, exist_ok=True)
    for file in files:
        try:
            found = table.read(file, given, ("layout",))
        except SystemExit as e:
            found = [(str(file), [e])]
        for l, said in found:
            if not isinstance(l, Layout):
                print("%s: %s" % (l, "; ".join(str(getattr(m, "text", m)) for m in said)))
                bad += 1
                continue
            pieces = find(l.top.copper, [(p.x, p.y) for p in l.ports], [(v.x, v.y, v.drill) for v in l.vias], l.height)
            print(text(l.name, pieces, l.height))
            show(l.name, l, pieces, out / (l.name + "_elements.png"))
            print("  %s" % (out / (l.name + "_elements.png")))
    return bad
