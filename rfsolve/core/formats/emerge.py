"""A Python script for EMerge (3D finite elements) that draws, meshes and solves the board, for people to read and to change. It needs only EMerge, so nothing has to be installed to write it.

The script is `emerge_script.py`, which works as it is, with a plain line. Here only its board is replaced. The scripts are not read again as designs; `drawn` reads the board of ours, to check it.
"""
import ast
import re
from pathlib import Path

import numpy as np
import shapely

import design
from formats.geometry import polygons, union
from formats.records import APPROXIMATED, NOTE, Dielectric, Layout, Message, Port, Question, Signal, Via

SCRIPT = Path(__file__).resolve().parents[1] / "emerge_script.py"
NAMES = ("BAND", "POINTS", "LAYERS", "COPPER_THICKNESS", "COPPER", "PORTS", "VIAS")


def _list(rows):
    return "[\n%s]" % "".join("    %s,\n" % r for r in rows)


def _corners(ring):
    return "[%s]" % ", ".join("(%.7g, %.7g)" % c for c in list(ring.coords)[:-1])


def points(d, band):
    """21 at least; more for a long board: 6 for each turn of the phase through it, as `rfsolve run` does, but no more than 25."""
    x0, y0, x1, y1 = d.bounds
    turns = np.hypot(x1 - x0, y1 - y0) * np.sqrt(0.75 * max(l["er"] for l in d.diel)) * (band[1] - band[0]) / 299.792458
    return int(np.clip(np.ceil(6 * turns), 21, 25))


def write(layout, folder):
    if not layout.band:
        raise Question("An EMerge script needs a band. Give band, START:STOP in GHz.", ["band"])
    d = design.of_layout(layout)
    copper = shapely.set_precision(d.copper, 1e-4).simplify(1e-3)             # no steps of some nm, which gmsh cannot draw
    board = dict(
        BAND="(%.9g, %.9g)" % tuple(layout.band), POINTS=str(points(d, layout.band)),
        LAYERS=_list("(%.6g, %.6g, %.6g)" % (l["t"], l["er"], l["tand"]) for l in reversed(d.diel)),
        COPPER_THICKNESS="%.6g" % d.cu_t,
        COPPER=_list("[%s]" % ",\n     ".join(_corners(r) for r in (p.exterior, *p.interiors)) for p in polygons(copper)),
        PORTS=_list("dict(x=%.7g, y=%.7g, into=(%d, %d), width=%.6g)" % (p["x"], p["y"], *p["d"], p["w"]) for p in d.ports),
        VIAS=_list("(%.7g, %.7g, %.6g)" % (v["x"], v["y"], v["drill"]) for v in d.vias))
    text = SCRIPT.read_text(encoding="utf-8")
    for name, value in board.items():
        text, n = re.subn(r"(?ms)^%s = (\[\n.*?^\]|[^#\n]*?)(?=\s*(#[^\n]*)?$)" % name, lambda m: "%s = %s" % (name, value), text, count=1)
        assert n == 1, name
    out = folder / (re.sub(r"\W+", "_", layout.name) + "_emerge.py")
    title = "%s: a microstrip board with %d port%s, %.6g to %.6g GHz." % (layout.name.replace("\\", " ").replace('"', "'"), len(d.ports), "s" * (len(d.ports) > 1), *layout.band)
    out.write_text(text.replace("TITLE", title, 1).replace("THISFILE", out.name), encoding="utf-8")
    said = [Message("emerge-sheet", NOTE, "copper is a sheet without thickness, and board and ground end 10 board heights beyond the copper, 5 mm at least")]
    if layout.vias:
        said.append(Message("emerge-vias", APPROXIMATED, "vias are solid, without loss, with 16 sides"))
    return [out], said


def drawn(path):
    """The layout in a script of ours."""
    values = {t.id: ast.literal_eval(n.value) if not isinstance(n.value, ast.List) else _value(n.value)
              for n in ast.parse(Path(path).read_text(encoding="utf-8")).body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name) and t.id in NAMES}
    copper = union([shapely.Polygon(p[0], p[1:]) for p in values["COPPER"]])
    return Layout(Path(path).stem, [Signal(copper, values["COPPER_THICKNESS"], [Dielectric(*l) for l in reversed(values["LAYERS"])])], [Port(p["x"], p["y"], p["width"]) for p in values["PORTS"]],
                  [Via(*v) for v in values["VIAS"]], band=values["BAND"], source="EMerge")


def _value(node):
    """A list of the script. Its ports are written as dict(...), which is no literal."""
    return [{k.arg: ast.literal_eval(k.value) for k in e.keywords} if isinstance(e, ast.Call) else ast.literal_eval(e) for e in node.elts]
