"""A schematic for LTspice, drawn as in the source: same places, same wires, same formulas.

LTspice has no microstrip parts. Ours are symbols with subcircuits from `rfsolve/ltspice/rf_microstrip.lib`, which goes beside the schematic; it says what
it leaves out. R, L, C, diodes, transistors and sources are those of LTspice.
`python3 write_ltspice.py` writes the symbols into rfsolve/ltspice.
"""
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import quote

HOME = Path(__file__).resolve().parent.parent / "ltspice"
SCALE, GRID = 0.384, 16
MIL = "rf_microstrip.lib"
# ---- our symbols: pins from the middle in steps of the grid, in the order of Genesys and of the subcircuit; what is drawn, in units of LTspice; what it is
STRIP = [(-32, -10, 32, -10), (32, -10, 32, 10), (32, 10, -32, 10), (-32, 10, -32, -10)]
ENDS = [(-48, 0, -32, 0), (32, 0, 48, 0)]
PAIR = [(-3, -2), (-3, 2), (3, 2), (3, -2)]
TWO = [tuple(v + (y if i % 2 else 0) for i, v in enumerate(l)) for y in (-14, 14) for l in ((-32, -8, 32, -8), (32, -8, 32, 8), (32, 8, -32, 8), (-32, 8, -32, -8))] + [
    l for y in (-1, 1) for l in ((-48, 32 * y, -32, 14 * y), (48, 32 * y, 32, 14 * y))]
DASH = [(-24, y, -8, y) for y in (0,)] + [(8, y, 24, y) for y in (0,)]
SYMBOLS = {
    "rf_line": ([(-3, 0), (3, 0)], STRIP + ENDS, "Microstrip line: width W, length L"),
    "rf_taper": ([(-3, 0), (3, 0)], [(-32, -6, 32, -16), (32, -16, 32, 16), (32, 16, -32, 6), (-32, 6, -32, -6)] + ENDS, "Microstrip taper from W1 to W2, length L"),
    "rf_coupled": (PAIR, TWO, "Two coupled microstrip lines: width W, gap S, length L"),
    "rf_tee": ([(-3, 0), (3, 0), (0, 3)], [(-32, -10, 32, -10), (32, -10, 32, 10), (32, 10, 10, 10), (10, 10, 10, 32), (10, 32, -10, 32), (-10, 32, -10, 10), (-10, 10, -32, 10), (-32, 10, -32, -10), (0, 32, 0, 48)] + ENDS,
               "Microstrip tee: W1 and W2 of the through line, W3 of the branch"),
    "rf_cross": ([(-3, 0), (3, 0), (0, -3), (0, 3)], [l for s in (-1, 1) for l in ((-32, 10 * s, -10, 10 * s), (-10, 10 * s, -10, 32 * s), (-10, 32 * s, 10, 32 * s), (10, 32 * s, 10, 10 * s), (10, 10 * s, 32, 10 * s), (0, 32 * s, 0, 48 * s))]
                 + [(-32, -10, -32, 10), (32, -10, 32, 10)] + ENDS, "Microstrip cross: W1 of the pins 1 and 2, W2 of 3 and 4"),
    "rf_bend": ([(-3, 0), (0, 3)], [(-32, -10, -6, -10), (-6, -10, 10, 6), (10, 6, 10, 32), (10, 32, -10, 32), (-10, 32, -10, 10), (-10, 10, -32, 10), (-32, 10, -32, -10), (-48, 0, -32, 0), (0, 32, 0, 48)], "Microstrip bend with a cut corner"),
    "rf_corner": ([(-3, 0), (0, 3)], [(-32, -10, 10, -10), (10, -10, 10, 32), (10, 32, -10, 32), (-10, 32, -10, 10), (-10, 10, -32, 10), (-32, 10, -32, -10), (-48, 0, -32, 0), (0, 32, 0, 48)], "Microstrip bend with a square corner"),
    "rf_step": ([(-3, 0), (3, 0)], [(-32, -6, 0, -6), (0, -6, 0, -16), (0, -16, 32, -16), (32, -16, 32, 16), (32, 16, 0, 16), (0, 16, 0, 6), (0, 6, -32, 6), (-32, 6, -32, -6)] + ENDS, "Step in the width of a microstrip line"),
    "rf_open": ([(-2, 0)], [(-32, 0, -16, 0), (-16, -10, 0, -10), (0, -10, 0, 10), (0, 10, -16, 10), (-16, 10, -16, -10)], "Open end of a microstrip line"),
    "rf_via": ([(-2, 0)], [(-32, 0, -10, 0), (-10, -10, 10, -10), (10, -10, 10, 10), (10, 10, -10, 10), (-10, 10, -10, -10), (0, 10, 0, 20), (-10, 20, 10, 20), (-6, 24, 6, 24), (-2, 28, 2, 28)], "Via to ground: diameter D"),
    "rf_ideal": ([(-3, 0), (3, 0)], STRIP + ENDS + DASH, "Ideal line without loss: impedance Z, length L, effective permittivity K"),
    "rf_ideal_coupled": (PAIR, TWO, "Two ideal coupled lines: ZE and ZO, length L, effective permittivities KE and KO"),
    "rf_transformer": ([(-2, -3), (2, -3), (-2, 3), (2, 3)], [l for s in (-1, 1) for l in ((32 * s, -48, 8 * s, -48), (32 * s, 48, 8 * s, 48), *(v for y in (-48, -16, 16) for v in ((8 * s, y, 20 * s, y + 8), (20 * s, y + 8, 20 * s, y + 24), (20 * s, y + 24, 8 * s, y + 32))))]
                       + [(-2, -48, -2, 48), (2, -48, 2, 48)], "Ideal transformer, N to 1"),
    "rf_ammeter": ([(0, -2), (0, 2)], [(0, -32, 0, -16), (0, 16, 0, 32), (-16, -16, 16, -16), (16, -16, 16, 16), (16, 16, -16, 16), (-16, 16, -16, -16), (0, -10, 0, 10), (0, 10, -5, 2), (0, 10, 5, 2)], "Ammeter: a source of 0 V")}
KIND = {"MLI": "rf_line", "MTAPER": "rf_taper", "MCP": "rf_coupled", "MTE": "rf_tee", "MCR": "rf_cross", "MBN": "rf_bend", "MST": "rf_step", "MEN": "rf_open", "MVH": "rf_via", "TLE": "rf_ideal", "TLP": "rf_ideal", "CPL": "rf_ideal_coupled",
        "TR": "rf_transformer", "AMP": "rf_ammeter"}
FIELD = {"LEN": "L", "WS": "W3"}
# ---- symbols of LTspice: pins from the middle, where the origin of the symbol is from there, the order of the pins here in its netlist
NATIVE = {"R": ("res", [(0, -2), (0, 3)], (-1, -3), (1, 2)), "L": ("ind", [(0, -2), (0, 3)], (-1, -3), (1, 2)), "C": ("cap", [(0, -2), (0, 2)], (-1, -2), (1, 2)), "D": ("diode", [(0, -2), (0, 2)], (-1, -2), (1, 2)),
          "VSRC": ("voltage", [(0, -2), (0, 3)], (0, -3), (1, 2)), "ISRC": ("current", [(0, -2), (0, 3)], (0, -2), (1, 2)),
          **{k: (k.lower(), [(-2, 0), (2, -3), (2, 3)], (-2, -3), (2, 1, 3)) for k in ("NPN", "PNP")},
          "NJF": ("njf", [(-1, 1), (2, -3), (2, 3)], (-1, -3), (2, 1, 3)), "NMOS": ("nmos4", [(-1, 2), (2, -3), (2, 3), (2, 0)], (-1, -3), (2, 1, 3, 4))}
LETTER = {"R": "R", "L": "L", "C": "C", "D": "D", "VSRC": "V", "AMP": "V", "ISRC": "I", "NPN": "Q", "PNP": "Q", "NJF": "J", "NMOS": "M"}      # every other part is a subcircuit, X
TAKEN = {"drive", "time", "temp", "tnom", "pi", "e", "k", "q", "i", "j", "boltz", "planck", "echarge", "kelvin", "true", "false", "freq", "frequency", "gmin", "inf", "mc", "flat", "gauss", "max", "min", "if", "limit", "table", "log", "exp", "int", "c", "x",
         "z", "r", "g", "t", "u", "a", "d", "n", "o", "w", "l", "s", "h", "f", "m", "p", "v", "y", "b"}       # also single letters: subcircuits have parameters with such names
BOARD = "board_"
PLAIN = "Placeholder_"


def labels(pins, turns, mirror, shown, origin=(0, 0), half=1):
    """Where the texts of a part stand: level, and where it has no pin. `shown`: the numbers of the texts at LTspice, the name first."""
    at = [turned(q, turns, mirror) for q in pins]
    far = max(2, max(abs(v) for q in at for v in q))
    side = lambda i, s: all(q[i] * s < 2 or abs(q[1 - i]) > 2 for q in at)   # no pin there
    n, step, out = len(shown), 22, []
    if side(0, 1) or side(0, -1) or not (side(1, 1) or side(1, -1)):
        s = 1 if side(0, 1) or not side(0, -1) else -1
        corner = not (side(0, 1) or side(0, -1))                            # pins on all sides: beside the upper one
        spots = [(s * 16 * (1 + half * (not corner)), (i - (n - 1) / 2) * step - 16 * 3 * corner, "Left" if s > 0 else "Right") for i in range(n)]
    elif side(1, 1) and side(1, -1):
        low = 16 * max(abs(q[1]) for q in at) + 14
        spots = [(0, -max(low, 32), "Middle")] + [(0, max(low, 32) + i * step, "Middle") for i in range(n - 1)]
    else:
        s = -1 if side(1, -1) else 1
        spots = [(0, s * 32 + (i - (n - 1) * (s < 0)) * step, "Middle") for i in range(n)]
    for k, (x, y, just) in zip(shown, spots):
        x = -x if mirror else x
        for _ in range(turns % 4):
            x, y = y, -x                                                    # back into the part's own directions
        flip = (turns % 4 in (2, 3)) != mirror
        if just == "Middle":
            just = "Center"
        elif flip:
            just = {"Left": "Right", "Right": "Left"}[just]
        out.append("WINDOW %d %d %d %s%s 1" % (k, round(x - 16 * origin[0]), round(y - 16 * origin[1]), "V" * (turns % 2), just))
    return "\n".join(out)


def turned(p, turns, mirror=False):
    """Where a pin is, from the middle: LTspice turns with the clock, then mirrors left to right. y down."""
    x, y = p
    for _ in range(turns % 4):
        x, y = -y, x
    return (-x if mirror else x), y


def symbol(name, pins, lines, says, model="", names=(), box=False):
    """The text of an .asy file."""
    low = min([y for *_, y in lines] + [16 * y for _, y in pins] + [0])
    high = max([y for *_, y in lines] + [16 * y for _, y in pins] + [0])
    o = ["Version 4", "SymbolType %s" % ("BLOCK" if box else "CELL")] + ["LINE Normal %d %d %d %d%s" % (*l, " 1" * box) for l in lines]
    beside = name in ("rf_ammeter", "rf_tee", "rf_cross", "rf_bend", "rf_corner")                    # text goes where no pin is
    o += ["WINDOW 0 24 %d Left 2" % (-28 if name != "rf_ammeter" else -8), "WINDOW 39 24 28 Left 2"] if beside else ["WINDOW 0 0 %d Bottom 2" % (low - 8), "WINDOW %d 0 %d Top 2" % (3 if box else 39, high + 8)]
    o += ["SYMATTR Value %s" % (model or ("0" if name == "rf_ammeter" else name)), "SYMATTR Prefix %s" % ("V" if name == "rf_ammeter" else "X"), "SYMATTR Description %s" % says]
    for i, (x, y) in enumerate(pins):
        o += ["PIN %d %d NONE 0" % (16 * x, 16 * y), "PINATTR PinName %s" % (names[i] if names and names[i] else "?%d" % (i + 1) if names else i + 1), "PINATTR SpiceOrder %d" % (i + 1)]
    return "\n".join(o) + "\n"


def write(sch, path):
    """Write the schematic, its symbols and the library beside it. Returns (notes, {name in LTspice: its nets in the order of LTspice})."""
    import devices
    from formulas import number
    from schematic import NONE, Boxes, Drawing, Values, box_shape, in_air, one_dielectric
    from write_qucs import one_name
    board, more = one_dielectric(sch.board or NONE, "LTspice")
    d, val, out, expect = Drawing(sch, SCALE, GRID), Values(sch.formulas, TAKEN, "%.6gm"), [], {}       # m is milli there
    d.notes += more
    boxes, told, remarks, models, used, flags, ports, driven, spot = Boxes(), [], [], [], set(), [], {}, [], {}
    ascii_ = lambda t: str(t).replace("µ", "u").replace("Ω", "ohm").encode("ascii", "replace").decode()
    clean = lambda n: re.sub(r"\W", "_", n, flags=re.ASCII)
    braces = lambda x: x if re.fullmatch(r"[-+]?[\d.]+(e[-+]?\d+)?[a-z]*", x, re.I) and x[0] not in "eE" else "{%s}" % x.replace("^", "**")

    def place(name, ref, at, turns, mirror, attributes, windows=""):
        out.append("\n".join(["SYMBOL %s %d %d %s%d" % (name, at[0] * GRID, at[1] * GRID, "M" if mirror else "R", 90 * (turns % 4))] + ([windows] if windows else []) + ["SYMATTR InstName " + ref] + ["SYMATTR %s %s" % (k, ascii_(v)) for k, v in attributes if v]))

    def own(p, kind, says, extra=()):
        """A part of ours: its values are parameters of the subcircuit."""
        used.add(kind)
        ref = clean(p.name) if not extra else extra[0]
        turns, words = (p.deg if not extra else extra[2]) // 90, ["%s=%s" % (k, braces(v)) for k, v in says.items()]
        half = len(words) if len(words) < 3 else (len(words) + 1) // 2
        lines = [" ".join(w) for w in (words[:half], words[half:]) if w]
        place(kind, ref, p.at if not extra else extra[1], turns, False, list(zip(("SpiceLine", "SpiceLine2"), lines)), labels(SYMBOLS[kind][0], turns, False, (0, 39, 40)[:1 + len(lines)], half=2 if kind == "rf_coupled" or kind == "rf_ideal_coupled" else 1))
        return ref

    for p in d.parts:
        if p.kind == "PORT":
            at, end = p.at, {0: (5, 0), 90: (0, 5), 180: (-5, 0), 270: (0, -5)}[p.deg]
            end = (at[0] + end[0], at[1] + end[1])
            d.wire(at, end)
            if p.deg == 270:                                            # a line goes down from here: the source stands beside it
                d.wire(end, (end[0] + 5, end[1]))
                end = (end[0] + 5, end[1])
            place("voltage", "Vport%d" % p.num, (end[0], end[1] - 1), 0, False, [("Value", "AC {2*(drive==%d)}" % p.num), ("SpiceLine", "Rser=%.9g" % p.ohm)])
            flags.append((end[0], end[1] + 5, "0"))
            d.held.add(end)
            ports[p.num] = (end, p.ohm)
            spot[p.num] = at
            expect["Vport%d" % p.num] = (p.nets[0],)
            continue
        if p.kind == "GND":
            flags.append((*p.at, "0"))
            continue
        ref = clean(p.name)
        if p.kind == "BOX":
            pins = [(x - p.at[0], y - p.at[1]) for x, y in p.pins]
            name = boxes.name(p, val)
            says = [quote(p.model[0], safe=" ")] + ["%s=%s" % (quote(k, safe=" "), quote(t, safe=" */+-()")) for k, t in p.model[1].items()]
            place(name, ref, p.at, 0, False, [("Description", "; ".join(says))])
            d.join(p, pins)
            expect[ref] = tuple(p.nets)
            told.append("%s = %s" % (p.name, ", ".join([p.model[0]] + ["%s=%s" % x for x in p.model[1].items()])))
            continue
        if p.kind in NATIVE:
            name, pins, origin, order = NATIVE[p.kind]
            if p.kind in "RLC":
                turns, mirror = (p.deg // 90 + 3) % 4, False                # it stands, and lies here with its first pin at the left
                d.join(p, [turned(q, 3) for q in pins])
                x = val.lumped(p.name, p.value, "%.9g")
                attributes = [("Value", braces(x))] + [("SpiceLine", "Rser=100u")] * (p.kind == "L")     # else LTspice gives it 1 milliohm; with 0 it refuses two of them side by side
                windows = labels(pins, turns, mirror, (0, 3), origin)
            else:
                (turns, mirror), _ = d.settle(p, pins, turned)
                windows = ""
                x = {k: braces(val.lumped("%s_%s" % (p.name, k), v, "%.9g")) for k, v in p.device.items()}
                if p.kind in ("VSRC", "ISRC"):
                    attributes = [("Value", x["V" if p.kind == "VSRC" else "I"])]
                else:
                    said = [k for k, (_, v) in p.device.items() if k not in ("Area", "Temp", *(devices.SIZE if p.kind == "NMOS" else ())) and (k in ("Is", "Tnom", "Tox") or v != devices.USUAL[p.kind][k])]
                    models.append(".model %s_model %s(%s)" % (ref, p.kind, " ".join("%s=%s" % (k, x[k]) for k in said)))
                    attributes = [("Value", ref + "_model"), ("Value2", " ".join("%s=%s" % (k, x[k]) for k in devices.SIZE if k in "WL" or p.device[k][1]) if p.kind == "NMOS" else "" if p.device["Area"][1] == 1 else x["Area"])]
                    more, said = devices.remarks(p, devices.lost(p, [k for k in p.device if k != "Temp"]))
                    remarks += more
                    d.notes += said
            o = turned(origin, turns, mirror)
            place(name, ref, (p.at[0] + o[0], p.at[1] + o[1]), turns, mirror, attributes, windows)
            expect[ref] = tuple(n for _, n in sorted(zip(order, p.nets)))
            continue
        kind = "rf_corner" if p.square else KIND[p.kind]
        pins = SYMBOLS[kind][0]
        if p.kind in ("TR", "AMP"):
            (turns, mirror), _ = d.settle(p, pins, turned)
            used.add(kind)
            said = [("SpiceLine", "N=" + braces(val.lumped(p.name + "_N", p.device["N"], "%.9g")))] if p.kind == "TR" else []
            place(kind, ref, p.at, turns, mirror, said, labels(pins, turns, mirror, (0, 39)[:1 + len(said)], half=2))
        else:
            if p.kind == "CPL":
                says = {k: val.lumped("%s_%s" % (p.name, k), p.line[k], "%.9g") for k in ("ZE", "ZO", "L", "KE", "KO")}
            elif p.kind in ("TLE", "TLP"):
                says = {"Z": val.lumped(p.name + "_Z", p.line["Z"], "%.9g"), "L": val.lumped(p.name + "_L", in_air(p.line), "%.9g")}       # one part, with a length in air
            else:
                says = {FIELD.get(k, k): val.get(*x) for k, x in p.sizes.items()}
                if p.kind == "MEN":
                    says = {"W": next(iter(says.values()))}
            own(p, kind, says)
            d.join(p, pins)
        if p.kind != "MEN":
            expect[ref] = tuple(p.nets)
        for i, a, to in d.open_ends(p):
            o = {0: (2, 0), 90: (0, 2), 180: (-2, 0), 270: (0, -2)}[to]
            own(p, "rf_open", {"W": says["W"]}, ("%s_open%d" % (ref, i), (a[0] + o[0], a[1] + o[1]), to))

    named = one_name({tuple((x, y) for x, y in w): t for w, t in d.cut().items()})
    from wiring import Wiring
    net = Wiring(list(named), [(w[0], t) for w, t in named.items() if t])
    called, taken = {net.root(w[0]): t for w, t in named.items() if t}, {t.lower() for t in named.values() if t}
    earth = {net.root(f[:2]) for f in flags}
    for n, (at, _) in sorted(ports.items()):
        name = "p%d" % n
        while name in taken:
            name += "_"
        if net.root(at) not in called and net.root(at) not in earth:
            flags.append((*spot[n], name))
            called[net.root(at)] = name
        driven.append(called.get(net.root(at), "0"))
    flags += [(*w[0], t) for w, t in named.items() if t and net.root(w[0]) not in earth]

    ends = [q for w in named for q in w] or [(0, 0)]
    x0, x1, y0, y1 = min(x for x, _ in ends), max(x for x, _ in ends), min(y for _, y in ends), max(y for _, y in ends) + 9
    texts = []
    note = lambda t, x, y, size=2, mark=";": texts.append("TEXT %d %d Left %d %s%s" % (x * GRID, y * GRID, size, mark, ascii_(t).replace("\n", "\\n")))
    note("%s, from %s" % (path.stem, sch.origin), x0, y0 - 14, 4)
    lo, hi = sch.band
    lines = [".ac lin 401 %.6gg %.6gg" % (lo, hi), ".param drive=1", ".options gshunt=1e-11"]       # the last: a node between capacitors has a voltage too
    if any(k not in ("rf_ammeter",) for k in used):
        lines.append(".lib " + MIL)
    if any(k.startswith("rf_") and k not in ("rf_ideal", "rf_ideal_coupled", "rf_transformer", "rf_ammeter") for k in used):
        height, er, tand = board.under[0]
        sub = lambda k, plain, same: (lambda t, v: val.text(t) if t and v is not None and abs(v - same) <= 1e-5 * abs(same) else None)(str(board.formulas.get(k) or ""), number(str(board.formulas.get(k) or ""), val.values)) or plain
        lines.append(".param " + " ".join(BOARD + "%s=%s" % (k, braces(v)) for k, v in (("er", sub("Er", "%.6g" % er, er)), ("h", val.get("board", "h", str(board.formulas.get("Height") or ""), height)), ("t", val.get("board", "t", str(board.formulas.get("Thick") or ""), max(board.copper, 1e-4))),
                                                                                    ("tand", sub("Tand", "%.6g" % tand, tand)), ("rough", val.get("board", "rough", str(board.formulas.get("Sr") or ""), board.rough)))) + " %sf0=%.6gg" % (BOARD, (lo + hi) / 2))
        d.notes.append("LTspice has no microstrip lines. The parts in %s have the speed and loss of %.4g GHz at all frequencies; board_f0 on the sheet changes that" % (MIL, (lo + hi) / 2))
    if val.used:
        lines += [".param %s=%s" % (val.name(k), braces(t)) for k, t in val.used.items()]
    for i, t in enumerate(lines + models):
        note(t, x0, y1 + 2 * i, mark="!")
    y1 += 2 * len(lines + models) + 2
    n = len(ports)
    trace = ["V(%s)%s" % (v, "-1" if i == 0 else "" if len({o for _, o in ports.values()}) == 1 else "*%.6g" % (ports[1][1] / ports[i + 1][1]) ** 0.5) for i, v in enumerate(driven)]
    note("S-parameters: port `drive` sends a wave of 1 V. Plot %s.\nFor all ports: .step param drive 1 %d 1" % (", ".join("S%d1 = %s" % (i + 1, t) for i, t in enumerate(trace)), n), x0, y1)
    if told:
        note("Placeholders: the pins and nets of the source, without a model. Every simulation stops at them.\n" + "\n".join(devices.sheet(told)), x0, y1 + 5)
        y1 += 5 + 2 * len(devices.sheet(told))
    more, said = devices.of_ports(d.parts)
    remarks += more
    d.notes += said
    if remarks:
        note("\n".join(devices.sheet(remarks)), x0, y1 + 5)
    for t, a in d.missing:
        note(t, *a)
    wires = ["WIRE %d %d %d %d" % tuple(GRID * v for q in w for v in q) for w in named]
    body = ["Version 4", "SHEET 1 %d %d" % (max(880, (x1 - x0 + 40) * GRID), max(680, (y1 - y0 + 40) * GRID))] + wires + ["FLAG %d %d %s" % (x * GRID, y * GRID, t) for x, y, t in dict.fromkeys(flags)] + out + texts
    path.write_text("\n".join(body) + "\n", encoding="ascii")
    path.with_suffix(".plt").write_text(plot(trace, lo, hi), encoding="ascii")
    for k in used:
        (path.parent / (k + ".asy")).write_text(symbol(k, *SYMBOLS[k]), encoding="utf-8")
    if used - {"rf_ammeter"}:
        shutil.copy(HOME / MIL, path.parent / MIL)
    for (model, says, names, pins), name in boxes.items():
        w, h, lead = box_shape(pins)
        w, h = 16 * w, 16 * h
        shapes = [(-w, -h, w, -h), (w, -h, w, h), (w, h, -w, h), (-w, h, -w, -h)] + [tuple(16 * v for q in ab for v in q) for ab in lead if ab[0] != ab[1]]
        (path.parent / (name + ".asy")).write_text(symbol(name, pins, shapes, "Placeholder for %s: its pins, no model" % quote(model, safe=" "), name + "_without_a_model", [quote(x) for x in names], True), encoding="ascii")
    return list(dict.fromkeys(d.notes + val.notes)), expect


def plot(traces, lo, hi):
    """The settings of the plot that opens with the first run: |S| in dB of the driven port."""
    return "[AC Analysis]\n{\n   Npanes: 1\n   {\n      traces: %d %s\n      X: ('G',1,%g,%g,%g)\n      Y[0]: (' ',0,0.001,5,1.77827941)\n      Y[1]: ('K',0,-1000,100,1000)\n      Log: 0 2 0\n      GridStyle: 1\n      PltMag: 1\n   }\n}\n" % (
        len(traces), " ".join('{%d,0,"%s"}' % (524290 + i, t) for i, t in enumerate(traces)), lo * 1e9, (hi - lo) * 1e8, hi * 1e9)


def connections(text):
    """{part: its nets} of a netlist of LTspice. A part whose name does not begin with the letter of its kind has that letter and a sign before it."""
    got = {}
    for line in re.sub(r"\n\+", " ", text.replace("\r", "")).splitlines():
        m = re.match(r"([A-Za-z])(\S*)((?: \S+)+)", line)
        if m and not line.startswith((".", "*")):
            name = (m[1] + m[2]).split("§")[-1]
            words = m[3].split()
            got[name] = [w for w in words[:max(1, len(words))]]
    return got


def named(got, expect):
    """LTspice XVII puts the letter of the kind straight before a name that starts with another one, XT1; newer ones write X§T1. Only a name that is expected and not there gets its own one back."""
    return {k[1:] if k not in expect and k[1:] in expect and k[1:] not in got else k: v for k, v in got.items()}


def compare(path, expect):
    """Notes on connections that differ from the netlist that LTspice makes; None if there is no LTspice."""
    import ltspice
    from schematic import same_nets
    if not ltspice.program():
        return None
    with tempfile.TemporaryDirectory() as t:
        for f in (path, *path.parent.glob("*.asy")):
            shutil.copy(f, t)
        try:
            text = ltspice.netlist(Path(t) / path.name)
        except subprocess.TimeoutExpired:
            return ["LTspice gave no answer in %d s" % ltspice.LIMIT]
    return same_nets(expect, named(connections(text), expect), "LTspice", "0") if text else ["LTspice could not read the schematic"]


if __name__ == "__main__":
    for k in SYMBOLS:
        (HOME / (k + ".asy")).write_text(symbol(k, *SYMBOLS[k]), encoding="utf-8")
