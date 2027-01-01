"""A KiCad schematic that rfsolve wrote (`write_kicad`), read again as a `Schematic`, to check it and to draw it. Only those symbols are known, so it is no way in
for other schematics: KiCad has no symbols of its own for microstrip lines."""
import re
from collections import Counter
from pathlib import Path

import devices
from formats.records import Element, Schematic
from formulas import number, si
from schematic import EARTH, IDEAL, turn
from wiring import Wiring, unused
from write_kicad import BOXES, FIELD, KIND, LIB, MM, SCALE, SYMBOLS, turned

DEVICES = {v[0]: k for k, v in devices.KICAD.items()}
KINDS = {v: k for k, v in KIND.items()}
PREFIX = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "": 1.0, "k": 1e3, "M": 1e6, "G": 1e9}


def tree(text):
    """Nested lists of the brackets of a KiCad file. Text in quotes comes without them."""
    out = [[]]
    for m in re.finditer(r'"((?:[^"\\]|\\.)*)"|([()])|([^\s()"]+)', text):
        if m[2] == "(":
            out.append([])
        elif m[2] == ")":
            out[-2].append(out.pop())
        else:
            out[-1].append(re.sub(r"\\(.)", lambda c: "\n" if c[1] == "n" else c[1], m[1]) if m[1] is not None else m[3])
    return out[0][0]


def read(path):
    path = Path(path)
    top = tree(path.read_text(encoding="utf-8"))
    of = lambda e, name: [x for x in e if isinstance(x, list) and x and x[0] == name]
    step = lambda x, y: (round(float(x) / MM), round(float(y) / MM))
    boxes = {}                                                              # placeholders: their pins and the names of these, from the symbols in the file
    for s in of(of(top, "lib_symbols")[0], "symbol"):
        if s[1].startswith(BOXES):
            pins = [p for u in of(s, "symbol") for p in of(u, "pin")]
            boxes[s[1]] = [(float(of(p, "at")[0][1]), -float(of(p, "at")[0][2])) for p in pins], [of(p, "name")[0][1].replace("~", "") for p in pins]
    found = []
    for s in of(top, "symbol"):
        lib, at = of(s, "lib_id")[0][1], of(s, "at")[0]
        par = {p[1]: p[2] for p in of(s, "property")}
        name, angle = lib.split(":")[1], int(float(at[3]))
        own = boxes[lib][0] if lib in boxes else [(0, 0)] if lib in DEVICES else [(x, -y) for x, y, _ in SYMBOLS[name][3]] if lib.startswith(LIB) else [(0, 0)] if name == "GND" else [(0, -3.81), (0, 3.81)]
        o = step(at[1], at[2])
        pins = [(o[0] + a, o[1] + b) for a, b in (step(*turn(p, -angle)) for p in own)]
        if lib in DEVICES:
            name, mirror = DEVICES[lib], [m[1] for m in of(s, "mirror")]
            turns = (angle // 90 + 2 * (mirror == ["x"])) % 4               # upside down is left to right and half a turn
            pins = [(o[0] + a, o[1] + b) for a, b in (turned(q, turns, bool(mirror)) for q in devices.KICAD[name][1])]
        if lib in boxes:
            par["pins"], name = boxes[lib][1], "BOX"
        found.append((name, par, o, angle, pins))
    wires = [tuple(step(*p[1:]) for p in of(of(w, "pts")[0], "xy")) for w in of(top, "wire")]
    labels = [(step(*of(l, "at")[0][1:3]), l[1]) for l in of(top, "label")]
    net = Wiring(wires, labels, [p for f in found for p in f[4]])
    earth = {net.root(f[4][0]) for f in found if f[0] == "GND"}
    label = {net.root(p): n for p, n in labels}
    number_of, free = {}, unused(label.values())
    on = lambda p: EARTH if net.root(p) in earth else label.get(net.root(p)) or free % number_of.setdefault(net.root(p), len(number_of) + 1)
    there = lambda p: (p[0] / SCALE, p[1] / SCALE)
    parts = []
    for name, par, at, angle, pins in found:
        ref, nets, own = par["Reference"], [on(p) for p in pins], [there(p) for p in pins]
        if name == "GND":
            parts.append(Element(ref, "GND", nets, 0, there(at), own, {}))
        elif name == "BOX":
            fixed = ("Reference", "Value", "Footprint", "Datasheet", "Description", "Name", "Placeholder", "pins")
            parts.append(Element(ref, "BOX", nets, 0, there(at), own, {}, model=(par["Value"], {k.rstrip("_") if k.rstrip("_").lower() in map(str.lower, fixed) else k: v for k, v in par.items() if k not in fixed}, par["pins"])))
        elif name == "Port":
            parts.append(Element(ref, "PORT", nets, (180 - angle) % 360, own[0], own, {}, number(si(par["Z0"]), {}), int(re.sub(r"\D", "", par["Reference"]))))
        elif name in devices.KICAD:
            said = dict(re.findall(r'(\w+)=([^\s"]+)', par.get("Sim.Params", "")))         # those of a transformer stand in quotes
            called = {"dc": "V" if name == "VSRC" else "I", **{k.lower(): k for k in devices.USUAL[name]}}
            device = {**{k: ("%g" % u, u) for k, u in devices.USUAL[name].items()}, **{called[k]: (v, float(v)) for k, v in said.items() if called.get(k) in devices.USUAL[name]}}
            parts.append(Element(ref, name, nets, 0, there(at), own, {}, model=(par["Value"], {}, []), device=device))
        elif name in "RLC":
            m = re.fullmatch(r"([-+\d.eE]+)([fpnumkMG]?)", par["Value"])
            v = float(m[1]) * PREFIX[m[2]]
            parts.append(Element(ref, name, nets, (90 - angle) % 360, there(at), own, {}, v if name == "R" else 0.0, 0, ("%.9g" % v, v)))
        elif name in ("Ideal", "IdealCoupled"):
            kind = "CPL" if name == "IdealCoupled" else "TLE" if "E" in par else "TLP"
            line = {k: (t, number(t, {})) for k in IDEAL[kind] for t in [si(re.sub(r"\s*deg$", "", par[k]))]}
            parts.append(Element(ref, kind, nets, -angle % 360, there(at), own, {}, line=line))
        else:
            kind = KINDS[name]
            back = {FIELD.get(k, k): k for k in {"MLI": "W L", "MTAPER": "W1 W2 LEN", "MCP": "W L S", "MTE": "W1 W2 WS", "MBN": "W", "MST": "W1 W2", "MCR": "W1 W2", "MVH": "D"}[kind].split()}
            sizes = {k: (ref, k, si(par[f]), 1e3 * number(si(par[f]), {})) for f, k in back.items()}
            parts.append(Element(ref, kind, nets, -angle % 360, there(at), own, sizes, square=par.get("Corner") == "square"))
    count = Counter(n for p in parts for n in p.nets)
    return Schematic(path.stem, parts, [([there(a), there(b)], "") for a, b in wires], count, {}, None, None, [], "KiCad")


def references(path):
    """{name in the source: reference in KiCad} of the parts that had to get another name: a reference ends in a number, and starts with R, L or C for those."""
    text = Path(path).read_text(encoding="utf-8")
    return {m[2]: m[1] for m in re.finditer(r'\(property "Reference" "([^"]+)"(?:(?!\(property "Reference").)*?\(property "Name" "([^"]+)"', text, re.S)}


def expected(sch):
    """{reference in KiCad: its nets}, in the order of the pins."""
    return {("P%d" % p.num if p.kind == "PORT" else p.name): tuple(n for _, n in sorted(zip(devices.KICAD[p.kind][2], p.nets))) if p.kind in devices.KICAD else tuple(p.nets) for p in sch.parts if p.kind not in ("GND", "MEN")}
