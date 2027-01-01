"""Copper that should touch and does not. Found once, when a board is read; what is found or closed is written into the prepared board.

Certain signs only: the pad of an R, L or C or of a port with no copper but its own, and, on boards with real nets, one net in several
pieces. A gap between two lines without nets is never taken for a mistake: it may be a coupled line. `suspicious` names those that hardly are.
"""
import math
from itertools import combinations

from shapely.geometry import Point, Polygon
from shapely.ops import nearest_points, unary_union

from formats.geometry import polygons

TOUCH = 1e-3     # mm
TINY = 0.05      # mm; also at most a fifth of the board height


class _Pieces:
    """The pieces of copper, and which of them are dealt with as one."""

    def __init__(self, copper):
        self.all = polygons(copper)
        self.up = list(range(len(self.all)))

    def root(self, i):
        while self.up[i] != i:
            i = self.up[i]
        return i

    def join(self, a, b):
        self.up[self.root(a)] = self.root(b)

    def at(self, shape):
        near = [(p.distance(shape), i) for i, p in enumerate(self.all)]
        d, i = min(near, default=(1e9, None))
        return i if d < TOUCH else None


def _this_side(copper, here, there):
    """The copper that is nearer to the middle of this pad than to that of the other one: [Polygon]."""
    (x, y), (u, v) = here.centroid.coords[0], there.centroid.coords[0]
    n = math.hypot(u - x, v - y)
    if n < TOUCH:
        return []
    ux, uy, mx, my, far = (u - x) / n, (v - y) / n, (x + u) / 2, (y + v) / 2, 1e4
    half = Polygon([(mx - far * uy, my + far * ux), (mx + far * uy, my - far * ux), (mx + far * (uy - ux), my - far * (ux + uy)), (mx - far * (uy + ux), my + far * (ux - uy))])
    return polygons(copper.intersection(half))


def bridge(a, b, others):
    """Copper that fills the gap between a and b, only where they are near, or None if that would touch something else or does not join them."""
    g = a.distance(b)
    both, first = unary_union([a, b]), None
    where = a.buffer(g + TOUCH).intersection(b.buffer(g + TOUCH))
    one = lambda s: len(polygons(s)) == 1
    for k in range(7):                                                      # straight edges need the smallest, round ends of tracks a larger one
        r = (g / 2 + TOUCH / 2) * 2 ** k
        parts = [p for p in polygons(both.buffer(r, join_style=2).buffer(-r, join_style=2).difference(both).intersection(where)) if p.distance(a) < TOUCH / 10 and p.distance(b) < TOUCH / 10]
        if not parts or any(p.distance(o) < 2 * TOUCH for p in parts for o in others):
            continue
        whole = unary_union([both, *parts]).buffer(TOUCH, join_style=2).buffer(-TOUCH, join_style=2)
        if not one(whole):
            continue
        first = first or parts
        neck = whole.intersection(where.buffer(4 * g)).buffer(-1.5 * g, join_style=2)
        if any(p.distance(a) < TOUCH and p.distance(b) < TOUCH for p in polygons(neck)):         # at least three times as wide as long: no needle
            return parts
    return first


def find(copper, pads, nets, vias, limit=0.0):
    """([what is still open], [what was closed], [added copper]). pads: [{ref, number, net, shape, port}] of the parts that are solved and of the ports;
    nets: {name: [points on its copper]}, only nets that mean something; limit: mm, close gaps up to this."""
    pieces, open_, closed, added = _Pieces(copper), [], [], []
    of_net = {n: {i for p in points if (i := pieces.at(Point(p))) is not None} for n, points in nets.items()}
    owner = {}
    for n, some in of_net.items():
        for i in some:
            owner.setdefault(i, set()).add(n)

    def gap(a, b, what, rivals=(), pb=None):
        pa, pb = pieces.all[a], pb or pieces.all[b]
        d, (q, _) = pa.distance(pb), nearest_points(pa, pb)
        text = "%s, %.3g mm apart at (%.3f, %.3f) mm" % (what, d, q.x, -q.y)
        patch, why = None, ""
        if d <= limit:
            if any(pa.distance(c) <= limit for c in rivals):
                why = ". Not closed: more than one line is that near"
            else:
                patch = bridge(pa, pb, [p for i, p in enumerate(pieces.all) if i not in (a, b)])
                why = "" if patch else ". Not closed: straight copper across would not join them, or would touch something else"
        if patch:
            added.extend(patch)
            closed.append(text)
        else:
            open_.append(text + why)
        pieces.join(a, b)

    where = [pieces.at(Point(p["shape"].representative_point())) for p in pads]
    for p, i in zip(pads, where):
        if i is None or not _only(pieces.all[i], p["shape"]) or any(p["shape"].distance(Point(v)) < TOUCH for v in vias):
            continue                                                        # there is a line on it, or a via in it
        name = "port %s" % p["ref"] if p["port"] else "%s pad %s" % (p["ref"], p["number"])
        if pieces.root(i) != i or any(pieces.root(k) == i for k in range(len(pieces.up)) if k != i):
            continue                                                        # said already, from the other side
        other = {k: q["shape"] for q, k in zip(pads, where) if q["ref"] == p["ref"] and q is not p and k is not None}
        fits = lambda k: k != i and (not nets or k not in owner or not owner.get(i) or bool(owner[i] & owner[k]))
        # across the part itself is never meant. But both ends can be on one piece, as at the resistor of a Wilkinson divider
        near = [(g, k) for k in range(len(pieces.all)) if fits(k) for g in (_this_side(pieces.all[k], p["shape"], other[k]) if k in other else [pieces.all[k]])]
        near.sort(key=lambda c: pieces.all[i].distance(c[0]))
        if near:
            gap(i, near[0][1], "%s and the nearest copper" % name, [g for g, _ in near[1:]], near[0][0])
        else:
            open_.append("%s touches no copper" % name)
    for n, some in sorted(of_net.items()):
        while len({pieces.root(i) for i in some}) > 1:
            _, a, b = min((pieces.all[a].distance(pieces.all[b]), a, b) for a in some for b in some if a < b and pieces.root(a) != pieces.root(b))
            gap(a, b, "two pieces of the net %s" % n)
    return open_, closed, added


def _only(piece, shape):
    """Is this piece of copper nothing but this pad?"""
    return piece.difference(shape.buffer(0.005)).area <= 0.01 * shape.area


def suspicious(copper, pads, nets, height):
    """Gaps between two lines that may be meant to touch: tiny, and across the end of a line. Coupled lines face each other over a long way, and corners that
    only pass each other over none. On circuitRF's examples and the boards here, mistakes had 13 to 33 um over 0.6 to 0.8 mm, coupled lines 72 um or more."""
    pieces, out = _Pieces(copper), []
    net = {i: n for n, points in nets.items() for p in points if (i := pieces.at(Point(p))) is not None}
    for i, j in combinations(range(len(pieces.all)), 2):
        a, b = pieces.all[i], pieces.all[j]
        g = a.distance(b)
        if not 2 * TOUCH < g <= min(TINY, height / 5) or i in net and j in net or any(_only(x, p["shape"]) for x in (a, b) for p in pads):
            continue                                                        # with nets on both it is known; a pad alone is reported already
        face = a.intersection(b.buffer(1.5 * g)).area / (0.5 * g)
        if 3 * g < face < 3 * height:
            q, _ = nearest_points(a, b)
            out.append("only %.3g mm between two lines at (%.3f, %.3f) mm, over a width of %.2g mm" % (g, q.x, -q.y, face))
    return out


def into(model, copper, limit):
    """Put what is found into the description of a board, and take out what was only needed to find it. A board without gaps is not changed."""
    seen = model.pop("touch", None)
    if not seen:
        return
    parts = {e.get("ref") for e in model.get("lumped_elements", [])}
    pads = [dict(p, shape=Polygon(p["shape"]).buffer(0)) for p in sorted(seen["pads"], key=lambda p: (p["ref"], p["number"])) if p["port"] or p["ref"] in parts]      # KiCad's order changes
    nets = seen["nets"] if len(seen["nets"]) > 1 else {}                    # all copper on one net, as on boards drawn here: the net says nothing
    open_, closed, added = find(copper, pads, nets, [(v["x"], v["y"]) for v in model.get("vias", [])], limit)
    z = {c["name"]: c["z"] for c in model["copper_layers"]}
    if near := suspicious(unary_union([copper, *added]).buffer(TOUCH, join_style=2).buffer(-TOUCH, join_style=2), pads, nets, abs(z[model["ports"][0]["layer"]] - z[model["ports"][0]["ref_layer"]])):
        model["near"] = near
    if open_:
        model["gaps"] = open_
    if closed:
        model["closed_gaps"], model["added"], model["close_gaps"] = closed, [[list(c) for c in p.exterior.coords[:-1]] for p in added], limit


def stop(d, allow, how=("--close-gaps 0.05", "--allow-gaps")):
    """Before solving: a part that is not connected makes another circuit."""
    if d.model.get("gaps") and not allow:
        raise SystemExit("Not solved: copper that should touch does not.\n  %s\nBest correct the layout. Or: %s adds copper across such gaps up to 0.05 mm, only in the copy that is solved. "
                         "%s solves it as drawn, open." % ("\n  ".join(d.model["gaps"]), *how))
