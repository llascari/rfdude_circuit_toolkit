"""Genesys workspaces: the layouts of all designs. Their schematics are in drawings.py."""
import genesys_drawing
import read_genesys
from formats.geometry import port
from formats.records import NOTE, Box, Dielectric, Layout, Message, Part, Port, Signal, Via


def read(path, answers):
    root, out = read_genesys.load(path), []
    _, everywhere = read_genesys.values(root)
    for d in read_genesys.items(root, "Design"):
        names, formulas = read_genesys.own_values(d, root, everywhere)
        found = list(read_genesys.layouts(d, root, names))
        if not found:
            out.append((read_genesys.safe(d.get("XName")), Message("schematic-only", NOTE, "it has no layout, only a schematic")))
        for l in found:
            if isinstance(l, Exception):
                out.append((read_genesys.safe(d.get("XName")), l))
                continue
            gone = [n for n in l["notes"] if read_genesys.UNKNOWN in n]
            if gone:                                                         # copper would be missing: that is another circuit
                out.append((read_genesys.safe(d.get("XName")), ValueError("copper would be missing: " + "; ".join(gone))))
                continue
            top, h = l["top"], l["size"]
            band = read_genesys.band(d.get("XName"), root)
            # y goes up from 0 at the upper wall, so the walls are below it
            box = Box((0.0, -h[1], h[0], 0.0), l["cover"]) if l["cover"] else None
            out.append((Layout(read_genesys.safe(d.get("XName")), [Signal(l["copper"], top["copper"], [Dielectric(*x) for x in l["diel"]], 1000 * top["rough"] or None)],
                               [Port(*port(l["copper"], x, y)) for x, y in l["ports"]], [Via(*v) for v in l["vias"]], [Part(*p) for p in l["parts"]], box, band, "Genesys", [Dielectric(*x) for x in l["drawing"]["mask"]]),
                        [Message("genesys-read", NOTE, n) for n in l["notes"]]
                        + [Message("layout-is-stale", NOTE, n) for n in genesys_drawing.other_sizes(d, {s["part"]: s for s in l["drawing"]["shapes"]}, names)]))
    return out
