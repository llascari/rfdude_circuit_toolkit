"""A FreeCAD model to practise with: a 50 ohm line with an open stub that has a round pad with a hole. Its sizes have names.

    freecadcmd freecad_example.py --pass stub.FCStd

Then: rfsolve sweep stub.FCStd --band 1:6 --vary ls=6,10mm, or freecad_to_dxf.py. In FreeCAD's window, change the sizes in the property view of "Sizes".
"""
import os
import sys

import FreeCAD

if "--pass" not in sys.argv[:-1]:
    print(__doc__)
    os._exit(1)
doc = FreeCAD.newDocument("stub")
sizes = doc.addObject("App::VarSet", "Sizes")
for name, mm, what in (("w", 1.112, "width of the line and the stub"), ("len", 20, "length of the line. Not l: that is a litre in a formula"), ("ls", 8, "from the middle of the line to that of the pad"),
                       ("pad", 4.4, "diameter of the pad"), ("hole", 0.8, "diameter of the hole"), ("height", 0.508, "thickness of the board"), ("cu", 0.035, "thickness of the copper")):
    sizes.addProperty("App::PropertyLength", name, "Sizes", what)
    setattr(sizes, name, mm)
for name, v, what in (("er", 3.66, "dielectric constant"), ("tand", 0.0037, "loss tangent")):
    sizes.addProperty("App::PropertyFloat", name, "Sizes", what)
    setattr(sizes, name, v)


def body(kind, name, **formulas):
    o = doc.addObject("Part::" + kind, name)
    for p, f in formulas.items():
        o.setExpression({"x": "Placement.Base.x", "y": "Placement.Base.y", "z": "Placement.Base.z"}.get(p, p), f)
    return o


flat = dict(Height="Sizes.cu", z="Sizes.height")
line = body("Box", "Line", Length="Sizes.len", Width="Sizes.w", y="-Sizes.w / 2", **flat)
stub = body("Box", "Stub", Length="Sizes.w", Width="Sizes.ls", x="(Sizes.len - Sizes.w) / 2", **flat)
pad = body("Cylinder", "Pad", Radius="Sizes.pad / 2", x="Sizes.len / 2", y="Sizes.ls", **flat)
hole = body("Cylinder", "Hole", Radius="Sizes.hole / 2", x="Sizes.len / 2", y="Sizes.ls", **flat)
whole = doc.addObject("Part::MultiFuse", "Whole")
whole.Shapes = [line, stub, pad]
copper = doc.addObject("Part::Cut", "Copper")
copper.Base, copper.Tool = whole, hole
body("Box", "Substrate", Length="Sizes.len", Width="20 mm", Height="Sizes.height", y="-6 mm")
for name, x in (("P1", "0 mm"), ("P2", "Sizes.len")):          # rfsolve sweep finds the ports by these labels
    doc.addObject("Part::Vertex", name).setExpression("X", x)
for o in (line, stub, pad, hole, whole):
    o.Visibility = False
doc.recompute()
doc.saveAs(os.path.abspath(sys.argv[-1]))
print("%s: %.4f mm2 of copper" % (sys.argv[-1], copper.Shape.Volume / 0.035))
sys.stdout.flush()
os._exit(0)
