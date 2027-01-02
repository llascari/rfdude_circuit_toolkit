"""KiCad board -> model.json. Runs in the system Python (it needs KiCad's pcbnew module).

RFsim's board reader does the work: copper outlines, vias, stackup and parts. Ports are the pads of the
footprints P1, P2, ... (or the references named with --ports).
"""
import json
import os
import re
import sys

import pcbnew


def port_pads(board, names):
    found = {}
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        if (ref in names) if names else re.fullmatch(r"P[1-9]\d*", ref):
            pads = list(fp.Pads())
            if len(pads) == 1 or any(p.GetNumber() == "1" for p in pads):
                found[ref] = pads[0] if len(pads) == 1 else next(p for p in pads if p.GetNumber() == "1")
    order = names or sorted(found, key=lambda r: int(r[1:]))
    missing = [n for n in order if n not in found]
    if missing or not order:
        raise SystemExit("No port footprint %s on this board. Put a one-pad footprint (kicad/Ports.pretty) with the "
                         "reference P1, P2, ... on the end of each line, or name others with --ports J1,J2."
                         % (", ".join(missing) or "P1"))
    return order, [found[n] for n in order]


def touch(board, layer, ports):
    """For formats/gaps.py: the pads on the signal layer, and points on the copper of each net that is on this layer only. mm, y up."""
    mm = lambda v: [v.x / 1e6, -v.y / 1e6]
    top, pads, nets, below = board.GetLayerID(layer), [], {}, set()

    def on(net, item, points):
        if not net:
            return
        if any(l != top and item.IsOnLayer(l) for l in board.GetEnabledLayers().CuStack()):
            below.add(net)
        elif item.IsOnLayer(top):
            nets.setdefault(net, []).extend(points)
    for fp in board.GetFootprints():
        for p in fp.Pads():
            on(p.GetNetname(), p, [mm(p.GetPosition())])
            if p.IsOnLayer(top):
                s = pcbnew.SHAPE_POLY_SET()
                p.TransformShapeToPolygon(s, top, 0, 5000, pcbnew.ERROR_INSIDE)
                if s.OutlineCount():
                    o = s.Outline(0)
                    pads.append({"ref": fp.GetReference(), "number": p.GetNumber(), "port": p in ports, "shape": [mm(o.CPoint(i)) for i in range(o.PointCount())]})
    for t in board.GetTracks():
        on(t.GetNetname(), t, [mm(t.GetStart()), mm(t.GetEnd())])
    for z in board.Zones():
        if not z.GetIsRuleArea():
            f = z.GetFilledPolysList(top) if z.IsOnLayer(top) else None
            on(z.GetNetname(), z, [mm(f.Outline(i).CPoint(0)) for i in range(f.OutlineCount())] if f else [])
    for d in board.GetDrawings():
        if isinstance(d, pcbnew.PCB_SHAPE) and d.IsOnLayer(top) and d.GetShape() == pcbnew.SHAPE_T_POLY and d.GetPolyShape().OutlineCount():
            on(d.GetNetname(), d, [mm(d.GetPolyShape().Outline(0).CPoint(0))])
    return {"pads": pads, "nets": {n: p for n, p in nets.items() if n not in below}}


def apart(board, model):
    """Marks each hole that is not joined to the ground: its net has a name and no area on the ground layer, such as the signal pin of a connector. RFsim lists all holes without their nets."""
    low, grounds, net = board.GetLayerID(model["ports"][0]["ref_layer"]), set(), {}
    for z in board.Zones():
        if not z.GetIsRuleArea() and z.IsOnLayer(low):
            grounds.add(z.GetNetname())
    for d in board.GetDrawings():
        if isinstance(d, pcbnew.PCB_SHAPE) and d.IsOnLayer(low):
            grounds.add(d.GetNetname())
    if not grounds or "" in grounds:                        # a ground without a name: every hole may belong to it
        return
    place = lambda v: (round(v.x / 1e6, 3), round(-v.y / 1e6, 3))
    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_VIA):
            net[place(t.GetPosition())] = t.GetNetname()
    for fp in board.GetFootprints():
        for p in fp.Pads():
            net[place(p.GetPosition())] = p.GetNetname() if p.GetDrillSize().x else net.get(place(p.GetPosition()), "")
    for v in model.get("vias", []):
        name = net.get((round(v["x"], 3), round(v["y"], 3)))
        if name and name not in grounds:
            v["apart"] = name


FILE = "S-parameters"                                       # the field of a part that names a file; docs/parts.md


def files(board, reader):
    """{reference: what its field says}. A part with a file needs no value that can be read, but RFsim leaves such a C1 out: in memory it gets one. {reference: kind} of these."""
    named, unread = {}, {}
    for fp in board.GetFootprints():
        text = next((f.GetText().strip() for f in fp.GetFields() if f.GetName().strip().lower() == FILE.lower()), "")
        ref, kind = fp.GetReference(), fp.GetReference()[:1].upper()
        if not text:
            continue
        if ref in named:
            raise SystemExit("Two parts are called %s, and one of them has an S-parameter file. Give them different references." % ref)
        named[ref] = text
        if kind in ("R", "L", "C") and reader._parse_value(fp.GetValue(), kind) is None:
            unread[ref] = kind
            fp.SetValue({"R": "50", "L": "1n", "C": "1p"}[kind])
    return named, unread


def main(path, out, names, plugins):
    sys.path.insert(0, plugins)
    import board_reader
    try:
        board = pcbnew.LoadBoard(path)
    except Exception:
        board = None
    if board is None:
        raise SystemExit("KiCad cannot read %s: it is no KiCad board, or one of a newer KiCad." % os.path.basename(path))
    if board.Zones():
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())  # in memory only: the file stays as it is
    order, pads = port_pads(board, names)
    named, unread = files(board, board_reader)
    substrate = None
    model = board_reader.extract(board, pads, margin_mm=1.0, substrate=substrate)
    for e in model.get("lumped_elements", []):
        if e["ref"] in named:
            e["field"] = named.pop(e["ref"])
            if e["ref"] in unread:
                e["type"] = e["value"] = None
    model["other_files"] = sorted(named)                    # of parts that are no part with two pads
    model["port_names"] = order
    model["port_nets"] = [p.GetNetname() for p in pads]
    apart(board, model)
    model["touch"] = touch(board, model["ports"][0]["layer"], pads)
    e = board.GetBoardEdgesBoundingBox()
    model["edge"] = [e.GetLeft() / 1e6, -e.GetBottom() / 1e6, e.GetRight() / 1e6, -e.GetTop() / 1e6]
    with open(out, "w") as fh:
        json.dump(model, fh)


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]), sys.argv[2], [n for n in sys.argv[3].split(",") if n], sys.argv[4])
