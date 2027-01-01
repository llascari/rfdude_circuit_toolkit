"""DXF: closed outlines of the copper. It knows no stackup, so reading needs answers: er, height and tand.

Written: one closed outline for each piece on layer COPPER (a piece with a hole is cut in two, for many programs know no holes), a circle for each
via on layer VIAS, and the names P1, P2 ... at the ends of the lines on layer PORTS. Unit mm. The reader finds vias and ports of such a file again.
"""
import re
from pathlib import Path

from formats.geometry import polygons, port, solid
from formats.records import APPROXIMATED, LOST, NOTE, Dielectric, Layout, Message, Port, Question, Refused, Signal, Via

COPPER, VIAS, PORTS = "COPPER", "VIAS", "PORTS"


def read(path, answers):
    import ezdxf
    import read_dxf
    missing = [k for k in ("er", "height", "tand") if answers.get(k) is None]
    try:
        doc = ezdxf.readfile(path)
    except (OSError, ezdxf.DXFError) as e:
        raise Refused("%s is not readable as a DXF drawing: %s" % (Path(path).name, str(e).replace(str(path), Path(path).name)))
    ours = {l.dxf.name for l in doc.layers} >= {COPPER, PORTS}
    layers = answers.get("layer") or ([COPPER] if ours else None)
    if not answers.get("unit") and doc.units not in read_dxf.KNOWN_UNITS:
        x0, y0, x1, y1 = read_dxf.outlines(path, "mm", layers)[0].bounds
        size = "%.4g x %.4g" % (x1 - x0, y1 - y0)
        raise Question("The drawing does not say its unit. Its copper is %s: give unit = mm, mil, in, um or m.%s" % (
            size, " A DXF holds no stackup either. Give %s." % ", ".join(missing) if missing else ""), ["unit"] + missing)
    copper, notes = read_dxf.outlines(path, answers.get("unit"), layers)
    at = [tuple(map(float, p.split(","))) for p in answers.get("port") or []]
    vias = [Via(*v) for v in read_dxf.vias(path, answers.get("unit"), answers.get("layer"))]
    if ours:
        at = at or [tuple(t.dxf.insert)[:2] for t in sorted((t for t in doc.modelspace().query("TEXT") if re.fullmatch(r"P\d+", t.dxf.text)), key=lambda t: int(t.dxf.text[1:]))]
    if missing or not at:
        known = Layout(Path(path).stem, [Signal(copper, answers.get("copper") or 0.018, [])], [Port(x, y, 0) for x, y in at], vias, source="DXF")
        raise Question(" ".join(t for t in ("A DXF holds no stackup. Give %s." % ", ".join(missing) if missing else "",
                                            "A DXF holds no ports. Give port for each: a point near the end of its line, in mm of the drawing." if not at else "") if t),
                       missing + ["port"] * (not at), known)
    return [(Layout(Path(path).stem, [Signal(copper, answers.get("copper") or 0.018, [Dielectric(answers["height"], answers["er"], answers["tand"])])],
                    [Port(*port(copper, x, y)) for x, y in at], vias, source="DXF"), [Message("dxf-not-used", LOST, n) if "NO via" in n or "NOT used" in n else Message("dxf-read", NOTE, n) for n in notes])]


def write(layout, folder):
    import ezdxf
    doc, out, messages = ezdxf.new(units=4), folder / (layout.name + ".dxf"), []
    for name, color in ((COPPER, 1), (VIAS, 5), (PORTS, 3)):
        doc.layers.add(name, color=color)
    m, cut = doc.modelspace(), 0
    for g in polygons(layout.top.copper):
        pieces = solid(g)
        cut += len(pieces) > 1
        for p in pieces:
            m.add_lwpolyline(list(p.exterior.coords)[:-1], close=True, dxfattribs=dict(layer=COPPER))
    for v in layout.vias:
        m.add_circle((v.x, v.y), v.drill / 2, dxfattribs=dict(layer=VIAS))
    for i, p in enumerate(layout.ports):
        m.add_text("P%d" % (i + 1), height=0.5 * p.w, dxfattribs=dict(layer=PORTS)).set_placement((p.x, p.y))
    if cut:
        messages.append(Message("holes-cut", APPROXIMATED, "%d pieces of copper with holes are cut into touching pieces" % cut))
    if layout.vias:
        messages.append(Message("vias-as-circles", APPROXIMATED, "%d vias are circles on layer %s: other programs do not know that these are vias" % (len(layout.vias), VIAS)))
    s = layout.top
    messages.append(Message("stackup-by-hand", NOTE, "to be typed in the other program: %s; copper %.4g mm%s" % (
        ", then ".join("%.6g mm of er %.6g, tan d %.6g" % (d.t, d.er, d.tand) for d in s.under), s.thickness, ", roughness %.4g um" % s.rough if s.rough else "")))
    doc.saveas(out)
    return [out], messages
