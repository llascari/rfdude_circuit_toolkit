#!/usr/bin/env python3
"""The copper of a Gerber file, or of a whole set with its drills, as a DXF in mm for `rfsolve from-dxf`. Needs its own Python environment: pip install gerbonara==1.6.3 shapely ezdxf

    python gerber_to_dxf.py gerbers/ board.dxf                         # a folder or a .zip: finds the top copper, the ground below it and the drills
    python gerber_to_dxf.py board-F_Cu.gtl board.dxf                   # one file: says the size and the area of the copper
    python gerber_to_dxf.py board-F_Cu.gtl board.dxf board.drl         # with the holes of a drill file

Holes on the top copper go to a layer VIAS, which from-dxf makes into vias. Those that the drill file calls not plated are left out.
What the file has is kept as it is: round ends of strokes, pads of connectors, texts in copper. Look at the DXF before you solve it.
"""
import os
import re
import sys
import tempfile
import warnings
import zipfile

import ezdxf
import shapely
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union


def shape(p):
    if type(p).__name__ == "Circle":
        return Point(p.x, p.y).buffer(p.r, 64)
    return Polygon(p.to_arc_poly().approximate_arcs(max_error=0.002).outline).buffer(0)


def copper(file):
    """Dark objects add copper and clear ones erase it, in the order of the file."""
    from gerbonara import GerberFile
    from gerbonara.utils import MM
    out, run, dark = Polygon(), [], True
    file = GerberFile.open(file) if isinstance(file, str) else file
    for p in (q for o in file.objects for q in o.to_primitives(MM)):
        if p.polarity_dark != dark:
            out, run = (out.union if dark else out.difference)(unary_union(run)), []
            dark = p.polarity_dark
        run.append(shape(p))
    return (out.union if dark else out.difference)(unary_union(run))


def drills(file):
    """[(x, y, diameter)] in mm, without what is said to be not plated."""
    from gerbonara import ExcellonFile
    from gerbonara.utils import MM
    file = ExcellonFile.open(file) if isinstance(file, str) else file
    if getattr(file, "is_nonplated", False):
        return []
    slots = sum(not hasattr(o, "x") for o in file.objects)
    if slots:
        print("NOT used: %d slots of the drill file" % slots)
    return [(MM(o.x, o.unit), MM(o.y, o.unit), MM(o.aperture.diameter, o.aperture.unit)) for o in file.objects if hasattr(o, "x") and getattr(o.aperture, "plated", None) is not False]


TOP, BOTTOM = 1, 1000
NAMES = ((r"\.(gtl|top|cmp)$|[-_.]f[_.]cu\b", TOP), (r"\.(gbl|bot|sol)$|[-_.]b[_.]cu\b", BOTTOM), (r"\.gp?(\d+)$", None), (r"[-_.]in(\d+)[_.]cu\b", None))


def kind(file):
    """Number of the copper layer from the top (the bottom is 1000), "drill", "npth" for holes without metal, or None. What the file says of itself counts before its name."""
    name = os.path.basename(file).lower()
    with open(file, encoding="utf-8", errors="replace") as f:
        head = f.read(20000)
    said = re.search(r"TF\.FileFunction,([^*\n]*)", head)
    if said:
        what = said[1].split(",")
        if what[0] == "Copper":
            return BOTTOM if "Bot" in what else int(what[1][1:])
        return {"Plated": "drill", "NonPlated": "npth", "MixedPlating": "drill"}.get(what[0])
    if re.search(r"^M48", head, re.M) or re.search(r"\.(drl|xln|exc|drd|nc)$", name) and "%FS" not in head:
        return "npth" if "npth" in name or "nonplated" in name.replace("-", "") else "drill"
    if "%FS" not in head:
        return None                                                             # a readme, a report, a picture
    for pattern, number in NAMES:
        m = re.search(pattern, name)
        if m:
            return number or 1 + int(m[1])
    return None


def whole_set(place):
    """(top copper, holes) of a folder or .zip, and what is to be known about the ground."""
    if not os.path.isdir(place):
        with tempfile.TemporaryDirectory() as t:
            zipfile.ZipFile(place).extractall(t)
            return whole_set(t)
    files = sorted(os.path.join(d, f) for d, _, names in os.walk(place) for f in names if not f.startswith(".") and "__MACOSX" not in d)
    kinds = {f: kind(f) for f in files}
    base = os.path.basename
    layers = {}
    for f, k in kinds.items():
        if isinstance(k, int):
            layers.setdefault(k, []).append(f)
    if len(layers.get(TOP, [])) != 1 or any(len(v) > 1 for v in layers.values()):
        sys.exit("Which file is the top copper? %s\nGive that file alone, and the drill file. The set has: %s" % (
            "Several could be the same layer." if layers.get(TOP) else "None says so, or has a usual name (.gtl, .top, .cmp, F_Cu).", ", ".join(map(base, files))))
    top = copper(layers[TOP][0])
    print("top copper: %s" % base(layers[TOP][0]))
    holes = [h for f, k in kinds.items() if k == "drill" for h in drills(f)]
    print("drills: %s" % (", ".join(base(f) for f, k in kinds.items() if k == "drill") or "none found"))
    if len(layers) < 2:
        print("No second copper layer in the set: rfsolve draws a full ground")
        return top, holes
    under = sorted(layers)[1]
    ground = copper(layers[under][0])
    print("ground, the next copper: %s%s" % (base(layers[under][0]), "" if len(layers) == 2 else ". The set has %d copper layers; the others are not used" % len(layers)))
    clear = unary_union([Point(x, y).buffer(d / 2 + 0.01) for x, y, d in holes])
    missing = top.difference(ground).difference(clear).buffer(-0.01).buffer(0.01)
    open_ = [g for g in getattr(missing, "geoms", [missing]) if g.area > 0.01]
    if open_:
        print("LOOK: %.2f mm2 of the top copper has no ground below it, in %d places. rfsolve draws a full ground there:" % (sum(g.area for g in open_), len(open_)))
        for g in sorted(open_, key=lambda g: -g.area)[:10]:
            print("  %.3f x %.3f mm at %.3f,%.3f mm" % (g.bounds[2] - g.bounds[0], g.bounds[3] - g.bounds[1], *g.representative_point().coords[0]))
    return top, holes


def write(g, file, holes=()):
    """An outline inside another one is a hole: `rfsolve from-dxf` knows that only for loose lines, so a piece with holes is cut in two."""
    doc = ezdxf.new(units=4)

    def cut(p):
        if not p.interiors:
            return [p]
        x0, y0, x1, y1 = p.bounds
        x = Polygon(p.interiors[0]).representative_point().x
        halves = [p.intersection(shapely.box(*b)) for b in ((x0, y0, x, y1), (x, y0, x1, y1))]
        return [r for h in halves for q in getattr(h, "geoms", [h]) if q.geom_type == "Polygon" and q.area for r in cut(q)]
    for p in getattr(g, "geoms", [g]):
        for q in cut(p):
            doc.modelspace().add_lwpolyline(list(q.exterior.coords)[:-1], close=True, dxfattribs=dict(layer="COPPER"))
    for x, y, d in holes:
        doc.modelspace().add_circle((x, y), d / 2, dxfattribs=dict(layer="VIAS"))
    doc.saveas(file)


def main(args):
    warnings.simplefilter("ignore")                                             # gerbonara tells every oddity of a file
    if len(args) not in (2, 3):
        sys.exit(__doc__)
    if os.path.isdir(args[0]) or args[0].lower().endswith(".zip"):
        g, holes = whole_set(args[0])
    else:
        g, holes = copper(args[0]), drills(args[2]) if len(args) == 3 else []
    if g.is_empty:
        sys.exit("No copper in %s" % args[0])
    on = [h for h in holes if g.distance(Point(h[:2])) < h[2] / 2]
    write(g, args[1], on)
    x0, y0, x1, y1 = g.bounds
    print("%d pieces of copper, %.4f mm2, %.4f x %.4f mm, lower left corner at %.4f,%.4f mm" % (len(getattr(g, "geoms", [g])), g.area, x1 - x0, y1 - y0, x0, y0))
    for h in on[:20]:
        print("via of %.3f mm at %.4f,%.4f mm" % (h[2], *h[:2]))
    if len(on) > 20:
        print("and %d more vias" % (len(on) - 20))
    if len(holes) > len(on):
        print("%d holes do not touch the top copper: left out" % (len(holes) - len(on)))


if __name__ == "__main__":
    main(sys.argv[1:])
