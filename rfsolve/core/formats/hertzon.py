"""Hertzon projects (.hzn). Hertzon must be installed: its own Python writes the file. They are not read."""
import json
import os
import subprocess
from pathlib import Path

import numpy as np

import design
from formats.records import APPROXIMATED, NOTE, Box, Dielectric, Layout, Message, Port, Question, Signal

HERE = Path(__file__).resolve().parents[1]
BIN = Path(os.environ.get("HERTZON_HOME", "~/.local/share/hertzon")).expanduser() / ".venv" / "bin"


def missing(read):
    return "" if (BIN / "hertzon-cli").exists() else "Hertzon is not installed"


def run(*args, **kw):
    """One of Hertzon's programs, without a window."""
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "DISPLAY", "WAYLAND_DISPLAY")}
    if not (BIN / "hertzon-cli").exists():
        raise SystemExit("Hertzon is not installed in %s" % BIN.parent.parent)
    return subprocess.run([str(BIN / args[0]), *map(str, args[1:])], env=dict(env, QT_QPA_PLATFORM="offscreen"), text=True, **kw)


def project(d, freqs, out, quality="normal", name="board"):
    """Write <out> (.hzn) with the designs MoM and FEM of this board."""
    if d.vias:
        raise SystemExit("vias are not connected to Hertzon yet")
    m = max(6 * d.h, 2 * max(p["w"] for p in d.ports))
    x0, y0, x1, y1 = d.bounds
    ring = lambda r: [list(c) for c in list(r.coords)[:-1]]
    job = dict(name=name, band=[freqs[0] / 1e9, freqs[-1] / 1e9], points=len(freqs), edge=d.box["walls"] if d.box else [x0 - m, y0 - m, x1 + m, y1 + m], box=d.box,
               layers=[dict(t=l["t"], er=l["er"], tand=l["tand"]) for l in reversed(d.diel)], cu_t=d.cu_t, rough=d.rough,
               copper=[[ring(g.exterior), [ring(i) for i in g.interiors]] for g in getattr(d.copper, "geoms", [d.copper])],
               ports=[dict(x=p["x"], y=p["y"], d=p["d"], w=p["w"]) for p in d.ports], mesh="Fast" if quality == "fast" else "Accurate",
               passes={"fast": 6, "normal": 12, "fine": 18}[quality], delta_s={"fast": 0.05, "normal": 0.02, "fine": 0.01}[quality])
    f = Path(out).with_suffix(".json")
    f.write_text(json.dumps(job))
    p = run("python", HERE / "make_hertzon.py", f, out, capture_output=True)
    f.unlink()
    if p.returncode:
        raise SystemExit("Hertzon project: " + (p.stderr.strip().splitlines() or ["no message"])[-1])


def write(layout, folder):
    if not layout.band:
        raise Question("A Hertzon project needs a band. Give band, START:STOP in GHz.", ["band"])
    out = folder / (layout.name + ".hzn")
    d = design.of_layout(layout)
    project(d, np.linspace(*layout.band, 201) * 1e9, out, name=layout.name)
    short = design.shorted_port(d)
    return [out], ([Message("shorted-port", APPROXIMATED, short + ": the result of Hertzon will be wrong")] if short else []) + [Message("hertzon-designs", NOTE, "design FEM in the metal box" if layout.box else "designs MoM (no roughness, ground without loss) and FEM")]


def drawn(path):
    """The layout in a project of ours, to check and to draw it. This is no reader for projects that somebody drew in Hertzon."""
    from shapely.geometry import Polygon

    from formats.geometry import union
    p = json.loads(Path(path).read_text(encoding="utf-8"))
    d = next(x for x in p["designs"] if x["name"] == "FEM")                       # it has the box and the roughness too
    made = {o["name"]: o["history"][0]["props"] for o in d["objects"]}
    ring = lambda t: [tuple(float(v) for v in q.split(",")[:2]) for q in t.split(";")]
    mm = lambda t: float(t.removesuffix("mm"))
    copper = union([Polygon(ring(o["Points"]), [ring(h) for h in o["Holes"].split("|") if h]) for n, o in made.items() if n.startswith("Copper")])
    material = {m["name"]: m for m in p["materials"]}
    boards = sorted((n for n in made if n.startswith("Board")), key=lambda n: -int(n[5:]))
    under = [Dielectric(mm(d["variables"][made[n]["ZSize"]]), float(material[n]["permittivity"]), float(material[n]["loss_tangent"])) for n in boards]
    top = next(b["props"] for b in d["boundaries"] if b["name"] == "Cu_Top")
    ports = []
    for e in sorted(d["excitations"], key=lambda e: int(e["props"]["PortNumber"])):
        o = made[e["objects"][0]]
        ports.append(Port(*(float(v) for v in e["props"]["IntegrationLine"].split(",")[:2]), float(o["YSize"] if o["Axis"] == "X" else o["XSize"])))
    box = None
    if "cover" in d["variables"]:
        g = made["Ground"]
        x, y = (float(v) for v in g["Position"].split(",")[:2])
        box = Box((x, y, x + float(g["XSize"]), y + float(g["YSize"])), mm(d["variables"]["cover"]))
    um = lambda t: float(t.removesuffix("um"))
    return Layout(Path(path).stem, [Signal(copper, um(top["Thickness"]) / 1000, under, um(top["Roughness"]) or None)], ports, box=box, source="Hertzon")
