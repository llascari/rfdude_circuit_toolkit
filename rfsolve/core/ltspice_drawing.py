"""An LTspice schematic that rfsolve wrote (`write_ltspice`), read again as a `Schematic`, to check it and to draw it. Those of others: `read_ltspice`."""
import re
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

import devices
from formats.records import Board, Element, Schematic
from formulas import number
from schematic import EARTH
from wiring import Wiring, unused
from write_ltspice import FIELD, GRID, KIND, NATIVE, PLAIN, SCALE, SYMBOLS, turned

NATIVES = {v[0]: k for k, v in NATIVE.items()}
KINDS = {"rf_corner": "MBN", **{v: k for k, v in KIND.items()}, "rf_ideal": "TLP"}
SI = {"g": 1e9, "meg": 1e6, "k": 1e3, "m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15, "": 1.0}
SIZE = {"MLI": "W L", "MTAPER": "W1 W2 LEN", "MCP": "W L S", "MTE": "W1 W2 WS", "MBN": "W", "MST": "W1 W2", "MCR": "W1 W2", "MVH": "D", "MEN": "W1"}


def plain(text):
    """A value as a formula in SI units: 0.6m is 0.0006."""
    text = text.strip().strip("{}")
    m = re.fullmatch(r"([-+]?[\d.]+(?:e[-+]?\d+)?)(g|meg|k|m|u|n|p|f|)", text, re.I)
    return "%.12g" % (float(m[1]) * SI[m[2].lower()]) if m else text


def pairs(text):
    return {m[1]: m[2] for m in re.finditer(r"(\w+)=(\{[^}]*\}|[^\s)]+)", text)}


def pins_of(file):
    """([places in steps], [names]) of an .asy file."""
    t = file.read_text(encoding="utf-8")
    found = re.findall(r"PIN (-?\d+) (-?\d+) .*\nPINATTR PinName (.*)\nPINATTR SpiceOrder (\d+)", t)
    found.sort(key=lambda m: int(m[3]))
    return [(int(x) / GRID, int(y) / GRID) for x, y, _, _ in found], ["" if n[0] == "?" else unquote(n) for _, _, n, _ in found]


def read(path):
    path = Path(path)
    if not re.search(rb"SYMATTR InstName Vport\d+\r?\n(?:SYMATTR .*\n)*?SYMATTR Value AC \{2\*\(drive==", path.read_bytes()):
        import read_ltspice
        return read_ltspice.read(path)
    wires, labels, found, directives = [], [], [], []
    for line in path.read_text(encoding="ascii").splitlines():
        w = line.split(" ")
        if w[0] == "WIRE":
            wires.append(((int(w[1]) / GRID, int(w[2]) / GRID), (int(w[3]) / GRID, int(w[4]) / GRID)))
        elif w[0] == "FLAG":
            labels.append(((int(w[1]) / GRID, int(w[2]) / GRID), w[3]))
        elif w[0] == "SYMBOL":
            found.append((w[1], (int(w[2]) / GRID, int(w[3]) / GRID), int(w[4][1:]) // 90, w[4][0] == "M", {}))
        elif w[0] == "SYMATTR":
            found[-1][4][w[1]] = line.split(" ", 2)[2]
        elif w[0] == "TEXT" and w[5].startswith("!"):
            directives += line.split("!", 1)[1].split("\\n")
    says = {k.lower(): plain(v) for t in directives if t.startswith(".param") for k, v in pairs(t).items()}
    values = {}
    for _ in says:
        values.update({k: number(t, values) for k, t in says.items() if number(t, values) is not None})
    models = {m[1]: pairs(m[2]) for t in directives for m in [re.match(r"\.model (\w+) \w+\((.*)\)", t)] if m}
    num = lambda t: number(plain(t), values)
    places = []
    for name, at, turns, mirror, _ in found:
        own, o = (NATIVE[NATIVES[name]][1:3]) if name in NATIVES else (SYMBOLS[name][0] if name in SYMBOLS else pins_of(path.with_name(name + ".asy"))[0], (0, 0))
        o = turned(o, turns, mirror)
        middle = (at[0] - o[0], at[1] - o[1])
        places.append((middle, [(middle[0] + a, middle[1] + b) for a, b in (turned(q, turns, mirror) for q in own)]))
    net = Wiring(wires, labels, [q for _, p in places for q in p])
    earth = {net.root(p) for p, n in labels if n == "0"}
    label = {net.root(p): n for p, n in labels if n != "0"}
    seen, free = {}, unused(label.values())
    on = lambda p: EARTH if net.root(p) in earth else label.get(net.root(p)) or free % seen.setdefault(net.root(p), len(seen) + 1)
    there = lambda p: (p[0] * GRID / SCALE, p[1] * GRID / SCALE)
    parts = []
    for (name, _, turns, mirror, a), (at, pins) in zip(found, places):
        ref, nets, own, deg = a["InstName"], [on(p) for p in pins], [there(p) for p in pins], 90 * turns
        line = {k: plain(v) for k, v in pairs(" ".join(a.get(k, "") for k in ("SpiceLine", "SpiceLine2"))).items()}
        if re.fullmatch(r"Vport\d+", ref) and "drive==" in a["Value"]:
            parts.append(Element(ref, "PORT", nets[:1], 180, own[0], own[:1], {}, num(line["Rser"]), int(ref[5:])))
        elif name.startswith(PLAIN):
            model, *more = a["Description"].split("; ")
            parts.append(Element(ref, "BOX", nets, 0, there(at), own, {}, model=(unquote(model), {unquote(k): unquote(v) for k, _, v in (x.partition("=") for x in more)}, pins_of(path.with_name(name + ".asy"))[1])))
        elif name in ("res", "ind", "cap"):
            k = NATIVES[name]
            v = num(a["Value"])
            parts.append(Element(ref, k, nets, (deg + 90) % 360, there(at), own, {}, v if k == "R" else 0.0, 0, (plain(a["Value"]), v)))
        elif name in NATIVES or name in ("rf_transformer", "rf_ammeter"):
            k = NATIVES.get(name) or KINDS[name]
            given = {"V": a["Value"]} if k == "VSRC" else {"I": a["Value"]} if k == "ISRC" else {"N": line["N"]} if k == "TR" else {} if k == "AMP" else {**models[a["Value"]], **(pairs(a["Value2"]) if k == "NMOS" else {"Area": a["Value2"]} if "Value2" in a else {})}
            device = {**{x: ("%g" % u, u) for x, u in devices.USUAL[k].items()}, **{x: (plain(v), num(v)) for x, v in given.items()}}
            parts.append(Element(ref, k, nets, 0, there(at), own, {}, model=(k, {}, []), device=device))
        elif name in ("rf_ideal", "rf_ideal_coupled"):
            line = line if "ZE" in line else {"Z": line["Z"], "L": line["L"], "K": "1"}
            parts.append(Element(ref, KINDS[name], nets, deg, there(at), own, {}, line={k: (v, num(v)) for k, v in line.items()}))
        else:
            kind = KINDS[name]
            sizes = {k: (ref, k, line[f], 1e3 * num(line[f])) for k in SIZE[kind].split() for f in ["W" if kind == "MEN" else FIELD.get(k, k)]}
            parts.append(Element(ref, kind, nets, deg, there(at), own, sizes, square=name == "rf_corner"))
    for i, (p, n) in enumerate(labels):
        if n == "0":
            parts.append(Element("GND%d" % (i + 1), "GND", [EARTH], 0, there(p), [there(p)], {}))
    v = lambda k: values["board_" + k]
    board = Board("board", [(1e3 * v("h"), v("er"), v("tand"))], 1e3 * v("t"), 1e3 * v("rough")) if "board_h" in values else None
    band = next((tuple(num(x) / 1e9 for x in t.split()[3:5]) for t in directives if t.startswith(".ac")), None)
    count = Counter(n for p in parts for n in p.nets)
    return Schematic(path.stem, parts, [([there(a), there(b)], next((t for p, t in labels if p == a and t != "0"), "")) for a, b in wires], count, {k: (says[k], x) for k, x in values.items() if not k.startswith("board_") and k != "drive"}, board, band, [], "LTspice")


def expected(sch):
    """{name in LTspice: its nets}, in the order of its netlist."""
    order = lambda p: tuple(n for _, n in sorted(zip(NATIVE[p.kind][3], p.nets))) if p.kind in NATIVE else tuple(p.nets)
    return {p.name: order(p) for p in sch.parts if p.kind not in ("GND", "MEN")}
