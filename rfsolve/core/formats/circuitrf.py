"""circuitRF: a workspace with one cell that has a layout. Reading needs circuitRF, writing does not."""
import json
import shutil

import read_clay
from formats.geometry import PAD, inwards, pads
from formats.records import LOST, NOTE, Dielectric, Layout, Message, Part, Port, Signal, Via, pads_added

UM = 1_000_000          # layout units (nm) in one millimetre
TURN = {(1, 0): "R0", (0, 1): "R90", (-1, 0): "R180", (0, -1): "R270"}


def _ring(r):
    return [int(round(v * UM)) for xy in list(r.coords)[:-1] for v in xy]


def _key(n):
    return {"Layer": n, "Datatype": 0}


def technology(cu_t, diel, rough=None):
    """diel: [(thickness, er, tand)] from the top."""
    layer = lambda n, name: {"Key": _key(n), "Name": name, "Color": {"r": 200, "g": 122, "b": 62, "a": 255}, "FillOpacity": 0.35,
                             "ZOrder": 9 - n, "Purpose": "drawing"}
    cu = lambda name, n, g: dict({"Kind": "Conductor", "Name": name, "ThicknessDbu": int(cu_t * UM), "Material": "Copper", "Epsr": 1,
                                  "TanD": 0, "Mur": 1, "SigmaSm": 58000000, "DrawingLayers": [_key(n)], "IsGroundReference": g},
                                 **({"RoughnessRmsM": rough * 1e-6} if rough else {}))
    st = [cu("Top", 1, False)]
    st += [{"Kind": "Dielectric", "Name": "d%d" % i, "ThicknessDbu": int(round(t * UM)), "Epsr": er, "TanD": tand,
            "Mur": 1, "SigmaSm": 0, "DrawingLayers": [], "IsGroundReference": False} for i, (t, er, tand) in enumerate(diel)]
    st += [cu("Bottom", 2, True),
           {"Kind": "Via", "Name": "PTH", "ThicknessDbu": 0, "Material": "Copper", "Epsr": 1, "TanD": 0, "Mur": 1,
            "SigmaSm": 58000000, "DrawingLayers": [_key(7)], "IsGroundReference": False, "Fill": "Plated", "WallThicknessDbu": 25000,
            "SpanFromLayer": "Top", "SpanToLayer": "Bottom"}]
    return {"FormatVersion": 1, "Name": "board", "DefaultDisplayUnit": "Mm", "DefaultSnapDbu": 1000, "DefaultFlattenTolDbu": 1000,
            "DefaultLabelHeightDbu": 1000000, "DefaultViaPadDbu": 600000, "DefaultViaDrillDbu": 300000,
            "Layers": [layer(1, "Top"), layer(2, "Bottom"), layer(7, "Drill")],
            "Stackup": {"Top": "Open", "Bottom": "Ground", "Layers": st}, "DrcRules": []}


def workspace(folder, cell, copper, ports, vias, tech, ground=None):
    """Write the workspace and return its layout file. ports: [(x, y, way into the line)]; vias: [(x, y, drill, pad)]; ground: x0, y0, x1, y1."""
    layout = folder / cell / "layout" / (cell + ".clay")
    layout.parent.mkdir(parents=True, exist_ok=True)
    (folder / ".cws").write_text(json.dumps({"FormatVersion": 2, "LibraryRefs": [], "KnownFiles": [], "DefaultTechRef": "board.ctech"}))
    (folder / "board.ctech").write_text(json.dumps(tech, indent=1))
    shapes = []
    for p in getattr(copper, "geoms", [copper]):
        s = {"$type": "Poly", "Xy": _ring(p.exterior), "Layer": _key(1)}
        if p.interiors:
            s["Holes"] = [_ring(i) for i in p.interiors]
        shapes.append(s)
    if ground:
        x0, y0, x1, y1 = (int(round(v * UM)) for v in ground)
        shapes.append({"$type": "Poly", "Xy": [x0, y0, x1, y0, x1, y1, x0, y1], "Layer": _key(2)})
    for x, y, drill, pad in vias:
        shapes.append({"$type": "Via", "Layer": _key(7), "X": int(x * UM), "Y": int(y * UM), "PadSize": int(pad * UM), "DrillSize": int(drill * UM)})
    for i, (x, y, way) in enumerate(ports):
        shapes.append({"$type": "Label", "X": int(round(x * UM)), "Y": int(round(y * UM)), "Text": str(i + 1),
                       "Height": 300000, "Rotation": "R0", "IsPort": True, "PortDirection": TURN[way], "Style": "Regular",
                       "PortKind": "Edge", "PortLayer": _key(1), "Layer": _key(1)})
    layout.write_text(json.dumps({"FormatVersion": 1, "DbuPerMicron": 1000, "DisplayUnit": "Mm", "SnapDbu": 1000,
                                  "AngleMode": "AnyAngle", "Shapes": shapes, "Instances": []}))
    return layout


def missing(read):
    return "circuitRF is not installed" if read and not shutil.which("circuitrf") else ""


def read(path, answers):
    m = read_clay.load(path)
    l = Layout(m["name"], [Signal(m["copper"], m["cu"], [Dielectric(*d) for d in m["diel"]], m["rough"])], [Port(*p) for p in m["ports"]],
               [Via(*v) for v in m["vias"]], [Part(*p) for p in m["parts"]], source="circuitRF")
    return [(l, [Message("circuitrf-read", NOTE, n) for n in m["notes"]] + [Message("circuitrf-read", LOST, w) for w in m["warnings"]])]


def write(layout, folder):
    s = layout.top
    x0, y0, x1, y1 = s.copper.bounds
    m = 5 * layout.height                               # as circuitRF draws its own ground: beside the lines, but not beyond the ends with a port
    room = dict(left=x0 - m, bottom=y0 - m, right=x1 + m, top=y1 + m)
    for p in layout.ports:
        way = inwards(s.copper, p)
        side, at = {(1, 0): ("left", p.x), (-1, 0): ("right", p.x), (0, 1): ("bottom", p.y), (0, -1): ("top", p.y)}[way]
        if abs(at - dict(left=x0, right=x1, bottom=y0, top=y1)[side]) < 1e-6:
            room[side] = at
    f = workspace(folder, layout.name, s.copper, [(p.x, p.y, inwards(s.copper, p)) for p in layout.ports],
                  [(v.x, v.y, v.drill, v.drill + PAD) for v in layout.vias], technology(s.thickness, [(d.t, d.er, d.tand) for d in s.under], s.rough),
                  (room["left"], room["bottom"], room["right"], room["top"]))
    return [f], pads_added(pads(s.copper, layout.vias))
