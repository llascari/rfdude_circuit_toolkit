"""Designs of a Genesys workspace as a circuitRF workspace: one cell with a schematic for each, drawn as in Genesys.

circuitRF adds the step between lines of different widths and the open end of a line by itself, so those parts of Genesys are not drawn.
"""
import json
import os
import re
import subprocess
from collections import Counter

import devices
from formats.records import FROM_LAYOUT
from formulas import scaled
from schematic import IDEAL, NO_MODEL, NONE, Boxes, Drawing, Values, angle_at_1_ghz, box_shape, mode, same_nets, turn

SCALE, GRID = 1.2, 100
NM = 1e6                                                    # units of a technology file in one mm
# model: symbol, its turn at 0 degrees, its pins from its middle in steps of the grid and in the order of Genesys, their numbers in circuitRF
PARTS = {"MLI": ("Mlin", 0, [(-2, 0), (2, 0)], (1, 2)), "MTAPER": ("Mtaper", 0, [(-2, 0), (2, 0)], (1, 2)), "R": ("Resistor", 270, [(-2, 0), (2, 0)], (1, 2)),
         "MCP": ("MCLine", 0, [(-2, -1), (-2, 1), (2, 1), (2, -1)], (1, 3, 4, 2)), "MTE": ("MTee", 0, [(-2, 0), (2, 0), (0, 2)], (1, 2, 3)),
         "MBN": ("MMiter", 0, [(-2, 0), (0, 2)], (1, 2)),
         "L": ("Inductor", 270, [(-2, 0), (2, 0)], (1, 2)), "C": ("Capacitor", 270, [(-2, 0), (2, 0)], (1, 2)), "MVH": ("ViaGnd", 270, [(-2, 0)], (1,)),
         "TLE": ("Tline", 0, [(-2, 0), (2, 0)], (1, 2)), "TLP": ("Tline", 0, [(-2, 0), (2, 0)], (1, 2)),       # one symbol: with E and F, or with L and Eeff
         "CPL": ("CLine", 0, [(-2, -1), (-2, 1), (2, 1), (2, -1)], (1, 3, 4, 2)),
         "MCR": ("MCross", 0, [(-2, 0), (2, 0), (0, -2), (0, 2)], (1, 2, 4, 3))}
TAKEN = {"j", "e", "pi", "freq", "db", "s", "nf", "te", "rn", "min", "max", "mag", "real", "imag", "phase", "conj", "exp", "ln", "log", "log10"}


def _circuitrf(*args):
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    return subprocess.run(["circuitrf", *map(str, args)], env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=120)


def _json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def technology(name, board):
    key = lambda n: {"Layer": n, "Datatype": 0}
    layer = lambda n, t: {"Key": key(n), "Name": t, "Color": {"r": 200, "g": 122, "b": 62, "a": 255}, "FillOpacity": 0.35, "ZOrder": 9 - n, "Purpose": "drawing"}
    copper = lambda t, n, ground: {
        "Kind": "Conductor", "Name": t, "ThicknessDbu": round(board.copper * NM), "Epsr": 1, "TanD": 0, "Mur": 1, "SigmaSm": 58000000,
        "RoughnessRmsM": board.rough * 1e-3, "DrawingLayers": [key(n)], "IsGroundReference": ground}
    return {"FormatVersion": 1, "Name": name, "DefaultDisplayUnit": "Mm", "DefaultSnapDbu": 1000, "DefaultFlattenTolDbu": 1000, "DefaultLabelHeightDbu": 1000000,
            "DefaultViaPadDbu": 600000, "DefaultViaDrillDbu": 300000, "Layers": [layer(1, "Top"), layer(2, "Bottom")], "DrcRules": [],
            "Stackup": {"Top": "Open", "Bottom": "Ground", "Layers": [copper("Top", 1, False)] + [
                {"Kind": "Dielectric", "Name": "d%d" % i, "ThicknessDbu": round(h * NM), "Epsr": er, "TanD": tand, "Mur": 1, "SigmaSm": 0, "DrawingLayers": [],
                 "IsGroundReference": False} for i, (h, er, tand) in enumerate(board.under)] + [copper("Bottom", 2, True)]}}


def placeholder(folder, model, says, names, pins):
    """A cell with the symbol of a box. Inside is a resistor to ground at each pin, whose value nobody defines: no analysis takes it. Its values are declared as parameters of the cell."""
    w, h, lead = box_shape(pins)
    line = lambda a, b: {"$type": "Line", "ColorRole": "SymbolLine", "StrokeTier": "Normal", "X1": a[0] * GRID, "Y1": a[1] * GRID, "X2": b[0] * GRID, "Y2": b[1] * GRID}
    text = lambda t, x, y: {"$type": "Text", "Content": t, "AnchorX": x, "AnchorY": y, "FontSize": 40, "FontStyle": "Regular", "Align": "Left", "VAlign": "Middle", "Rotation": "R0", "ForceReadable": True, "ColorRole": "SymbolLine"}
    rect = lambda w, h: {"$type": "Rect", "ColorRole": "SymbolLine", "StrokeTier": "Normal", "Filled": False, "Cx": 0, "Cy": 0, "W": w, "H": h}
    shown = ["%s = %s" % x for x in says.items()]
    shown = [t if len(t) < 32 else t[:29] + "..." for t in (shown if len(shown) < 5 else shown[:3] + ["and %d more" % (len(shown) - 3)])]
    x, y = (w * GRID + 60, 60) if h > w else (-w * GRID, -h * GRID - 50 * len(shown))
    _json(folder / "symbol" / (folder.name + ".csym"), {
        "FormatVersion": 6, "GridSize": GRID, "PortCount": len(pins), "Primitives": [rect(2 * w * GRID, 2 * h * GRID), rect(2 * w * GRID - 40, 2 * h * GRID - 40)] + [line(a, b) for a, b in lead if a != b] + [
            text(t, x, y + 50 * i) for i, t in enumerate(shown)],
        "Pins": [{"LocalX": x * GRID, "LocalY": y * GRID, "PortIndex": i, "Name": n} for i, ((x, y), n) in enumerate(zip(pins, names))]})
    part = lambda symbol, n, x, y, turned="R0", **par: {"InstanceName": n, "Symbol": symbol, "X": x, "Y": y, "Rotation": turned, "MirrorX": False, "Disable": "None",
                                                        "Parameters": [{"Name": k, "Expression": v, "Unit": "", "ShowOnSchematic": True} for k, v in par.items()]}
    comps, wires = [], []
    for i in range(len(pins)):
        y = 6 * GRID * i
        comps += [part("Pin", "P%d" % (i + 1), -300, y, Num=str(i + 1), Name="p%d" % (i + 1)), part("Resistor", "R%d" % (i + 1), 200, y, "R270", R=NO_MODEL), part("Ground", "GND%d" % (i + 1), 400, y)]
        wires.append({"Points": [[-200, y], [0, y]]})
    _json(folder / "schematic" / (folder.name + ".csch"), {"FormatVersion": 2, "GridSize": GRID, "GridSnap": True, "AuthorGridDivisor": 20, "CellName": folder.name, "Components": comps, "Wires": wires, "NetLabels": []})
    _json(folder / ".ccell", {
        "FormatVersion": 1, "Parameters": [{"Name": k, "DefaultExpression": v, "Unit": "", "Dimension": "None", "ShowOnSchematic": False} for k, v in {"Placeholder": model, **says}.items()],
        "PrimarySchematic": folder.name + ".csch", "IsTestBench": False, "Terminals": [{"Port": i + 1, "Name": "p%d" % (i + 1), "LayoutPin": "p%d" % (i + 1)} for i in range(len(pins))], "NumPorts": len(pins)})


def turned(p, turns, mirror):
    """Where a pin is, from the middle: circuitRF mirrors left to right, then turns with the clock."""
    return turn((-p[0] if mirror else p[0], p[1]), 90 * turns)


def _closer(d, comps, cut):
    """The wires of a drawing made from a layout, closer together (tidy.py). A schematic that somebody drew stays as it is. Its symbols are the small ones of
    circuitRF, in the room that those of the other programs need. The room of the texts was measured in its pictures."""
    import tidy                                                             # it needs numpy, which a translation between schematics does without
    own = {p.name: [turn(a, p.deg) for a in PARTS[p.kind][2]] for p in d.parts if p.kind in PARTS}
    places = []
    for c in comps:
        if c["Symbol"] in ("TermG", "Ground"):
            pins = [(0, -2 if c["Symbol"] == "TermG" else 0)]
            body = (-1, pins[0][1], 1, 2)
        elif c["InstanceName"] in own:
            pins = own[c["InstanceName"]]
            body = tuple(f([f([q[k] for q in pins]), m]) for f, m in ((min, -1), (max, 1)) for k in (0, 1))
        else:
            return cut                                                      # a placeholder or a part without a known room
        rows = [c["Symbol"], c["InstanceName"]] + ["%s = %s" % (x["Name"], x["Expression"]) for x in c["Parameters"]]
        x, y = (c["LabelOffsets"][0][k] / GRID for k in (0, 1)) if c["LabelOffsets"] else (0, 0)
        y += c["Symbol"] == "TermG"                                         # it hangs one step lower
        text = (0, 0, 0, 0) if c["Symbol"] == "Ground" else (x - 2, y + 2.2, x - 2 + 0.45 * max(map(len, rows)), y + 2.4 + 0.8 * len(rows))
        places.append(tidy.Part((c["X"] // GRID, c["Y"] // GRID), pins, body, text))
    new = tidy.tidy(places, cut)
    for c, q in zip(comps, places):
        c["X"], c["Y"] = q.at[0] * GRID, q.at[1] * GRID
    return new


def write(sch, root, name):
    """Write the cell `name` in the workspace `root`. Returns (its schematic, notes, {part: net of Genesys at each pin})."""
    if not (root / ".cws").exists():
        _json(root / ".cws", {"FormatVersion": 2, "LibraryRefs": [], "KnownFiles": [], "DefaultTechRef": "tech/%s.ctech" % name})
    _json(root / "tech" / (name + ".ctech"), technology(name, sch.board or NONE))
    _json(root / name / ".ccell", {"FormatVersion": 1, "Parameters": [], "PrimarySchematic": name + ".csch", "IsTestBench": True, "NumPorts": 0})

    d, val, comps, expect = Drawing(sch, SCALE, GRID), Values(sch.formulas, TAKEN, "%.6gmm"), [], {}
    if sch.source == FROM_LAYOUT:                                           # nobody typed these values
        val.scaled = lambda v, kind: scaled(v, {"R": "", "L": "H", "C": "F"}[kind]).replace(" ", "")
    boxes, remarks = Boxes(), []
    used = Counter(k for p in d.parts if p.kind != "MEN" for k in p.nets)
    step = {}                                                           # the two nets of a step are one net here

    def net(k):
        while k in step:
            k = step[k]
        return k

    for p in d.parts:
        if p.kind == "MST" and net(p.nets[0]) != net(p.nets[1]):       # steps can lie in a ring
            step[net(p.nets[1])] = net(p.nets[0])

    def add(kind, n, at, deg, par, aside=None):
        comps.append({"LabelOffsets": [aside] * (len(par) + 2) if aside else None,"InstanceName": n, "Symbol": kind, "X": at[0] * GRID, "Y": at[1] * GRID, "Rotation": "R%d" % (deg % 360), "MirrorX": False, "Disable": "None",
                      "Parameters": [{"Name": k, "Expression": str(x), "Unit": "deg" if kind in ("Tline", "CLine") and k in ("E", "Eo") else "", "ShowOnSchematic": True}      # an angle without a unit is in radians
                                     for k, x in par.items()]})

    for p in d.parts:
        if p.kind == "PORT":
            end = {0: (4, 0), 90: (0, 4), 180: (-4, 0), 270: (0, -4)}[p.deg]
            if p.deg == 270 and sch.source == FROM_LAYOUT:              # room for its text above that of the line; what is too much goes in _closer
                end = (0, -10)
            end = (p.at[0] + end[0], p.at[1] + end[1])
            d.wire(p.at, end)
            if p.deg == 270:                                            # a line goes down from here: the port stands beside it
                d.wire(end, (end[0] + 4, end[1]))
                end = (end[0] + 4, end[1])
            d.held.add(end)
            add("TermG", "P%d" % p.num, (end[0], end[1] + 2), 0, {"Num": p.num, "Z": "%g" % p.ohm})
            expect["P%d" % p.num] = (net(p.nets[0]),)
            continue
        if p.kind == "MEN":
            continue
        if p.kind == "GND":
            d.held.add(p.at)
            add("Ground", p.name, p.at, 0, {})                          # its pin is its origin
            d.wire(p.at, p.at)
            continue
        if p.kind == "MST":
            d.wire(p.pins[0], p.at)
            d.wire(p.at, p.pins[1])
            continue
        if p.kind == "BOX":
            w, h, _ = box_shape([(x - p.at[0], y - p.at[1]) for x, y in p.pins])
            add("Generic", p.name, p.at, 0, {}, [260, -100 * h - 160] if h > w else None)      # keep the text off a line that goes down
            comps[-1]["CellRef"] = "../../" + boxes.name(p, val)
            d.join(p, [(x - p.at[0], y - p.at[1]) for x, y in p.pins])
            expect[p.name] = tuple(net(k) for k in p.nets)
            continue
        if p.kind in devices.CIRCUITRF:
            symbol, own, order, called = devices.CIRCUITRF[p.kind]
            (turns, mirror), _ = d.settle(p, own, turned)
            add(symbol, p.name, p.at, 90 * turns, {t: val.lumped("%s_%s" % (p.name, k), p.device[k], "%.9g") for k, t in called.items()})
            comps[-1]["MirrorX"] = bool(mirror)
            for x in comps[-1]["Parameters"]:
                x["ShowOnSchematic"] = x["Name"] in ("Is", "N", "Bf", "Vdc", "Idc")
            expect[p.name] = tuple(x for _, x in sorted(zip(order, map(net, p.nets))))
            more, said = devices.remarks(p, devices.lost(p, called))
            remarks += more
            d.notes += said
            continue
        kind, base, symbol, order = PARTS[p.kind]
        v = {k: val.get(*own) for k, own in p.sizes.items()}
        half = lambda x: "%.6gmm" % (float(x[:-2]) / 2) if x.endswith("mm") else x + "/2"
        # Arms that end exactly at the edge of the junction switch its model off in circuitRF: it takes the part for a plain line then. So 0.1 um more
        past = lambda x: "%.7gmm" % (float(x[:-2]) / 2 + 1e-4) if x.endswith("mm") else x + "/2+1e-07"
        if p.kind == "MTE":                                             # arms up to the edges of the junction, as Genesys draws it
            wide = max((p.sizes[k][3] or 0, k) for k in ("W1", "W2"))[1]
            v = {"W1": v["W1"], "W2": v["W2"], "W3": v["WS"], "L1": half(v["WS"]), "L2": half(v["WS"]), "L3": past(v[wide])}
        par = {"MTAPER": lambda: {"W1": v["W1"], "W2": v["W2"], "L": v["LEN"]}, "R": lambda: {"R": val.lumped(p.name, p.value)}, "L": lambda: {"L": val.lumped(p.name, p.value)}, "C": lambda: {"C": val.lumped(p.name, p.value)},
               "MVH": lambda: {"Drill": v["D"]}, "MCR": lambda: {"W1": v["W1"], "W2": v["W1"], "W3": v["W2"], "W4": v["W2"], "L1": past(v["W2"]), "L2": past(v["W2"]),
                                                                  "L3": past(v["W1"]), "L4": past(v["W1"])},
               "MCP": lambda: {"W": v["W"], "S": v["S"], "L": v["L"]}, "MBN": lambda: {"W": v["W"], "Angle": "90 deg", "M": "0" if p.square else "0.5"}}.get(p.kind, lambda: v)()
        if p.kind == "CPL":
            if p.line["ZE"][1] < p.line["ZO"][1]:
                d.notes.append("%s (CPL): left out, circuitRF takes no even mode impedance below that of the odd mode. The circuit is not complete without it" % p.name)
                continue
            even, odd = (angle_at_1_ghz(mode(p.line, m)) for m in "EO")
            par = {"Ze": p.line["ZE"], "Zo": p.line["ZO"], "E": even, "F": ("1e9", 1e9), **({} if even[0] == odd[0] else {"Eo": odd})}
            par = {k: val.lumped("%s_%s" % (p.name, k), x, "%.9g") for k, x in par.items()}
        elif p.kind in IDEAL:
            par = {{"K": "Eeff"}.get(k, k): val.lumped("%s_%s" % (p.name, k), x, "%.9g") for k, x in p.line.items()}
        down = any(turn(a, p.deg)[1] > 0 and turn(a, p.deg)[0] == 0 for a in symbol)
        aside = ([260, -260] if p.kind not in ("MTE", "MBN", "MCR") else [260, 0]) if down else None       # keep the text off a line that goes down
        add(kind, p.name, p.at, p.deg + base, par, aside)
        joined = [(a, b) for a, b, k in zip(symbol, p.pins, p.nets) if used[k] > 1]       # an open end stays without a wire
        pins = p.pins
        p.pins = [b for _, b in joined]
        d.join(p, [a for a, _ in joined])
        p.pins = pins
        e = [None] * len(order)
        for k, x in zip(order, p.nets):
            e[k - 1] = net(x)
        expect[p.name] = tuple(e)

    for (model, says, names, places), cell in boxes.items():
        placeholder(root / cell, model, dict(says), names, places)
    cut = d.cut(loose=False)
    if sch.source == FROM_LAYOUT:
        cut = _closer(d, comps, cut)
    ends = [q for w in cut for q in w] or [(0, 0)]
    x0, y0, y1 = min(x for x, _ in ends) * GRID, min(y for _, y in ends) * GRID, max(y for _, y in ends) * GRID
    if val.used:
        comps.append({"InstanceName": "VAR1", "Symbol": "Var", "X": x0 - 2200, "Y": y0, "Rotation": "R0", "MirrorX": False, "Disable": "None",
                      "Parameters": [{"Name": val.name(k), "Expression": t, "Unit": "", "ShowOnSchematic": True} for k, t in val.used.items()]})
    told = ["%s = %s" % (p.name, ", ".join([p.model[0]] + ["%s=%s" % x for x in p.model[1].items()])) for p in d.parts if p.kind == "BOX"]
    more, said = devices.of_ports(d.parts)
    remarks += more
    ring = devices.rings(d.parts) if any(p.kind in devices.ACTIVE for p in d.parts) else []
    if ring:
        remarks.append("%s: closes a ring of lines, inductors or vias without resistance. circuitRF finds no operating point then and counts on with 0 V everywhere: "
                       "put 0.001 ohm in series with it" % ", ".join(ring))
        d.notes.append(remarks[-1])
    d.notes += said
    texts = devices.sheet((["Placeholders: the pins and nets of the source, without a model. Every simulation stops at them."] if told else []) + told + remarks)
    if texts:                                                               # a sheet of circuitRF has no text of its own, but its equations can have a remark
        comps.append({"InstanceName": "NOTES", "Symbol": "Var", "X": x0, "Y": y1 + 1000 + 150 * (sum(1 for p in d.parts if p.kind == "PORT") + 5), "Rotation": "R0", "MirrorX": False, "Disable": "None",
                      "Parameters": [{"Name": "note%d" % (i + 1), "Expression": "0 ; " + t, "Unit": "", "ShowOnSchematic": True} for i, t in enumerate(texts)]})
    n = sum(1 for p in d.parts if p.kind == "PORT")
    comps.append({"InstanceName": "MEAS1", "Symbol": "Meas", "X": x0, "Y": y1 + 1000, "Rotation": "R0", "MirrorX": False, "Disable": "None", "Parameters": [
        {"Name": "S%d1_dB" % k, "Expression": "dB(SP1.S(%d,1))" % k, "Unit": "", "ShowOnSchematic": True} for k in range(1, n + 1)]})
    lo, hi = ("%.6g" % f for f in sch.band)
    if sch.board and len(sch.board.under) > 1:
        d.notes.append("the board has %d dielectrics; circuitRF takes them all, its line models may not" % len(sch.board.under))
    file = root / name / "schematic" / (name + ".csch")
    _json(file, {
        "FormatVersion": 2, "GridSize": GRID, "GridSnap": True, "AuthorGridDivisor": 20, "CellName": name, "TechRef": "../../tech/%s.ctech" % name, "Components": comps,
        "Wires": [{"Points": [[x * GRID, y * GRID] for x, y in w]} for w in cut],
        "NetLabels": [{"X": a[0] * GRID, "Y": a[1] * GRID, "Name": t, "OwnerWireIndex": i} for i, ((a, _), t) in enumerate(cut.items()) if t],
        "Analyses": [{"Type": "sp", "Name": "SP1", "Enabled": True, "Sweeps": [{"StartExpr": lo, "StopExpr": hi, "StartUnit": "GHz", "StopUnit": "GHz",
                                                                               "Mode": "PointCount", "NumPoints": 401, "Kind": "Linear"}]}]})
    return file, list(dict.fromkeys(d.notes + val.notes)), expect


def compare(sch, expect):
    """Notes on connections that differ from the netlist of circuitRF; None if there is no circuitRF."""
    try:
        p = _circuitrf("netlist", sch)
    except FileNotFoundError:
        return None
    if p.returncode:
        return ["circuitRF could not read the schematic: " + (p.stderr.strip().splitlines() or ["?"])[-1][:200]]
    got = {m[1]: m[2].split() for m in re.finditer(r"^\w+:(\w+)((?:[ \t]+[^\s=]+(?=\s|$))+)", p.stdout, re.M)}
    return same_nets(expect, got, "circuitRF", "0")
