"""The copper of a FreeCAD model as a DXF in mm, for `rfsolve from-dxf`, after changing its sizes if you like. FreeCAD itself runs it, without a window:

    freecadcmd freecad_to_dxf.py --pass model.FCStd                                    # lists the named sizes, and the bodies with their heights
    freecadcmd freecad_to_dxf.py --pass model.FCStd Copper board.dxf                   # the top of the object, part or group with the label "Copper"
    freecadcmd freecad_to_dxf.py --pass model.FCStd Copper board.dxf w2=4 l2="7 mm"    # the same with other sizes. The model itself is not changed
    freecadcmd freecad_to_dxf.py --pass job.json                                       # how `rfsolve sweep` calls it: many sizes in one start

Named sizes are the properties of a VarSet, the aliases of a spreadsheet and the dimensions with a name in a sketch. The flat top of the copper must lie across z. Needs nothing but FreeCAD (tried with 1.1.4).
"""
import json
import os
import re
import sys

import FreeCAD
import Part


def own_sizes(o):
    """The names in one object that somebody typed a value for: those with a formula follow from the others."""
    if o.TypeId == "App::VarSet":
        follow = {p for p, _ in o.ExpressionEngine}
        return [p for p in o.PropertiesList if 21 in o.getPropertyStatus(p) and p not in follow and is_number(getattr(o, p))]        # 21: added by the user
    if o.TypeId == "Sketcher::SketchObject":
        follow = {p.split(".")[-1].strip("<>[]") for p, _ in o.ExpressionEngine}
        return [c.Name for k, c in enumerate(o.Constraints) if c.Name and c.Driving and c.Name not in follow and str(k) not in follow
                and c.Type in ("Distance", "DistanceX", "DistanceY", "Radius", "Diameter", "Angle")]
    names = []
    if o.TypeId == "Spreadsheet::Sheet":
        for cell in o.getUsedCells():
            try:
                FreeCAD.Units.Quantity(o.getContents(cell).lstrip("="))
            except (ValueError, OSError, FreeCAD.Base.FreeCADError):
                continue
            names += [o.getAlias(cell)] if o.getAlias(cell) else []
    return names


def is_number(v):
    return isinstance(v, (int, float, FreeCAD.Units.Quantity)) and not isinstance(v, bool)


def value(o, name):
    return o.getDatum(name) if o.TypeId == "Sketcher::SketchObject" else getattr(o, name)


def change(o, name, new):
    """A bare number is in the unit that FreeCAD shows: mm for a length, degrees for an angle."""
    if new.replace(".", "", 1).replace("-", "", 1).isdigit():
        new += " " + {"Length": "mm", "Angle": "deg"}.get(getattr(getattr(value(o, name), "Unit", None), "Type", ""), "")
    if o.TypeId == "Spreadsheet::Sheet":
        o.set(o.getCellFromAlias(name), new)
    elif o.TypeId == "Sketcher::SketchObject":
        o.setDatum(name, FreeCAD.Units.Quantity(new))
    elif isinstance(value(o, name), FreeCAD.Units.Quantity):
        setattr(o, name, FreeCAD.Units.Quantity(new))
    else:
        setattr(o, name, type(value(o, name))(float(new)))


def used(doc):
    """Bodies that another one is made from, such as the drill of a cut. FreeCAD's window hides them; in a model from a script a group would fill its holes with them."""
    out = set()
    for o in doc.Objects:
        if o.isDerivedFrom("Part::Feature"):
            for p in o.PropertiesList:
                if o.getTypeIdOfProperty(p) in ("App::PropertyLink", "App::PropertyLinkList"):
                    v = getattr(o, p)
                    out |= {q.Name for q in (v if isinstance(v, (list, tuple)) else [v]) if q}
    return out


def top(shape):
    """Its flat faces at the greatest height, joined."""
    z = shape.BoundBox.ZMax
    faces = [f for f in shape.Faces if f.BoundBox.ZLength < 1e-6 and abs(f.BoundBox.ZMax - z) < 1e-6]
    if not faces:
        raise SystemExit("There is no flat face on top, at z = %.4f mm" % z)
    return faces[0].multiFuse(faces[1:]).removeSplitter() if faces[1:] else faces[0], z


def write(face, file):
    """Every edge as loose lines: `rfsolve from-dxf` then knows an outline inside another one as a hole. 0.002 mm is the error of a curve."""
    out = ["0", "SECTION", "2", "HEADER", "9", "$INSUNITS", "70", "4", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"]
    for e in face.Edges:
        straight = e.Curve.TypeId == "Part::GeomLine"
        points = [v.Point for v in e.Vertexes] if straight else e.discretize(Deflection=0.002)
        for a, b in zip(points, points[1:]):
            out += ["0", "LINE", "8", "COPPER"] + [str(t) for c, v in ((10, a.x), (20, a.y), (30, 0), (11, b.x), (21, b.y), (31, 0)) for t in (c, "%.6f" % v)]
    with open(file, "w") as f:
        f.write("\n".join(out + ["0", "ENDSEC", "0", "EOF", ""]))


def named_sizes(doc):
    """{name: the object that has it}"""
    sizes = {}
    for o in doc.Objects:
        for name in own_sizes(o):
            if name in sizes:
                raise SystemExit("Two sizes have the name %s: in %s and in %s" % (name, sizes[name].Label, o.Label))
            sizes[name] = o
    return sizes


def opened(file):
    doc = FreeCAD.openDocument(os.path.abspath(file), True)
    for name in used(doc):
        doc.getObject(name).Visibility = False
    return doc


def resize(doc, sizes, changes):
    for name, new in changes.items():
        if name not in sizes:
            raise SystemExit("%s: write name=value, with one of these names: %s" % (name, ", ".join(sizes) or "the model has none"))
        change(sizes[name], name, new)
    doc.recompute()
    bad = [o.Label for o in doc.Objects if not o.isValid()]
    if bad:
        raise SystemExit("FreeCAD cannot build the model with these sizes: " + ", ".join(bad))


def labelled(doc, label):
    found = doc.getObjectsByLabel(label)
    if not found:
        raise SystemExit("Nothing has the label %s. Give the model alone to see the labels" % label)
    return Part.getShape(found[0])


# ---- for rfsolve sweep

def number(v):
    """(value, unit) with lengths in mm and angles in degrees."""
    return (v.Value, {"Length": "mm", "Angle": "deg"}.get(v.Unit.Type, "")) if isinstance(v, FreeCAD.Units.Quantity) else (v, "")


def drawing(doc, label, sizes, file=None):
    """All that makes a board, in mm: the copper, the points P1, P2 ..., the vias V1, V2 ..., the thickness of the board and what the sizes er, tand and height say."""
    shape = labelled(doc, label)
    face, _ = top(shape)
    if file:
        write(face, file)
    out = dict(ports={}, vias={}, copper=shape.BoundBox.ZLength, height=None, er=None, tand=None, edges=sorted([round(c, 6) for v in e.Vertexes for c in v.Point[:2]] + [round(e.Length, 6)] for e in face.Edges))
    for o in doc.Objects:
        if re.fullmatch(r"P[1-9]\d*", o.Label):
            s = Part.getShape(o)
            c = s.BoundBox.Center if not s.isNull() and s.BoundBox.isValid() and s.BoundBox.DiagonalLength < 1e6 else o.getGlobalPlacement().Base
            out["ports"][o.Label] = [c.x, c.y]
        elif re.fullmatch(r"V[1-9]\d*", o.Label) and not Part.getShape(o).isNull():        # a round body from the ground to the copper
            b = Part.getShape(o).BoundBox
            out["vias"][o.Label] = [b.Center.x, b.Center.y, b.XLength]
        elif o.Label in ("Substrate", "Board", "Dielectric"):
            s = Part.getShape(o)
            if not s.isNull():
                out["height"] = s.BoundBox.ZLength
    for name, o in sizes.items():
        if name.lower() in ("er", "tand", "height"):
            out[name.lower()] = number(value(o, name))[0]
    return out


def job(file):
    """Reads {"model", "copper", "cases": {case: {size: value as text}} or none to look only}, writes result.json beside it."""
    with open(file) as f:
        todo = json.load(f)
    here = os.path.dirname(os.path.abspath(file))
    model, result = os.path.join(here, todo["model"]), {"cases": {}}
    doc = opened(model)
    sizes = named_sizes(doc)
    if "cases" in todo:
        FreeCAD.closeDocument(doc.Name)
        for i, (case, changes) in enumerate(todo["cases"].items()):
            doc = opened(model)
            try:
                sizes = named_sizes(doc)
                resize(doc, sizes, changes)
                result["cases"][case] = drawing(doc, todo["copper"], sizes, os.path.join(here, "%d.dxf" % i))
                doc.saveCopy(os.path.join(here, "%d.FCStd" % i))
            except (Exception, SystemExit) as error:        # noqa: B902
                result["cases"][case] = {"error": str(error)}
            FreeCAD.closeDocument(doc.Name)
    else:
        was = drawing(doc, todo["copper"], sizes)
        result.update(nominal=was, sizes={})
        for name in list(sizes):
            v, unit = number(value(sizes[name], name))
            size = result["sizes"][name] = dict(value=v, unit=unit, changes=True)
            FreeCAD.closeDocument(doc.Name)
            doc = opened(model)
            sizes = named_sizes(doc)
            try:
                resize(doc, sizes, {name: "%.10g %s" % (v + 1 if isinstance(v, int) else v * 1.01 + (0 if v else 0.01), unit)})
                now = drawing(doc, todo["copper"], sizes)
                size.update(changes=now != was, shape=now["edges"] != was["edges"])
            except (Exception, SystemExit):                 # it does change the model, only not to this value
                pass
    with open(os.path.join(here, "result.json"), "w") as f:
        json.dump(result, f)


def main(args):
    if args and args[0].endswith(".json"):
        return job(args[0])
    if not args or len(args) == 2:
        raise SystemExit(__doc__)
    if not os.path.exists(args[0]):
        raise SystemExit("Cannot read %s. FreeCAD as a snap sees only your home folder, and no hidden folders in it" % args[0])
    doc = opened(args[0])
    sizes = named_sizes(doc)
    if len(args) == 1:
        parts = used(doc)
        for name, o in sizes.items():
            print("size %s = %s   (%s)" % (name, value(o, name), o.Label))
        for o in doc.Objects:
            s = Part.getShape(o)
            if not s.isNull() and s.Faces and s.BoundBox.isValid() and s.BoundBox.DiagonalLength < 1e6 and o.Name not in parts:
                b = s.BoundBox
                print("%s: %.4f x %.4f mm, z = %.4f to %.4f mm" % (o.Label, b.XLength, b.YLength, b.ZMin, b.ZMax))
        return
    changes = dict(a.partition("=")[::2] for a in args[3:])
    if not all(changes.values()):
        raise SystemExit("Write a size as name=value, for example w=1.2")
    resize(doc, sizes, changes)
    face, z = top(labelled(doc, args[1]))
    write(face, args[2])
    b = face.BoundBox
    print("%.4f mm2 of copper at z = %.4f mm, %.4f x %.4f mm, lower left corner at %.4f,%.4f mm" % (face.Area, z, b.XLength, b.YLength, b.XMin, b.YMin))


# FreeCAD goes into its console after a script and ends well after a failed one: say it, and leave at once.
try:
    main(sys.argv[sys.argv.index("--pass") + 1:] if "--pass" in sys.argv else [])
    code = 0
except (Exception, SystemExit) as error:        # noqa: B902
    print(error)
    code = 1
sys.stdout.flush()
os._exit(code)
