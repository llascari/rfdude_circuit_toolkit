"""A Qucs or Qucs-S schematic (.sch) as a `Schematic`: parts, places, wires, sizes with their names and formulas. Qucs is not needed to read it."""
import re
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

import devices
from formats.records import Board, Element, Refused, Schematic
from formulas import equations, number, si
from schematic import EARTH, NO_MODEL, PREFIX, as_drawn, no_line, upright
from wiring import Wiring, plain_names, unused
from write_qucs import QUCS, SCALE, turned

# part of Qucs: the kind here, and its sizes in the order of its properties after the substrate
SIZES = {"MLIN": ("MLI", ("W", "L")), "MCOUPLED": ("MCP", ("W", "L", "S")), "MTEE": ("MTE", ("W1", "W2", "WS")), "MMBEND": ("MBN", ("W",)), "MCORN": ("MBN", ("W",)),
         "MSTEP": ("MST", ("W1", "W2")), "MOPEN": ("MEN", ("W1",)), "MVIA": ("MVH", ("D",)), "MCROSS": ("MCR", ("W1", "W2", "W1b", "W2b"))}
SHEET = ("GND", "Pac", "SUBST", "Eqn", ".SP", ".DC")
DEVICES = {**{v[0]: k for k, v in devices.QUCS.items()}, "_BJT": "NPN"}


def placeholder(file):
    """((model, {parameter: text}, [names of the pins]), places of the pins in px from the middle) of a file that `write_qucs.placeholder` made, or None. One that got a model is none."""
    if not (file.name.startswith(PREFIX) and file.is_file()):
        return None
    t = file.read_text(encoding="utf-8", errors="replace")
    says = [tuple(map(unquote, x.split(" = ", 1))) if not x.startswith("pins = ") else ("pins", [unquote(n) for n in x[7:].split(",")])
            for x in re.findall(r'<Text [^"]*"([^"]* = [^"]*)">', t[t.find("<Paintings>"):])]
    pins = sorted((int(m[3]), (int(m[1]), int(m[2]))) for m in re.finditer(r"<\.PortSym (-?\d+) (-?\d+) (\d+)", t))
    if NO_MODEL not in t or [k for k, _ in says[:2]] != ["placeholder", "pins"] or len(pins) != len(says[1][1]):
        return None
    return (says[0][1], dict(says[2:]), says[1][1]), [p for _, p in pins]


def read(path):
    path = Path(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    if not text.lstrip().startswith("<Qucs"):
        raise Refused("%s is no Qucs schematic." % path.name)
    part = lambda name: (re.search(r"<%s>\n(.*?)</%s>" % (name, name), text, re.S) or [None, ""])[1]
    notes, found = [], []
    for line in part("Components").splitlines():
        m = re.match(r"\s*<(\.?\w+) (\S+) (\d+) (-?\d+) (-?\d+) (-?\d+) (-?\d+) (\d) (\d)(.*)>\s*$", line)
        if not m:
            if line.strip():
                notes.append("a line of the file is not understood, left out. The circuit is not complete without it: %s" % line.strip()[:60])
            continue
        state = int(m[3]) & 3
        if state == 1:
            found.append((m[1], m[2], (int(m[4]), int(m[5])), int(m[8]), int(m[9]) % 4, re.findall(r'"([^"]*)" [01]', m[10])))
        elif m[1] not in SHEET:
            notes.append("%s (%s): switched off in Qucs, left out%s" % (m[2], m[1], "" if state == 0 else ", and Qucs shorts it. The circuit is not complete without it"))
    formulas = equations([p for k, *_, v in found if k == "Eqn" for p in v[:-1]])
    values = {k: v for k, (_, v) in formulas.items()}

    # places of the pins, and what they are joined to
    shape = {k: (p, o) for k, p, o in QUCS.values()}
    shape["MCORN"] = shape["MMBEND"]
    shape.update({name: devices.QUCS[k][1:3] for name, k in DEVICES.items()})
    boxes = {i: b for i, f in enumerate(found) if f[0] == "Sub" and f[5] for b in [placeholder(path.parent / f[5][0])] if b}
    where = {}
    for i, (kind, name, at, mirror, turns, _) in enumerate(found):
        own = [(0, 0)] if kind == "GND" else [(3, 0), (-3, 0)] if kind == "Pac" else shape[kind][0] if kind in shape else []
        own = boxes[i][1] if i in boxes else [(10 * a, 10 * b) for a, b in own]
        where[i] = [(at[0] + x, at[1] + y) for x, y in (turned(p, turns, mirror) for p in own)]
    wires, labels = [], []
    for m in re.finditer(r'<(-?\d+) (-?\d+) (-?\d+) (-?\d+) "([^"]*)"', part("Wires")):
        a, b = (int(m[1]), int(m[2])), (int(m[3]), int(m[4]))
        wires += [(a, b)] if a != b else []
        labels += [(a, m[5])] if m[5] else []
    net = Wiring(wires, labels, [p for w in where.values() for p in w])
    earth = {net.root(where[i][0]) for i, f in enumerate(found) if f[0] == "GND"}
    clean = plain_names(n for _, n in labels)
    label = {net.root(p): clean[n] for p, n in labels}
    number_of, free = {}, unused(label.values())
    on = lambda p: EARTH if net.root(p) in earth else label.get(net.root(p)) or free % number_of.setdefault(net.root(p), len(number_of) + 1)

    # results of other programs can stand on the same sheet: files with ports of their own
    strange = [i for i, f in enumerate(found) if f[0] not in shape and f[0] not in SHEET and i not in boxes]
    circuit = {on(p) for i, f in enumerate(found) if f[0] in shape or i in boxes for p in where[i]} - {EARTH}
    files = [found[i][1] for i in strange if found[i][0] == "SPfile"]
    beside = [i for i, f in enumerate(found) if files and f[0] == "Pac" and on(where[i][0]) not in circuit]
    if beside:
        notes.append("%s: results from files beside the circuit, with %d ports of their own. They are left out" % (", ".join(files), len(beside)))
    for i in strange:
        if not (found[i][0] == "SPfile" and beside):
            notes.append("%s (%s): left out. The circuit is not complete without it" % (found[i][1], found[i][0]))

    unit = 1 / SCALE                                                        # of the record, for one pixel of Qucs
    there = lambda p: (p[0] * unit, p[1] * unit)
    parts, boards, kept = [], Counter(), set()
    for i, (kind, name, at, mirror, turns, v) in enumerate(found):
        deg, pins = -90 * turns % 360, where[i]
        if kind == "Pac":
            if i in beside:
                continue
            if on(pins[1]) != EARTH:
                notes.append("%s (Pac): a port that does not end on ground, left out. The circuit is not complete without it" % name)
                continue
            away = (pins[1][0] - pins[0][0], pins[1][1] - pins[0][1])
            ohm = number(si(v[1]), values)
            num = number(si(v[0]), values)
            if not ohm or not num:
                notes.append("%s (Pac): its number or impedance is not a value, left out. The circuit is not complete without it" % name)
                continue
            parts.append(Element(name, "PORT", [on(pins[0])], {(1, 0): 0, (0, 1): 90, (-1, 0): 180, (0, -1): 270}[tuple((a > 0) - (a < 0) for a in away)],
                                 there(pins[0]), [there(pins[0])], {}, ohm, int(num)))
            kept |= {net.piece(pins[0])}
        elif i in boxes:
            parts.append(Element(name, "BOX", [on(p) for p in pins], 0, there(at), [there(p) for p in pins], {}, model=boxes[i][0]))
            kept |= {net.piece(p) for p in pins}
        elif kind in DEVICES:
            new = DEVICES[kind] if kind != "_BJT" else v[0].upper()
            device, bad = {}, [] if new in devices.QUCS and (new not in ("NJF", "NMOS") or v[0] == "nfet") else ["it is a %s" % v[0]]
            for (k, _, fixed), t in zip((x.partition("=") for x in devices.QUCS.get(new, ("",) * 4)[3].split()), v):
                t = "0" if k == "Tox" and t == devices.NO_OXIDE else t
                w = number(si(t), values)
                bad += ["its %s = %s cannot be worked out" % (k, t)] if w is None and not fixed else []
                device.update({} if fixed else {k: (si(t), w)})
            if bad:
                notes.append("%s (%s): left out, %s. The circuit is not complete without it" % (name, kind, ", ".join(bad)))
                continue
            more = {} if new not in ("NPN", "PNP") or number(si(v[26]), values) == 0 else {"Cjs": v[26]}
            parts.append(Element(name, new, [on(p) for p in pins], 0, there(at), [there(p) for p in pins], {}, model=(kind, more, []), device={k: device.get(k, ("%g" % u, u)) for k, u in devices.USUAL[new].items()}))
            kept |= {net.piece(p) for p in pins}
        elif kind in shape:
            new, order = next(((k, o) for k, (q, _, o) in QUCS.items() if q == kind), ("MBN", (1, 2)))
            sizes, value, ohm, line = {}, (), 0.0, {}
            # QUCS has the pins in the order of the record already; `order` is only the number that Qucs gives them
            nets = [on(p) for p in pins]
            if new in "RLC":
                formula = si(v[0])
                w = number(formula, values)
                if w is None:
                    notes.append("%s (%s): its value %s cannot be worked out, left out. The circuit is not complete without it" % (name, kind, v[0]))
                    continue
                value, ohm = (formula, w), w if new == "R" else 0.0
            elif kind in ("TLIN", "CTLIN"):
                new, own, lost = ("TLP", ("Z", "L"), v[2:3]) if kind == "TLIN" else ("CPL", ("ZE", "ZO", "L", "KE", "KO"), v[5:7])
                line = {k: (si(x), number(si(x), values)) for k, x in zip(own, v)}
                line.update({"K": ("1", 1.0)} if kind == "TLIN" else {})
                loss = any(number(re.sub(r"\s*dB$", "", x), values) != 0 for x in lost)
                why = "it has loss, and the programs mean different things by it" if loss else no_line(line)
                if why:
                    notes.append("%s (%s): left out, %s. The circuit is not complete without it" % (name, kind, why))
                    continue
            else:
                boards[v[0]] += 1
                for k, x in zip(SIZES[kind][1], v[1:]):
                    f = si(x)
                    w = number(f, values)
                    sizes[k] = (name, k, f, None if w is None else 1e3 * w)
                gone = [k for k, s in sizes.items() if s[3] is None]
                if gone or len(sizes) < len(SIZES[kind][1]):
                    notes.append("%s (%s): left out, a size is missing or cannot be worked out. The circuit is not complete without it" % (name, kind))
                    continue
                if new == "MCR":
                    if any(abs(sizes[k][3] - sizes[k + "b"][3]) > 1e-6 for k in ("W1", "W2")):
                        notes.append("%s (MCROSS): lines that go on across it have two widths; the first one is used" % name)
                    sizes = {k: sizes[k] for k in ("W1", "W2")}
            nets, pins, sizes, deg = upright(new, nets, pins, sizes, deg, mirror)
            parts.append(Element(name, new, nets, deg, there(at), [there(p) for p in pins], sizes, ohm, 0, value, kind == "MCORN", line, bool(mirror)))
            kept |= {net.piece(p) for p in where[i]}
    k = 0
    for i, f in enumerate(found):                                           # the ground of a port comes with the port
        if f[0] == "GND" and net.piece(where[i][0]) in kept:
            k += 1
            parts.append(Element("GND%d" % k, "GND", [EARTH], 0, there(f[2]), [there(f[2])], {}))
    ports = sorted(p.num for p in parts if p.kind == "PORT")
    if ports != list(range(1, len(ports) + 1)):
        raise Refused("The ports of the circuit must be numbered 1, 2, 3 without gaps, not %s." % ", ".join(map(str, ports)))

    subs = {f[1]: f[5] for f in found if f[0] == "SUBST"}
    if len(boards) > 1:
        raise Refused("The lines are on %d substrates (%s). Only one can be translated." % (len(boards), ", ".join(boards)))
    board = None
    if boards:
        name = next(iter(boards))
        if name not in subs:
            raise Refused("The lines are on %s, but there is no such substrate in the schematic." % name)
        typed = dict(zip(("Er", "Height", "Thick", "Tand", "Rho", "Sr"), map(si, subs[name])))
        v = {k: number(t, values) for k, t in typed.items()}
        if any(v.get(k) is None for k in ("Er", "Height", "Thick", "Tand")):
            raise Refused("The substrate %s has a value that cannot be worked out: %s." % (name, ", ".join(k for k, x in v.items() if x is None)))
        board = Board(name, [(1e3 * v["Height"], v["Er"], v["Tand"])], 1e3 * v["Thick"], 1e3 * (v.get("Sr") or 0), typed)
    band = next(((number(si(v[1]), values), number(si(v[2]), values)) for k, *_, v in found if k == ".SP" and v[0] in ("lin", "log")), None)
    sheet = [([there(a), there(b)], label.get(net.root(a), "") if (a, b) == next((w for w in wires if net.root(w[0]) == net.root(a)), None) else "")
             for a, b in wires if net.piece(a) in kept]
    return Schematic(path.stem, parts, sheet, Counter(n for p in parts for n in p.nets), formulas, board, tuple(f / 1e9 for f in band) if band and all(band) else None,
                     notes, "Qucs-S")


def expected(sch):
    """{name: nets in the order of Qucs}, to compare with the netlist that Qucs-S makes of the same file."""
    out = {}
    for p in sch.parts:
        if p.kind in QUCS:
            order, e = QUCS[p.kind][2], {}
            for k, n in zip(order, as_drawn(p)):
                e[k] = n
            out[p.name] = tuple(e[k] for k in sorted(e))
        elif p.kind in devices.QUCS:
            out[p.name] = tuple(n for _, n in sorted(zip(devices.QUCS[p.kind][2], p.nets)))
        elif p.kind in ("PORT", "BOX"):
            out[p.name] = tuple(p.nets)
    return out
