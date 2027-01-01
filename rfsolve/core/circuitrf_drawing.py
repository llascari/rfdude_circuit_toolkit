"""A circuitRF schematic (.csch) as a `Schematic`: parts, places, wires, sizes with their names and formulas. circuitRF is not needed to read it.

circuitRF mirrors a symbol left to right, then turns it with the clock. Checked with its netlist, for each turn with and without the mirror.
"""
import json
import math
import re
from collections import Counter
from pathlib import Path

import devices
from formats.records import Board, Element, Refused, Schematic
from formulas import NUMBER, equations, factor, number, si
from schematic import EARTH, IDEAL, NO_MODEL, PREFIX, as_drawn, in_air, no_line, turn, upright
from wiring import Wiring, plain_names, unused
from write_circuitrf import GRID, PARTS, SCALE

# kind here: the parameters of circuitRF for its sizes
SIZES = {"MLI": dict(W="W", L="L"), "MTAPER": dict(W1="W1", W2="W2", LEN="L"), "MCP": dict(W="W", L="L", S="S"), "MTE": dict(W1="W1", W2="W2", WS="W3"),
         "MBN": dict(W="W"), "MVH": dict(D="Drill"), "MCR": dict(W1="W1", W2="W3")}
KINDS = {**{PARTS[k][0]: k for k in PARTS}, "MBend": "MBN", "Tline": "TLE"}          # MBend has the pins of MMiter; `circuitrf recognize` makes it
PINS = {"TermG": [(0, -2)], "Term": [(0, -2), (0, 2)], "Port": [(0, -2), (0, 2)], "Ground": [(0, 0)]}
DEVICES = {v[0]: k for k, v in devices.CIRCUITRF.items()}
LINES = ("MLI", "MTAPER", "MCP")


def coupled(v):
    """Two coupled lines as a length with an effective permittivity for each mode: the length is that of the faster mode in air."""
    even = {k: v[k] for k in ("Z", "E", "F") if k in v} | {"Z": v["Ze"]}
    if "Eo" not in v or v["Eo"][1] in (0, v["E"][1]) or not v["E"][1]:
        return {"ZE": v["Ze"], "ZO": v["Zo"], "L": in_air(even), "KE": ("1", 1.0), "KO": ("1", 1.0)}
    slow, fast, ke, ko = (v["E"], v["Eo"], "KE", "KO") if v["E"][1] > v["Eo"][1] else (v["Eo"], v["E"], "KO", "KE")
    ratio = "(%s)/(%s)" % (slow[0], fast[0])
    line = {"ZE": v["Ze"], "ZO": v["Zo"], "L": in_air(even | {"E": fast}), ke: ("(%s)*(%s)" % (ratio, ratio), (slow[1] / fast[1]) ** 2), ko: ("1", 1.0)}
    return {k: line[k] for k in IDEAL["CPL"]}


def placeholder(cell):
    """((model, {parameter: text}, [names of the pins]), places of the pins from the middle) of a cell that `write_circuitrf.placeholder` made, or None. One that got a model is none."""
    try:
        if not cell.name.startswith(PREFIX) or NO_MODEL not in (cell / "schematic" / (cell.name + ".csch")).read_text(encoding="utf-8-sig"):
            return None
        says = {p["Name"]: str(p["DefaultExpression"]) for p in json.loads((cell / ".ccell").read_text(encoding="utf-8-sig"))["Parameters"]}
        pins = sorted(json.loads((cell / "symbol" / (cell.name + ".csym")).read_text(encoding="utf-8-sig"))["Pins"], key=lambda p: p["PortIndex"])
        return (says.pop("Placeholder"), says, [p.get("Name") or "" for p in pins]), [(p["LocalX"], p["LocalY"]) for p in pins]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def read(path):
    path = Path(path)
    try:
        c = json.loads(path.read_text(encoding="utf-8-sig"))
        comps = c["Components"]
    except (ValueError, KeyError, TypeError):
        raise Refused("%s is no circuitRF schematic." % path.name)
    notes, found, boxes = [], [], {}
    for x in comps:
        if x["Symbol"] == "Meas" or x["InstanceName"] == "NOTES" or x["Symbol"] == "Var" and x.get("Disable", "None") != "None":
            continue
        if x.get("Disable", "None") != "None":
            notes.append("%s (%s): switched off in circuitRF, left out%s" % (x["InstanceName"], x["Symbol"], "" if x["Disable"] == "Open" else ". The circuit is not complete without it"))
            continue
        box = placeholder((path.parent / x["CellRef"]).resolve()) if x.get("CellRef") else None
        boxes.update({len(found): box} if box else {})
        found.append((x["Symbol"], x["InstanceName"], (x["X"], x["Y"]), bool(x.get("MirrorX")), int(x.get("Rotation", "R0")[1:]) % 360,
                      {p["Name"]: (str(p["Expression"]), p.get("Unit") or "") for p in x["Parameters"]}))
    typed = {k: " ".join(v).strip() for s, *_, par in found if s == "Var" for k, v in par.items()}
    radians = lambda text: re.sub(NUMBER.replace("[-+]?(", "(", 1) + r"\s*(deg|rad)\b", lambda m: "%.12g" % (math.radians(float(m[1])) if m[2] == "deg" else float(m[1])), text)
    formulas = equations(["%s=%s" % (k, radians(v)) for k, v in typed.items()])
    values = {k: v for k, (_, v) in formulas.items()}

    def has_unit(expression, seen=()):
        """Whether a number or a name in it brings a unit."""
        return si(expression) != expression.strip() or any(has_unit(typed[k], (*seen, k)) for k in re.findall(r"[A-Za-z_]\w*", expression) if k in typed and k not in seen)

    def formula(expression, unit):
        """In SI units. circuitRF counts the unit behind a formula only if nothing in the formula has one. Asked of circuitRF with ten ways to write 5 mm."""
        f, plain = si(expression), factor(unit)
        if plain in (None, 1) or has_unit(expression):
            return f
        v = number(f, {}) if re.fullmatch(r"[-+\d.eE]+", f) else None
        return "(%s)*%.12g" % (f, plain) if v is None else "%.12g" % (v * plain)

    def degrees(expression, unit):
        """An angle as a formula in degrees. Without a unit circuitRF takes it in radians: measured with twelve ways to write 60 degrees."""
        names = re.findall(r"[A-Za-z_]\w*", radians(expression))
        if re.fullmatch(NUMBER + r"\s*deg", expression.strip()) or unit == "deg" and radians(expression) == expression and not any(radians(typed[k]) != typed[k] for k in names if k in typed):
            return re.sub(r"\s*deg$", "", expression.strip())
        f = radians(expression)
        v = number(f, {})
        return "(%s)*%.12g" % (f, math.degrees(1)) if v is None else "%.12g" % math.degrees(v)

    where = {}
    for i, (symbol, _, at, mirror, deg, _) in enumerate(found):
        if symbol in KINDS:
            _, base, own, _ = PARTS[KINDS[symbol]]
        else:
            base, own = 0, devices.CIRCUITRF[DEVICES[symbol]][1] if symbol in DEVICES else PINS.get(symbol, [])
        flat = [turn(p, -base) for p in own]                                # of the symbol before it is turned
        places = [turn((-x if mirror else x, y), deg) for x, y in flat]
        where[i] = [(at[0] + GRID * x, at[1] + GRID * y) for x, y in places]
        if i in boxes:
            where[i] = [(at[0] + x, at[1] + y) for x, y in (turn((-x if mirror else x, y), deg) for x, y in boxes[i][1])]
    wires = [tuple(map(tuple, w)) for x in c.get("Wires") or [] for w in zip(x["Points"], x["Points"][1:]) if w[0] != w[1]]
    labels = [((x["X"], x["Y"]), x["Name"]) for x in c.get("NetLabels") or []]
    net = Wiring(wires, labels, [p for w in where.values() for p in w])
    earth = {net.root(where[i][0]) for i, f in enumerate(found) if f[0] == "Ground"} | {net.root(p) for p, n in labels if n in ("0", "gnd", "GND")}
    clean = plain_names(n for _, n in labels)
    label = {net.root(p): clean[n] for p, n in labels}
    number_of, free = {}, unused(label.values())
    on = lambda p: EARTH if net.root(p) in earth else label.get(net.root(p)) or free % number_of.setdefault(net.root(p), len(number_of) + 1)

    unit = 1 / SCALE
    there = lambda p: (p[0] * unit, p[1] * unit)
    parts, kept, width = [], set(), {}
    left_out = lambda i, why: notes.append("%s (%s): left out%s. The circuit is not complete without it" % (found[i][1], found[i][0], ", " + why if why else ""))
    for i, (symbol, name, at, mirror, deg, par) in enumerate(found):
        pins = where[i]
        if symbol in ("TermG", "Term", "Port"):
            if len(pins) == 2 and on(pins[1]) != EARTH:
                left_out(i, "a port that does not end on ground")
                continue
            ohm, num = (number(formula(*par.get(k, (d, ""))), values) for k, d in (("Z", "50"), ("Num", "")))
            if not ohm or not num:
                left_out(i, "its number or impedance is not a value")
                continue
            away = turn((0, 1), deg)
            parts.append(Element(name, "PORT", [on(pins[0])], {(1, 0): 0, (0, 1): 90, (-1, 0): 180, (0, -1): 270}[away], there(pins[0]), [there(pins[0])], {}, ohm, int(num)))
            kept.add(net.piece(pins[0]))
            continue
        if symbol in ("Var", "Ground"):
            continue
        if i in boxes:
            parts.append(Element(name, "BOX", [on(p) for p in pins], 0, there(at), [there(p) for p in pins], {}, model=boxes[i][0]))
            kept |= {net.piece(p) for p in pins}
            continue
        if symbol in DEVICES:
            new, device = DEVICES[symbol], {}
            for k, t in devices.CIRCUITRF[new][3].items():
                f = formula(*par[t]) if par.get(t, ("",))[0] else ""
                device[k] = (f, number(f, values))
            bad = [k for k, (_, v) in device.items() if v is None]
            if bad:                                                         # what is not stated there is the value of a certain transistor, which only circuitRF knows
                left_out(i, "its %s cannot be worked out" % ", ".join(bad))
                continue
            parts.append(Element(name, new, [on(p) for p in pins], 0, there(at), [there(p) for p in pins], {}, model=(symbol, {}, []), device={k: device.get(k, ("%g" % u, u)) for k, u in devices.USUAL[new].items()}))
            kept |= {net.piece(p) for p in pins}
            continue
        kind = KINDS.get(symbol)
        if not kind:
            left_out(i, "")
            continue
        nets, sizes, value, ohm, square, line = [on(p) for p in pins], {}, (), 0.0, False, {}
        if kind in "RLC":
            f = formula(*par.get(kind, ("", "")))
            w = number(f, values)
            if w is None:
                left_out(i, "its value cannot be worked out")
                continue
            value, ohm = (f, w), w if kind == "R" else 0.0
        elif kind in IDEAL:
            if any(par.get(k, ("0", ""))[0] and number(re.sub(r"\s*dB(/m)?$", "", par.get(k, ("0", ""))[0]), values) != 0 for k in ("A", "Ac", "Ad")):
                left_out(i, "it has loss, and the programs mean different things by it")
                continue
            kind = "CPL" if kind == "CPL" else "TLP" if par.get("L", ("",))[0] else "TLE"
            usual = {"Z": "50", "E": "90", "F": "1e9", "L": "", "K": "1", "Ze": "69.37", "Zo": "36.04", "Eo": ""}
            for k in ("Ze", "Zo", "E", "F", "Eo") if kind == "CPL" else IDEAL[kind]:
                t, u = par.get({"K": "Eeff"}.get(k, k), ("", ""))
                t, u = (t, u) if t else (usual[k], "deg" if k in ("E", "Eo") else "")
                if t or k != "Eo":                                          # without it both modes have the same
                    f = degrees(t, u) if k in ("E", "Eo") else formula(t, u)
                    line[k] = (f, number(f, values))
            if kind == "CPL" and not no_line(line):
                line = coupled(line)
            if no_line(line):
                left_out(i, no_line(line))
                continue
        else:
            for k, p in SIZES[kind].items():
                f = formula(*par.get(p, ("", "")))
                w = number(f, values)
                sizes[k] = (name, k, f, None if w is None else 1e3 * w)
            if any(s[3] is None for s in sizes.values()):
                left_out(i, "a size is missing or cannot be worked out")
                continue
            number_at = lambda p, d=0.0: (lambda v: d if v is None else v)(number(formula(*par.get(p, ("", ""))), values))
            mm = {k: s[3] for k, s in sizes.items()}
            if kind == "MBN":
                angle, cut = number(re.sub(r"\s*deg$", "", par.get("Angle", ("90", ""))[0]), values), number_at("M", 0.5) if symbol == "MMiter" else 0.5 * (number_at("Miter") != 0)
                if angle != 90:
                    left_out(i, "a bend of %s degrees" % angle)
                    continue
                square = cut < 0.25
                if cut not in (0, 0.5):
                    notes.append("%s (MMiter): its corner is cut by %g, the other programs have %s" % (name, cut, "a square one" if square else "their usual cut"))
            arms = {"MTE": dict(L1=mm.get("WS"), L2=mm.get("WS"), L3=max(mm.get("W1") or 0, mm.get("W2") or 0)),
                    "MCR": dict(L1=mm.get("W2"), L2=mm.get("W2"), L3=mm.get("W1"), L4=mm.get("W1"))}.get(kind, {})
            other = ["%s by %.4g mm" % (k, 1e3 * number_at(k) - w / 2) for k, w in arms.items() if abs(1e3 * number_at(k) - w / 2) > 1e-3]
            if other:
                notes.append("%s (%s): its arms are longer than the junction is wide (%s). The other programs have no arms: make the lines longer by that" % (name, symbol, ", ".join(other)))
            if kind == "MCR" and any(abs(1e3 * number_at(a) - 1e3 * number_at(b)) > 1e-6 for a, b in (("W1", "W2"), ("W3", "W4"))):
                notes.append("%s (MCross): lines that go on across it have two widths; the first one is used" % name)
        own = [there(p) for p in pins]
        turned = (deg - (PARTS[kind][1])) % 360
        if mirror:                                                          # left to right is upside down and half a turn
            turned = (turned + 180 * (PARTS[kind][1] % 180 == 0)) % 360
            nets, own, sizes, turned = upright(kind, nets, own, sizes, turned, True)
        parts.append(Element(name, kind, nets, turned, there(at), own, sizes, ohm, 0, value, square, line, mirror))
        kept |= {net.piece(p) for p in pins}
        if kind in LINES:
            w = {"MLI": ("W", "W"), "MTAPER": ("W1", "W2"), "MCP": ("W",) * 4}[kind]
            for p, k in zip(pins, w):
                width.setdefault(net.root(p), []).append((p, sizes[k]))
    k = 0
    for i, f in enumerate(found):
        if f[0] == "Ground" and net.piece(where[i][0]) in kept:
            k += 1
            parts.append(Element(f[1] or "GND%d" % k, "GND", [EARTH], 0, there(where[i][0]), [there(where[i][0])], {}))
    ports = sorted(p.num for p in parts if p.kind == "PORT")
    if ports != list(range(1, len(ports) + 1)):
        raise Refused("The ports of the circuit must be numbered 1, 2, 3 without gaps, not %s." % ", ".join(map(str, ports)))

    # circuitRF puts a step between two lines of different widths by itself. The other programs want a part for it: it goes on the wire between the lines
    count, steps, bare = Counter(n for p in parts for n in p.nets), [], []
    for root, ends in width.items():
        if len(ends) != 2 or count[on(ends[0][0])] != 2 or abs(ends[0][1][3] - ends[1][1][3]) < 1e-6:
            continue
        (a, s), (b, t) = ends
        between = [w for w in wires if net.root(w[0]) == root]
        long = math.dist(a, b)
        if (a[0] == b[0] or a[1] == b[1]) and long >= 4 * GRID - 1 and abs(sum(math.dist(*w) for w in between) - long) < 1:
            deg = {(1, 0): 0, (0, 1): 90, (-1, 0): 180, (0, -1): 270}[tuple((v > u) - (v < u) for u, v in zip(a, b))]
            far = on(a) + "_step"
            for p in parts:                                                 # the net behind the step gets a name of its own
                p.nets = [far if n == on(a) and q == there(b) else n for n, q in zip(p.nets, p.pins)]
            wires = [w for w in wires if w not in between]
            middle = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            steps.append(Element("Step%d" % (len(steps) + 1), "MST", [on(a), far], deg, there(middle), [there(a), there(b)], {"W1": s, "W2": t}))
        else:
            bare.append("%s to %s" % (s[0], t[0]))
    parts += steps
    if steps:
        notes.append("%d steps between lines of different widths are drawn as parts: circuitRF has them without a part" % len(steps))
    if bare:
        notes.append("%s: circuitRF counts a step between these lines by itself. There is no room to draw it, so the other programs calculate without it" % ", ".join(bare))

    board = None
    if any(p.sizes for p in parts):
        import read_clay                                                    # it needs the packages for layouts
        tech = read_clay._technology(path, c)
        ls = (tech.get("Stackup") or {}).get("Layers") or []
        low = next((i for i, l in enumerate(ls) if l["Kind"] == "Conductor" and l.get("IsGroundReference")), None)
        tops = [i for i, l in enumerate(ls[:low or 0]) if l["Kind"] == "Conductor"]
        if not tops:
            raise Refused("The technology of %s has no conductor above a ground." % path.name)
        if len(tops) > 1:
            notes.append("the technology has %d conductors above the ground. The lines are taken to be on the lowest, %s" % (len(tops), ls[tops[-1]]["Name"]))
        top, mm = ls[tops[-1]], 1e-6
        under = [(l["ThicknessDbu"] * mm, l["Epsr"], l.get("TanD") or 0) for l in ls[tops[-1] + 1:low] if l["Kind"] == "Dielectric"]
        if not under:
            raise Refused("The technology of %s has no dielectric under its conductor." % path.name)
        board = Board(re.sub(r"\W", "_", tech.get("Name") or "Subst1"), under, top["ThicknessDbu"] * mm, 1e3 * (top.get("RoughnessRmsM") or 0))
    band = None
    for a in c.get("Analyses") or []:
        if a.get("Type") == "sp" and a.get("Sweeps"):
            s = a["Sweeps"][0]
            band = tuple(number(formula(str(s[k + "Expr"]), s.get(k + "Unit") or ""), values) for k in ("Start", "Stop"))
            break
    count = Counter(n for p in parts for n in p.nets)
    first = {}
    sheet = []
    for a, b in wires:
        if net.piece(a) in kept:
            r = net.root(a)
            sheet.append(([there(a), there(b)], label.get(r, "") if first.setdefault(r, (a, b)) == (a, b) else ""))
    return Schematic(path.stem, parts, sheet, count, formulas, board, tuple(f / 1e9 for f in band) if band and all(band) else None, notes, "circuitRF")


def expected(sch):
    """{name: nets in the order of circuitRF}, to compare with the netlist that circuitRF makes of the same file."""
    step = {p.nets[1]: p.nets[0] for p in sch.parts if p.kind == "MST"}
    out = {}
    for p in sch.parts:
        nets = [step.get(n, n) for n in as_drawn(p)]
        if p.kind in PARTS:
            out[p.name] = tuple(n for _, n in sorted(zip(PARTS[p.kind][3], nets)))
        elif p.kind in devices.CIRCUITRF:
            out[p.name] = tuple(n for _, n in sorted(zip(devices.CIRCUITRF[p.kind][2], nets)))
        elif p.kind in ("PORT", "BOX"):
            out[p.name] = tuple(nets)
    return out
