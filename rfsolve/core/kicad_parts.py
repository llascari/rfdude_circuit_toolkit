"""Pieces of a board that is ready to solve: ports, outline, ground plane and stackup. Needs KiCad's pcbnew."""
import re

import pcbnew

MM = pcbnew.FromMM


def at(x, y):
    return pcbnew.VECTOR2I(MM(x), MM(y))


def port_footprint(board, number, size):
    f = pcbnew.FOOTPRINT(board)
    f.SetFPID(pcbnew.LIB_ID("Ports", "RF_Port"))
    f.SetReference("P%d" % number)
    f.SetValue("RF_Port")
    f.Value().SetVisible(False)
    f.SetAttributes(pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES | pcbnew.FP_BOARD_ONLY)
    pad = pcbnew.PAD(f)
    pad.SetNumber("1")
    pad.SetShape(pcbnew.PAD_SHAPE_RECT)
    pad.SetAttribute(pcbnew.PAD_ATTRIB_SMD)
    layers = pcbnew.LSET()
    layers.AddLayer(pcbnew.F_Cu)
    pad.SetLayerSet(layers)
    pad.SetSize(at(size, size))
    f.Add(pad)
    f.Reference().SetPosition(at(0, -2))
    return f


def port(board, number, x, y, size, net):
    f = port_footprint(board, number, size)
    f.SetPosition(at(x, y))
    for p in f.Pads():
        p.SetNetCode(net.GetNetCode())
    board.Add(f)


METRIC = {"0201": "0603", "0402": "1005", "0603": "1608", "0805": "2012", "1206": "3216", "1210": "3225", "2010": "5025", "2512": "6332"}


def text(kind, value):
    """1.87566e-12 of a C -> 1.87566pF, as people write it in KiCad."""
    unit = {"R": "", "L": "H", "C": "F"}[kind]
    for p, s in (("k", 1e3), ("", 1.0), ("m", 1e-3), ("u", 1e-6), ("n", 1e-9), ("p", 1e-12)):
        if value >= s * 0.9999999:
            return "%.7g%s%s" % (value / s, p, unit)
    return "%.7gp%s" % (value / 1e-12, unit) if value else "0" + unit


def part(board, ref, value, package, pads):
    """R, L or C. pads: [(x, y, width, height, net)] in mm on the board."""
    f = pcbnew.FOOTPRINT(board)
    f.SetFPID(pcbnew.LIB_ID("circuitRF", "%s_%s_%sMetric" % (ref[0].upper(), package, METRIC[package]) if package else ref[0].upper() + "_other"))
    f.SetReference(ref)
    f.SetValue(text(ref[0].upper(), value))
    f.SetAttributes(pcbnew.FP_SMD)
    f.SetPosition(at((pads[0][0] + pads[1][0]) / 2, (pads[0][1] + pads[1][1]) / 2))
    layers = pcbnew.LSET()
    layers.AddLayer(pcbnew.F_Cu)
    for n, (x, y, w, h, net) in enumerate(pads):
        p = pcbnew.PAD(f)
        p.SetNumber(str(n + 1))
        p.SetShape(pcbnew.PAD_SHAPE_RECT)
        p.SetAttribute(pcbnew.PAD_ATTRIB_SMD)
        p.SetLayerSet(layers)
        p.SetSize(at(w, h))
        p.SetPosition(at(x, y))
        f.Add(p)
        p.SetNetCode(net.GetNetCode())
    board.Add(f)


def via(board, x, y, drill, pad, net):
    v = pcbnew.PCB_VIA(board)
    v.SetPosition(at(x, y))
    v.SetDrill(MM(drill))
    v.SetWidth(MM(pad))
    v.SetNetCode(net.GetNetCode())
    board.Add(v)


def outline_and_ground(board, x0, y0, x1, y1, net):
    e = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_RECT)
    e.SetStart(at(x0, y0))
    e.SetEnd(at(x1, y1))
    e.SetLayer(pcbnew.Edge_Cuts)
    e.SetWidth(MM(0.1))
    board.Add(e)
    zone = pcbnew.ZONE(board)
    zone.SetLayer(pcbnew.B_Cu)
    zone.SetNetCode(net.GetNetCode())
    zone.SetLocalClearance(0)
    zone.Outline().NewOutline()
    for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        zone.Outline().Append(MM(x), MM(y))
    board.Add(zone)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())


def write_stackup(path, diel, t):
    """diel: [(thickness, er, tan d)] from the signal layer down. KiCad keeps them as sub-layers of one dielectric."""
    s = open(path).read()
    sub = " addsublayer ".join('(thickness %g) (material "from the design") (epsilon_r %g) (loss_tangent %g)' % tuple(l) for l in diel)
    st = """(stackup
			(layer "F.Cu" (type "copper") (thickness %g))
			(layer "dielectric 1" (type "core") %s)
			(layer "B.Cu" (type "copper") (thickness %g))
			(copper_finish "None")
			(dielectric_constraints no)
		)""" % (t, sub, t)
    s = re.sub(r"\(setup\b", lambda _: "(setup\n\t\t" + st, s, count=1)
    s = re.sub(r"\(thickness [0-9.]+\)", "(thickness %g)" % (sum(l[0] for l in diel) + 2 * t), s, count=1)
    open(path, "w").write(s)
    pcbnew.LoadBoard(path)          # KiCad must be able to read what was written
