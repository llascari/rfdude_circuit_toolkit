"""Copper of a DXF drawing, in mm, for from-dxf and read_clay.py. A port is given as a rough point: the middle of the nearest edge is used."""
import logging
from collections import Counter

import ezdxf
from ezdxf import path as dxfpath
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import linemerge, unary_union

from formats.geometry import port, union  # noqa: F401  used by those who import this module

logging.getLogger("ezdxf").setLevel(logging.ERROR)   # circuitRF repeats entity handles, which does no harm here
GRID = 1e-3          # mm. Drawings in metres carry rounding errors of some 1e-5 mm


def _flat(entities):
    """Entities with blocks taken apart, however deep; arrays of a block too."""
    for e in entities:
        if e.dxftype() == "INSERT":
            for i in e.multi_insert() if e.mcount > 1 else [e]:
                yield from _flat(i.virtual_entities())
        else:
            yield e


def loops(pieces):
    """(outlines, number of pieces left over). KiCad draws an outline as loose lines, one after another; other programs in any order."""
    closed, rest, chain = [], [], []
    for p in [*pieces, None]:
        if chain and (p is None or p[0] != chain[-1][-1]):                     # this piece does not go on from the last one
            rest += chain
            chain = []
        if p is not None:
            chain.append(p)
            if p[-1] == chain[0][0] and sum(map(len, chain)) > len(chain) + 2:
                closed.append([c for q in chain for c in q[:-1]])
                chain = []
    left = len(rest)
    if rest:
        merged = linemerge([LineString(q) for q in rest if len(set(q)) > 1])
        for g in getattr(merged, "geoms", [merged]):
            if g.is_closed and len(g.coords) > 3:
                closed.append(list(g.coords))
                left -= sum(LineString(q).within(g.buffer(1e-9)) for q in rest if len(set(q)) > 1)
    return [g for g in (Polygon(c).buffer(0) for c in closed) if g.area > 0], left


def with_holes(rings):
    """(copper, number of holes): an outline inside another one is a hole in it, an outline inside the hole is copper again."""
    rings = sorted(rings, key=lambda g: -g.area)
    around = [[j for j in range(i) if rings[j].contains(rings[i].representative_point()) and rings[j].buffer(1e-6).contains(rings[i])] for i in range(len(rings))]
    pieces = []
    for i, g in enumerate(rings):
        if len(around[i]) % 2 == 0:
            holes = [rings[j] for j in range(len(rings)) if i in around[j] and len(around[j]) == len(around[i]) + 1]
            pieces.append(g.difference(unary_union(holes)) if holes else g)
    return pieces, sum(len(a) % 2 for a in around)


KNOWN_UNITS = {1: 25.4, 2: 304.8, 4: 1.0, 5: 10.0, 6: 1e3, 8: 25.4e-6, 9: 0.0254, 13: 1e-3, 14: 100.0}        # $INSUNITS that a board can have, in mm. With others the unit is asked for


def shapes(file, unit=None, layers=None, grid=GRID):
    """[(layer, geometry or None, circle or None)] in mm: closed outlines, also of loose lines and arcs, and lines that have a width."""
    doc = ezdxf.readfile(file)
    code = doc.header.get("$INSUNITS", 0)
    if unit is None and code not in KNOWN_UNITS:
        raise SystemExit("The drawing does not say its unit. Add --unit mm (or m, um, in, mil).")
    scale = {"mm": 1.0, "m": 1e3, "um": 1e-3, "in": 25.4, "mil": 0.0254}[unit] if unit else KNOWN_UNITS[code]
    out, loose = [], {}
    for e in _flat(doc.modelspace()):
        kind, layer = e.dxftype(), e.dxf.layer
        if layers and layer not in layers:
            continue
        g = circle = None
        if kind in ("LINE", "ARC"):
            loose.setdefault(layer, []).append([(round(v.x * scale / grid) * grid, round(v.y * scale / grid) * grid) for v in dxfpath.make_path(e).flattening(0.002 / scale)])
            continue
        if kind in ("LWPOLYLINE", "POLYLINE", "CIRCLE", "ELLIPSE", "SPLINE"):
            p = dxfpath.make_path(e)
            pts = [(round(v.x * scale / grid) * grid, round(v.y * scale / grid) * grid) for v in p.flattening(0.002 / scale)] if len(p) else []
            width = 0                                      # the older POLYLINE, which KLayout writes for a path, has it at both ends
            if kind in ("LWPOLYLINE", "POLYLINE"):
                ends = [e.dxf.get("default_%s_width" % k, 0) for k in ("start", "end")] if kind == "POLYLINE" else [e.dxf.get("const_width", 0)]
                width = ends[0] * scale if ends[0] == ends[-1] else 0
            if pts and (p.is_closed or getattr(e, "is_closed", False)):
                g = Polygon(pts).buffer(0) if len(set(pts)) > 2 else None
            elif width and len(set(pts)) > 1:
                g = LineString(pts).buffer(width / 2, cap_style="flat", join_style="mitre")
            if g is not None and kind == "CIRCLE":
                circle = (e.dxf.center.x * scale, e.dxf.center.y * scale, 2 * e.dxf.radius * scale)
        out.append((layer, g, circle) if g is not None else (layer, None, kind))
    for layer, pieces in loose.items():
        rings, left = loops(pieces)
        copper, holes = with_holes(rings)
        out += [(layer, g, None) for g in copper] + [(layer, None, "HOLE")] * holes + [(layer, None, "LINE or ARC")] * left
    return out


def _via(found):
    return found[0].upper() == "VIAS" and isinstance(found[2], tuple)


def vias(file, unit=None, layers=None):
    """[(x, y, drill)] in mm: the circles on a layer with the name VIAS, as `rfsolve convert --to dxf` and extra/gerber_to_dxf.py write them."""
    return [f[2] for f in shapes(file, unit, layers) if _via(f)]


def outlines(file, unit=None, layers=None):
    """(copper, notes): one shapely geometry of all closed outlines. Circles on a layer VIAS are no copper: see `vias`."""
    found = [f for f in shapes(file, unit, layers) if not _via(f)]
    used = Counter(l for l, g, _ in found if g is not None)
    skipped = Counter(k for _, g, k in found if g is None)
    if not used:
        raise SystemExit("No closed outline in %s. Layers: %s" % (file, ", ".join(l.dxf.name for l in ezdxf.readfile(file).layers)))
    notes = ["%d outlines on layer %s" % (n, l) for l, n in used.items()]
    holes = skipped.pop("HOLE", 0)
    notes += ["%d outlines lie inside another one: they are holes" % holes] if holes else []
    copper = unary_union([g for _, g, _ in found if g is not None])
    drills = sum(isinstance(c, tuple) and unary_union([g for _, g, q in found if g is not None and q != c]).buffer(1e-6).contains(Point(c[:2]).buffer(c[2] / 2)) for _, _, c in found)
    notes += ["%d circles lie inside the copper. If they are drills of vias: a DXF does not say so, and the board has NO via there. On a layer VIAS they would be" % drills] if drills else []
    notes += ["NOT used: %d x %s (only closed outlines and lines with a width are copper)" % (n, t) for t, n in skipped.items()]
    return copper, notes
