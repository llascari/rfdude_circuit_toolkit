"""Outlines (JSON, mm) -> KiCad board that is ready to solve. Runs in the system Python (needs pcbnew)."""
import json
import sys

import pcbnew

import kicad_parts as k


def main(src, out):
    m = json.load(open(src))
    b = pcbnew.NewBoard(out)
    sig, gnd = (pcbnew.NETINFO_ITEM(b, n) for n in ("RF", "GND"))
    b.Add(sig)
    b.Add(gnd)
    for rings, short in zip(m["areas"], m["shorted"]):                             # the outline, then its holes
        p = pcbnew.SHAPE_POLY_SET()
        p.NewOutline()
        for i, ring in enumerate(rings):
            if i:
                p.NewHole()
            for x, y in ring:
                p.Append(k.at(x, y).x, k.at(x, y).y, -1, i - 1)
        if len(rings) > 1:
            p.Fracture()                               # a drawn shape in KiCad is one outline: join the holes to it
        s = pcbnew.PCB_SHAPE(b, pcbnew.SHAPE_T_POLY)
        s.SetPolyShape(p)
        s.SetFilled(True), s.SetWidth(0), s.SetLayer(pcbnew.F_Cu), s.SetNetCode((gnd if short else sig).GetNetCode())
        b.Add(s)
    for i, (x, y, w, short) in enumerate(m["ports"]):
        k.port(b, i + 1, x, y, min(w, 0.5), gnd if short else sig)
    for ref, value, package, pads in m["parts"]:
        k.part(b, ref, value, package, [(x, y, w, h, gnd if short else sig) for x, y, w, h, short in pads])
    for x, y, drill, pad in m["vias"]:
        k.via(b, x, y, drill, pad, gnd)
    k.outline_and_ground(b, *m["edge"], gnd)
    pcbnew.SaveBoard(out, b)
    k.write_stackup(out, m["diel"], m["copper"])


if __name__ == "__main__":
    main(*sys.argv[1:3])
