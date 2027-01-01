"""A FreeCAD model with named sizes from the plan of rfsolve/core/formats/freecad.py. `rfsolve convert board.kicad_pcb --to freecad` calls it; FreeCAD itself runs it, without a window:

    freecadcmd freecad_from_plan.py --pass plan.json          # writes model.FCStd
"""
import json
import os
import sys

import FreeCAD
import Part

V = FreeCAD.Vector


def main(file):
    with open(file) as f:
        plan = json.load(f)
    doc = FreeCAD.newDocument("model")
    sizes, places = doc.addObject("App::VarSet", "Sizes"), doc.addObject("App::VarSet", "Places")
    for kind, rows in (("Length", plan["sizes"]), ("Float", plan["numbers"])):
        for name, value, what in rows:
            sizes.addProperty("App::Property" + kind, name, "Sizes", what)
            setattr(sizes, name, value)
    for name, _ in plan["places"]:
        places.addProperty("App::PropertyDistance", name, "Places", "follows from the sizes")
    for name, formula in plan["places"]:
        places.setExpression(name, formula)
    doc.recompute()

    def put(o, label, x, y, z, **formulas):
        o.Label = label
        for p, f in {"Placement.Base.x": x, "Placement.Base.y": y, "Placement.Base.z": z, **formulas}.items():
            o.setExpression(p, f)
        return o
    parts = [put(doc.addObject("Part::Box", "Line"), n, x, y, "Sizes.height", Length=w, Width=h, Height="Sizes.cu") for n, x, y, w, h in plan["boxes"]]
    for n, rings, x, y in plan["shapes"]:
        wires = [Part.makePolygon([V(*c, 0) for c in [*r, r[0]]]) for r in rings]
        o = doc.addObject("Part::Feature", "Outline")
        o.Shape = Part.Face(wires)
        o.Label = n + " outline"
        put(o, n + " outline", x, y, "Sizes.height")
        solid = doc.addObject("Part::Extrusion", "Shape")
        solid.Base, solid.DirMode, solid.Dir, solid.Solid, solid.Label = o, "Custom", V(0, 0, 1), True, n
        solid.setExpression("LengthFwd", "Sizes.cu")
        o.Visibility = False
        parts.append(solid)
    if len(parts) > 1:
        copper = doc.addObject("Part::MultiFuse", "Copper")
        copper.Shapes = parts
        copper.Refine = True
        for o in parts:
            o.Visibility = False
    else:
        copper = parts[0]
    copper.Label = "Copper"
    x, y, w, h = plan["board"]
    board = put(doc.addObject("Part::Box", "Substrate"), "Substrate", "%.6f mm" % x, "%.6f mm" % y, "0 mm", Height="Sizes.height")
    board.Length, board.Width = w, h
    for name, x, y, drill in plan["points"]:
        if drill:
            put(doc.addObject("Part::Cylinder", name), name, x, y, "0 mm", Radius=drill + " / 2", Height="Sizes.height")
        else:
            o = doc.addObject("Part::Vertex", name)
            o.setExpression("X", x)
            o.setExpression("Y", y)
    doc.recompute()
    bad = [o.Label for o in doc.Objects if not o.isValid()]
    if bad:
        raise SystemExit("FreeCAD cannot build: " + ", ".join(bad))
    doc.saveAs(os.path.join(os.path.dirname(os.path.abspath(file)), "model.FCStd"))


try:
    main(sys.argv[sys.argv.index("--pass") + 1])
    code = 0
except (Exception, SystemExit) as error:        # noqa: B902
    print(error)
    code = 1
sys.stdout.flush()
os._exit(code)
