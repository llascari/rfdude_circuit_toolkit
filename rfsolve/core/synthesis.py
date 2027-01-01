"""A schematic from the elements of a layout (elements.py), drawn as the layout lies. Any program gets it through the usual record (formats/records.py).

1. Each line is cut where a line beside it begins or ends to couple, and at vias. What couples becomes one part, a pair of coupled lines.
2. Every part has ends: a place, a way out, a width and a net. Ends that meet are joined, with a step between them if their widths differ.
3. R, L and C end where the copper of their pads ends, as in the field solvers: at the end of a line, or on the side of one, which is cut there.
4. What has no circuit model becomes a box with a pin for each line that goes into it: an odd shape, three coupled lines, a tee with a via in it. It counts as a part that is
   not known, so nothing is written with it unless placeholders are allowed.
5. A slanted line is a line as long as its middle. It is drawn along x or y, and a wire goes round the corner to its other end.
6. The drawing keeps the order of the layout. Each x where something ends is a column and each y a row, as far apart as the symbols need.
Lengths go up to the edges of a tee, cross or bend, and to the middle of a via, as in the other programs.
"""
import heapq
import math
from collections import Counter
from dataclasses import dataclass

import microstrip
from shapely.geometry import LineString, Point

from elements import SAME, Piece
from formats.records import FROM_LAYOUT, Board, Element, Refused, Schematic
from schematic import EARTH, SHAPE, turn

U = 1000 / 3                                    # one step of the drawing
WIDTHS = 0.03                                   # two widths that differ by less are one, for a part that can have only one
WAY = {"l": (-1, 0), "r": (1, 0), "u": (0, -1), "d": (0, 1)}        # on the screen: y down
BACK = {"l": "r", "r": "l", "u": "d", "d": "u"}


class No(Refused):
    """Why there is no schematic."""

    def __init__(self, why):
        super().__init__("no schematic from this layout: " + why)


@dataclass(eq=False)
class End:
    x: float                                    # y is that of the screen
    y: float
    way: str                                    # out of its part
    w: float
    net: object = None
    mate: object = None
    X: object = None                            # its column and row
    Y: object = None
    real: object = None                         # of a slanted line, which is drawn along x or y: the End where it is on the board

    @property
    def flat(self):
        return self.way in "lr"

    @property
    def far(self):
        return self.x if self.flat else self.y

    @property
    def side(self):
        return self.y if self.flat else self.x


@dataclass(eq=False)
class Bit:
    """A part to be."""
    kind: str
    ends: list
    mm: dict
    square: bool = False
    name: str = ""
    at: tuple = ()
    why: str = ""                               # of a BOX: what is there
    shape: object = None                        # of a joint or BOX: its copper


class Same:
    """Things that are one."""

    def __init__(self):
        self.up = {}

    def root(self, a):
        while self.up.get(a, a) != a:
            a = self.up[a]
        return a

    def join(self, a, b):
        self.up[self.root(b)] = self.root(a)


@dataclass(eq=False)
class Strip:
    """A line of the layout: along x or y of the screen."""
    flat: bool
    a: float
    b: float
    side: float
    w: float


def _strip(p):
    x0, y0, x1, y1 = p.shape.bounds
    return Strip(True, x0, x1, -(y0 + y1) / 2, y1 - y0) if p.along == "x" else Strip(False, -y1, -y0, (x0 + x1) / 2, x1 - x0)


def _ends(flat, a, b, side, wa, wb=None):
    wb = wa if wb is None else wb
    return [End(a, side, "l", wa), End(b, side, "r", wb)] if flat else [End(side, a, "u", wa), End(side, b, "d", wb)]


def _bits(layout, pieces, said):
    """The parts without steps, ports and vias: [Bit], [(via, End that it is at)], [(R, L or C, its two places)]."""
    strips = {id(p): _strip(p) for p in pieces if p.kind == "line"}
    cuts = {k: set() for k in strips}
    grounded = _grounded(layout, pieces, strips, cuts)
    for p in layout.parts:
        if len(p.pads) != 2 or p.name[:1].upper() not in ("R", "L", "C"):
            raise No("%s has no two pads, or is no R, L or C" % p.name)
    lumped = [(p, [_contact(layout, p, strips, cuts, *q) for q in (p.pads[:2], p.pads[1::-1])]) for p in layout.parts]
    pairs = []                                                              # (from, to, line, line, may it be a pair of coupled lines)
    for p in pieces:
        if p.kind in ("coupled", "many"):
            s, t = (strips[id(q)] for q in p.parts)
            x0, y0, x1, y1 = p.shape.bounds
            a, b = (x0, x1) if s.flat else (-y1, -y0)
            a, b = max(a, s.a, t.a), min(b, s.b, t.b)
            if b - a < SAME:
                continue
            alike = abs(s.w - t.w) <= WIDTHS * max(s.w, t.w)
            apart = abs(s.side - t.side) - (s.w + t.w) / 2
            if not alike and apart >= layout.height:
                said.append("two lines side by side at (%.3f, %.3f) mm have different widths, %.4g and %.4g mm, and the circuit model of coupled lines has one. They are %.2g board heights apart, "
                            "so their coupling is left out" % (*p.shape.centroid.coords[0], s.w, t.w, apart / layout.height))
                continue
            pairs.append((a, b, *p.parts, alike))
            for q in p.parts:
                cuts[id(q)] |= {a, b}
    groups = _groups(pairs, strips, cuts)
    tapers = [_taper(p) for p in pieces if p.kind == "taper"]
    out = list(tapers)
    for p in pieces:
        if p.kind == "line":
            s = strips[id(p)]
            spots = [s.a] + sorted(c for c in cuts[id(p)] if s.a + SAME < c < s.b - SAME) + [s.b]
            spots = [c for i, c in enumerate(spots) if i == 0 or c - spots[i - 1] > SAME]
            for a, b in zip(spots, spots[1:]):
                if not any(u - SAME < a and b < v + SAME and any(p is q for q in lines) for u, v, lines, _ in groups):
                    out.append(Bit("MLI", _ends(s.flat, a, b, s.side, s.w), dict(W=s.w, L=b - a)))
        elif p.kind == "slant":
            out.append(_slant(p, strips))
        elif p.kind in ("tee", "cross", "bend"):
            out.append(_joint(p, strips, tapers))
    for a, b, lines, alike in groups:
        lines = sorted((strips[id(q)] for q in lines), key=lambda s: s.side)
        left, right = zip(*(_ends(s.flat, a, b, s.side, s.w) for s in lines))
        if len(lines) == 2 and alike:
            s, t = lines
            out.append(Bit("MCP", [left[0], left[1], right[1], right[0]], dict(W=(s.w + t.w) / 2, L=b - a, S=t.side - s.side - (s.w + t.w) / 2)))
        else:
            sizes = ", ".join("%.4g" % s.w for s in lines), ", ".join("%.4g" % (t.side - s.side - (s.w + t.w) / 2) for s, t in zip(lines, lines[1:]))
            out.append(Bit("BOX", [*left, *right], {}, why="%d coupled lines, %s mm wide, %s mm apart, over %.4g mm" % (len(lines), *sizes, b - a),
                           at=((a + b) / 2, lines[0].side) if lines[0].flat else (lines[0].side, (a + b) / 2)))
    alone = [v for v in layout.vias if v not in [g[4] for g in grounded]]
    out += _odd(layout, pieces, strips, alone)
    for v in alone:
        _inside(out, v.x, -v.y, "the via at (%.3f, %.3f) mm is on no line" % (v.x, v.y)).why += ", with a via of %.4g mm" % v.drill
    for p, where in lumped:
        for i, q in enumerate(where):
            if q[0] is None:
                _, x, y, way = q
                b = _inside(out, x, y, "%s is not at a line" % p.name)
                b.ends.append(End(x, y, way, 0.0))
                where[i] = b.ends[-1]
    for b in [b for b in out if not b.ends]:
        said.append("%s at (%.3f, %.3f) mm is joined to no line, part or port, and is left out. It may be the place of a part that the file does not have" % (b.why, b.at[0], -b.at[1]))
        out.remove(b)
    return out, grounded, lumped


def _corners(p, strips):
    """[(x, y, way out of the slanted line)] where it meets its two lines."""
    out = []
    for q in p.parts:
        s = strips[id(q)]
        e = min(_ends(s.flat, s.a, s.b, s.side, s.w), key=lambda e: p.shape.distance(Point(e.x, -e.y)))
        out.append((e.x, e.y, BACK[e.way]))
    return out


def _drawn(two):
    """How a slanted line lies in the drawing: the ends of a line along x or y that begins where the first one of its lines ends. A wire goes from its other end to the
    second one. None if it turns back in a way that has no such place."""
    (x, y, way), (x2, y2, way2) = two
    dx, dy = WAY[way]
    on, side = (x - x2) * dx + (y - y2) * dy, (x2 - x) * WAY[way2][0] + (y2 - y) * WAY[way2][1]
    if way == way2:                                                         # half a turn: it lies across, beyond both
        far = max((x, x2), key=lambda v: v * -dx) if dx else max((y, y2), key=lambda v: v * -dy)
        if (y == y2) if dx else (x == x2):
            return None
        a, b = ((far, y), (far, y2)) if dx else ((x, far), (x2, far))
        k = 1 if dx else 0
        ways = "ud" if dx else "lr"
        return [(*a, ways[a[k] > b[k]]), (*b, ways[b[k] > a[k]])]
    if on <= SAME or way2 != BACK[way] and side <= SAME:
        return None
    return [(x, y, way), (*((x2, y) if dx else (x, y2)), BACK[way])]


def _slant(p, strips):
    w, long = p.mm
    two = _corners(p, strips)
    ends = [End(*q, strips[id(l)].w, real=End(*c, w)) for q, c, l in zip(_drawn(two), two, p.parts)]
    return Bit("MLI", sorted(ends, key=lambda e: e.way in "rd"), dict(W=w, L=long))


def _plain(layout, pieces):
    """The pieces, with each slanted line that no line can stand for made a piece of another shape again: a port, part or via is on it, or it turns back."""
    strips, out = {id(p): _strip(p) for p in pieces if p.kind == "line"}, []
    on = [Point(q.x, q.y) for q in (*layout.ports, *layout.vias)] + [LineString([p.pads[0][:2], p.pads[1][:2]]) for p in layout.parts if len(p.pads) == 2]
    for p in pieces:
        if p.kind == "slant" and (any(p.shape.distance(q) < 2 * SAME for q in on) or _drawn(_corners(p, strips)) is None):
            p = Piece("other", p.shape, "with slanting or round edges")
        out.append(p)
    return out


def _groups(pairs, strips, cuts):
    """[(from, to, lines that couple there, may they be a pair of coupled lines)]. Lines are cut where any of them is, so that each group has one end at each side."""
    out = []
    spots = sorted({c for a, b, *_ in pairs for c in (a, b)} | {c for _, _, f, g, _ in pairs for q in (f, g) for c in cuts[id(q)]})
    spots = [c for i, c in enumerate(spots) if i == 0 or c - spots[i - 1] > SAME]
    for flat in (True, False):
        mine, last = [q for q in pairs if strips[id(q[2])].flat == flat], []
        for a, b in zip(spots, spots[1:]):
            here, one, line = [q for q in mine if q[0] < a + SAME and b < q[1] + SAME], Same(), {}
            for _, _, f, g, _ in here:
                line.update({id(f): f, id(g): g})
                one.join(id(f), id(g))
            now = []
            for r in {one.root(k) for k in line}:
                lines = [q for k, q in line.items() if one.root(k) == r]
                same = {id(q) for q in lines}
                before = next((q for q in last if {id(x) for x in q[2]} == same), None)
                if before and not any(abs(c - a) < SAME for k in same for c in cuts[k]):
                    before[1] = b
                    now.append(before)
                else:
                    now.append([a, b, lines, all(q[4] for q in here if id(q[2]) in same)])
                    out.append(now[-1])
            last = now
    for a, b, lines, _ in out:
        for q in lines:
            cuts[id(q)] |= {a, b}
    return out


def _odd(layout, pieces, strips, alone):
    """A box for each piece of copper that is no standard element (`alone`: the vias that are on no line), with a pin for every line that ends at it, and for every port on it."""
    import shapely
    whole = shapely.union_all([p.shape.buffer(SAME, join_style="mitre") for p in pieces if p.kind == "other" or p.kind == "via" and any(p.shape.distance(shapely.Point(v.x, v.y)) < SAME for v in alone)])
    out = []
    for g in (g for g in getattr(whole, "geoms", [whole]) if g.area):
        x0, y0, x1, y1 = g.bounds
        ends = []
        for s in strips.values():
            for e in _ends(s.flat, s.a, s.b, s.side, s.w):
                if g.distance(shapely.Point(e.x, -e.y)) < 2 * SAME:
                    ends.append(End(e.x, e.y, BACK[e.way], e.w))
        for p in layout.ports:
            if g.distance(shapely.Point(p.x, p.y)) < 2 * SAME and not any(math.dist((e.x, e.y), (p.x, -p.y)) < 0.05 for e in ends):
                ends.append(End(p.x, -p.y, min(((p.x - x0, "l"), (x1 - p.x, "r"), (y1 - p.y, "u"), (p.y - y0, "d")))[1], p.w))
        if ends or not g.area < SAME:                                       # without a line: a part or a via may still be on it
            out.append(Bit("BOX", ends, {}, at=((x0 + x1) / 2, -(y0 + y1) / 2), why="copper of another shape, %.4g x %.4g mm" % (x1 - x0, y1 - y0), shape=g))
    return out


def _inside(bits, x, y, what):
    """The joint or odd shape at this place, made a box."""
    import shapely
    b = next((b for b in bits if b.shape is not None and b.shape.distance(shapely.Point(x, -y)) < 2 * SAME), None)
    if b is None:
        raise No("%s, and in no tee, bend or cross either" % what)
    if b.kind != "BOX":
        b.why, b.kind, b.mm = _named(b.kind, b.mm), "BOX", {}
    return b


def _named(kind, mm):
    return "%s of %s mm" % ({"MTE": "a tee", "MCR": "a cross", "MBN": "a bend"}[kind], ", ".join("%.4g" % v for v in mm.values()))


def _contact(layout, part, strips, cuts, pad, other):
    """Where a part touches the copper: (its line, place along the line)."""
    import shapely
    place = "%s at (%.3f, %.3f) mm" % (part.name, pad[0], pad[1])
    dx, dy = other[0] - pad[0], other[1] - pad[1]
    if min(abs(dx), abs(dy)) > 0.05 * max(abs(dx), abs(dy)):
        raise No("%s lies neither along x nor along y" % place)
    flat = abs(dx) > abs(dy)
    to = (other[0], pad[1]) if flat else (pad[0], other[1])
    way = shapely.LineString([pad[:2], to]).intersection(layout.top.copper)
    first = next((g for g in getattr(way, "geoms", [way]) if g.length and g.distance(shapely.Point(pad[:2])) < 0.05), None)
    if first is None or first.length > 0.98 * math.dist(pad[:2], to):
        raise No("%s: %s" % (place, "there is no copper at its pad" if first is None else "copper joins its two pads"))
    x, y = max(first.coords, key=lambda q: math.dist(q, pad[:2]))
    y = -y
    at, side = (x, y) if flat else (y, x)
    sign = 1 if (dx if flat else -dy) > 0 else -1
    for k, s in strips.items():
        if s.flat == flat:                                                  # at the end of the line
            if abs((s.b if sign > 0 else s.a) - at) < 2 * SAME and abs(side - s.side) < s.w / 2 + SAME:
                return s, s.b if sign > 0 else s.a
        elif abs(s.side + sign * s.w / 2 - at) < 2 * SAME and s.a - SAME < side < s.b + SAME:             # on its side
            end = next((v for v in (s.a, s.b) if abs(v - side) < 0.02 * s.w), None)
            cuts[k].add(side)
            return s, side if end is None else end
    return None, x, y, ("r" if sign > 0 else "l") if flat else ("d" if sign > 0 else "u")


def _grounded(layout, pieces, strips, cuts):
    """Which line each via is on: a line ends in the middle of the via at its end. [(drill, strip, where)]"""
    out = []
    for v in layout.vias:
        x, y = v.x, -v.y
        of = lambda s: (x, y) if s.flat else (y, x)
        near = [(abs(of(s)[1] - s.side), k, s) for k, s in strips.items() if abs(of(s)[1] - s.side) <= s.w / 2 + SAME and s.a - s.w / 2 - v.drill <= of(s)[0] <= s.b + s.w / 2 + v.drill]
        if near:                                                            # else it is in a tee, bend or other shape: see `_inside`
            _, k, s = min(near, key=lambda q: q[0])
            at = of(s)[0]
            if not (at < s.a - SAME and _taken(s, s.a, pieces, strips) or at > s.b + SAME and _taken(s, s.b, pieces, strips)):
                out.append([v.drill, k, s, at, v])
    for _, k, s, at, _ in out:
        together = [q for q in out if q[1] == k and abs(q[3] - at) < s.w]              # side by side: one place
        middle = sum(q[3] for q in together) / len(together)
        for q in together:
            q[3] = middle
    for q in out:
        _, k, s, at, _ = q
        if at - s.a < s.w and not _taken(s, s.a, pieces, strips):
            s.a = at
        elif s.b - at < s.w and not _taken(s, s.b, pieces, strips):
            s.b = at
        else:
            cuts[k].add(at)
    return out


def _taken(s, far, pieces, strips):
    """Does the line go on at this end?"""
    lo, hi = s.side - s.w / 2, s.side + s.w / 2
    for p in pieces:
        if p.kind in ("line", "slant", "bend", "tee", "cross", "taper") and strips.get(id(p)) is not s:
            x0, y0, x1, y1 = p.shape.bounds
            (a, b), (c, d) = ((x0, x1), (-y1, -y0)) if s.flat else ((-y1, -y0), (x0, x1))
            if min(abs(a - far), abs(b - far)) < SAME and min(hi, d) - max(lo, c) > SAME:
                return True
    return False


def _joint(p, strips, tapers):
    x0, y0, x1, y1 = p.shape.bounds
    y0, y1 = -y1, -y0
    x, y = (x0 + x1) / 2, (y0 + y1) / 2
    ends = {}
    for q in p.parts:
        s = strips.get(id(q)) or _strip(q)                                       # one that is not there any more is a part of a taper
        way = ("r" if s.a > x else "l") if s.flat else ("d" if s.a > y else "u")
        ends[way] = End(x0 if way == "l" else x1 if way == "r" else s.side, y0 if way == "u" else y1 if way == "d" else s.side, way, s.w)
        if id(q) not in strips:
            e = ends[way]
            f = next((f for t in tapers for f in t.ends if f.way == BACK[way] and abs(f.far - e.far) < 2 * SAME and abs(f.side - e.side) < f.w / 2), None)
            if f is None:
                raise No("the %s at (%.3f, %.3f) mm has an arm that is no line" % (p.kind, x, -y))
            ends[way] = End(e.x if e.flat else f.x, f.y if e.flat else e.y, way, f.w)
    kind = {"tee": "MTE", "cross": "MCR", "bend": "MBN"}[p.kind]
    turned = next(d for d in (0, 90, 180, 270) if {_way(kind, i, d) for i in range(len(SHAPE[kind][0]))} == set(ends))
    e = [ends[_way(kind, i, turned)] for i in range(len(ends))]

    unlike = [(a.w, b.w) for a, b in {"MTE": [], "MCR": [e[:2], e[2:]], "MBN": [e]}[kind] if abs(a.w - b.w) > WIDTHS * max(a.w, b.w)]
    if unlike:
        return Bit("BOX", e, {}, at=(x, y), shape=p.shape, why="a %s that joins lines of %.4g and %.4g mm. Its circuit model has one width for both" % (p.kind, *unlike[0]))

    def one(a, b):
        return (a.w + b.w) / 2
    mm = dict(W1=e[0].w, W2=e[1].w, WS=e[2].w) if kind == "MTE" else dict(W1=one(e[0], e[1]), W2=one(e[2], e[3])) if kind == "MCR" else dict(W=one(*e))
    return Bit(kind, e, mm, square=p.text == "square", at=(x, y), shape=p.shape)


def _way(kind, i, deg):
    """Where pin i of a symbol points to on the screen, if it is turned by deg."""
    (x, y), (mx, my) = SHAPE[kind][0][i], SHAPE[kind][1]
    q = turn((x - mx, y - my), deg)
    return next(k for k, d in WAY.items() if d[0] * q[0] + d[1] * q[1] > 1)


def _taper(p):
    import shapely
    c = shapely.get_coordinates(p.shape.simplify(SAME))[:-1]
    x0, y0, x1, y1 = p.shape.bounds
    flat = p.along == "x"
    a, b = (x0, x1) if flat else (-y1, -y0)

    def edge(v):
        s = [(q[1] if flat else q[0]) for q in c if abs((q[0] if flat else -q[1]) - v) < 2 * SAME]
        return (-(max(s) + min(s)) / 2 if flat else (max(s) + min(s)) / 2), max(s) - min(s)
    (sa, wa), (sb, wb) = ([float(v) for v in edge(q)] for q in (a, b))
    first, last = _ends(flat, a, b, sa, wa, wb)
    if flat:
        last.y = sb
    else:
        last.x = sb
    return Bit("MTAPER", [first, last], dict(W1=wa, W2=wb, LEN=b - a))


def schematic(layout, pieces, band, joints=False):
    """The Schematic of a layout whose copper is all elements. Its notes say what the circuit models do not have. joints: an edge where several lines end is one point, not a box."""
    said, pieces = [], _plain(layout, pieces)
    bits, vias, lumped = _bits(layout, pieces, said)
    ends = [e for b in bits for e in b.ends]
    # ends that meet
    steps, meet, one = [], [], Same()
    for i, e in enumerate(ends):
        for f in ends[:i]:
            u, v = e.real or e, f.real or f
            if v.way == BACK[u.way] and abs(u.far - v.far) < 2 * SAME and abs(u.side - v.side) < (u.w + v.w) / 2 - SAME:
                meet.append((e, f))
                one.join(id(e), id(f))
    size = Counter(one.root(id(e)) for e in ends)
    for e, f in meet:
        if size[one.root(id(e))] == 2:
            e.mate, f.mate = f, e
            if abs(e.w - f.w) > 2 * SAME and abs(e.w - f.w) > 1e-3 * max(e.w, f.w):
                steps.append((e, f) if e.way in "rd" else (f, e))
    joined = []
    for r in (r for r, k in size.items() if k > 2):                         # one line ends at two others: no element, so a plain joint or a box between them
        them = [e for e in ends if one.root(id(e)) == r]
        if joints and not any(e.real for e in them):
            joined.append(them)
            said.append("%d lines of %s mm end at one edge at (%.3f, %.3f) mm. No circuit model has that: they are joined as if the edge were one point, a rough guess" % (
                len(them), ", ".join("%.4g" % e.w for e in them), sum(e.x for e in them) / len(them), -sum(e.y for e in them) / len(them)))
            continue
        across = [End(e.x, e.y, BACK[e.way], e.w) for e in them]
        for e, f in zip(them, across):
            e.mate, f.mate = f, e
        bits.append(Bit("BOX", across, {}, at=(sum(e.x for e in them) / len(them), sum(e.y for e in them) / len(them)),
                        why="one edge where %d lines of %s mm end" % (len(them), ", ".join("%.4g" % e.w for e in them))))
    ends = [e for b in bits for e in b.ends]
    for a, b in steps:
        off = abs(a.side - b.side)
        edge = off > SAME and abs(off - abs(a.w - b.w) / 2) < SAME
        bit = Bit("MST", [End(a.x, a.y, BACK[a.way], a.w), End(b.x, b.y, BACK[b.way], b.w)], dict(W1=a.w, W2=b.w), square=edge)
        bits.append(bit)
        if off > SAME and not edge:
            said.append("the lines meet %.3g mm out of line at (%.3f, %.3f) mm, but the circuit model of the step takes them as centred. It has too little inductance" % (off, a.x, -a.y))
    order = {"MLI": "TL", "MCP": "CL", "MTE": "Tee", "MCR": "Cross", "MBN": "Bend", "MST": "Step", "MTAPER": "Taper", "BOX": "Open"}
    middle = lambda b: (sum(e.x for e in b.ends) / len(b.ends), sum(e.y for e in b.ends) / len(b.ends))
    n = Counter()
    for b in sorted(bits, key=lambda b: tuple(round(v, 3) for v in middle(b))):
        n[b.kind] += 1
        b.name = "%s%d" % (order[b.kind], n[b.kind])
    # nets
    nets = Same()
    for b in bits:
        for i, e in enumerate(b.ends):
            e.net = (b.name, i)
    stepped = {id(e): s for s, (a, b) in zip((b for b in bits if b.kind == "MST"), steps) for e in (a, b)}
    for e in ends:
        if e.mate and id(e) not in stepped:
            nets.join(e.net, e.mate.net)
    for s, (a, b) in zip((b for b in bits if b.kind == "MST"), steps):
        nets.join(a.net, s.ends[0].net)
        nets.join(b.net, s.ends[1].net)
    for them in joined:
        for e in them[1:]:
            nets.join(them[0].net, e.net)
    boxes = [b for b in bits if b.kind == "BOX"]
    loose = {id(e): b for b in boxes for e in b.ends}                       # a box is drawn below, joined by name: its ends have no place in the drawing
    named = [(e.mate, e) for b in boxes for e in b.ends if e.mate]
    for e, f in named:
        e.mate = f.mate = None
    tied = [e for them in joined for e in them]                             # these too are joined by name
    free = [e for e in ends if not e.mate and not any(e is q for pair in named for q in pair) and not any(e is q for q in tied)]
    ports = []
    for i, p in enumerate(layout.ports, 1):
        e = min(free, key=lambda e: math.dist((e.x, e.y), (p.x, -p.y)), default=None)
        if e is None or math.dist((e.x, e.y), (p.x, -p.y)) > max(0.05, 0.02 * e.w):
            raise No("port P%d is not in the middle of the end of a line" % i)
        ports.append((i, p.z0, e))
        free.remove(e)
    shorted = []
    for k, (drill, _, s, at, v) in enumerate(vias, 1):
        e = next((e for e in ends if not e.real and e.flat == s.flat and abs(e.far - at) < 2 * SAME and abs(e.side - s.side) < SAME), None)
        if e is None:
            raise No("the via at (%.3f, %.3f) mm is on no line" % (v.x, v.y))
        shorted.append(("Via%d" % k, drill, e))
    hung = []
    for p, where in lumped:
        two = []
        for q in where:
            if isinstance(q, End):
                two.append(q)
                continue
            s, at = q
            e = next((e for e in ends if not e.real and e.flat == s.flat and abs(e.far - at) < 2 * SAME and abs(e.side - s.side) < SAME), None)
            if e is None:
                raise No("%s is not at the end of a line or beside one" % p.name)
            two.append(e)
        if nets.root(two[0].net) == nets.root(two[1].net):
            raise No("copper joins the two pads of %s" % p.name)
        hung.append((p, *two))
    gaps = _gaps(layout, [p for p in pieces if p.kind != "gap" or not bridged(layout, p)], free, said)
    return _draw(layout, [b for b in bits if b.kind != "BOX"], steps, ports, shorted, gaps, nets, band, said, hung, boxes, [e for e, _ in named] + tied, loose)


def bridged(layout, piece):
    """Is this gap, or place too close, the one that a part of the board goes across?"""
    import shapely
    return any(shapely.LineString([p.pads[0][:2], p.pads[1][:2]]).intersection(piece.shape).length > 0.5 * min(b - a for a, b in ((piece.shape.bounds[0], piece.shape.bounds[2]), (piece.shape.bounds[1], piece.shape.bounds[3]))) for p in layout.parts)


def _gaps(layout, pieces, free, said):
    """[(End, End, (between them, to ground, to ground) in F)]"""
    out = []
    er = _er(layout)
    for p in pieces:
        if p.kind == "gap":
            x0, y0, x1, y1 = p.shape.bounds
            hit = []
            for e in free:
                a, b, lo, hi = (x0, x1, -y1, -y0) if e.flat else (-y1, -y0, x0, x1)
                if min(abs(e.far - a), abs(e.far - b)) < 2 * SAME and min(hi, e.side + e.w / 2) - max(lo, e.side - e.w / 2) > SAME:
                    hit.append(e)
            if len(hit) != 2:
                raise No("the gap at (%.3f, %.3f) mm is not between the open ends of two lines" % p.shape.centroid.coords[0])
            a, b = sorted(hit, key=lambda e: e.far)
            out.append((a, b, microstrip.gap(a.w, b.w, abs(b.far - a.far), layout.height, er)))
    return out


def _er(layout):
    return layout.height / sum(d.t / d.er for d in layout.top.under)


# ---- the drawing

class Lanes:
    """Columns or rows: places of the layout in their order, with the least distance that the symbols need, in steps."""

    def __init__(self):
        self.one, self.spots, self.need = Same(), {}, []

    def at(self, v, sub):
        key = next((k for k in self.spots if k[1] == sub and abs(k[0] - v) < SAME), None) or (v, sub)
        self.spots[key] = v
        return key

    def apart(self, a, b, steps):
        self.need.append((a, b, steps))

    def places(self):
        groups = {}
        for k in self.spots:
            groups.setdefault(self.one.root(k), []).append(k)
        where = {r: (sum(k[0] for k in g) / len(g), sum(k[1] for k in g) / len(g)) for r, g in groups.items()}
        board = sorted(where, key=lambda r: (round(where[r][0] / SAME), where[r][1]))
        pos = {r: i for i, r in enumerate(board)}
        # The order is the board's, unless a constraint says otherwise (a series chain whose rows a flipped section turns over):
        # a topological sort that takes the earliest board place first, so it is the board's order when that order fits
        succ, indeg = {i: set() for i in range(len(board))}, [0] * len(board)
        for a, b, n in self.need:
            i, j = pos[self.one.root(a)], pos[self.one.root(b)]
            if n and i != j and j not in succ[i]:
                succ[i].add(j)
                indeg[j] += 1
        ready, order = [i for i in range(len(board)) if not indeg[i]], []
        heapq.heapify(ready)
        while ready:
            i = heapq.heappop(ready)
            order.append(i)
            for j in succ[i]:
                indeg[j] -= 1
                if not indeg[j]:
                    heapq.heappush(ready, j)
        if len(order) < len(board):
            return None                                                     # the constraints contradict each other
        row = [board[i] for i in order]
        rank = {r: i for i, r in enumerate(row)}
        need = [(rank[self.one.root(a)], rank[self.one.root(b)], n) for a, b, n in self.need]
        need += [(i, i + 1, 1 if abs(where[row[i + 1]][0] - where[row[i]][0]) > SAME else 0) for i in range(len(row) - 1)]
        if any(a >= b for a, b, n in need if n):
            return None                                                     # places a hair apart that are one for one part and two for another
        out = [0] * len(row)
        for j in range(len(row)):
            out[j] = max([0] + [out[a] + n for a, b, n in need if b == j and a < b])
        return {k: out[rank[self.one.root(k)]] for k in self.spots}


def _chain(real, ports):
    """A series chain of lines and coupled sections between two ports. A person draws it in one row. The layout is a staircase, as each section goes in
    on one line and out on the other: every second section is turned over, so that all ends lie on two rails.
    Gives the ends of the two rails, the pairs of ends that meet, and the sections to turn over. None when the layout is anything else."""
    owner = {id(e): b for b in real for e in b.ends}
    first = next((b for b in real if b.kind == "MCP"), None)
    if first is None or len(ports) != 2 or any(b.kind not in ("MLI", "MTAPER", "MCP") for b in real) or len({e.flat for b in real for e in b.ends}) > 1:
        return None
    second = lambda e: owner[id(e)].kind == "MCP" and any(e is q for q in owner[id(e)].ends[1:3])
    over, todo, pairs = {id(first): False}, [first], []                     # for a line: whether it lies on the second rail
    while todo:
        b = todo.pop()
        for e in b.ends:
            f = e.mate
            if not f:
                continue
            c, turn = owner[id(f)], over[id(b)] ^ second(e) ^ second(f)
            if id(c) not in over:
                over[id(c)] = turn
                todo.append(c)
            elif over[id(c)] != turn:
                return None
            if e.way in "rd":
                pairs.append((e, f))
    if len(over) != len(real):
        return None
    rails = [], []
    for b in real:
        for e in b.ends:
            rails[over[id(b)] ^ second(e)].append(e)
    return rails, pairs, {id(b) for b in real if b.kind == "MCP" and over[id(b)]}


def _draw(layout, bits, steps, ports, shorted, gaps, nets, band, said, hung=(), boxes=(), named=(), loose=()):
    X, Y = Lanes(), Lanes()
    step_bits = [b for b in bits if b.kind == "MST"]
    real = [b for b in bits if b.kind != "MST"]
    chain = _chain(real, ports)
    rails, pairs, over = chain or ((), (), ())
    for b in real:
        for e in b.ends:
            sub = {"r": 0, "d": 0, "l": 2, "u": 2}[e.way]
            e.X, e.Y = (X.at(e.x, sub), Y.at(e.y, 1)) if e.flat else (X.at(e.x, 1), Y.at(e.y, sub))
    for b in real:
        if b.kind in ("MLI", "MTAPER"):
            a, c = b.ends
            along, across = (X, Y) if a.flat else (Y, X)
            along.apart(*((a.X, c.X) if a.flat else (a.Y, c.Y)), 5)
            across.one.join(*((a.Y, c.Y) if a.flat else (a.X, c.X)))
        elif b.kind == "MCP":
            a, a2, c2, c = b.ends
            for p, q in ((a, c), (a2, c2)):
                (X if a.flat else Y).apart(*((p.X, q.X) if a.flat else (p.Y, q.Y)), 3)
            p, q = (a2, a) if id(b) in over else (a, a2)
            (Y if a.flat else X).apart(*((p.Y, q.Y) if a.flat else (p.X, q.X)), 3)
        else:
            cx, cy = X.at(b.at[0], 1), Y.at(b.at[1], 1)
            b.at = (cx, cy)
            for e in b.ends:
                if e.flat:
                    Y.one.join(cy, e.Y)
                    X.apart(*((e.X, cx) if e.way == "l" else (cx, e.X)), 2)
                else:
                    X.one.join(cx, e.X)
                    Y.apart(*((e.Y, cy) if e.way == "u" else (cy, e.Y)), 2)
    stepped = {id(a): (a, b, s) for (a, b), s in zip(steps, step_bits)}
    done = set()
    for b in real:
        for e in b.ends:
            f = e.mate
            if not f or id(e) in done:
                continue
            done |= {id(e), id(f)}
            a, c = (e, f) if e.way in "rd" else (f, e)
            if abs(a.side - c.side) < SAME:
                (Y if a.flat else X).one.join(*((a.Y, c.Y) if a.flat else (a.X, c.X)))
            if id(a) in stepped:
                (X if a.flat else Y).apart(*((a.X, c.X) if a.flat else (a.Y, c.Y)), 9 if stepped[id(a)][2].square else 3)
    for rail in rails:
        for e in rail[1:]:
            (Y if e.flat else X).one.join(*((rail[0].Y, e.Y) if e.flat else (rail[0].X, e.X)))
    for a, c in pairs:                                                      # the open ends that face each other on a rail do not touch
        (X if a.flat else Y).apart(*((a.X, c.X) if a.flat else (a.Y, c.Y)), 2)
    for a, b, _ in gaps:
        (X if a.flat else Y).apart(*((a.X, b.X) if a.flat else (a.Y, b.Y)), 6)
    straight, used = {}, Counter(id(e) for _, a, b in hung for e in (a, b))
    used.update(id(e) for e in named)
    busy = {*loose, *(id(e) for e in named)} | {id(q) for e in [e for _, _, e in shorted] + [e for a, b, _ in gaps for e in (a, b)] for q in (e, e.mate) if q}
    for p, a, b in hung:
        # drawn between its two places: from an open end to one that faces it, or to a line across its way. All others are drawn below and joined by name
        for u, v in ((a, b), (b, a)):
            face = not v.mate and v.way == BACK[u.way] and abs(v.side - u.side) < SAME
            across = v.flat != u.flat and abs(v.far - u.side) < SAME
            ahead = ((v.far if face else v.side) - u.far) * (1 if u.way in "rd" else -1) > SAME
            if not u.mate and used[id(u)] == 1 and not {id(u), id(v)} & busy and ahead and (across or face and used[id(v)] == 1):
                straight[p.name] = (u, v)
                along, side = (X, Y) if u.flat else (Y, X)
                of, by = (lambda e: e.X if u.flat else e.Y), (lambda e: e.Y if u.flat else e.X)
                along.apart(*((of(u), of(v)) if u.way in "rd" else (of(v), of(u))), 6)
                for e in (v, v.mate):
                    if e:
                        side.one.join(by(u), by(e))
                break
    # room for the names between parts side by side that do not belong together
    for lanes, flat in () if chain else ((Y, True), (X, False)):
        side = sorted({(e.Y if flat else e.X) for b in real if b.kind in ("MLI", "MTAPER", "MCP") for e in b.ends if e.flat == flat}, key=lambda k: k[0])
        for p, q in zip(side, side[1:]):
            if lanes.one.root(p) != lanes.one.root(q) and q[0] - p[0] > SAME:
                lanes.apart(p, q, 3)
    xs, ys = X.places(), Y.places()
    laid = xs is not None and ys is not None
    spot = (lambda e: (U * xs[e.X], U * ys[e.Y])) if laid else (lambda e: (0.0, 0.0))
    names, parts, wires = {}, [], []

    def net(e):
        return names.setdefault(nets.root(e.net), "n%d" % (len(names) + 1))

    short = {}

    def wire(*points, label=""):
        q = [p for i, p in enumerate(points) if i == 0 or p != points[i - 1]]
        if len(q) > 1:
            wires.append((q, label))

    def put(b, ends, at, deg, pins, **k):
        parts.append(Element(b.name, b.kind, [net(e) for e in ends], deg, at, pins, {p: (b.name, p, "%.9g" % (v / 1000), v) for p, v in b.mm.items()}, square=b.square and b.kind == "MBN", **k))
    for b in real:
        q = [spot(e) for e in b.ends]
        if b.kind in ("MLI", "MTAPER", "MCP"):
            flat = b.ends[0].flat
            k = 0 if flat else 1
            half = (abs(q[-1][k] - q[0][k]) - 3 * U) / 2 if laid else 0
            half = U * math.floor(half / U)
            pins = []
            for e, p in zip(b.ends, q):
                inward = half if e.way in "lu" else abs(q[-1][k] - q[0][k]) - half - 3 * U
                pin = (p[0] - WAY[e.way][0] * inward, p[1] - WAY[e.way][1] * inward)
                pins.append(pin)
                if any(e is q for q in named) and math.dist(p, pin) > 1:     # what it met is a box now: it stops on the way, with a name
                    short[id(e)] = pin, ((p[0] + pin[0]) / 2, (p[1] + pin[1]) / 2)
                else:
                    wire(p, pin)
            ends = b.ends
            if b.kind == "MCP" and flat == (id(b) in over):                 # turned over, or by 90 degrees (the first line is then the right one)
                ends, pins = [ends[i] for i in (1, 0, 3, 2)], [pins[i] for i in (1, 0, 3, 2)]
            put(b, ends, (sum(p[0] for p in pins) / len(pins), sum(p[1] for p in pins) / len(pins)), 0 if flat else 90, pins)
        else:
            at = (U * xs[b.at[0]], U * ys[b.at[1]]) if laid else (0.0, 0.0)
            deg = next(d for d in (0, 90, 180, 270) if all(_way(b.kind, i, d) == e.way for i, e in enumerate(b.ends)))
            pins = [(at[0] + U * WAY[e.way][0], at[1] + U * WAY[e.way][1]) for e in b.ends]
            for p, pin in zip(q, pins):
                wire(pin, p)
            put(b, b.ends, at, deg, pins)
    owner = {id(e): (b.name, {"MTAPER": "W%d" % (i + 1)}.get(b.kind, "W"), "%.9g" % (e.w / 1000), e.w) for b in real for i, e in enumerate(b.ends)}
    joined = set()
    for b in real:
        for e in b.ends:
            f = e.mate
            if not f or id(e) in joined:
                continue
            joined |= {id(e), id(f)}
            a, c = (e, f) if e.way in "rd" else (f, e)
            p, q = spot(a), spot(c)
            corner = (q[0], p[1]) if a.flat else (p[0], q[1])
            if id(a) not in stepped:
                wire(p, corner, q)
                continue
            s = stepped[id(a)][2]
            d, wide = WAY[a.way], 3 if s.square else 1
            one = (p[0] + d[0] * U, p[1] + d[1] * U)
            two = (one[0] + d[0] * 2 * wide * U, one[1] + d[1] * 2 * wide * U)
            wire(p, one)
            wire(two, corner, q)
            parts.append(Element(s.name, "MST", [net(a), net(c)], 0 if a.flat else 90, ((one[0] + two[0]) / 2, (one[1] + two[1]) / 2), [one, two], {"W1": owner[id(a)], "W2": owner[id(c)]}, common_edge=s.square))
    out = lambda e, n: (spot(e)[0] + n * U * WAY[e.way][0], spot(e)[1] + n * U * WAY[e.way][1])
    apart, said_at = [(i, ohm, e) for i, ohm, e in ports if id(e) in loose], {}

    def label_of(e):
        """The name that joins this end to what is drawn below. A place that is in the drawing gets a short wire with it."""
        n = net(e)
        if n not in said_at or id(e) not in loose and not said_at[n]:
            if id(e) in loose:
                said_at.setdefault(n, False)
            else:
                said_at[n] = True
                q, way = spot(e), e.way if not e.mate and used[id(e)] <= 1 else "u" if e.flat else "l"
                wire(q, (q[0] + U * WAY[way][0], q[1] + U * WAY[way][1]), label="to_" + n)
        return "to_" + n
    for i, ohm, e in ports:
        if id(e) in loose:
            continue
        parts.append(Element("P%d" % i, "PORT", [net(e)], {"r": 0, "d": 90, "l": 180, "u": 270}[e.way], out(e, 2), [out(e, 2)], {}, ohm=ohm, num=i))
        wire(spot(e), out(e, 2))
    for i, (name, drill, e) in enumerate(shorted):
        way = e.way if not e.mate else "d" if e.flat else "r"
        d, p = WAY[way], spot(e)
        pin = (p[0] + U * d[0], p[1] + U * d[1])
        parts.append(Element(name, "MVH", [net(e)], {"r": 0, "d": 90, "l": 180, "u": 270}[way], (pin[0] + U * d[0], pin[1] + U * d[1]), [pin], {"D": (name, "D", "%.9g" % (drill / 1000), drill)}))
        wire(p, pin)
    low = max([p[1] for e in parts for p in e.pins] + [0]) + 6 * U
    left = min([p[0] for e in parts for p in e.pins] + [0])
    for i, (a, c, farad) in enumerate(gaps, 1):
        p, q = spot(a), spot(c)
        corner = (q[0], p[1]) if a.flat else (p[0], q[1])
        d = WAY[a.way]
        one, two = (p[0] + d[0] * U, p[1] + d[1] * U), (p[0] + d[0] * 4 * U, p[1] + d[1] * 4 * U)
        cap = lambda name, v, ns, deg, pins: parts.append(Element(name, "C", ns, deg, ((pins[0][0] + pins[1][0]) / 2, (pins[0][1] + pins[1][1]) / 2), pins, {}, value=("%.4g" % v, float("%.4g" % v))))
        cap("Gap%d" % i, farad[0], [net(a), net(c)], 0 if a.flat else 90, [one, two])
        for e, end, v, k in ((a, one, farad[1], "a"), (c, two, farad[2], "b")):
            label = "gap%d_%s" % (i, k)
            wire(*((p, one) if e is a else (two, corner, q)), label=label)
            top = (left, low)
            pins = [(top[0], top[1] + U), (top[0], top[1] + 4 * U)]
            wire((top[0] + 2 * U, top[1]), top, pins[0], label=label)
            cap("Gap%d%s" % (i, k), v, [net(e), EARTH], 90, pins)
            parts.append(Element("GND%d" % (2 * i - (k == "a")), "GND", [EARTH], 0, pins[1], [pins[1]], {}))
            left += 5 * U
    value = lambda v: ("%.6g" % v, float("%.6g" % v))
    for p, a, b in hung:
        kind = p.name[0].upper()
        ohm = {"ohm": p.value} if kind == "R" else {}
        if p.name in straight:
            u, v = straight[p.name]
            q, r, d = spot(u), spot(v), WAY[u.way]
            one, two = (q[0] + d[0] * U, q[1] + d[1] * U), (q[0] + d[0] * 4 * U, q[1] + d[1] * 4 * U)
            turned = u.way in "lu"                                          # its first pin is the left or upper one
            ends, pins = ((v, u), [two, one]) if turned else ((u, v), [one, two])
            parts.append(Element(p.name, kind, [net(e) for e in ends], 0 if u.flat else 90, ((one[0] + two[0]) / 2, (one[1] + two[1]) / 2), pins, {}, value=value(p.value), **ohm))
            wire(q, one)
            wire(two, r)
            continue
        pins = [(left, low + U), (left, low + 4 * U)]
        for e, pin, turned in ((a, pins[0], -1), (b, pins[1], 1)):
            label = label_of(e)
            wire((pin[0] + 2 * U, pin[1] + turned * U), (pin[0], pin[1] + turned * U), pin, label=label)
        parts.append(Element(p.name, kind, [net(a), net(b)], 90, (left, low + 2.5 * U), pins, {}, value=value(p.value), **ohm))
        left += 6 * U
    for i, ohm, e in apart:
        parts.append(Element("P%d" % i, "PORT", [net(e)], 180, (left, low), [(left, low)], {}, ohm=ohm, num=i))
        wire((left, low), (left + 2 * U, low), label=label_of(e))
        left += 6 * U
    for e in named:                                                         # short: another line may end at the other side of the same box
        if id(e) not in loose and not said_at.get(net(e)):
            said_at[net(e)] = True
            wire(*short.get(id(e), (spot(e), out(e, 0.25))), label="to_" + net(e))
    unknown, low = [], low + 9 * U
    for b in boxes:
        ns, half = [net(e) for e in b.ends], (len(b.ends) + 1) // 2
        pins = [(left + 3 * U * (k // half), low + U * (k % half)) for k in range(len(ns))]
        for k, (e, q) in enumerate(zip(b.ends, pins)):
            n = 1 if k // half else -1
            wire(q, (q[0] + 2 * n * U, q[1]), label=label_of(e))
        place = "(%.3f, %.3f) mm" % (b.at[0], -b.at[1])
        box = Element(b.name, "BOX", ns, 0, (left + 1.5 * U, low + U * (half - 1) / 2), pins, {},
                      model=("to be finished", {"What": b.why, "Place": place}, ["%.4g mm %s" % (e.w, {"l": "left", "r": "right", "u": "top", "d": "bottom"}[e.way]) if e.w else "a part" for e in b.ends]))
        note = "%s (%s at %s): left out. No circuit model has it. The circuit is not complete without it" % (b.name, b.why, place)
        said.append(note)
        unknown.append((box, note, None))
        left += 12 * U
    top = layout.top
    board = Board("board", [(d.t, d.er, d.tand) for d in top.under], top.thickness, (top.rough or 0.0) / 1000)
    sch = Schematic(layout.name, parts, wires, Counter(n for p in [*parts, *(u[0] for u in unknown)] for n in p.nets), {}, board, band, list(said), FROM_LAYOUT, unknown)
    if hung:
        sch.notes.append("%s: only the value, without package. The field solvers here add the inductance of the package in series, 0.25 nH for an 0402" % ", ".join(p.name for p, _, _ in hung))
    if gaps:
        sch.notes.append("%s: %s drawn as three capacitors, with its values at low frequency (Kirschning, Jansen and Koster 1983). They are not real components" % (", ".join("Gap%d" % (i + 1) for i in range(len(gaps))), "each gap is" if len(gaps) > 1 else "the gap is"))
    if not laid:
        from schematic import with_names
        sch = with_names(sch)
    return sch
