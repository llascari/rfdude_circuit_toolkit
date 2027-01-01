#!/usr/bin/env python3
"""The copper of a 3D board (STEP, IGES or BREP) as a DXF in mm, for `rfsolve from-dxf`. Needs its own Python environment: pip install gmsh==5.0.0 shapely ezdxf

    python step_to_dxf.py board.step                        # lists the flat faces: height z, number, area
    python step_to_dxf.py board.step 0.543 board.dxf        # writes those at this height: the top of the copper

It takes flat faces that lie across z. A part that stands or is turned must be laid flat in a CAD program first.
"""
import math
import sys

import ezdxf
import gmsh
from shapely.geometry import Polygon
from shapely.ops import unary_union

from gerber_to_dxf import write


def ring(curves):
    """The curves of one outline, joined end to end. Bent ones get 32 pieces."""
    left = []
    for c in map(abs, curves):
        (a,), (b,) = gmsh.model.getParametrizationBounds(1, c)
        n = 1 if gmsh.model.getType(1, c) == "Line" else 32
        left.append([tuple(gmsh.model.getValue(1, c, [a + (b - a) * k / n])[:2]) for k in range(n + 1)])
    chain = left.pop(0)
    if left and min(math.dist(chain[0], q[k]) for q in left for k in (0, -1)) < min(math.dist(chain[-1], q[k]) for q in left for k in (0, -1)):
        chain.reverse()
    while left:
        i, k = min(((i, k) for i in range(len(left)) for k in (0, -1)), key=lambda e: math.dist(chain[-1], left[e[0]][e[1]]))
        chain += left.pop(i)[::1 if k == 0 else -1][1:]
    return Polygon(chain).buffer(0)


def main(file, z=None, out=None):
    gmsh.initialize()
    gmsh.option.setNumber("General.Terminal", 0)
    gmsh.option.setString("Geometry.OCCTargetUnit", "MM")
    gmsh.model.occ.importShapes(file)
    gmsh.model.occ.synchronize()
    flat = {}
    for d, t in gmsh.model.getEntities(2):
        b = gmsh.model.getBoundingBox(d, t)
        if b[5] - b[2] < 1e-4:
            flat.setdefault(round(b[2], 3) + 0.0, []).append(t)
    if z is None:
        for h, faces in sorted(flat.items()):
            print("z = %.3f mm: %d flat faces, %.3f mm2" % (h, len(faces), sum(gmsh.model.occ.getMass(2, t) for t in faces)))
        return
    near = min(flat, key=lambda h: abs(h - float(z)))
    if abs(near - float(z)) > 0.0015:
        sys.exit("No flat face at z = %s mm. The nearest is at %.3f mm" % (z, near))
    pieces = []
    for t in flat[near]:
        rings = sorted((ring(c) for c in gmsh.model.occ.getCurveLoops(t)[1]), key=lambda p: -p.area)
        pieces.append(rings[0].difference(unary_union(rings[1:])))
    g = unary_union(pieces)
    write(g, out)
    x0, y0, x1, y1 = g.bounds
    print("%.4f mm2 of copper at z = %.3f mm, %.4f x %.4f mm, lower left corner at %.4f,%.4f mm" % (g.area, near, x1 - x0, y1 - y0, x0, y0))


if __name__ == "__main__":
    if len(sys.argv) not in (2, 4):
        sys.exit(__doc__)
    main(*sys.argv[1:])
