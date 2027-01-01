"""A `Schematic` as a Genesys workspace (.wsg) with one design: schematic, substrate, equations and a linear analysis. All values are in m, ohm, H, F and Hz.

The frame of the file is genesys_frame.xml: a workspace that Genesys saved, without its parts. The records of the parts are made here. A bend, step or open end
has no width of its own where the line beside it has the right one: Genesys then takes it from there, also after a change.
"""
import copy
import math
import re
import struct
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import escape

from formats.records import Element
from formulas import number
from read_genesys import DIGITS
from schematic import EARTH, IDEAL, NONE, Drawing, Values, one_dielectric, turn

GRID = 1000 / 6                                             # the snap of a Genesys schematic; a line is six long
M, OHM, H, F, HZ, DEG = 6004, 2001, 4003, 5006, 1001, 8001                       # units
TAKEN = {"freq", "time", "pi", "e", "i", "j"}
# kind: model, symbol, name in the list of parts, category, y of the centre of the symbol, place of the text; pins from the middle in steps of the grid;
# (parameter, size here, unit, check that Genesys makes)
PARTS = {
    "MLI": ("MLI", "TLE", "MLI_MLI_SLI", "Microstrip", 125, (443, -300), [(-3, 0), (3, 0)], [("L", "L", M, 2), ("W", "W", M, 2)]),
    "MTAPER": ("MTAPER", "TAPER", "MTAPER_TAPER", "Microstrip", 125, (500, 290), [(-3, 0), (3, 0)], [("LEN", "LEN", M, 0), ("W1", "W1", M, 0), ("W2", "W2", M, 0)]),
    "MCP": ("MCP", "TRL_COUPLED", "MCP_TRL_COUPLED", "Microstrip", 500, (500, 998), [(-3, -1), (-3, 1), (3, 1), (3, -1)], [("L", "L", M, 2), ("S", "S", M, 2), ("W", "W", M, 2)]),
    "MTE": ("MTE", "TRL_TEE3", "MTE_TRL_TEE3", "Microstrip", 333, (333, 719), [(-2, 0), (2, 0), (0, 2)], [("W1", "W1", M, 5), ("W2", "W2", M, 5), ("WS", "WS", M, 5)]),
    "MBN": ("MBN", "TRL_BEND", "MBN_TRL_BEND", "Microstrip", 333, (218, 716), [(-2, 0), (0, 2)], [("W", "W", M, 5)]),
    "MST": ("MST", "TRL_STEP", "MST_TRL_STEP", "Microstrip", 125, (333, 290), [(-2, 0), (2, 0)], []),
    "MEN": ("MEN", "TRL_END", "MEN_TRL_END", "Microstrip", 125, (205, 290), [(-1, 0)], [("W", "W1", M, 5)]),
    "MVH": ("MVH", "TRL_VIA", "MVH_TRL_VIA_SMALL", "Microstrip", 166, (333, 400), [(-2, 0), (2, 0)], [("R", "D", M, 1)]),
    "MCR": ("MCR", "TRL_CROSS", "MCR_TRL_CROSS", "Microstrip", 333, (333, 716), [(-2, 0), (2, 0), (0, -2), (0, 2)], [("WC", "W2", M, 5), ("WT", "W1", M, 5)]),
    "R": ("RES", "RESISTOR", "RES_RESISTOR", "Lumped;Resistors;Ideal", 83, (500, 206), [(-3, 0), (3, 0)], [("R", "", OHM, 1)]),
    "L": ("IND", "INDUCTOR", "IND_INDUCTOR", "Lumped;Inductors;Ideal", 125, (500, 290), [(-3, 0), (3, 0)], [("L", "", H, 1)]),
    "C": ("CAP", "CAPACITOR", "CAP_CAPACITOR", "Lumped;Capacitors;Ideal", 125, (500, 290), [(-3, 0), (3, 0)], [("C", "", F, 1)]),
    "TLE": ("TLE", "TLE", "TLE_TLE", "T-Line", 125, (443, -300), [(-3, 0), (3, 0)], [("F", "F", HZ, 2), ("L", "E", DEG, 2), ("Z", "Z", OHM, 0)]),
    "TLP": ("TLP", "TLE", "TLP_TLP", "T-Line", 125, (443, -300), [(-3, 0), (3, 0)], [("K", "K", 0, 2), ("L", "L", M, 2), ("Z", "Z", OHM, 0)]),
    "GND": ("*GND", "GROUND", "GND_GROUND", "Basic", 111, (128, 262), [(0, 0)], []),
    "PORT": ("*INP", "INPUT", "INP_INPUT", "Basic", 83, (78, 206), [(0, 0)], [])}
WORDS = {"MLI": "Microstrip Line", "MTAPER": "Microstrip Taper", "MCP": "Coupled Microstrip Lines", "MTE": "Microstrip Tee", "MBN": "Microstrip Bend", "MST": "Microstrip Step",
         "MEN": "Microstrip End", "MVH": "Microstrip Via", "MCR": "Microstrip Cross", "R": "Resistor", "L": "Inductor", "C": "Capacitor", "TLE": "Electrical transmission line", "TLP": "Physical transmission line", "GND": "Ground", "PORT": "Port"}
SHORT = {"MLI": "SHORT_TLE", "TLE": "SHORT_TLE", "TLP": "SHORT_TLE", "MCP": "SHORT_TRL_COUPLED", "R": "SHORT_RESISTOR", "L": "SHORT_INDUCTOR", "C": "SHORT_CAPACITOR", "GND": "SIGNAL_GROUND"}


def digits(v):
    """A number as Genesys writes it in an array: its 64 bits in digits of 6 bits, the lowest first and its zeros left out."""
    n = struct.unpack("<Q", struct.pack("<d", v))[0]
    s = "".join(DIGITS[n >> (6 * k) & 63] for k in range(11))
    return s.lstrip("0")


def item(kind, name, *inside, **fields):
    """An item with its fields. A field is a text, or (kind of number, value)."""
    e = ET.Element("Item", dict(XName=name, Type=kind))
    for k, v in fields.items():
        c = ET.SubElement(e, k)
        if isinstance(v, tuple):
            ET.SubElement(c, "T").text = v[0]
            ET.SubElement(c, "D").text = "%.15g" % v[1] if v[0] == "Double" else str(v[1])
        else:
            c.text = v
    e.extend(inside)
    return e


def lines(e, out):
    """The text of an item as Genesys writes it: each field in one line, with line ends and letters outside ASCII as &#x000A;."""
    head = lambda x: "<" + x.tag + "".join(' %s="%s"' % (k, escape(v, {'"': "&quot;"})) for k, v in x.attrib.items())
    plain = lambda x: re.sub(r"[\r\n]|[^\x00-\x7f]", lambda m: "&#x%04X;" % ord(m[0]), escape(x.text, {'"': "&quot;"}))
    flat = lambda x: head(x) + (">%s</%s>" % ("".join(map(flat, x)) if len(x) else plain(x), x.tag) if len(x) or x.text else " />")
    if e.tag != "Item" or not len(e):
        out.append(flat(e) if e.tag != "Item" else head(e) + " />")
        return
    out.append(head(e) + ">")
    for c in e:
        lines(c, out)
    out[-1] += "</Item>"


BOOL = lambda b: ("Bool", int(b))
INT = lambda n: ("Int", n)
REAL = lambda v: ("Double", float(v))


def file(root):
    out = ['<?xml version="1.0" encoding="utf-8"?>', "<!DOCTYPE GENESYSV1.00>", ""]
    lines(root, out)
    return ("\r\n".join(out) + " ").encode("utf-8")


def parameters(kind, texts, subst, square):
    """The parameters of a part. An empty text is a value that Genesys finds itself."""
    out = [item("PartParam", n, DataEntry=texts[n], **({} if texts[n] else dict(Default=BOOL(1))), Description=n, **(dict(Show=BOOL(0)) if check == 5 else {}), Unit=INT(unit), Validate=INT(check))
           for n, _, unit, check in PARTS[kind][7]]
    if PARTS[kind][3] == "Microstrip":
        out.append(item("PartParam", "SUBST", DataEntry=subst, Description="Substrate Name", Show=BOOL(0), Validate=INT(4)))
    own = lambda n, check, unit=None: item("PartParam", n, DataEntry="", Default=BOOL(1), Description=n, Show=BOOL(0), **(dict(Unit=INT(unit)) if unit else {}), Validate=INT(check))
    if kind in IDEAL:
        out += [own("A", 2)]
        out += [own("F", 2, HZ)] if kind != "TLE" else []
    if kind == "MBN":
        out.append(item("PartParam", "OPTION", DataEntry=str(int(square)), Default=BOOL(0), Description="Option: 0 for Chamfer, 1 for Square", Show=BOOL(0), Validate=INT(16)))
    if kind == "MST":
        out += [own("NAR", 5, M), item("PartParam", "OPTION", DataEntry="0", Default=BOOL(1), Description="OPTION", Show=BOOL(0), Validate=INT(16)), own("W", 5, M)]
    if kind == "MVH":
        out += [own("H", 5, M), own("T", 5, M)]
    return sorted(out, key=lambda e: e.get("XName"))


def write(sch, path, scale=1):
    """Write the workspace, `scale` times as large as the source is drawn. Returns (notes, {part: its nets in the order of its pins})."""
    path, frame = Path(path), ET.parse(Path(__file__).with_name("genesys_frame.xml")).getroot()
    d, val = Drawing(sch, scale, GRID), Values(sch.formulas, TAKEN, "%.9g mm")
    board, notes = one_dielectric(sch.board or NONE, "a Genesys schematic")
    metres = lambda t: "%.9g" % (float(t[:-3]) / 1e3) if t.endswith(" mm") else t
    count, parts, k = Counter(sch.count), list(d.parts), 0
    if sch.source == "circuitRF":                                       # it counts the open end of a line by itself; Genesys wants a part
        for p in d.parts:
            for i, at, to in d.open_ends(p):
                k += 1
                way = turn((1, 0), to)
                w = p.sizes["W"]
                parts.append(Element("Open%d" % k, "MEN", [p.nets[i - 1]], to, (at[0] + round(way[0]), at[1] + round(way[1])), [at], {"W1": w}))
                count[p.nets[i - 1]] += 1

    # the widths of the lines at each net: what Genesys gives to a part that has none
    beside = {}
    for p in parts:
        for n, s in zip(p.nets, {"MLI": ("W", "W"), "MTAPER": ("W1", "W2"), "MCP": ("W",) * 4}.get(p.kind, ())):
            beside.setdefault(n, []).append(p.sizes[s][3])
    same = lambda n, mm: n in beside and all(abs(w - mm) < 1e-6 for w in beside[n])

    records, expect, vias = [], {}, 0                                    # (name, kind, deg, pins, nets, texts, square, number, ohm)
    for p in parts:
        texts, name = {}, p.name
        if p.kind == "PORT":
            name = "Port_%d" % p.num
        elif p.kind in "RLC":
            texts[PARTS[p.kind][7][0][0]] = val.lumped(p.name, p.value, "%.9g")
        elif p.kind in IDEAL:
            texts = {n: val.lumped("%s_%s" % (p.name, s), p.line[s], "%.9g") for n, s, _, _ in PARTS[p.kind][7]}
        elif p.kind != "GND":
            for n, s, _, _ in PARTS[p.kind][7]:
                t, mm = metres(val.get(*p.sizes[s])), p.sizes[s][3]
                if p.kind in ("MBN", "MEN") and any(x in beside for x in p.nets) and all(same(x, mm) for x in p.nets if x in beside):
                    t = ""
                texts[n] = t if p.kind != "MVH" else "%.9g" % (mm / 2e3) if number(t, {}) is not None else "(%s)/2" % t
            if p.kind == "MST" and not all(same(n, p.sizes[s][3]) for n, s in zip(p.nets, ("W1", "W2"))):
                notes.append("%s: a step whose widths are not those of the lines beside it. Genesys takes those of the lines" % name)
        d.join(p, PARTS[p.kind][6][:len(p.pins)])                         # wires from the pins of the symbol to where the pins were
        pins = [(p.at[0] + a, p.at[1] + b) for a, b in (turn(q, p.deg) for q in PARTS[p.kind][6])]
        nets = list(p.nets)
        records.append([name, p.kind, p.deg, pins, nets, texts, p.square, p.num, p.ohm])
        if p.kind == "MVH":                                             # its other end needs a ground
            vias += 1
            nets.append(EARTH)
            records.append(["GND_via%d" % vias, "GND", 0, [pins[1]], [EARTH], {}, False, 0, 0])
    expect.update({r[0]: tuple(r[4]) for r in records if r[1] != "GND"})

    # wires between the pins, and which net each one is on
    cut = d.cut(loose=False)
    from wiring import Wiring
    net = Wiring(list(cut), [(a, t) for (a, _), t in cut.items() if t], [q for r in records for q in r[3]])
    names = {EARTH: "0"}
    number_of = lambda n: names.setdefault(n, str(len(names)))
    of = {net.root(q): n for r in records for q, n in zip(r[3], r[4])}
    if any(t for t in cut.values()):
        notes.append("nets are joined by their names here. No workspace with such names was there to compare with")
    x0, y0 = (min((q[i] for r in records for q in r[3]), default=0) for i in (0, 1))
    put = lambda q: ((q[0] - x0 + 12) * GRID, (q[1] - y0 + 12) * GRID)
    objects = [("Part%d" % i, r) for i, r in enumerate(records)]
    wires = [("Connect%d" % i, w, t) for i, (w, t) in enumerate(cut.items())]
    at = {}                                                             # what is at each place: (object, pin or None)
    for o, r in objects:
        for i, q in enumerate(r[3]):
            at.setdefault(q, []).append((o, i))
    for o, w, _ in wires:
        for q in w:
            at.setdefault(q, []).append((o, None))
    other = lambda o, q: [x for x, _ in at[q] if x != o]

    find = lambda t: next(e for e in frame.iter("Item") if e.get("Type") == t)
    design, page, plist, topology = (find(t) for t in ("Design", "CSchematic", "PartList", "DesignTopology"))
    sheet = next(e for e in page if e.get("Type") == "PageMgr")
    subst = re.sub(r"\W", "_", board.name)
    subst = subst if re.match(r"[A-Za-z]", subst) else "Subst1"
    title = re.sub(r"\W", "_", sch.name)

    nexus = {}
    for o, (name, kind, deg, pins, nets, texts, square, num, ohm) in objects:
        model, symbol, listed, category, cy, spot, _, _ = PARTS[kind]
        if kind == "PORT" and num > 1:
            model, symbol, listed = "*OUT", "OUTPUT", "OUT_OUTPUT"
        netlist = []
        for i, (q, n) in enumerate(zip(pins, nets)):
            m = other(o, q)
            netlist.append("Port_%d,%s%s" % (i + 1, number_of(n), "?" + m[0] if m else ""))
            subs = [item("SubTerm", "T%d" % (j + 1), MappedSchObject=x, NetName=number_of(n)) for j, x in enumerate(m)] or [item("SubTerm", "T1", NetName=number_of(n))]
            nexus.setdefault(n, []).append(("PartPin", dict(PartID=name, PinName="Port_%d" % (i + 1), SchObject=o, TermNum=str(i + 1)), item("SerItem", "Subterminals", *subs)))
        if kind == "PORT":
            sets = [item("ParamSet", "ParamSet", item("PartParam", "PORT", Data=INT(num), Description="Port Number", Show=BOOL(0), Validate=INT(3)),
                         item("PartParam", "ZO", DataEntry="" if ohm == 50 else "%.9g" % ohm, **(dict(Default=BOOL(1)) if ohm == 50 else {}), Description="Impedance", Unit=INT(OHM), Validate=INT(5)))]
            shown = {"ZO": "%g ohm" % ohm}
        else:
            sets = [item("ParamSet", "ParamSet", *parameters(kind, texts, subst, square))]
            shown = {k: v for k, v in texts.items() if v and kind in ("MLI", "MTAPER", "MCP", "R", "L", "C", "MVH", *IDEAL)}
            if category == "Microstrip":
                sets.insert(0, item("ModelsParamSet", "ModelsParamSet", item("ModelListEntry", "ModelSet_0", copy.deepcopy(sets[0]), Indentifier="", ModelName=model, SymbolName=symbol)))
        plist.insert(len(plist) - 1, item("Part", name, *sets, Category=category, Description=WORDS[kind], Footprint="", MathLang=BOOL(0), Model=model, ModelID="", Netlist="|".join(netlist), ParentPartName=listed,
                                          **(dict(Rotate=INT(180)) if model == "*INP" else {}), SectionNum=INT(0), ShortSymbol=SHORT.get(kind, ""), Symbol=symbol))
        above = spot[1] < 0
        text = lambda n, t, line, color: item("SchParameter", n, BorderStyle=INT(5), Filled=BOOL(0), FontColor=INT(color), Justification=INT(9 if above else 1), PosX=REAL(0), PosY=REAL(77.9075 * (line - above * len(shown))), Text=t, Visible=BOOL(1))
        labels = [text("__p" + name, name, 0, 0)] + [text("_p" + k, "%s=%s" % x, i, 11141120) for i, x in enumerate(shown.items(), 1) for k in x[:1]]
        px, py = put(pins[0])                                           # every symbol turns around its first pin
        sheet.append(item("SchPart", o, item("DrawGroup", "DrawParams", *labels, Description="\n".join([name] + ["%s=%s" % x for x in shown.items()]), PosX=REAL(spot[0]), PosY=REAL(spot[1]), Rotate=REAL(-deg),
                                                 Visible=BOOL(kind != "GND"), ZOrder=INT(1)),
                          CenterX=REAL(0), CenterY=REAL(cy), Designator=name, PosX=REAL(px), PosY=REAL(py - cy), Rotate=REAL(deg), Selected=BOOL(0), Symbol=symbol))
    for o, w, t in wires:
        (ax, ay), (bx, by) = map(put, w)
        n = of.get(net.root(w[0]))
        if n is None:
            continue                                                    # a wire that no pin is on
        coords = (ax, ay, bx, by)
        sheet.append(item("SchConnector", o, BorderColor=INT(0), BorderStyle=INT(0), BorderWeight=INT(1), Coords=("Array_Dbl64", "1;4;" + ";".join(map(digits, coords))), Filled=BOOL(0), IsABus=BOOL(0),
                          NetLabel=t, PosX=REAL(0), PosY=REAL(0), Selected=BOOL(0), eLeft=INT(min(2, len(other(o, w[0])))), eRight=INT(min(2, len(other(o, w[1]))))))
        nexus.setdefault(n, []).insert(0, ("ConnEndpoint", dict(ResolvedNetName=number_of(n), SchObject=o), None))
    for i, ends in enumerate(nexus.values(), 1):
        topology.append(item("Nexus", "N%d" % i, *[item(kind, "P%d" % j, *([inside] if inside is not None else []), **f) for j, (kind, f, inside) in enumerate(ends, 1)]))

    # names, substrate, equations, analysis
    typed = {k: str(board.formulas.get(k) or "") for k in ("Er", "Height", "Tand", "Thick", "Sr")}
    plain = lambda k, v: (val.text(typed[k]) if typed[k] and math.isclose(number(typed[k], val.values) or 0, v, rel_tol=1e-5) else None) or "%.9g" % v
    (h, er, tand), = board.under
    has = {"Er": plain("Er", er), "Tand": plain("Tand", tand), "Rho": "1", **{k: metres(val.get(subst, k, typed[k], v)) for k, v in (("Height", h), ("Thick", board.copper), ("Sr", board.rough))}}
    s = find("Substrate")
    s.set("XName", subst)
    s.set("UserName", subst)
    s.find("Text").text = subst + " (Substrate)\n"
    for q in s:
        if q.get("XName") in has:
            for c in q.findall("Data"):
                q.remove(c)
            q.find("DataEntry").text = has[q.get("XName")]
            if q.get("XName") in ("Height", "Thick", "Sr") and q.find("Unit") is not None:
                q.find("Unit/D").text = str(M)
    design.set("XName", title)
    design.set("UserName", title)
    for q in find("Linear Analysis"):
        new = {"DesignName": title, "Start": "%.9g" % (sch.band[0] * 1e9), "Stop": "%.9g" % (sch.band[1] * 1e9), "NumPoints": "401"}.get(q.get("XName"))
        if new:
            q.find("DataEntry").text = new
    text = "".join("%s=%s\n" % (val.name(k), t) for k, t in reversed(val.used.items()))
    equation = next(e for e in frame if e.get("Type") == "Equation" and e.get("XName") == "Equation")
    equation.find("Text").text = in_order(text)
    find("Notes").find("Text").text = "%s, from %s. Written by rfsolve. All values are in m, ohm, H, F and Hz." % (path.stem, sch.origin)
    # a larger page for a larger drawing: 1000 units are one inch
    far = [max((put(q)[i] for r in records for q in r[3]), default=0) + 2500 for i in (0, 1)]
    for box, side, name in ((sheet, 0, "Width"), (sheet, 1, "Height")):
        b = next(e for e in box if e.get("Type") == "PageBox").find(name + "/D")
        wide = max(float(b.text), far[side])
        b.text = "%.9g" % wide
        next(e for e in page if e.get("XName") == name).find("Data/D").text = "%.7g" % (wide * 25.4e-6)
    path.write_bytes(file(frame))
    return list(dict.fromkeys(d.notes + notes + val.notes)), expect


def in_order(text):
    """Equations with each name before it is used: Genesys works through them line by line."""
    lines = dict(l.split("=", 1) for l in text.splitlines())
    out = []

    def add(k):
        for w in re.findall(r"[A-Za-z_]\w*", lines[k]):
            if w in lines and w != k and w not in out:
                add(w)
        if k not in out:
            out.append(k)
    for k in lines:
        add(k)
    return "".join("%s=%s\n" % (k, lines[k]) for k in out)


def compare(path, expect):
    """There is no Genesys that answers without its window."""
    return None
