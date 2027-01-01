"""The drawn schematic of a Genesys design as a `Schematic`: parts, places, wires, sizes."""
import copy
import math
import re
from collections import Counter
from dataclasses import replace

import devices
import read_genesys as g
from formats.records import Board, Element, Schematic
from read_genesys import entries, pins
from schematic import EARTH, SHAPE, SIZES, same_nets, turn, upright, with_names, with_placeholders
from wiring import Wiring, plain_names


def around(p, deg):
    """`turn` for any angle."""
    a = math.radians(deg)
    return turn(p, deg) if deg % 90 == 0 else (p[0] * math.cos(a) - p[1] * math.sin(a), p[0] * math.sin(a) + p[1] * math.cos(a))


def together(parts, wires, near=3):
    """Genesys joins what is a unit or two apart (a line is 1000 long): a pin at 1999 and a wire that ends at 2000. Here both get the same place."""
    parts, same = [p for p in parts if isinstance(p, Element)], []
    points = [q for p in parts for q in p.pins if q] + [q for w, _ in wires for q in w]
    for k in (0, 1):                                                # x and y each for itself: what is straight stays straight
        place, first = {}, None
        for v in sorted({q[k] for q in points}):
            first = v if first is None or v - first > near else first
            place[v] = first
        same.append(place)
    move = lambda q: (same[0][q[0]], same[1][q[1]])
    for p in parts:
        p.pins = [q and move(q) for q in p.pins]
    return [([move(q) for q in w], t) for w, t in wires]


def every_pin(name, part):
    """The nets of a part. Genesys can leave a pin out of its list if nothing is joined to it: that pin gets a net of its own."""
    nets, full = pins(part), len(SHAPE.get(g.field(part, "Model"), ((),))[0]) + (g.field(part, "Model") == "MVH")
    if len(nets) < full:
        at = [re.match(r"(?:Port_)?(\d+)", x) for x in (g.field(part, "Netlist") or "").split("|")]
        have = {int(m[1]): n for m, n in zip(at, nets) if m}
        if len(have) == len(nets) and max(have, default=0) <= full:
            return [have.get(i, "open_%s_%d" % (name, i)) for i in range(1, full + 1)]
    return nets


# where the symbols of parts that are not translated have their pins, from the first one. Measured on the maintainer's own drawings; for all others the wires tell it
SYMBOLS = {**dict.fromkeys(("CAPACITOR", "INDUCTOR", "RESISTOR", "TLE", "DIODE", "VDC"), ((0, 0), (1000, 0))),
           **dict.fromkeys(("ATTN",), ((0, 0), (2000 / 3, 0))), **dict.fromkeys(("BIP_NPN", "N_FET"), ((0, 0), (2000 / 3, -1000 / 3), (2000 / 3, 1000 / 3))),
           "OP_AMP": ((0, 0), (0, 1000 / 3), (1000, 500 / 3)), "CURRENT_PROBE": ((0, 0), (500 / 3, 0)), "TRANSFORMER": SHAPE["TR"][0], "TRFCT": (*SHAPE["TR"][0], (2000 / 3, 500)), "MIXER_RF": ((0, 0), (1000 / 3, 1000 / 3), (2000 / 3, 0))}


# units of other parts, only to be shown: the names that Genesys prints beside such values
SHOWN = {**{k: u for k, (_, u) in g.UNITS.items()}, 3001: "S", 7001: "ns", 9001: "V", 10001: "A", 10002: "mA", 11001: "W", 11002: "dBm", 12001: "degC", 12003: "K", 13001: "dB", 13002: "dB", 15001: "dB"}
SHORT = {"SHORT_CAPACITOR": 500, "SHORT_RESISTOR": 833, "SHORT_INDUCTOR": 833}      # these are not 1000 long as the usual ones


def parameters(p):
    """The parameters of the model that a part has now. It can keep those of others that it had before."""
    model = g.field(p, "Model") or ""
    own = next((m for m in g.items(p, "ModelListEntry") if g.field(m, "ModelName") == model), None)
    return g.items(own, "PartParam") if own is not None and g.items(own, "PartParam") else g.items(p, "PartParam")


def about(p, model, designs):
    """What else the file says about a part that is not known: {name: text}. `designs`: those of the workspace, as a part can be one of them."""
    out = {k: str(g.field(p, k)).strip() for k in ("Description", "ParentPartName", "Category") if g.field(p, k)}
    if model in designs:
        inside = []
        for q in g.items(designs[model], "Part"):
            name, says, _ = what_it_says(q)
            if name not in ("*GND", "*INP", "*OUT"):
                inside.append("%s %s%s" % (q.get("XName"), name, "".join(" %s=%s" % x for x in says.items())))
        out["Inside"] = "; ".join(inside)
    elif "@" in model:
        out["Library"] = model.split("@", 1)[1] + " of Genesys: the file has only its name"
    return {k: " ".join(v.split()) for k, v in out.items() if v}


def as_device(box, p, names):
    """The diode, transistor or source that a placeholder stands for, or in words why it cannot be one. "" for all other parts."""
    kind = devices.MODELS.get(g.field(p, "Model"))
    if not kind:
        return ""
    if g.field(p, "Model") == "BIPNPN4" and len(box.nets) == 4:             # the pin of its substrate becomes that of a diode
        box = replace(box, nets=box.nets[:3], pins=box.pins[:3], model=(box.model[0], box.model[1], box.model[2][:3]))
    if len(box.nets) != len(SHAPE[kind][0]) and not (kind in ("VSRC", "ISRC") and len(box.nets) == 1):
        return "it has %d pins" % len(box.nets)
    read = {}
    for q in parameters(p):
        text, data = g.field(q, "DataEntry"), g.field(q, "Data")
        usual = str(g.field(q, "Default")) in ("1", "True")
        given = "" if usual else str(text) if text not in (None, "") else repr(data) if isinstance(data, (int, float)) else ""
        read[q.get("XName")] = (given, g.unit_code(q), what_it_says(p)[1].get(q.get("XName"), given))
    if kind == "TR":                                                        # P turns to S turns
        turns = [read.pop(k, ("",))[0] or "1" for k in "PS"]
        read["N"] = ("(%s)/(%s)" % tuple(turns) if g.number(turns[1], names) else "nothing", 0, "%s to %s" % tuple(turns))
    values, rest, why = devices.stated(kind, read, names)
    rest.update({k: t for k, t in box.model[1].items() if k in devices.ABOUT and "@" in box.model[1].get("ParentPartName", "")})      # of a library: the others say only what the symbol shows
    return ", ".join(why) or replace(box, kind=kind, device=values, model=(g.field(p, "Model"), rest, []))


def leads(q, p, values):
    """{pin: (formula, value)} of the inductances of the leads, which only the transistor of Genesys has in itself."""
    out = {}
    for x in g.items(p, "PartParam") if q.kind in ("NPN", "PNP") else ():
        if x.get("XName") in ("Lb", "Lc", "Le") and x.get("XName") in q.model[1]:
            text = str(g.field(x, "DataEntry") or repr(g.field(x, "Data")))
            v = g.number(text, values)
            if v and v > 0:
                out[x.get("XName")[1]] = (text, v)
                del q.model[1][x.get("XName")]
    return out


def named(pin, way):
    """A short wire from a pin, to carry the name of its net."""
    x, y = way
    return [pin, (pin[0] + math.copysign(200, x), pin[1]) if abs(x) >= abs(y) else (pin[0], pin[1] + math.copysign(200, y))]


def with_leads(q, found, x, y):
    """The transistor beside the drawing at (x, y), with its leads as inductors, for lack of room where it was: there its nets get names. Returns (parts, wires)."""
    pins, inner = dict(b=(x, y), c=(x + 2000 / 3, y - 1000 / 3), e=(x + 2000 / 3, y + 1000 / 3)), {}
    parts, wires = [], []
    aim = lambda old: (q.at[0] - old[0], q.at[1] - old[1])
    for (k, way, deg), net, old in zip((("b", (-1, 0), 0), ("c", (0, -1), 90), ("e", (0, 1), 90)), q.nets, q.pins):
        a, name, end = pins[k], "%s_%s" % (q.name, k), pins[k]
        inner[k] = net
        if k in found:
            inner[k], end = name + "_inside", (a[0] + 1000 * way[0], a[1] + 1000 * way[1])
            first = k != "e"                                                # the inductor's own first pin is the left or upper one
            parts.append(Element("L%s_%s" % (k, q.name), "L", [net, inner[k]] if first else [inner[k], net], deg, ((a[0] + end[0]) / 2, (a[1] + end[1]) / 2), [end, a] if first else [a, end], {}, value=found[k]))
        wires.append(([end, (end[0] + 500 * way[0], end[1] + 500 * way[1])], name))
        wires.append((named(old, aim(old)), name))
    return parts + [replace(q, nets=list(inner.values()), pins=list(pins.values()), at=(x + 1000 / 3, y))], wires


def lift(port, volt):
    """The direct voltage of a source with a number, as a DC source between the port and where it was. The port moves outwards."""
    way, a = turn((1, 0), port.deg), port.at
    b = (a[0] + 1000 * way[0], a[1] + 1000 * way[1])
    source = Element("V_" + port.name, "VSRC", [port.nets[0], port.name + "_inside"], 0, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), [a, b], {}, model=("VDC", {}, []), device={"V": volt})
    port.nets, port.at, port.pins = [port.name + "_inside"], b, [b]
    port.model[1].pop("VDC", None)
    return source


def lift_all(sch):
    """Draw the direct voltages of the ports, if a part here has an operating point. After the designs inside parts are drawn: the only diode may be in one."""
    if any(isinstance(p, Element) and p.kind in devices.ACTIVE for p in sch.parts):
        for p in [p for p in sch.parts if isinstance(p, Element) and p.kind == "PORT" and p.name in sch.volts]:
            sch.parts.append(lift(p, sch.volts.pop(p.name)))
            sch.count.update({p.nets[0]: 2})
            sch.notes.append("Port %d (%s): its direct voltage is drawn as the source V_%s behind it" % (p.num, p.name, p.name))


def free_way(start, taken, wires):
    """Where the ground of a source with one pin has room: 1000 away from it, off all pins and wires."""
    def near(p, a, b):
        d = (b[0] - a[0], b[1] - a[1])
        t = max(0, min(1, ((p[0] - a[0]) * d[0] + (p[1] - a[1]) * d[1]) / ((d[0] ** 2 + d[1] ** 2) or 1)))
        return math.dist(p, (a[0] + t * d[0], a[1] + t * d[1])) < 90
    lines = [w for points, _ in wires for w in zip(points, points[1:])] + [(q, q) for q in taken if math.dist(q, start) > 1]
    for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        if not any(near((start[0] + k * d[0], start[1] + k * d[1]), *w) for k in range(150, 1001, 50) for w in lines):
            break
    return start[0] + 1000 * d[0], start[1] + 1000 * d[1]


def what_it_says(p):
    """(model, {parameter: text}, [name of each pin]) of a part, for a person to read."""
    model, out = g.field(p, "Model") or "", {}
    for q in parameters(p):
        text, data, code = g.field(q, "DataEntry"), g.field(q, "Data"), g.unit_code(q)
        if str(g.field(q, "Default")) in ("1", "True") or hasattr(data, "ravel") and not text:
            continue
        if q.get("As"):
            out[q.get("XName")] = q.get("As")
        elif text not in (None, ""):
            out[q.get("XName")] = str(text) + (" " + SHOWN[code] if code in SHOWN else " (Genesys' unit %d)" % code if code >= 1000 else "")
        elif isinstance(data, (int, float)):
            out[q.get("XName")] = "%.9g%s" % (data, " (SI units)" if code >= 1000 else "")
    names = [x.split(",")[0].replace("Port_", "") for x in (g.field(p, "Netlist") or "").split("|") if "," in x]
    return model, {k: v[:300] for k, v in out.items()}, names


def find_pins(boxes, raw, there, known, ends):
    """Give each placeholder the places of its pins: of its symbol, else where the wire or the part that Genesys names for a pin ends. None where nothing tells it."""
    name = {d.get("XName"): n for n, d in there.items()}
    touched = {p.name: [x.partition("?")[2] for x in (g.field(raw[p.name], "Netlist") or "").split("|") if "," in x] for p in boxes}
    byname, start = {p.name: p for p in known + boxes}, {}
    for p in boxes:
        d = there[p.name]
        code, deg = int(g.field(d, "Mirror") or 0), g.field(d, "Rotate") or 0
        o = start[p.name] = tuple((g.field(d, "Pos" + k) or 0) + (g.field(d, "Center" + k) or 0) for k in "XY")
        put = lambda q: around((q[0], -q[1] if code in (1, 2) else q[1]), (deg + 180 * (code & 1)) % 360)
        own = SYMBOLS.get(g.field(d, "Symbol"), ())
        p.pins = [(o[0] + put(q)[0], o[1] + put(q)[1]) for q in own] if len(own) == len(p.nets) else [None] * len(p.nets)
    for _ in range(len(boxes) + 1):                                     # one placeholder can tell the place of the next
        for p in boxes:
            for i, t in enumerate(touched[p.name][:len(p.pins)]):
                if p.pins[i] is None:
                    q = byname.get(name.get(t))
                    near = ends.get(t) or [a for a, n in zip(q.pins, q.nets) if n == p.nets[i] and a] if t in ends or q else []
                    near = [a for a in near if math.dist(a, start[p.name]) < 5000 and a not in p.pins]
                    p.pins[i] = min(near, key=lambda a: math.dist(a, start[p.name])) if near else None
    for p in boxes:
        have = [q for q in p.pins if q] or [start[p.name]]
        p.at = tuple((min(q[k] for q in have) + max(q[k] for q in have)) / 2 for k in (0, 1))
        if len(set(have)) == 1:                                         # beside its pin, on the side of the symbol
            p.at = (have[0][0] + 500, have[0][1])


def read(design, lay, metal, diel, formulas, substrate, band, designs={}):
    """metal, diel, lay: from `read_genesys.copper`, the board and the shapes of the layout. substrate: {parameter: formula} of its substrate."""
    notes, wires = [], []
    raw = {p.get("XName"): p for p in g.items(design, "Part")}
    earth = {n for p in raw.values() if g.field(p, "Model") == "*GND" for n in pins(p)}
    nets = {k: [EARTH if n in earth else n for n in every_pin(k, p)] for k, p in raw.items()}       # all grounds are one net
    count = Counter(n for v in nets.values() for n in v)
    clean = {**plain_names(str(g.field(c, "NetLabel")) for c in g.items(design, "SchConnector") if g.field(c, "NetLabel")), "": ""}
    for c in g.items(design, "SchConnector"):
        x, y, q = g.field(c, "PosX") or 0, g.field(c, "PosY") or 0, g.field(c, "Coords")       # a place at 0 is not written
        if hasattr(q, "ravel"):
            wires.append(([(x + a, y + b) for a, b in zip(q.ravel()[0::2], q.ravel()[1::2])], clean[str(g.field(c, "NetLabel") or "")]))
    shapes, values = {s["part"]: s for s in lay["shapes"]}, {k: v for k, (_, v) in formulas.items()}
    there = {g.field(p, "Designator"): p for p in g.items(design, "SchPart")}
    only = {s["part"]: s for s in g.sized(design, values)["shapes"] if s["part"] not in shapes}
    told = [n for n in only if n in there and g.field(raw[n], "Model") in SIZES]
    if shapes and told:
        notes.append("%s: not in the layout, drawn with the size of the schematic" % ", ".join(told))
    shapes = {**only, **shapes}
    widths, out, lifted = {}, [], {}                                            # width of the line at each net, for parts that do not name theirs
    for n, p in raw.items():
        s, kind = shapes.get(n), g.field(p, "Model")
        if s and kind in SIZES:
            w = {"MTAPER": ("W1", "W2"), "MTE": ("W1", "W2", "WS")}.get(kind, ("W",) * 4)
            widths.update({k: (n, i, entries(p).get(i), s["size"][SIZES[kind][i]]) for k, i in zip(nets[n], w) if i in SIZES[kind] and (entries(p).get(i) or k not in widths)})
    ideal, off, unknown, ends = {}, {}, [], {}
    for c in g.items(design, "SchConnector"):
        q = g.field(c, "Coords")
        if hasattr(q, "ravel"):
            x, y, q = g.field(c, "PosX") or 0, g.field(c, "PosY") or 0, q.ravel()
            ends[c.get("XName")] = [(x + q[0], y + q[1]), (x + q[-2], y + q[-1])]

    def left_out(n, p, note, text=None):
        """Say so, and keep what a placeholder needs."""
        notes.append(note)
        out.extend([text] if text else [])
        if there.get(n) is not None and nets[n]:
            unknown.append((Element(n, "BOX", list(nets[n]), 0, (0, 0), [], {}, model=what_it_says(p)), note, text))
            unknown[-1][0].model[1].update({k + "_" * (k in unknown[-1][0].model[1]): t for k, t in about(p, g.field(p, "Model") or "", designs).items()})
    for n, p in raw.items():
        kind, net, d, entry, s = g.field(p, "Model") or "", nets[n], there.get(n), entries(p), shapes.get(n)
        if s is None and kind in SIZES and d is not None:                    # a size with no unit in the file: left out and named, not drawn with no size
            why = [k for k, t in entry.items() if "unit not in the file" in t]
            left_out(n, p, "%s (%s): left out, its size cannot be worked out: %s has no unit in the file. Type the unit in Genesys and solve again. The circuit is not complete without it" % (n, kind, ", ".join(why) or "a size"))
            continue
        if d is not None and int(g.field(d, "Mirror") or 0) in (2, 3):     # upside down, or both: not read (the maintainer's own files have only 1)
            left_out(n, p, "%s (%s): left out, it is flipped upside down, which rfsolve does not read yet. Turn it in Genesys so that it is not flipped. The circuit is not complete without it" % (n, kind))
            continue
        what, value = g.lumped(kind, entry, values), ()
        line = g.ideal(p, values) if kind in g.IDEAL_NAMES else {}
        if what:
            ideal.setdefault(kind, []).append(n)
            kind, net, value = what[0], net[:2], (entry[what[0]], what[1])
        if len(net) < len(SHAPE.get(kind, ((),))[0]):
            notes.append("%s (%s): left out, the file does not name all of its pins. The circuit is not complete without it" % (n, kind))
            continue
        port = g.is_port(kind, entry)
        pin = kind.startswith("PIN_") and {"Rpin", "Cp", "Lp", "Rpack"} <= set(entry) and len(net) == 2
        if kind == "*GND":
            same = [k for k, q in raw.items() if k != n and set(pins(q)) & set(pins(p))]
            if any(g.field(raw[k], "Model") != "MVH" and (g.field(raw[k], "Model") in SHAPE or g.lumped(g.field(raw[k], "Model"), entries(raw[k]), values))
                   for k in same):
                kind = "GND"
            elif d is not None and any(g.field(raw[k], "Model") not in ("MVH", "*GND") for k in same):       # only placeholders are on it
                at = ((g.field(d, "PosX") or 0) + (g.field(d, "CenterX") or 0), (g.field(d, "PosY") or 0) + (g.field(d, "CenterY") or 0))
                unknown.append((Element(n, "GND", net[:1], int(g.field(d, "Rotate") or 0) % 360, at, [at], {}), None, None))
                continue
            else:
                continue                                            # only vias are on it, and their symbol goes to ground itself
        if kind == "MVH":
            if EARTH not in net:
                notes.append("%s (MVH): a via that does not end on ground, left out. The circuit is not complete without it" % n)
                continue
            back = net[1] != EARTH                                  # drawn the other way round: its first pin is on ground
            net = net[1:] if back else net[:1]
        if kind == "TEST_POINT":
            continue
        if d is None or isinstance(line, str) or not port and not pin and kind not in SHAPE:
            helper = [k for k in net if count[k] > 1]
            why = ", " + line if isinstance(line, str) else g.valueless(kind, entry)
            left_out(n, p, "%s (%s): left out%s" % (n, kind, "%s. The circuit is not complete without it" % why if why else ", it hangs on one net only" if len(helper) < 2 else ". The circuit is not complete without it"),
                     ("%s %s: left out" % (n, kind.split("@")[0]), ((g.field(d, "PosX") or 0) + 400, (g.field(d, "PosY") or 0))) if d is not None and len(helper) > 1 else None)
            continue
        # Mirror: 1 is left to right, 2 upside down, 3 both; then it is turned. Checked with the nets of 169 mirrored parts. Left to right is upside down and half a turn
        code = int(g.field(d, "Mirror") or 0)
        deg, flip = ((g.field(d, "Rotate") or 0) + 180 * (code & 1)) % 360, code in (1, 2)
        exact, deg = deg, 90 * round(deg / 90) % 360                # at 45 degrees the symbol is straightened, its wires still end where the pins were
        put = lambda q: around((q[0], -q[1] if flip else q[1]), exact)
        ox, oy = (g.field(d, "PosX") or 0) + (g.field(d, "CenterX") or 0), (g.field(d, "PosY") or 0) + (g.field(d, "CenterY") or 0)
        if port:
            if kind not in ("*INP", "*OUT", "INP_PAC"):
                notes.append("%s (%s): a source with a number. Here it is a plain port with that number and impedance" % (n, kind))
            num = int(s["size"][2]) + 1 if s else int(re.sub(r"\D", "", n) or 1)
            at, typed = (ox, oy), entry.get("ZO") or entry.get("R") or ""
            standard = any(q.get("XName") == "ZO" and str(g.field(q, "Default")) in ("1", "True") for q in g.items(p, "PartParam"))       # then what is typed does not count
            ohm = 50 if standard or not typed else g.number(typed, values)
            if not ohm:
                notes.append("%s (%s): its impedance %s is no plain number. Here it is 50 ohm" % (n, kind, typed))
            more = {k: t for k, t in what_it_says(p)[1].items() if k not in ("PORT", "ZO", "R", "ZFreq") and not (k == "VDC" and g.number(entry.get(k) or "", values) == 0)}
            out.append(Element(n, "PORT", net[:1], int(deg), at, [at], {}, ohm or 50, num, model=(kind, more, [])))
            text = next((str(g.field(q, "DataEntry") or repr(g.field(q, "Data"))) for q in parameters(p) if q.get("XName") == "VDC"), "")
            if "VDC" in more and g.number(text, values):
                lifted[n] = (text, g.number(text, values))
            elif kind == "INP_VPULSE" and g.number(entry.get("V1") or "", values):      # a pulse begins at V1, and that is its direct voltage
                lifted[n] = (entry["V1"], g.number(entry["V1"], values))
            continue
        if pin:                                                     # Lp, Rpack, then Rpin with Cp beside it
            off.setdefault(g.field(p, "Model"), []).append(n)
            mid, step = [n + "#1", n + "#2"], 1000 / 3
            count.update(mid * 2)
            for k, (par, letter, a, b, aside) in enumerate((("Lp", "L", 0, 1, 0), ("Rpack", "R", 1, 2, 0), ("Rpin", "R", 2, 3, 0), ("Cp", "C", 2, 3, 1))):
                chain = [net[0], *mid, net[1]]
                at = [(ox + turn(q, deg)[0], oy + turn(q, deg)[1]) for q in (((a + b) / 2 * step, (-aside if flip else aside) * step), (a * step, 0), (b * step, 0))]
                v = g.number(entry[par], values)
                if v is not None:
                    out.append(Element("%s_%s" % (n, par), letter, [chain[a], chain[b]], int(deg), at[0], at[1:], {}, v if letter == "R" else 0.0, 0, (entry[par], v)))
                else:
                    notes.append("%s (%s): %s has no value, left out. The circuit is not complete without it" % (n, kind, par))
            continue
        if kind == "MVH" and back:
            ox, oy, deg, exact = ox + put((2000 / 3, 0))[0], oy + put((2000 / 3, 0))[1], (deg + 180) % 360, exact + 180
        places, middle = SHAPE[kind]
        if g.field(d, "Symbol") in SHORT:
            long = SHORT[g.field(d, "Symbol")]
            places, middle = [(0, 0), (long, 0)], (long / 2, 0)
        world = [(ox + put(q)[0], oy + put(q)[1]) for q in (middle, *places)]
        sizes = {k: (n, k, entry.get(k), s["size"][i] if s else None) for k, i in SIZES.get(kind, {}).items()}
        if kind in ("MCR", "MTE"):                                  # they can take the widths from the lines that they join
            for k, i in (("W1", 0), ("W2", 2)) if kind == "MCR" else (("W1", 0), ("W2", 1), ("WS", 2)):
                own = widths.get(net[i])
                if own and (kind == "MCR" or not sizes[k][2]) and sizes[k][3] is not None and abs(own[3] - sizes[k][3]) < 1e-6:
                    sizes[k] = own
        if kind in ("MST", "MEN"):
            sizes = {"W%d" % (i + 1): widths.get(k, (None,) * 4) for i, k in enumerate(net)}
        if any(mm is None for _, _, _, mm in sizes.values()):
            left_out(n, p, "%s (%s): left out, a size is missing. The circuit is not complete without it" % (n, kind))
            continue
        net, own, sizes, deg = upright(kind, net, world[1:], sizes, int(deg), flip)
        out.append(Element(n, kind, net, deg, world[0], own, sizes, value[1] if kind == "R" else 0.0, 0, value,
                        kind == "MBN" and g.number(entry.get("OPTION") or "0", values) == 1, line, flip))
    boxes = [p for p, _, _ in unknown if p.kind == "BOX"]
    known = [p for p in out if isinstance(p, Element)] + [p for p, _, _ in unknown if p.kind == "GND"]
    find_pins(boxes, raw, there, known, ends)
    for i, (box, note, text) in reversed(list(enumerate(unknown))):         # those that every program has are no placeholders
        if box.kind != "BOX":
            continue
        real = as_device(box, raw[box.name], values)
        if isinstance(real, str):
            box.model[1].update({"Why it is only a box": real} if real else {})
            continue
        if len(real.nets) == 1:                                             # a source with one pin has the other one on ground
            end = free_way(real.pins[0], [q for p in known + boxes for q in p.pins if q], wires) if real.pins[0] else None
            real = replace(real, nets=real.nets + [EARTH], pins=[real.pins[0], end], at=tuple((a + b) / 2 for a, b in zip(real.pins[0], end)) if end else real.at)
            if end:
                out.append(Element("G_" + box.name, "GND", [EARTH], 0, end, [end], {}))
        elif all(real.pins):
            real = replace(real, at=tuple((min(q[k] for q in real.pins) + max(q[k] for q in real.pins)) / 2 for k in (0, 1)))
        found, new = leads(real, raw[box.name], values), [real]
        if found and all(real.pins):
            every = [q for w, _ in wires for q in w] + [q for p in known + boxes for q in p.pins if q]
            new, more = with_leads(real, found, min(q[0] for q in every) + 2000, max(q[1] for q in every) + 3500)
            wires = wires + more
        elif found:                                                         # it will be laid out anew
            inside = [("%s_%s_inside" % (box.name, k) if k in found else n) for k, n in zip("bce", real.nets)]
            new = [replace(real, nets=inside)] + [Element("L%s_%s" % (k, box.name), "L", [real.nets["bce".index(k)], "%s_%s_inside" % (box.name, k)], 0, real.at, [None, None], {}, value=v) for k, v in found.items()]
        q = new[0] if new[0].kind == real.kind else new[-1]
        cjs = q.device.get("Cjs", ("0", 0))
        ground = box.nets[3] if len(box.nets) == 4 else EARTH
        if ground != EARTH and count[ground] < 2:                           # a substrate that hangs in the air does nothing
            q.device["Cjs"] = cjs = ("0", 0)
        if cjs[1] > 0:                                                      # to ground. circuitRF has no such parameter and Qucs-S another node for it
            net, name = q.nets[1], q.nets[1] if q.nets[1].endswith("_inside") else box.name + "_c"
            q.device["Cjs"] = ("0", 0)
            diode = Element("Dsub_" + box.name, "D", [ground, net], 0, q.at, [None, None], {}, model=("substrate of " + box.name, {}, []), device={
                **{k: ("%g" % u, u) for k, u in devices.DIODE.items()}, "Is": ("1e-30", 1e-30), "Cjo": cjs, "Vj": q.device["Vjs"], "M": q.device["Mjs"], **{k: q.device[k] for k in ("Fc", "Area", "Temp", "Tnom")}})
            if all(q.pins):
                every = [v for w, _ in wires for v in w] + [v for p in known + boxes + new for v in p.pins if v]
                x, y = min(v[0] for v in every) + 6000 if found else min(v[0] for v in every) + 2000, max(v[1] for v in every) + 1500 - 2500 * bool(found)
                diode.pins, diode.at = [(x, y + 500), (x, y - 500)], (x, y)
                wires = wires + [([(x, y - 500), (x, y - 1000)], name), (named(q.pins[1], (1, 0) if found else (q.at[0] - q.pins[1][0], q.at[1] - q.pins[1][1])), name)]
                if ground == EARTH:
                    new.append(Element("G_Dsub_" + box.name, "GND", [EARTH], 0, diode.pins[0], [diode.pins[0]], {}))
                elif box.pins[3]:
                    wires = wires + [([(x, y + 500), (x, y + 1000)], box.name + "_s"), (named(box.pins[3], (q.at[0] - box.pins[3][0], q.at[1] - box.pins[3][1])), box.name + "_s")]
                else:
                    q.pins = [None] * 3
            new.append(diode)
            count.update({net: 1, ground: 1 + (ground == EARTH)})
            notes.append("%s (%s): the capacitance of its substrate, Cjs, is drawn as the diode Dsub_%s%s" % (box.name, real.model[0], box.name, " to ground" if ground == EARTH else ""))
        if found:
            count.update({"%s_%s_inside" % (box.name, k): 2 for k in found})
            notes.append("%s (%s): its lead inductances are drawn as %s" % (box.name, real.model[0], ", ".join("L%s_%s" % (k, box.name) for k in found)))
        out += new
        notes.remove(note)
        if text:
            out.remove(text)
        del unknown[i]
    if any(isinstance(p, Element) and p.kind in devices.USUAL for p in out):       # their grounds are no longer beside placeholders only
        out += [p for p, _, _ in unknown if p.kind == "GND"]
        unknown[:] = [u for u in unknown if u[0].kind != "GND"]
    wires = together(out + [p for p, _, _ in unknown], wires)
    for k, n in ideal.items():
        notes.append("%s (%s): ideal, without the pads and parasitics of the model" % (", ".join(n), k))
    for k, n in off.items():
        notes.append("%s (%s): drawn as Lp and Rpack in series with Rpin, and Cp across Rpin. That model is not in the workspace; its parts are taken from "
                          "their names" % (", ".join(n), k))
    board = Board(metal["substrate"], [tuple(x) for x in diel], metal["copper"], metal["rough"], substrate)
    return Schematic(design.get("XName") or "", out, wires, count, formulas, board, band, notes, "Genesys", unknown, lifted)


def put_in(sch, u, inner):
    """Draw `inner` below the schematic in place of the box of `u`, joined by net names. Returns why not, or ""."""
    box, note, text = u
    ports = {p.num: p for p in inner.parts if isinstance(p, Element) and p.kind == "PORT"}
    outer = list(zip(box.nets, box.pins, box.model[2]))
    if len(outer) == len(ports) + 1 and outer[-1][0] == EARTH:              # the third pin of a two-port is ground, which is one net everywhere
        outer.pop()
    if len(ports) != sum(isinstance(p, Element) and p.kind == "PORT" for p in inner.parts) or not set(range(1, len(outer) + 1)) <= set(ports):
        return "its %d pins are not the ports of the design inside" % len(outer)
    ends = [ports[i + 1].nets[0] for i in range(len(outer))]
    if EARTH in ends or len(set(ends)) < len(ends):
        return "the design inside joins its ports to each other or to ground"
    if any(isinstance(p, Element) and p.sizes for p in inner.parts) and inner.board and sch.board and inner.board.name != sch.board.name:
        return "the design inside is on another substrate, %s" % inner.board.name
    here = re.sub(r"\W", "_", box.name) + "_"
    nets = {**{ports[k].nets[0]: here + "open%d" % k for k in ports}, **{n: o[0] for n, o in zip(ends, outer)}, EARTH: EARTH}
    points = lambda s: [q for w, _ in s.wires for q in w] + [q for p in s.parts if isinstance(p, Element) for q in p.pins if q]
    old, new = points(sch) + [q for p, _, _ in sch.unknown for q in p.pins if q] or [(0, 0)], points(inner) or [(0, 0)]
    dx, dy = min(q[0] for q in old) - min(q[0] for q in new), max(q[1] for q in old) + 3000 - min(q[1] for q in new)
    move = lambda q: q and (q[0] + dx, q[1] + dy)
    plain = lambda x: ("%.12g" % x[1], x[1]) if len(x) == 2 and x[1] is not None else x       # its equations hold only inside
    taken, parts, wires = {p.name for p in sch.parts if isinstance(p, Element)} | {p.name for p, _, _ in sch.unknown}, [], []

    def moved(p):
        name = here + p.name
        while name in taken:
            name += "_"
        taken.add(name)
        return replace(p, name=name, nets=[nets.get(n, here + n) for n in p.nets], at=move(p.at), pins=[move(q) for q in p.pins], value=plain(p.value),
                       sizes={k: (here + s[0], s[1], "%.12g" % (s[3] / 1e3) if s[3] is not None else s[2], s[3]) for k, s in p.sizes.items()},
                       line={k: plain(x) for k, x in p.line.items()}, device={k: plain(x) for k, x in p.device.items()})
    for p in inner.parts:
        if isinstance(p, Element) and p.kind != "PORT":
            parts.append(moved(p))
    held = [q for p in inner.parts + [u[0] for u in inner.unknown] if isinstance(p, Element) for q in p.pins if q]
    net = Wiring([x for w, _ in inner.wires for x in zip(w, w[1:])], [(w[0], t) for w, t in inner.wires if t], held)
    earth = {net.root(ports[i + 1].at) for i, o in enumerate(outer) if o[0] == EARTH}
    drawn, middle = [], box.at
    for w, t in inner.wires:                                                # a net that is ground outside: ground signs in place of its name
        if t and net.root(w[0]) in earth:
            end = move(next((q for q in (w[-1], w[0]) if q not in held), w[-1]))
            parts.append(Element("G_%s%d" % (here, len(parts)), "GND", [EARTH], 0, end, [end], {}))
            t = ""
        drawn.append(([move(q) for q in w], t and here + t))
    for i, (net, pin, name) in enumerate(outer):
        q, label = ports[i + 1], here + (re.sub(r"\W", "_", name) or str(i + 1))
        way, a = turn((500, 0), q.deg), move(q.at)
        end = (a[0] + way[0], a[1] + way[1])
        wires.append(([a, end], "" if net == EARTH else label))
        if net == EARTH:
            parts.append(Element("G_" + label, "GND", [EARTH], 0, end, [end], {}))
        elif pin:
            wires.append((named(pin, (middle[0] - pin[0], middle[1] - pin[1])), label))
        else:
            box.at = None                                                   # the places of its pins are not known: the sheet is laid out anew
    if box.at is None:
        parts = [replace(p, pins=[None] * len(p.pins)) if p.kind in devices.USUAL or p.kind in "RLC" else p for p in parts]
    sch.wires = sch.wires + drawn + wires
    if box.at:
        parts.append(("%s (%s) is drawn below: %s" % (box.name, box.model[0], here), (middle[0] - 500, middle[1] - 700)))
    sch.unknown.remove(u)
    sch.notes.remove(note)
    if text:
        sch.parts.remove(text)
    for p, n, t in inner.unknown:                                           # what is not known inside is not known here
        t = t and (here + t[0], move(t[1]))
        sch.unknown.append((moved(p), n and here + n, t))                   # a ground sign that only boxes are on has no note
        parts += [t] if t else []
        sch.notes += [here + n] if n else []
    if any(p.kind == "GND" for p in parts if isinstance(p, Element)) or any(p.kind in devices.USUAL for p in parts if isinstance(p, Element)):
        parts += [p for p, _, _ in sch.unknown if p.kind == "GND"]
        sch.unknown[:] = [x for x in sch.unknown if x[0].kind != "GND"]
    sch.parts += parts
    sch.count = Counter(n for p in [p for p in sch.parts if isinstance(p, Element)] + [p for p, _, _ in sch.unknown] for n in p.nets)
    sch.notes.append("%s (%s): drawn as what it holds, %d parts with names from %s" % (box.name, box.model[0], sum(isinstance(p, Element) and p.kind != "GND" for p in parts), here))
    sch.notes += ["%s: %s" % (box.name, n) for n in inner.notes if n not in [x[1] for x in inner.unknown] and ": ideal, " not in n and "names a substrate" not in n]
    return ""


NETWORKS = {"SRX": "RLC"}                                                   # one part in Genesys: R, L and C in series


def network(model, box, names):
    """What such a part holds, as a design: R, L and C in a row. Or in words why not."""
    letters = NETWORKS[model]
    parts, n, wires = [(k, k, "%d %d" % (i, i + 1), 1000 * i, 0) for i, k in enumerate(letters)], len(letters), []
    d = g.ET.Element("Item", Type="Design", XName=model)

    def put(e, **places):
        for k, v in places.items():
            x = g.ET.SubElement(e, k)
            g.ET.SubElement(x, "T").text, g.ET.SubElement(x, "D").text = "Double", str(v)

    for name, kind, nets, par, value, x, y, turned in [("Port_1", "*INP", "0", "", "", 0, 0, 180), ("Port_2", "*OUT", str(n), "", "", 1000 * n, 0, 0)] + [
            (par, {"R": "RES", "L": "IND", "C": "CAP"}[k], nets, k, g.number(box.get(par) or "", names), x, y, 0) for k, par, nets, x, y in parts]:
        if value is None:
            return "its %s%s cannot be worked out" % (par and name, " = " + box[name] if box.get(name) else "")
        e = g.ET.SubElement(d, "Item", Type="Part", XName=name)
        g.ET.SubElement(e, "Model").text = kind
        g.ET.SubElement(e, "Netlist").text = "|".join("Term_%d,%s" % (i + 1, q) for i, q in enumerate(nets.split()))
        if par:
            g.ET.SubElement(g.ET.SubElement(e, "Item", Type="PartParam", XName=par), "DataEntry").text = "%.12g" % value
        s = g.ET.SubElement(d, "Item", Type="SchPart", XName="s" + name)
        g.ET.SubElement(s, "Designator").text = name
        put(s, PosX=x, PosY=y, Rotate=turned, Mirror=0)
    return d, wires


# A centre tap: two transformers with their primaries side by side. Pins of the part: primary 1 and 3, secondary 2 and 4, the tap 5
CENTRE_TAP = """<Item Type="Design" XName="TRFCT"><Item Type="Parameters"><Item Type="ParamSet">%s</Item></Item>%s</Item>""" % (
    "".join('<Item Type="PartParam" XName="%s"><DataEntry>1</DataEntry></Item>' % k for k in ("P", "S1", "S2")),
    "".join('<Item Type="Part" XName="%s"><Model>%s</Model><Netlist>%s</Netlist>%s</Item>' % (
        n, m, "|".join("Term_%d,%s" % (i + 1, k) for i, k in enumerate(nets.split())), "".join('<Item Type="PartParam" XName="%s"><DataEntry>%s</DataEntry></Item>' % x for x in par))
        for n, m, nets, par in [("Port_%d" % k, "*INP", str(k), ()) for k in range(1, 6)] + [("T1", "TRF", "1 2 3 5", (("P", "P"), ("S", "S1"))), ("T2", "TRF", "1 5 3 4", (("P", "P"), ("S", "S2")))]))


def load(path):
    """[(name of the design, its Schematic, or in words why there is none)] of a workspace. The sizes are those of the schematic, also where a layout has others."""
    root, out = g.load(path), []
    _, everywhere = g.values(root)
    subs = g.substrates(root)
    designs = {"TRFCT": g.ET.fromstring(CENTRE_TAP), **{d.get("XName"): d for d in g.items(root, "Design")}}

    def design_of(model):
        """A part can name a design with the library that it came from: AB1@Library is the design AB1, if it is here."""
        return model if model in designs else model.split("@")[0]

    def inside(box, d, outer, above):
        """What a part holds that is itself a design of the workspace, as a Schematic; or in words why it cannot be drawn."""
        model = d.get("XName")
        if model in above:
            return "it holds itself"
        names, formulas = g.own_values(d, root, everywhere)
        usual = {q.get("XName"): q for e in g.items(d, "Parameters") for s in g.items(e, "ParamSet") for q in g.items(s, "PartParam")}
        given = {k.lower(): g.number(str(g.field(q, "DataEntry") or repr(g.field(q, "Data"))), names) for k, q in usual.items()}
        given.update({k.lower(): g.number(t, outer) for k, t in box.items() if t})
        given = {k: v for k, v in given.items() if v is not None}
        names.update(given)
        formulas = {**formulas, **{k: ("%.12g" % v, v) for k, v in given.items()}}
        board = g.named_board(d, subs, names)
        if isinstance(board, str):
            return board
        drawn = {g.field(p, "Designator") for p in g.items(d, "SchPart")}
        listed = [p.get("XName") for p in g.items(d, "Part") if p.get("XName") not in drawn]
        if listed:                                                          # a model from a library is a list without a drawing: any places will do, it is laid out below
            d = copy.deepcopy(d)
            for i, n in enumerate(listed):
                s = g.ET.SubElement(d, "Item", Type="SchPart", XName="s" + n)
                g.ET.SubElement(s, "Designator").text = n
                for k, v in (("PosX", 5000 * i), ("PosY", 50000)):
                    e = g.ET.SubElement(s, k)
                    g.ET.SubElement(e, "T").text, g.ET.SubElement(e, "D").text = "Double", str(v)
        s = read(d, dict(shapes=g.sized(d, names)["shapes"]), board[0], board[1], formulas, board[2], (1, 2), designs)
        flatten(s, d, names, (*above, model))
        rename(s)
        s.board = s.board if board[2] else None
        if not listed and all(q for p in s.parts + [u[0] for u in s.unknown] if isinstance(p, Element) for q in p.pins):
            return s
        notes = {p.name: note for p, note, _ in s.unknown}
        t = with_names(with_placeholders(s))
        t.notes, t.unknown = s.notes, [(p, notes[p.name], None) for p in t.parts if isinstance(p, Element) and p.name in notes]
        t.parts = [p for p in t.parts if not (isinstance(p, Element) and p.name in notes)]
        return t

    def flatten(sch, design, names, above):
        """Draw what the parts hold that are designs themselves."""
        raw = {p.get("XName"): p for p in g.items(design, "Part")}
        for u in [u for u in sch.unknown if u[0].kind == "BOX" and (design_of(u[0].model[0]) in designs or u[0].model[0] in NETWORKS)]:
            box, given = u[0], {}
            if box.model[0] not in designs and box.model[0] in NETWORKS:
                why = network(box.model[0], g.entries(raw[box.name]), names)
                if not isinstance(why, str):
                    s = read(why[0], dict(shapes=[]), dict(substrate="", copper=0, rough=0), [], {}, {}, (1, 2))
                    s.wires = s.wires + [([(x, y), (x + a, y + b)], "") for x, y, a, b in why[1]]
                    s.board = None
                    why = put_in(sch, u, s)
                if why:
                    box.model[1]["Why it is only a box"] = why
                continue
            for q in parameters(raw[box.name]):
                given[q.get("XName")] = str(g.field(q, "DataEntry") or (repr(g.field(q, "Data")) if g.field(q, "Data") is not None else ""))
            if box.model[0] == "TRFCT" and g.number(given.get("OPTION") or "0", names) != 0:
                box.model[1]["Why it is only a box"] = "its OPTION is not known here"
                continue
            inner = inside(given, designs[design_of(box.model[0])], names, above)
            why = inner if isinstance(inner, str) else put_in(sch, u, inner)
            if why:
                box.model[1]["Why it is only a box"] = why

    for d in g.items(root, "Design"):
        names, formulas = g.own_values(d, root, everywhere)
        name, why = d.get("XName"), g.drawable(d, names, root)
        board = g.named_board(d, subs, names) if not why else ""
        if why or isinstance(board, str):
            out.append((g.safe(name), "" if why == "nothing" else why or board))
            continue
        top, diel, typed, known = board
        # the sizes of the schematic. Where it has none that can be worked out, those of the layout
        own, drawn = g.sized(d, names)["shapes"], in_layout(d)
        have = {s["part"] for s in own}
        gone = [n for n in drawn if n not in have and drawn[n]["shape"] in ("*Line", "*Taper", "*CPN", "*Tee3", "*Via", "*Bend", "*Cross")]
        sch = read(d, dict(shapes=own + [drawn[n] for n in gone]), top, diel, formulas, typed, g.band(name, root) or g.asked_band(name, root, names), designs)
        flatten(sch, d, names, (name,))
        lift_all(sch)
        if gone:
            sch.notes.append("%s: their sizes cannot be worked out from the schematic. They are those of the layout" % ", ".join(gone))
        sch.name = g.safe(name)
        if not known and not any(p.sizes for p in sch.parts if isinstance(p, Element)):
            sch.board = None                                                # R, L and C only: there is no board to speak of
        elif not typed:
            sch.notes.append("no part names a substrate: the one here means nothing")
        sch.notes += other_sizes(d, drawn, names)
        rename(sch)
        out.append((sch.name, sch))
    return out


def rename(sch):
    """Names of parts such as 'C!1' become 'C_1', which every program takes."""
    parts = [p for p in sch.parts if isinstance(p, Element)] + [p for p, _, _ in sch.unknown]
    used, new = {p.name for p in parts}, {}
    for p in parts:
        if re.search(r"[^\w#]", p.name):
            name = re.sub(r"[^\w#]", "_", p.name)
            while name in used:
                name += "_"
            used.add(name)
            new[p.name] = name
    for p in parts:
        p.name = new.get(p.name, p.name)
        p.sizes = {k: (new.get(s[0], s[0]), *s[1:]) for k, s in p.sizes.items()}


def in_layout(d):
    """{part: its shape} in the layouts of a design."""
    have = {}
    for b in [b for b in (g.field(l, "OLDDATA") for l in g.items(d, "Layout")) if hasattr(b, "tobytes")]:
        try:
            have.update({s["part"]: s for s in g.layout(b)["shapes"]})
        except (ValueError, IndexError, g.struct.error):
            continue
    return have


def expected(sch):
    """{part: its nets in the order of its pins}. A via has its ground as the second one."""
    return {p.name: (*p.nets, EARTH) if p.kind == "MVH" else tuple(p.nets) for p in sch.parts if isinstance(p, Element) and p.kind != "GND"}


def drawn_apart(sch):
    """Notes on parts whose pins are not joined in the drawing as in the list of connections. Genesys makes the list again from the drawing."""
    spot = lambda q: (round(q[0]), round(q[1]))
    net = Wiring([(spot(a), spot(b)) for points, _ in sch.wires for a, b in zip(points, points[1:])], [(spot(points[0]), t) for points, t in sch.wires if t], [spot(q) for p in sch.parts if isinstance(p, Element) for q in p.pins])
    drawn = {p.name: [net.root(spot(q)) for q in p.pins] for p in sch.parts if isinstance(p, Element) and p.kind != "GND"}
    ground = {net.root(spot(p.pins[0])) for p in sch.parts if isinstance(p, Element) and p.kind == "GND"}
    return same_nets({p.name: p.nets for p in sch.parts if isinstance(p, Element) and p.kind != "GND"}, {n: ["0" if r in ground else r for r in v] for n, v in drawn.items()}, "the drawing", "0")


STALE = "%d sizes are not the same in the schematic and in the layout: %s%s. The layout is probably older: tuned after its parts were connected the last time. Each is translated as it is"


def other_sizes(design, drawn, names):
    """Notes on lines whose size in the layout is not that of the schematic. drawn: {part: its shape in the layout}."""
    other = []
    for s in g.sized(design, names)["shapes"]:
        kind, there = {"*Line": "MLI", "*Taper": "MTAPER", "*CPN": "MCP", "*Tee3": "MTE"}.get(s["shape"]), drawn.get(s["part"])
        if kind and there and there["shape"] == s["shape"]:
            other += ["%s %s %.4g mm, layout %.4g" % (s["part"], k, s["size"][i], there["size"][i]) for k, i in SIZES[kind].items()
                      if abs(s["size"][i] - there["size"][i]) > 1e-4 + 1e-4 * abs(s["size"][i])]
    return [STALE % (len(other), "; ".join(other[:3]), " and more" if len(other) > 3 else "")] if other else []
