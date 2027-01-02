"""model.json -> one design that every solver gets, so that a difference comes from the solver and not from the import.

Millimetres, y up. The reference plane of a port is the centre of its pad: copper behind it is cut off, and every
solver's S-parameters are referred to that plane in 50 ohm.
"""
import json
import math

from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box
from shapely.ops import unary_union

from formats.geometry import polygons
from microstrip import er_eff_z0          # noqa: F401, the solvers take it from here

C0 = 299792458.0
CLOSE = 1e-3     # mm on each side


class DesignError(SystemExit):
    pass


def _area(r):
    return 0.5 * sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(r, r[1:] + r[:1]))


def _polygon(points, split_rings):
    outline, loops = split_rings(points)
    p = Polygon(outline).buffer(0)
    for r in loops:
        q = Polygon(r).buffer(0)
        p = p.difference(q) if (_area(r) > 0) != (_area(outline) > 0) else p.union(q)
    return p


def _run(copper, x, y, d, limit=500.0):
    """Length of copper from (x, y) along d."""
    hit = LineString([(x, y), (x + d[0] * limit, y + d[1] * limit)]).intersection(copper)
    parts = [g for g in getattr(hit, "geoms", [hit]) if g.distance(LineString([(x, y), (x, y + 1e-9)])) < 1e-3]
    return max((g.length for g in parts), default=0.0)


def _width(copper, x, y, d):
    n = (-d[1], d[0])
    return _run(copper, x, y, n) + _run(copper, x, y, (-n[0], -n[1]))


class Design:
    pass


def load(path, split_rings):
    """The prepared board of a KiCad board, from the file that read_board.py made."""
    with open(path) as fh:
        m = json.load(fh)
    m.get("vias", []).sort(key=lambda v: (v["x"], v["y"]))      # KiCad gives them in another order each time
    return prepare(m, {k: [_polygon(p, split_rings) for p in v] for k, v in m["polygons"].items()})


def of_layout(l):
    """The prepared board of a layout record, without KiCad: for the writers that need the ports measured. The solvers get theirs from KiCad."""
    s, (x0, y0, x1, y1) = l.top, l.top.copper.bounds
    m = max(10 * l.height, 5)
    edge = l.box.walls if l.box else (x0 - m, y0 - m, x1 + m, y1 + m)
    z, diel = l.height, []
    for d in s.under:
        diel.append(dict(z_top=z, z_bottom=z - d.t, epsilon=d.er, loss_tangent=d.tand))
        z = round(z - d.t, 9)
    model = dict(copper_layers=[dict(name="F.Cu", z=l.height, thickness=s.thickness), dict(name="B.Cu", z=0.0)], dielectric_layers=diel,
                 ports=[dict(layer="F.Cu", ref_layer="B.Cu", x=p.x, y=p.y) for p in l.ports], port_names=["P%d" % (i + 1) for i in range(len(l.ports))],
                 vias=[dict(x=v.x, y=v.y, r=v.drill / 2) for v in l.vias], edge=list(edge), roughness=s.rough,
                 box=dict(walls=list(l.box.walls), cover=l.box.cover) if l.box else None, lumped_elements=[dict(ref=p.name) for p in l.parts])
    return prepare(model, {"F.Cu": [s.copper], "B.Cu": [box(*edge)]})


def closed(shapes):
    """One area of copper. Gaps below 2 um are closed: Qucs-RFlayout rounds its coordinates, and a solver sees such a gap as an open circuit."""
    return unary_union(shapes).buffer(CLOSE, join_style=2).buffer(-CLOSE, join_style=2).simplify(CLOSE)


def prepare(m, shapes):
    """What the solvers need to know. m: the description; shapes: {copper layer: polygons}."""
    d = Design()
    d.model, d.warnings = m, [w for w in m.get("warnings", [])]
    layers = m["copper_layers"]
    d.signal = m["ports"][0]["layer"]
    if any(p["layer"] != d.signal for p in m["ports"]):
        raise DesignError("The ports are on different copper layers. This flow handles one signal layer above a ground plane.")
    names = [c["name"] for c in layers]
    d.ground = m["ports"][0]["ref_layer"]
    z = {c["name"]: c["z"] for c in layers}
    if names.index(d.signal) != 0:
        raise DesignError("The ports are on %s. This flow handles lines on the top copper layer (F.Cu)." % d.signal)
    d.diel = [dict(t=l["z_top"] - l["z_bottom"], er=l["epsilon"], tand=l["loss_tangent"])
              for l in m["dielectric_layers"] if l["z_bottom"] >= z[d.ground] - 1e-6 and l["z_top"] <= z[d.signal] + 1e-6]
    d.h = sum(l["t"] for l in d.diel)          # from the ground up to the signal layer; RFsim lists the top one first
    d.cu_t = layers[0].get("thickness", 0.035)
    d.rough = m.get("roughness")               # um; and a metal box: walls x0, y0, x1, y1 and the air under its cover, mm
    d.box = m.get("box")
    top = closed(list(shapes.get(d.signal, [])) + [Polygon(p) for p in m.get("added", [])])          # added: copper across gaps, see formats/gaps.py
    gnd = unary_union(shapes.get(d.ground, []))
    if m.get("etch"):                                        # mm: every line this much wider (or narrower), every gap the opposite
        drawn, top = top, top.buffer(m["etch"] / 2, join_style=2)
        if len(polygons(top)) != len(polygons(drawn)) or sum(len(p.interiors) for p in polygons(top)) != sum(len(p.interiors) for p in polygons(drawn)):
            raise DesignError("With lines %+.4g mm wider a gap closes, or a line breaks or vanishes. That is another circuit." % m["etch"])
    d.warnings += ["OPEN: " + g + "." for g in m.get("gaps", [])] + ["Copper was added to close a gap, not in your drawing: " + g + "." for g in m.get("closed_gaps", [])]
    d.warnings += ["Is this meant to touch? There are " + g + ". It is solved as drawn, open." for g in m.get("near", [])]
    d.ports = []
    for name, p in zip(m["port_names"], m["ports"]):
        x, y = p["x"], p["y"]
        runs = sorted(((_run(top, x, y, v), v) for v in ((1, 0), (-1, 0), (0, 1), (0, -1))), reverse=True)
        if not runs[0][0]:
            raise DesignError("Port %s: no copper under the centre of its pad." % name)
        v = runs[0][1]
        w0 = _width(top, x + 1e-3 * v[0], y + 1e-3 * v[1], v)
        step = min(0.5 * w0, 0.3 * runs[0][0])
        w = _width(top, x + step * v[0], y + step * v[1], v)
        if runs[0][0] < 1.5 * w:
            d.warnings.append("Port %s: only %.2f mm of straight line at a width of %.2f mm. Give each port at least two "
                              "line widths of straight line." % (name, runs[0][0], w))
        back = max(runs, key=lambda r: -(r[1][0] * v[0] + r[1][1] * v[1]))[0]
        if back > max(1.5 * w, 1.0):
            raise DesignError("Port %s is in the middle of a line, not on its end: %.2f mm of copper goes on behind it."
                              % (name, back))
        n = (abs(v[1]), abs(v[0]))
        s = 0.5 * w + 0.02
        cut = box(min(x, x - v[0] * (back + 1)) - n[0] * s, min(y, y - v[1] * (back + 1)) - n[1] * s,
                  max(x, x - v[0] * (back + 1)) + n[0] * s, max(y, y - v[1] * (back + 1)) + n[1] * s)
        top = top.difference(cut)
        if m.get("etch", 0) < 0:                             # the line goes on to the port: its end is not etched back there
            e = 2 * abs(m["etch"])
            top = top.union(box(min(x, x + v[0] * e) - n[0] * w / 2, min(y, y + v[1] * e) - n[1] * w / 2, max(x, x + v[0] * e) + n[0] * w / 2, max(y, y + v[1] * e) + n[1] * w / 2))
        d.ports.append(dict(name=name, x=x, y=y, d=v, w=w, run=runs[0][0]))
    touching = [p for p in polygons(top)]
    d.copper = MultiPolygon(touching)
    d.vias = [dict(x=v["x"], y=v["y"], drill=2 * v["r"], diameter=v.get("pad", 2 * v["r"] + 0.3)) for v in m.get("vias", [])
              if d.copper.distance(Point(v["x"], v["y"])) < v["r"] and not v.get("apart")]
    pins = [v["apart"] for v in m.get("vias", []) if v.get("apart")]
    if pins:
        d.warnings.append("%d plated holes are not on the ground net (%s), such as the signal pin of a connector: for the planar solvers and Hertzon they are copper without a hole." % (len(pins), ", ".join(sorted(set(pins)))))
    xs = [d.copper.bounds]
    d.bounds = xs[0]
    under = d.copper.buffer(3 * d.h).intersection(box(*m["edge"])) if m["edge"][2] > m["edge"][0] else d.copper
    open_part = under.difference(gnd).area / under.area
    d.ground_open = open_part
    if open_part > 0.002:
        d.warnings.append("%.1f %% of the ground under and beside the lines is open. The planar solvers (mom25d, Fieldforge, "
                          "circuitRF) assume a solid ground there; openEMS and EMerge model it as drawn." % (100 * open_part))
    d.ground_poly = gnd
    d.parts = [e.get("ref", "?") for e in m.get("lumped_elements", [])]
    if d.parts:
        files = [e["ref"] for e in m["lumped_elements"] if e.get("file")]
        d.warnings.append("The board has R/L/C parts (%s). Only %s; the other solvers are skipped." % (
            ", ".join(map(str, d.parts)), "mom25d and Sonnet take S-parameter files (%s)" % ", ".join(files) if files else "mom25d, EMerge, openEMS and Sonnet take them"))
    empty = [e["ref"] for e in m.get("lumped_elements", []) if "pads" in e and not e.get("field") and not e.get("file") and (not e.get("type") or e.get("value") is None)]
    if empty:
        d.warnings.append("No value of R, L or C for %s: left open. --part %s=50ohm gives one." % (", ".join(empty), empty[0]))
    return d


def shorted_port(d, walls=None, cell=0.0):
    """Why an upright port does not work in this box, or "". A metal wall closer behind it than half the board height shorts it; measured with a
    straight line (docs/solver-notes.md, Traps). mom25d puts its ports on the walls and does not need this. walls: where the solver really has them.
    cell: of its grid, mm. With half a cell or more, at least one stays empty between the port and the wall."""
    if not d.box:
        return ""
    x0, y0, x1, y1 = walls or d.box["walls"]
    gap = lambda p: p["x"] - x0 if p["d"][0] > 0 else x1 - p["x"] if p["d"][0] < 0 else p["y"] - y0 if p["d"][1] > 0 else y1 - p["y"]
    near, name = min((gap(p), p["name"]) for p in d.ports)
    if near >= max(d.h, cell) / 2 - 1e-6:
        return ""
    return "a wall of the metal box is %.3g mm behind port %s, closer than half %s (%.3g mm), and shorts it" % (
        abs(round(near, 6)), name, "a cell of its grid" if cell > d.h else "the board height", max(d.h, cell) / 2)


def _across(copper, a, b):
    """Copper from the middle of the edge a-b straight to the other side."""
    n = math.dist(a, b)
    x, y, v = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2, ((a[1] - b[1]) / n, (b[0] - a[0]) / n)
    return max(_run(copper, x + s * 1e-3 * v[0], y + s * 1e-3 * v[1], (s * v[0], s * v[1])) for s in (1, -1))


def curve_width(copper, long=3):
    """Width in mm of the narrowest curved or slanted line, or None. A mitred corner is no such line: it is only twice as long as wide. A round pad on a line is up to 3.1 times:
    long=2.5 finds it too."""
    found = []
    for p in polygons(copper):
        for r in (p.exterior, *p.interiors):
            c = list(r.coords)[:-1]
            edges = [(a, b, math.dist(a, b)) for a, b in zip(c, c[1:] + c[:1])]
            slant = [n > 0 and min(abs(a[0] - b[0]), abs(a[1] - b[1])) > 0.02 * n for a, b, n in edges]
            if all(slant):
                start = 0
            elif any(slant):
                start = slant.index(False)
            else:
                continue
            run = []
            for k in range(len(c) + 1):                # once around, from an edge that ends a run
                i = (start + k) % len(c)
                if k < len(c) and slant[i]:
                    run.append(edges[i])
                    continue
                if run:
                    across = sorted((_across(p, a, b), n) for a, b, n in run)
                    total, half = sum(e[2] for e in run), 0.0
                    for w, n in across:                # the width at the middle of the run's length: not at an end or a corner
                        half += n
                        if half >= total / 2:
                            break
                    if total > long * w > 0:
                        found.append(w)
                run = []
    return min(found, default=None)


def er_mix(d):
    """One permittivity for estimates: layers in series."""
    return d.h / sum(l["t"] / l["er"] for l in d.diel)


def narrow(d):
    """Width in mm of the narrowest lines that matter: more than 3 % of all copper is not wider."""
    for w in sorted([p["w"] for p in d.ports] + [d.h * k for k in (0.15, 0.3, 0.5, 0.7, 1, 1.5, 2)]):
        if 1 - d.copper.buffer(-0.501 * w, join_style=2).buffer(0.501 * w, join_style=2).area / d.copper.area > 0.03:
            break
    return w
