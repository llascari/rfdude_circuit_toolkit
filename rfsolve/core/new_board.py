"""A starter board: a straight 50 ohm line with ports, ground plane, outline and stackup, to edit in KiCad."""
import sys

import pcbnew

import kicad_parts as k


def main(out, er, h, tand, w, length):
    er, h, tand, w, length = map(float, (er, h, tand, w, length))
    b = pcbnew.NewBoard(out)
    sig, gnd = (pcbnew.NETINFO_ITEM(b, n) for n in ("RF", "GND"))
    b.Add(sig)
    b.Add(gnd)
    x0, y0, side = 100.0, 100.0, max(10 * h, 10.0)
    t = pcbnew.PCB_TRACK(b)
    t.SetStart(k.at(x0, y0))
    t.SetEnd(k.at(x0 + length, y0))
    t.SetWidth(k.MM(w))
    t.SetLayer(pcbnew.F_Cu)
    t.SetNetCode(sig.GetNetCode())
    b.Add(t)
    for i, x in enumerate((x0, x0 + length)):
        k.port(b, i + 1, x, y0, min(w, 0.5), sig)
    k.outline_and_ground(b, x0 - side, y0 - side, x0 + length + side, y0 + side, gnd)
    pcbnew.SaveBoard(out, b)
    k.write_stackup(out, [(h, er, tand)], 0.035)


def library(folder):
    """kicad/Ports.pretty: the port footprint, for boards that you draw yourself."""
    import os
    os.makedirs(folder, exist_ok=True)
    f = k.port_footprint(None, 1, 0.5)
    f.SetReference("P**")
    pcbnew.PCB_IO_KICAD_SEXPR().FootprintSave(folder, f)


if __name__ == "__main__":
    library(sys.argv[2]) if sys.argv[1] == "--library" else main(*sys.argv[1:7])
