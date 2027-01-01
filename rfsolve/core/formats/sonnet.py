"""Sonnet projects (.sonx). Sonnet itself is not needed."""
import math
from pathlib import Path

import design
import read_sonnet
import write_sonnet
from formats.geometry import port
from formats.records import APPROXIMATED, LOST, NOTE, Box, Dielectric, Layout, Message, Port, Question, Signal, Via


def whole(copper, ports):
    """(ports, messages). A port of Sonnet can be narrower than the edge that it sits on. Here, and in the other programs, a port is the whole edge."""
    out, messages = [], []
    for i, (x, y, w) in enumerate(ports, 1):
        try:
            u, v, edge = port(copper, x, y)
        except SystemExit:
            u, v, edge = x, y, w
        if edge > 1.02 * w and math.dist((x, y), (u, v)) <= edge / 2:
            messages.append(Message("port-narrow", APPROXIMATED, "it is %.4g mm of an edge of %.4g mm. The whole edge is the port now" % (w, edge), "P%d" % i, (edge - w) / 2))
            x, y, w = u, v, edge
        out.append(Port(x, y, w))
    return out, messages


def read(path, answers):
    m = read_sonnet.load(path)
    ports, narrow = whole(m["copper"], m["ports"])
    box = Box((0.0, 0.0, *m["size"]), m["box"]["cover"]) if m["box"] else None
    l = Layout(Path(path).stem, [Signal(m["copper"], m["cu"], [Dielectric(*d) for d in m["diel"]], m["rough"] or None)], ports,
               [Via(*v) for v in m["vias"]], box=box, band=tuple(m["band"]) if m["band"] else None, source="Sonnet")
    return [(l, [Message("sonnet-read", NOTE, n) for n in m["notes"]] + [Message("sonnet-read", LOST, w) for w in m["warnings"]] + narrow)]


def write(layout, folder):
    if not layout.band:
        raise Question("A Sonnet project needs a band. Give band, START:STOP in GHz.", ["band"])
    d, out = design.of_layout(layout), folder / (layout.name + ".sonx")
    text, i = write_sonnet.text(d, layout.band)
    out.write_text(text, encoding="utf-8")
    fits = i["moved"] < 1e-5
    messages = [Message("grid", NOTE, "the copper fits the cells of %.4g x %.4g um" % tuple(1000 * c for c in i["cell"])) if fits else Message("grid", APPROXIMATED, "copper moved up to %.2g um, to cells of %.4g x %.4g um" % (1000 * i["moved"], *(1000 * c for c in i["cell"])), size=i["moved"])]
    if i["short"]:
        messages.append(Message("no-reference-plane", APPROXIMATED, "results count from the wall, up to %.2g mm outside the port" % max(i["short"].values()),
                                " and ".join(k.lower() for k in i["short"]) + " side"))
    if not layout.box:
        messages.append(Message("open-as-box", NOTE, "a box of %.4g x %.4g mm with an open top %.4g mm above the board stands for the free space" % (*i["box"], i["cover"])))
    return [out], messages
