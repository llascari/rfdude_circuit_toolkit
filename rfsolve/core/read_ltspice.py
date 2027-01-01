"""LTspice schematics that somebody drew (`.asc`) as a `Schematic`. Those that rfsolve wrote have parts and ports of their own: `ltspice_drawing`.

LTspice has no ports. They come from the `.net` line, or from the only source with an AC value: its impedance is its Rser, or a resistor in series behind it. The second port
is then the load, a resistor to ground called Rload, RL, Rout or Ro, or on the net out. What was taken is said in a note. Whatever changes the circuit and cannot be read is named, never skipped.
"""
import math
import re
from collections import Counter
from pathlib import Path

import devices
import ltspice
from formats.records import Element, Refused, Schematic
from formulas import number
from schematic import EARTH
from wiring import Wiring, plain_names, unused
from write_ltspice import turned

UNITS = 0.096                                                               # LTspice's units in one of ours: its transistor is as large as ours then
C0 = 299792458
SI = {"t": 1e12, "g": 1e9, "meg": 1e6, "k": 1e3, "m": 1e-3, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15, "mil": 25.4e-6, "": 1.0}
VALUE = r"(\d+\.?\d*(?:e[-+]?\d+)?|\.\d+(?:e[-+]?\d+)?)(meg|mil|[tgkmuµμnpf]?)[a-zµμΩ%°]*"
UP, STAND, BIP, FET = [(16, 0), (16, 64)], [(16, 16), (16, 96)], [(0, 48), (64, 0), (64, 96)], [(0, 64), (48, 0), (48, 96)]
MOS = [(0, 80), (48, 0), (48, 96)]
# symbol of LTspice: kind here, its pins in the order of that kind
KNOWN = {"res": ("R", STAND), "res2": ("R", UP), "cap": ("C", UP), "polcap": ("C", UP), "ind": ("L", STAND), "ind2": ("L", STAND), **dict.fromkeys(("diode", "schottky", "zener", "led", "varactor"), ("D", UP)),
         **dict.fromkeys(("voltage", "battery", "signal"), ("VSRC", [(0, 16), (0, 96)])), "current": ("ISRC", [(0, 0), (0, 80)]), **dict.fromkeys(("npn", "npn2", "npn3"), ("NPN", BIP)), **dict.fromkeys(("pnp", "pnp2"), ("PNP", BIP)),
         "njf": ("NJF", FET), "nmos": ("NMOS", MOS + [(48, 96)]), "nmos4": ("NMOS", MOS + [(48, 48)]), "tline": ("TLP", [(-48, -16), (48, -16), (-48, 16), (48, 16)])}
OTHER = {"cj0": "Cjo", "cj": "Cjo", "vt0": "Vto", "va": "Vaf", "ik": "Ikf", "vb": "Var", "pe": "Vje", "me": "Mje", "pc": "Vjc", "mc": "Mjc", "ps": "Vjs", "ms": "Mjs", "ccs": "Cjs", "pt": "Xti", "uo": "U0"}      # second names in SPICE
TOLD = {"mfg", "type", "vceo", "icrating", "iave", "vpk", "ipk", "irms", "vds", "ron_", "qg", "level"}        # only for people
FLAWS = {"R": (), "C": ("rser", "lser", "rpar", "cpar", "rlshunt"), "L": ("rser", "rpar", "cpar")}          # what LTspice keeps inside a part
SMALL = 1e-3                                                                # ohm: the resistance that LTspice gives an inductor anyway
LOAD = re.compile(r"R_?(load|l|out|o)$", re.I)


def words(path):
    b = Path(path).read_bytes()
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return b.decode("utf-16", "replace")
    if b[1:2] == b"\0":
        return b.decode("utf-16-le", "replace")
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("cp1252", "replace")


def formula(text):
    """A value or an expression with SPICE's suffixes, as a formula in SI units."""
    text = re.sub(r"(?i)(?<![\w.])pi(?!\w)", "%.15g" % math.pi, text.strip().strip("{}'\"").strip())
    return re.sub(r"(?<![\w.])" + VALUE + r"(?![\w.(])", lambda m: "%.12g" % (float(m[1]) * SI[m[2].lower()]), text, flags=re.I)


def pairs(text):
    """{name in lower case: text} of a list a=1 b={x*2} c = 3."""
    return {m[1].lower(): m[2] for m in re.finditer(r"([A-Za-z_]\w*)\s*=\s*(\{[^}]*\}|[^\s,)]+)", text)}


def symbol_file(name, folder):
    """The .asy of a symbol, beside the schematic or in the library of LTspice."""
    if not name or "/" in name or ".." in name:
        return None
    here = [f for f in folder.glob("*.asy") if f.stem.lower() == name.lower()]
    return here[0] if here else next((f for d in library("sym") for f in d.rglob("*.asy") if f.stem.lower() == name.lower()), None)


def library(what):
    return sorted(ltspice.ROOM.glob("drive_c/users/*/AppData/Local/LTspice/lib/" + what))


def models_in(text):
    out = {}
    for m in re.finditer(r"(?im)^\s*\.model\s+(\S+)\s+([A-Za-z]\w*)[ \t]*\(?(.*?)\)?\s*$", re.sub(r"\r?\n\s*\+", " ", text.replace("\r", ""))):
        out.setdefault(m[1].lower(), (m[2].upper(), pairs(m[3])))
    return out


def library_model(name):
    """The model of a part that LTspice's own library has, if it is on this computer."""
    for d in library("cmp"):
        for f in sorted(d.glob("standard.*")):
            if name.lower() in words(f).lower():
                found = models_in(words(f)).get(name.lower())
                if found:
                    return found
    return None


def device(kind, value, extra, models, values):
    """({parameter: (formula, number)}, what else is said, [why it cannot be])"""
    if kind in ("VSRC", "ISRC"):
        rest = re.sub(r"[A-Za-z]\w*\s*=\s*(\{[^}]*\}|\S+)", " ", value)        # without Rser=50
        rest = re.sub(r"(?i)\bac\b(\s*(\{[^}]*\}|[-+]?[\d.][^\s(]*)){0,2}", " ", rest)      # and without the size and phase of the AC value
        m = re.match(r"(?i)\s*(?:dc\s+)?(?:(sine|pulse|exp|sffm)\s*\(\s*)?(\{[^}]*\}|[-+]?[\w.µμ]+)?", rest)      # of a wave: its first value
        text = m[2] or "0"
        if re.match(r"(?i)pwl|wavefile|r=|v=|i=", text):
            return {}, {}, ["its value %s is no number" % value.strip()]
        return devices.stated(kind, {"VDC" if kind == "VSRC" else "I": (formula(text), 0, text)}, values)
    name = (value.split() or [""])[0]
    kinds = {"D": "D", "NPN": "NPN", "PNP": "PNP", "NJF": "NJF", "NMOS": "NMOS"}
    model = models.get(name.lower()) or ((kinds[kind], {}) if name.upper() in ("", kinds[kind]) else library_model(name))
    if not model:
        return {}, {}, ["the values of its model %s are not in the file" % name]
    if model[0] != kinds[kind]:
        return {}, {}, ["its model %s is a %s" % (name, model[0])]
    given = dict(model[1])
    if kind == "D" and {"ron", "roff", "vfwd"} & set(given):
        return {}, {}, ["its model %s is LTspice's diode of straight lines" % name]
    if kind == "NMOS" and given.get("level", "1") != "1":
        return {}, {}, ["its model %s is of level %s" % (name, given["level"])]
    rest = " ".join(value.split()[1:]) + " " + extra
    given.update({k: v for k, v in pairs(rest).items() if k in ("area", "w", "l", "ad", "as", "pd", "ps", "m")} if kind == "NMOS" else {"area": v for v in [pairs(rest).get("area") or (re.findall(r"(?<![\w=.])[\d.]+(?=\s|$)", rest) or [""])[0]] if v})
    if kind == "NMOS" and "tox" not in given:
        given["tox"] = "0"
        given.setdefault("kp", "2e-5")
    right = {k.lower(): k for k in (*devices.USUAL[kind], "U0", "Nsub", "Nss", "Tpg", "Rsh", "Nrd", "Nrs")}
    own = devices.OWN.get(kind, {})
    said = {}
    for k, v in given.items():
        k = right.get(k) or (OTHER[k] if k in OTHER and OTHER[k].lower() in right else k)
        if k not in TOLD:
            said[own.get(k, k)] = (formula(v), 0, v)
    return devices.stated(kind, said, values)


def read(path):
    path = Path(path)
    text = words(path).replace("\r", "")
    if not re.match(r"\s*Version 4", text):
        raise Refused("%s is no schematic of LTspice 4 or later." % path.name)
    wires, labels, found, lines = [], [], [], []
    for line in text.splitlines():
        w = line.split()
        if not w:
            continue
        if w[0] == "WIRE":
            wires.append(((int(w[1]), int(w[2])), (int(w[3]), int(w[4]))))
        elif w[0] == "FLAG":
            labels.append(((int(w[1]), int(w[2])), w[3].lower()))                 # Out and OUT are one net there
        elif w[0] == "SYMBOL":
            m = re.match(r"SYMBOL (.*) (-?\d+) (-?\d+) ([RM])(\d+)", line)
            found.append((re.split(r"[\\/]", m[1])[-1], (int(m[2]), int(m[3])), int(m[5]) // 90, m[4] == "M", {}))
        elif w[0] == "SYMATTR" and len(w) > 2:
            found[-1][4][w[1]] = line.split(" ", 2)[2].strip()
        elif w[0] == "TEXT" and "!" in line:
            lines += re.sub(r"\n\s*\+", " ", line.split("!", 1)[1].replace("\\n", "\n")).split("\n")
    lines = [t.split(";")[0].strip() for t in lines]
    lines = [t for t in lines if t and t[0] != "*"]
    says = {}
    for t in lines:
        if re.match(r"(?i)\.params?\s", t):
            says.update({k: formula(v) for k, v in pairs(t).items()})
    values = {}
    for _ in says:
        values.update({k: v for k, t in says.items() if (v := number(t, values)) is not None})
    models, notes, unknown = models_in("\n".join(lines)), [], []
    gone = lambda name, why: "%s: %s. The circuit is not complete without it" % (name, why)

    # places
    places, files = [], {}
    for name, at, turns, mirror, a in found:
        own, order = KNOWN.get(name.lower(), (None, None))[1], None
        if own is None:
            f = files.setdefault(name, symbol_file(name, path.parent))
            pins = sorted(re.findall(r"PIN (-?\d+) (-?\d+) .*\n(?:PINATTR PinName (.*)\n)?(?:PINATTR SpiceOrder (\d+))?", words(f).replace("\r", "")), key=lambda m: int(m[3] or 0)) if f else []
            own, order = [(int(m[0]), int(m[1])) for m in pins], [m[2] or str(i + 1) for i, m in enumerate(pins)]
        places.append(([(round(at[0] + x), round(at[1] + y)) for x, y in (turned(q, turns, mirror) for q in own)], order))
    net = Wiring(wires, labels, [q for p, _ in places for q in p])
    earth = {net.root(p) for p, n in labels if n == "0"}
    clean = plain_names(n for _, n in labels)
    label = {net.root(p): clean[n] for p, n in labels if n != "0"}
    seen, free = {}, unused(label.values())
    on = lambda p: EARTH if net.root(p) in earth else label.get(net.root(p)) or free % seen.setdefault(net.root(p), len(seen) + 1)
    there = lambda p: (p[0] / UNITS, p[1] / UNITS)
    spot, parts, driven = {}, [], []

    def left_out(p, why, order):
        note = gone("%s (%s)" % (p.name, p.model[0]), "left out" + (", " + why if why else ""))
        notes.append(note)
        if p.nets:
            unknown.append((Element(p.name, "BOX", p.nets, 0, p.at, p.pins, {}, model=(p.model[0], {**p.model[1], **({"Why it is only a box": why} if why else {})}, order or [str(i + 1) for i in range(len(p.nets))])), note, None))
    for (name, _, _, _, a), (pins, order) in zip(found, places):
        kind = KNOWN.get(name.lower(), (None,))[0]
        ref, nets = a.get("InstName", name), [on(p) for p in pins]
        middle = tuple(sum(p[i] for p in pins) / len(pins) for i in (0, 1)) if pins else (0, 0)
        value, extra = " ".join(a.get(k, "") for k in ("Value", "SpiceModel") if k == "Value" or kind is None), " ".join(a.get(k, "") for k in ("Value2", "SpiceLine", "SpiceLine2"))
        said = {k: v for k, v in a.items() if k != "InstName"}
        if re.search(r"\[\d+:\d+\]", ref):                                    # one symbol for several parts
            notes.append(gone(ref, "a row of parts in one symbol, left out"))
            continue
        p = Element(ref, kind or "BOX", nets, 0, there(middle), [there(q) for q in pins], {}, model=(name if kind is None or kind in "RLC" or kind == "TLP" else (value.split() or [name])[0], said, []))
        spot[ref] = pins
        if not kind:
            left_out(p, "" if pins else "its symbol is not here", order)
            continue
        if kind in ("R", "L", "C"):
            t = formula(value if value.startswith("{") else (value.split() or [""])[0])
            v = number(t, values)
            flaws = {k: x for k, x in pairs(value + " " + extra).items() if k in FLAWS[kind]}
            much = [k for k, x in flaws.items() if (number(formula(x), values) or (0 if number(formula(x), values) == 0 else 1)) > (SMALL if k == "rser" else 0)]
            if v is None:
                left_out(p, "its value %s cannot be worked out" % (value or "is missing"), None)
                continue
            if much:
                notes.append(gone(ref, "its %s inside the part left out" % ", ".join("%s = %s" % (k.capitalize(), flaws[k]) for k in much)))
            (x0, y0), (x1, y1) = pins
            p.deg = 0 if x1 > x0 else 180 if x1 < x0 else 90 if y1 > y0 else 270
            p.value, p.ohm, p.model = (t, v), v if kind == "R" else 0.0, ()
        elif kind == "TLP":
            given = {k: number(formula(x), values) for k, x in pairs(value + " " + extra).items()}
            delay = given.get("td") or (given.get("nl", 0.25) / given["f"] if given.get("f") else None)
            if not given.get("z0") or not delay or nets[2:] != [EARTH, EARTH]:
                left_out(p, "only a line with Z0, Td and both lower pins on ground can be read", None)
                continue
            text = {k: formula(x) for k, x in pairs(value + " " + extra).items()}
            (x0, y0), (x1, y1) = pins[:2]
            p = Element(ref, "TLP", nets[:2], 0 if x1 > x0 else 180 if x1 < x0 else 90 if y1 > y0 else 270, there(((x0 + x1) / 2, (y0 + y1) / 2)), [there(q) for q in pins[:2]], {},
                        line={"Z": (text["z0"], given["z0"]), "L": ("%.12g" % (delay * C0), delay * C0), "K": ("1", 1.0)})
            spot[ref] = pins[:2]
        else:
            if kind in ("VSRC", "ISRC") and re.search(r"(?i)\bac\b", value + " " + extra):
                driven.append((p, value + " " + extra))
            p.device, rest, why = device(kind, value + (" " + extra if kind in ("VSRC", "ISRC") else ""), extra, models, values)
            if why:
                left_out(p, ", ".join(why), None)
                continue
            p.model = (p.model[0], rest, [])
        parts.append(p)
    for t in lines:
        if t[0] != ".":
            notes.append(gone(t.split()[0], "a line of SPICE that is no part of the drawing, left out (%s)" % t[:60]))

    ports(parts, driven, [t for t in lines if re.match(r"(?i)\.net\s", t)], values, notes, spot, path.name, clean)

    kept = {net.piece(q) for p in [*parts, *(u for u, _, _ in unknown)] for q in spot[p.name if p.kind != "PORT" else "port%d" % p.num]}
    twice = Counter(n for p, n in {(net.piece(p), n) for p, n in labels if n != "0" and net.piece(p) in kept})
    done = set()
    sheet = [([there(a), there(b)], "") for a, b in wires if net.piece(a) in kept]
    for i, (p, n) in enumerate(labels):
        if net.piece(p) not in kept:
            continue
        if n == "0":
            parts.append(Element("GND%d" % (i + 1), "GND", [EARTH], 0, there(p), [there(p)], {}))
        elif twice[n] > 1 and (net.piece(p), n) not in done:                # the name joins two places of the sheet
            done.add((net.piece(p), n))
            sheet.append(([there(p), (there(p)[0], there(p)[1] - 200)], clean[n]))
    band = None
    for t in lines:
        m = re.match(r"(?i)\.ac\s+(lin|oct|dec)\s+\S+\s+(\S+)\s+(\S+)", t)
        if m:
            lo, hi = (number(formula(x), values) for x in m.groups()[1:])
            if lo and hi and lo < hi:
                band = lo / 1e9, hi / 1e9
            elif lo and lo == hi:
                band = lo / 2e9, 1.5 * lo / 1e9
                notes.append("the file asks for %.6g GHz only: the band here is %.6g to %.6g GHz" % (lo / 1e9, *band))
    count = Counter(n for p in parts for n in p.nets) + Counter(n for u, _, _ in unknown for n in u.nets)
    return Schematic(path.stem, parts, sheet, count, {k: (says[k], v) for k, v in values.items()}, None, band, notes, "LTspice", unknown)


def ports(parts, driven, lines, values, notes, spot, name, clean):
    """Put the ports into `parts`, in place of the source and the load."""
    if len(lines) > 1:
        raise Refused("%s has %d .net lines, so %d circuits. Leave one of them in each file." % (name, len(lines), len(lines)))
    byname = {p.name.lower(): p for p in parts}

    def port(num, old, ohm, keep, more=()):
        """keep: which pin of the old part is that of the port."""
        spot["port%d" % num] = [spot[old.name][keep]]
        for q in (old, *more):
            parts.remove(q)
        parts.append(Element("P%d" % num, "PORT", [old.nets[keep]], 180 if num == 1 else 0, old.pins[keep], [old.pins[keep]], {}, ohm, num))
    given, out = {}, None
    if lines:
        m = re.match(r"(?i)\.net\s+(?:([VI])\(([^)]*)\)\s+)?(\S+)(.*)", lines[0])
        given = {k: number(formula(x), values) for k, x in pairs(m[4]).items()}
        out, sources = (m[1] or "").upper(), [d for d in driven if d[0].name.lower() == m[3].lower()]
        if not sources:
            raise Refused("%s: the source %s of its .net line is not there, or has no AC value." % (name, m[3]))
    else:
        sources = driven
    if len(sources) != 1:
        raise Refused("%s has %s. A port here is one source with an AC value and its resistance (Rser, or a resistor behind it), and a load called Rload; or the line .net V(out) V1 Rin=50 Rout=50." % (
            name, "%d sources with an AC value" % len(sources) if sources else "no source with an AC value, so no port"))
    source, text = sources[0]
    if source not in parts:
        raise Refused("%s: its source %s cannot be read." % (name, source.name))
    hot = 0 if source.nets[1] == EARTH else 1
    if source.nets[1 - hot] != EARTH:
        raise Refused("%s: its source %s does not end on ground." % (name, source.name))
    dc, inner = next(iter(source.device.values()))[1], number(formula(pairs(text).get("rser", "")), values) if "rser" in pairs(text) else None
    if dc:
        notes.append("%s: its direct %s %.6g left out, a port here gives none. The circuit is not complete without it" % (source.name, "voltage" if source.kind == "VSRC" else "current", dc))
    beside = [p for p in parts if p is not source and source.nets[hot] in p.nets]
    ohm = given.get("rin") or inner
    if ohm:
        port(1, source, ohm, hot)
        said = "%s of %.6g ohm" % (source.name, ohm)
    elif len(beside) == 1 and beside[0].kind == "R" and source.kind == "VSRC" and beside[0].value[1] > 0:
        r = beside[0]
        port(1, r, r.value[1], 1 - r.nets.index(source.nets[hot]), (source,))
        said = "%s with %s" % (source.name, r.name)
    else:
        raise Refused("%s: the source %s has no resistance, so it is no port. Give it Rser=50, or put a resistor behind it." % (name, source.name))
    load, named = None, {n for n in map(clean.get, ("out", "output", "vout")) if n}
    if out == "I":
        load = byname.get(m[2].strip().lower())
        if load is None or load.kind != "R" or EARTH not in load.nets:
            raise Refused("%s: %s of its .net line is no resistor to ground." % (name, m[2]))
    elif out == "V":
        node = clean.get(m[2].strip().lower(), m[2].strip().lower())
        near = [(p, i) for p in parts for i, n in enumerate(p.nets) if n == node and p.kind != "PORT"]
        if not near or not given.get("rout"):
            raise Refused("%s: its .net line needs a node that is there, and Rout." % name)
        p, i = near[0]
        spot["port2"] = [spot[p.name][i]]
        parts.append(Element("P2", "PORT", [node], 0, p.pins[i], [p.pins[i]], {}, given["rout"], 2))
        said += ", port 2 is the node %s with %.6g ohm" % (m[2], given["rout"])
    elif not lines:
        loads = [p for p in parts if p.kind == "R" and p.nets.count(EARTH) == 1 and p.value[1] > 0 and (LOAD.match(p.name) or set(p.nets) & named)]
        load = loads[0] if len(loads) == 1 else None
    if load is not None:
        ohm = given.get("rout") or load.value[1]
        port(2, load, ohm, 1 - load.nets.index(EARTH))
        said += ", port 2 is the load %s of %.6g ohm" % (load.name, ohm)
    notes.append("port 1 is the source %s%s" % (said, "" if any(p.kind == "PORT" and p.num == 2 for p in parts) else ". There is no second port: no load called Rload was found"))
