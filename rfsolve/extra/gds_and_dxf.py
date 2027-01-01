#!/usr/bin/env python3
"""One metal of a GDSII or OASIS file as a DXF in mm, for `rfsolve from-dxf`, and back. Needs its own Python environment: pip install klayout==0.30.14 shapely ezdxf

    python gds_and_dxf.py chip.gds                           # lists the cells, the layers with their area, and the texts
    python gds_and_dxf.py chip.gds 5/0 chip.dxf              # layer 5, datatype 0, with all cells inside cells and all paths
    python gds_and_dxf.py board.gds 1/0+2/0 board.dxf        # with the vias of layer 2/0
    python gds_and_dxf.py chip.gds 5/0 chip.dxf CELL         # only this cell; needed if the file has several at the top
    python gds_and_dxf.py board.dxf board.gds                # the other way, for a DXF of `rfsolve convert --to dxf`: copper on 1/0, vias on 2/0, the names of the ports on 3/0

Texts P1, P2 ... in the file become the ports of the command that it prints. Ports drawn as small boxes on layers of their own: the list gives their middle, in mm.
A via is a round hole with the area of its shape. Vias that touch each other are one shape, and vias without metal of the chosen layer are left out: it says so.
"""
import math
import re
import sys
from pathlib import Path

import klayout.db as kdb
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

HERE = Path(__file__).resolve().parent


def cell(layout, name=None):
    top = layout.top_cells()
    if name:
        return layout.cell(name) or sys.exit("There is no cell %s" % name)
    if len(top) != 1:
        sys.exit("The file has %d cells at the top. Add the name of one: %s" % (len(top), ", ".join(c.name for c in top)))
    return top[0]


def texts(layout, c):
    """[(text, x, y in mm, layer)]"""
    out, mm = [], layout.dbu / 1000
    for i in layout.layer_indexes():
        it = c.begin_shapes_rec(i)
        while not it.at_end():
            if it.shape().is_text():
                p = it.trans() * it.shape().text_pos
                out.append((it.shape().text_string, p.x * mm, p.y * mm, name(layout, i)))
            it.next()
    return out


def name(layout, i):
    info = layout.get_info(i)
    return "%d/%d" % (info.layer, info.datatype)


def look(layout):
    for c in layout.top_cells():
        b = c.dbbox()
        print("cell %s: %.4f x %.4f mm" % (c.name, b.width() / 1000, b.height() / 1000))
        for i in layout.layer_indexes():
            r, mm = kdb.Region(c.begin_shapes_rec(i)).merged(), layout.dbu / 1000
            boxes = [s.shape().bbox().transformed(s.trans()) for s in c.begin_shapes_rec(i) if not s.shape().is_text()]
            if boxes:
                area = r.area() * mm * mm
                few = [b.center() for b in boxes] if len(boxes) <= 4 else []            # ports are often small boxes on a layer of their own
                print("  layer %s%s: %s in %d pieces%s" % (name(layout, i), " (%s)" % layout.get_info(i).name if layout.get_info(i).name else "", "%.4f mm2" % area if area >= 0.1 else "%.4g um2" % (area * 1e6), r.count(),
                                                           ", middle at " + ", ".join("%.4f,%.4f" % (p.x * mm, p.y * mm) for p in few) if few else ""))
        for t, x, y, where in texts(layout, c)[:40]:
            print("  text %s at %.4f,%.4f mm on layer %s" % (t, x, y, where))


def holes_of(region, mm):
    """[(x, y, diameter)] in mm: a circle with the same area for each shape. A square via of a chip and a circle drawn with few corners keep their metal."""
    out = []
    for p in region.each_merged():
        b = p.bbox()
        if max(b.width(), b.height()) > 1.5 * min(b.width(), b.height()):
            print("WARNING: the via at %.4f,%.4f mm is %.4g x %.4g mm: a slot, or vias that touch. It becomes one round hole" % (b.center().x * mm, b.center().y * mm, b.width() * mm, b.height() * mm))
        out.append((b.center().x * mm, b.center().y * mm, 2 * math.sqrt(p.area() / math.pi) * mm))
    return out


def to_dxf(layout, layer, file, only=None):
    from gerber_to_dxf import write
    if not re.fullmatch(r"\d+(/\d+)?(\+\d+(/\d+)?)?", layer):
        sys.exit("%s is no layer: write the number, or number/datatype, for example 5/0. With vias: 5/0+6/0" % layer)
    c, mm = cell(layout, only), layout.dbu / 1000

    def shapes(layer):
        i = layout.find_layer(*[int(v) for v in (layer + "/0").split("/")[:2]])
        r = kdb.Region(c.begin_shapes_rec(i)).merged() if i is not None else kdb.Region()
        return r if not r.is_empty() else sys.exit("Layer %s has no shapes in %s. Give the file alone to see its layers" % (layer, c.name))
    layer, _, drills = layer.partition("+")
    r = shapes(layer)
    ring = lambda points: [(p.x * mm, p.y * mm) for p in points]
    g = unary_union([Polygon(ring(p.each_point_hull()), [ring(p.each_point_hole(k)) for k in range(p.holes())]).buffer(0) for p in r.each_merged()])
    holes = holes_of(shapes(drills), mm) if drills else []
    on = [h for h in holes if g.distance(Point(h[:2])) < h[2] / 2]
    write(g, file, on)
    if holes:
        print("%d vias, %s mm wide%s" % (len(on), " and ".join("%.4g" % d for d in sorted({round(h[2], 4) for h in on})) or "?", "; %d are not on this metal and were left out" % (len(holes) - len(on)) if len(on) < len(holes) else ""))
    x0, y0, x1, y1 = g.bounds
    print("%d pieces of metal, %.4f mm2, %.4f x %.4f mm, lower left corner at %.4f,%.4f mm" % (len(getattr(g, "geoms", [g])), g.area, x1 - x0, y1 - y0, x0, y0))
    ports = sorted({int(t[1:]): (x, y) for t, x, y, _ in texts(layout, c) if re.fullmatch(r"P[1-9]\d*", t)}.items())
    print("rfsolve from-dxf %s --er ER --height MM --tand TAND %s" % (file, " ".join("--port %.4f,%.4f" % p for _, p in ports) or "--port X,Y"))


def to_gds(drawing, file):
    sys.path.insert(0, str(HERE.parent / "core"))
    import ezdxf
    import read_dxf
    out = kdb.Layout()
    out.dbu = 0.001
    c, nm = out.create_cell("TOP"), lambda v: int(round(v * 1e6))                # one unit of the file is 1 nm
    ring = lambda q: [kdb.Point(nm(x), nm(y)) for x, y in list(q.coords)[:-1]]
    done = {}
    for source, number in (("COPPER", 1), ("VIAS", 2)):
        found = [g for _, g, _ in read_dxf.shapes(drawing, None, [source]) if g is not None]
        r = kdb.Region()
        for g in found:
            for p in getattr(g, "geoms", [g]):
                q = kdb.Polygon(ring(p.exterior))
                for h in p.interiors:
                    q.insert_hole(ring(h))
                r.insert(q)
        c.shapes(out.layer(number, 0, source)).insert(r.merged())
        done[source] = r.merged().area() * 1e-12
    for e in ezdxf.readfile(drawing).modelspace().query("TEXT"):
        p = e.get_placement()[1]
        c.shapes(out.layer(3, 0, "PORTS")).insert(kdb.Text(e.dxf.text, kdb.Trans(nm(p.x), nm(p.y))))
    if not done["COPPER"]:
        sys.exit("No closed outline on a layer COPPER in %s" % drawing)
    out.write(file)
    print("%.4f mm2 of copper on layer 1/0, %.4f mm2 of vias on 2/0, names of the ports on 3/0. The ground, the board and its thickness are not in the file" % (done["COPPER"], done["VIAS"]))


def main(args):
    if len(args) == 2 and args[0].lower().endswith(".dxf"):
        return to_gds(*args)
    if len(args) not in (1, 3, 4):
        sys.exit(__doc__)
    layout = kdb.Layout()
    layout.read(args[0])
    look(layout) if len(args) == 1 else to_dxf(layout, *args[1:])


if __name__ == "__main__":
    main(sys.argv[1:])
