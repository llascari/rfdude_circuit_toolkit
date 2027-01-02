"""The solved copper as one block with N ports, and every part connected to it: a sheet for Qucs-S and one for circuitRF. For debugging, and for work that belongs in a circuit simulator (docs/parts.md).

The port across a part lies between its two pads, so in the sheet the part goes from its pin to ground. The copper has a row at 0 Hz, which no field solver gives: there it is only connections.
The sheets are written once and then belong to the person who works with them: a later run renews only the file of the copper.
"""
import json
import re
import shutil

import numpy as np

import part_values
from formulas import scaled

HZ = "%.17g"


def at_dc(d):
    """S of the copper at direct current, 50 ohm, without loss: the ports of the board, then those across the parts as mom25d counts them. Exact, from what touches what.

    The voltages of the ports are differences of the voltages of pieces of copper: v = A u. The currents into each piece add up to nothing: A' i = 0. So a + b lies in the range of A, a - b across it, and
    b = (2 P - 1) a with P the projector on that range. Copper with a hole to ground is at 0 V."""
    from shapely.geometry import Point
    pieces = list(getattr(d.copper, "geoms", [d.copper]))
    grounded = [any(p.distance(Point(v["x"], v["y"])) < v["drill"] / 2 for v in d.vias) for p in pieces]
    at = lambda x, y: min(range(len(pieces)), key=lambda i: pieces[i].distance(Point(x, y)))

    def row(plus, minus=None):
        out = np.zeros(len(pieces))
        for piece, sign in ((plus, 1), (minus, -1)):
            if piece is not None and not grounded[piece]:
                out[piece] += sign
        return out
    a = [row(at(p["x"], p["y"])) for p in d.ports]
    a += [row(at(*e["pads"][1]), at(*e["pads"][0])) for e in part_values.every(d.model)]                   # from the second pad to the first: the sign of add_gap_port
    a = np.array(a)
    return 2 * a @ np.linalg.pinv(a) - np.eye(len(a))


def touchstone(path, f, s, lines):
    """f in Hz."""
    n = s.shape[1]
    with open(path, "w", encoding="utf-8") as h:
        h.writelines("! %s\n" % t for t in lines)
        h.write("# HZ S RI R 50\n")
        for x, m in zip(f, s):
            m = m.T if n == 2 else m                         # the order of two ports is S11 S21 S12 S22
            words = ["%.12g %.12g" % (v.real, v.imag) for v in m.ravel()]
            if n <= 2:
                h.write(HZ % x + " " + " ".join(words) + "\n")
                continue
            for i in range(n):
                row = words[i * n:(i + 1) * n]
                for j in range(0, n, 4):
                    h.write((HZ % x + " " if i + j == 0 else "  ") + " ".join(row[j:j + 4]) + "\n")


def branches(model):
    """[(reference, [(name, kind, value)])]: what hangs between the pin of a part and ground. kind: R, L, C in ohm, H, F, or FILE. The part itself has its own name, its package C1_L and C1_R."""
    import solverenv
    out = []
    for e in part_values.every(model):
        ref = re.sub(r"\W", "_", e["ref"])
        if e.get("file") and not e.get("open"):
            out.append((ref, [(ref, "FILE", ref + ".s1p")]))
            continue
        c = {} if e.get("open") else solverenv.components(e, True)
        if not c:
            out.append((ref, [(ref, "R", 1e12)]))
        else:
            out.append((ref, [(ref if k == e["type"] else ref + "_" + k, k, v or 1e-6) for k, v in sorted(c.items(), key=lambda x: x[0] != e["type"])]))
    return out


def part_file(e, path):
    """The file of a part as the load of one port, as rfsolve uses it. With a row at 0 Hz where the kind of the part says it."""
    x = e["file"]
    f, g = [v * 1e9 for v in x["ghz"]], [complex(a, b) for a, b in zip(*x["g"])]
    told = ["%s, from %s: its reflection from pad to pad in 50 ohm" % (e["ref"], x["name"])]
    if e.get("type") in ("R", "L", "C"):
        f, g = [0.0] + f, [1.0 if e["type"] == "C" else complex(g[0].real) if e["type"] == "R" else -1.0] + g
        told.append("0 Hz is not from the file: %s" % {"C": "open, as a capacitor", "L": "a short, as an inductor", "R": "as at the lowest frequency"}[e["type"]])
    touchstone(path, f, np.array(g)[:, None, None], told)


def qucs(path, name, board, parts, band):
    """band: (start Hz, stop Hz, points)."""
    n, comps, wires = board + len(parts), [], []

    def wire(x0, y0, x1, y1, label=""):
        wires.append('  <%d %d %d %d "%s" %d %d 0 "">' % (x0, y0, x1, y1, label, min(x0, x1) + (10 if label else 0), y0 - 30 if label else 0))
    step = 60 if n <= 8 else 20                             # its pins, measured in Qucs-S 26.2.0: odd ones on the left, even ones on the right, and the reference below
    half = step * ((n + 1) // 2 - 1) // 2
    high = half + 30
    nets = ["P%d" % (i + 1) for i in range(board)] + [r for r, _ in parts]
    comps.append('  <SPfile COPPER 1 0 0 -26 %d 0 0 "copper.s%dp" 1 "rectangular" 0 "linear" 0 "open" 0 "%d" 0>' % (high + 20, n, n))
    for i, t in enumerate(nets):
        y = step * (i // 2) - half
        wire(*((-130, y, -30, y) if i % 2 == 0 else (30, y, 130, y)), "n_" + t)
    comps.append("  <GND * 1 0 %d 0 0 0 0>" % high)
    for i in range(board):
        x = 300 + 160 * i
        wire(x, 0, x + 60, 0, "n_P%d" % (i + 1))
        comps += ['  <Pac P%d 1 %d 30 18 -26 0 1 "%d" 1 "50 Ohm" 1 "0 dBm" 0 "1 GHz" 0 "26.85" 0>' % (i + 1, x, i + 1), "  <GND * 1 %d 60 0 0 0 0>" % x]
    for k, (ref, chain) in enumerate(parts):
        x, y = 300, 180 + 110 * k
        wire(x, y, x + 60, y, "n_" + ref)
        x += 60
        for own, kind, v in chain:
            x += 30
            if kind == "FILE":
                comps.append('  <SPfile %s 1 %d %d 24 -12 0 0 "%s" 1 "rectangular" 0 "linear" 0 "open" 0 "1" 0>' % (own, x, y, v))
                comps.append("  <GND * 1 %d %d 0 0 0 0>" % (x, y + 30))
                x = None
                break
            rest = {"R": '"26.85" 0 "0.0" 0 "0.0" 0 "26.85" 0 "US" 0', "L": '"" 0', "C": '"" 0 "neutral" 0'}[kind]
            comps.append('  <%s %s 1 %d %d -26 15 0 0 "%s" 1 %s>' % (kind, own, x, y, scaled(v, {"R": "Ohm", "L": "H", "C": "F"}[kind]), rest))
            x += 30
            if own != chain[-1][0]:
                wire(x, y, x + 60, y)
                x += 60
        if x is not None:
            comps.append("  <GND * 1 %d %d 0 0 0 0>" % (x, y))
    y = max(180 + 110 * len(parts), high + 100)
    comps.append('  <.SP SP1 1 0 %d 0 61 0 0 "lin" 1 "%.12g Hz" 1 "%.12g Hz" 1 "%d" 1 "no" 0 "1" 0 "2" 0 "no" 0 "no" 0>' % (y, *band))
    shown = ["S[%d,1]" % (i + 1) for i in range(min(board, 9))]
    comps.append('  <Eqn Results 1 300 %d -31 16 0 0 %s "yes" 0>' % (y + 20, " ".join('"dB_%s=dB(%s)" 1' % (re.sub(r"\W", "", s), s) for s in shown)))
    colours = ("#0000ff", "#ff0000", "#00aa00", "#aa00aa")
    text = "%s: the copper from mom25d as one block, and the parts.\\nA part goes from its pin to ground, also one in series on the board: the port lies between its two pads.\\nFor S-parameters only. Qucs takes the block as open at direct current." % name.replace("_", " ")
    path.write_text("\n".join([
        "<Qucs Schematic 0.0.19>", "<Properties>", "  <View=-200,%d,1500,%d,0.8,0,0>" % (-high - 220, y + 500), "  <Grid=10,10,1>", "  <DataSet=%s.dat>" % path.stem, "  <DataDisplay=%s.dpl>" % path.stem,
        "  <OpenDisplay=0>", "  <Script=%s.m>" % path.stem, "  <RunScript=0>", "  <showFrame=0>", "</Properties>", "<Symbol>", "</Symbol>", "<Components>", *comps, "</Components>", "<Wires>", *wires, "</Wires>", "<Diagrams>",
        '  <Rect 560 %d 560 300 3 #c0c0c0 1 00 0 %g %g %g 0 -50 10 0 1 -1 1 1 315 0 225 1 0 0 "Frequency (Hz)" "dB" "">' % (y + 360, band[0], (band[1] - band[0]) / 10, band[1]),
        *['\t<"dB_%s" %s 2 3 0 0 0>' % (re.sub(r"\W", "", s), c) for s, c in zip(shown, colours)], "  </Rect>", "</Diagrams>", "<Paintings>",
        '  <Text -130 %d 12 #000000 0 "%s">' % (-high - 130, text), "</Paintings>", ""]), encoding="utf-8")


def circuitrf(root, name, board, parts, band):
    """A workspace with one cell. Returns its schematic."""
    from write_circuitrf import GRID, _json, technology
    from schematic import NONE
    n, comps, wires, labels = board + len(parts), [], [], []
    nets = ["P%d" % (i + 1) for i in range(board)] + [r for r, _ in parts]

    def add(symbol, own, x, y, turned="R0", show=True, **par):
        comps.append({"InstanceName": own, "Symbol": symbol, "X": x * GRID, "Y": y * GRID, "Rotation": turned, "MirrorX": False, "Disable": "None",
                      "Parameters": [{"Name": k, "Expression": str(v), "Unit": "", "ShowOnSchematic": k not in ("NumPorts", "InterpDomain")} for k, v in par.items()]})
        if symbol == "Ground":
            comps[-1].update(ShowTypeLabel=False, ShowInstanceName=False)

    def wire(x0, y0, x1, y1, label=""):
        if label:
            labels.append({"X": x0 * GRID, "Y": y0 * GRID, "Name": "n_" + label, "OwnerWireIndex": len(wires)})
        wires.append({"Points": [[x0 * GRID, y0 * GRID], [x1 * GRID, y1 * GRID]]})
    add("Snp", "COPPER", 0, 0, NumPorts=n, File="%s/em/copper.s%dp" % (name, n), InterpDomain="RI")
    left = (n + 1) // 2                                     # as the legs of a chip, measured in circuitRF 1.11.10: down on the left, up on the right, each side around the middle
    right = n - left
    for i, t in enumerate(nets):
        if n == 3:                                          # a symbol of its own: left, right, and the third on top
            wire(*((-6, 0, -2, 0), (6, 0, 2, 0), (0, -6, 0, -2))[i], t)
        elif i < left:
            y = 2 * i - (left - 1)
            wire(-6, y, -2, y, t)
        else:
            y = (right - 1) - 2 * (i - left)
            wire(6, y, 2, y, t)
    for i in range(board):
        x = 14 + 9 * i
        wire(x, 0, x, 2, "P%d" % (i + 1))
        add("TermG", "P%d" % (i + 1), x, 4, Num=i + 1, Z=50)
    for k, (ref, chain) in enumerate(parts):
        x, y = 14, 12 + 7 * k
        wire(x, y, x + 3, y, ref)
        x += 3
        for own, kind, v in chain:
            if kind == "FILE":
                add("Snp", own, x + 2, y, NumPorts=1, File="%s/em/%s" % (name, v), InterpDomain="RI")
                x = None
                break
            add({"R": "Resistor", "L": "Inductor", "C": "Capacitor"}[kind], own, x + 2, y, "R270", **{kind: scaled(v, {"R": "", "L": "H", "C": "F"}[kind]).replace(" ", "")})
            x += 4
            if own != chain[-1][0]:
                wire(x, y, x + 5, y)
                x += 5
        if x is not None:
            add("Ground", "GND_" + ref, x, y)
    y = max(12 + 7 * len(parts), left + 6)
    add("Meas", "MEAS1", 0, y, **{"S%d1_dB" % k: "dB(SP1.S(%d,1))" % k for k in range(1, board + 1)})
    notes = ["The copper from mom25d as one block, and the parts", "A part goes from its pin to ground, also one in series on the board", "The port of a part lies between its two pads, so ground is its second pad"]
    add("Var", "NOTES", 0, y + 4 + board, **{"note%d" % (i + 1): "0 ; " + t for i, t in enumerate(notes)})             # a sheet of circuitRF has no text of its own, but its equations can have a remark
    if not (root / ".cws").exists():
        _json(root / ".cws", {"FormatVersion": 2, "LibraryRefs": [], "KnownFiles": [], "DefaultTechRef": "tech/%s.ctech" % name})
    _json(root / "tech" / (name + ".ctech"), technology(name, NONE))
    _json(root / name / ".ccell", {"FormatVersion": 1, "Parameters": [], "PrimarySchematic": name + ".csch", "IsTestBench": True, "NumPorts": 0})
    file = root / name / "schematic" / (name + ".csch")
    _json(file, {"FormatVersion": 2, "GridSize": GRID, "GridSnap": True, "AuthorGridDivisor": 20, "CellName": name, "TechRef": "../../tech/%s.ctech" % name, "Components": comps, "Wires": wires, "NetLabels": labels,
                 "Analyses": [{"Type": "sp", "Name": "SP1", "Enabled": True, "Sweeps": [{"StartExpr": "%.12g" % (band[0] / 1e9), "StopExpr": "%.12g" % (band[1] / 1e9), "StartUnit": "GHz", "StopUnit": "GHz",
                                                                                       "Mode": "PointCount", "NumPoints": band[2], "Kind": "Linear"}]}]})
    return file


NOTE = "block.json"


def _copper(d, copper, ports, places):
    f, s = np.r_[0.0, copper.f], np.concatenate([at_dc(d)[None], copper.s])
    for folder in places:
        touchstone(folder / ("copper.s%dp" % len(ports)), f, s, ["The copper alone, from mom25d. Ports: " + ", ".join("%d = %s" % x for x in enumerate(ports, 1)),
                                                                 "The port of a part lies between its two pads: connect the part from the pin to ground",
                                                                 "0 Hz is not from the solver: copper without loss, from what touches what"])


def _ports(d):
    return [p["name"] for p in d.ports] + [e["ref"] for e in part_values.every(d.model)]


def renew(d, copper, folder):
    """The copper of a new run into the sheets that are there. They are somebody's work: nothing else is touched. Returns what to say."""
    try:
        was = json.loads((folder / NOTE).read_text(encoding="utf-8"))
        ports, places = was["ports"], [folder / p for p in was["copper"]]
    except (OSError, ValueError, KeyError, TypeError):
        return ["%s was not made by this program, and is left as it is. For new sheets give it another name" % folder]
    if ports != _ports(d):
        return ["%s is left as it is: its block has the ports %s, and the board now has %s. For new sheets give the folder another name, and run again with --sheet" % (folder, ", ".join(ports), ", ".join(_ports(d)))]
    gone = [p for p in places if not p.is_dir()]
    _copper(d, copper, ports, [p for p in places if p.is_dir()])
    now = {e["ref"]: part_values.words(e) for e in part_values.every(d.model)}
    other = ["%s %s, here %s" % (k, was["parts"].get(k), v) for k, v in now.items() if was["parts"].get(k) != v]
    return ["the copper in the sheets of %s is renewed, and nothing else" % folder] + ["they keep their own parts. When they were made: " + "; ".join(other)] * bool(other) + ["%s is gone, and was not made again" % p for p in gone]


def normal(d, name, folder, band):
    """The schematic of the board with circuit models for its lines, as `rfsolve convert` draws it, beside the block. Returns {program: file}, what to say."""
    from formats import drawings, kicad, recognized
    from formats.records import Refused
    files, told = {}, []
    try:
        sch, said = recognized.recognize(kicad.layout_of(d, name, (band[0] / 1e9, band[1] / 1e9)))
        for key, to in (("qucs", folder), ("circuitrf-sch", folder / "circuitrf")):
            files[key] = drawings.write(sch, key, to)[0][0]
        told = [m.text for m in said if m.level != "NOTE"]
        told += ["%s there has its value, %s, and not its file" % (e["ref"], part_values.words(dict(e, file=None))) if e.get("value") is not None else "%s has a file and no value, and is not in it" % e["ref"] for e in part_values.with_files(d.model)]
    except (Refused, SystemExit) as e:
        told = ["no schematic with circuit models: %s" % e]
    return files, told


def write(d, name, copper, folder):
    """New sheets. copper: a Network of copper.sNp. Returns {"qucs", "circuitrf": the block; "qucs normal", "circuitrf normal": with circuit models, if there is one}, [what to say]."""
    import os
    import tempfile
    from pathlib import Path
    plain = re.sub(r"\W", "_", name)
    plain = plain if re.match(r"[A-Za-z]", plain) else "b_" + plain
    name, ports = plain + "_block", _ports(d)
    chain, band = branches(d.model), (float(copper.f[0]), float(copper.f[-1]), len(copper.f))
    with tempfile.TemporaryDirectory(dir=folder.parent, prefix="block-") as t:          # all or nothing
        t = Path(t) / "new"
        em = t / "circuitrf" / name / "em"
        em.mkdir(parents=True)
        _copper(d, copper, ports, [t, em])
        for e in part_values.with_files(d.model):
            for to in (t, em):
                part_file(e, to / (re.sub(r"\W", "_", e["ref"]) + ".s1p"))
        qucs(t / (name + ".sch"), name, len(d.ports), chain, band)
        made = {"qucs": t / (name + ".sch"), "circuitrf": circuitrf(t / "circuitrf", name, len(d.ports), chain, band)}
        files, told = normal(d, plain, t, band)
        made.update({k.removesuffix("-sch") + " normal": f for k, f in files.items()})
        (t / NOTE).write_text(json.dumps(dict(ports=ports, parts={e["ref"]: part_values.words(e) for e in part_values.every(d.model)}, copper=[".", "circuitrf/%s/em" % name]), indent=1), encoding="utf-8")
        os.rename(t, folder)
    return {k: folder / f.relative_to(t) for k, f in made.items()}, told


def check(made, copper, d):
    """What both programs calculate from the block, against the sum that rfsolve makes itself: {program: largest |dS|, linear}. Programs that are not here are left out."""
    import check_genesys
    want, out = part_values.join(copper.s, [part_values.reflection(e, copper.f) for e in part_values.every(d.model)]), {}
    for key, run in (("qucs", check_genesys.qucs), ("circuitrf", check_genesys.circuitrf)):
        got = run(made[key], len(d.ports)) if shutil.which({"qucs": "qucsator_rf"}.get(key, key)) else None
        if got and np.shape(got["s"]) == want.shape:
            out[key] = float(np.abs(got["s"] - want).max())
    return out


def after_run(d, out, name, wanted, say=print):
    """After a run with mom25d. wanted: --sheet. Sheets that are there get the new copper also without it."""
    import skrf
    folder, file = out / "block", next(out.glob("copper.s*p"), None)
    if not file or not wanted and not (folder / NOTE).exists():
        if wanted:
            say("NOTE: --sheet shows how the parts are connected to the solved copper, so it needs a board with parts, solved with mom25d. No sheet was made.")
        return
    copper = skrf.Network(str(file))
    if folder.exists():
        return [say("Block sheets: " + t) for t in renew(d, copper, folder)]
    made, told = write(d, name, copper, folder)
    say("Block sheets: the solved copper as one block with its parts, for Qucs-S: %s\n  for circuitRF, open this folder as a workspace: %s" % (made["qucs"], folder / "circuitrf"))
    if "circuitrf normal" in made:
        say("  beside them the board with circuit models for its lines, to compare: %s and the cell %s" % (made["qucs normal"].name, made["circuitrf normal"].stem))
    for t in told:
        say("  NOTE: " + t)
    for k, v in check(made, copper, d).items():
        say("  %s calculates the block sheet as rfsolve does: largest |dS| %.1e (linear, no unit)%s" % ({"qucs": "Qucs", "circuitrf": "circuitRF"}[k], v, "" if v < 2e-3 else ". THAT IS TOO MUCH: do not use this sheet"))
