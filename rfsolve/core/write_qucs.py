"""A design of a Genesys workspace as a Qucs-S schematic, drawn as it was in Genesys: same places, same wires, same formulas.

Every value is compared with the layout, and every connection with the netlist that Qucs-S makes of the result. What does not agree is said.
"""
import math
from dataclasses import replace
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import quote

import devices
from formats.records import FROM_LAYOUT
from wiring import Wiring
from formulas import number, scaled
from schematic import IDEAL, NO_MODEL, NONE, PREFIX, Boxes, Drawing, Values, box_shape, in_air, one_dielectric, same_nets

SCALE, GRID = 0.18, 10                                      # px for one unit of a Genesys drawing: its pins then fall on the grid of Qucs
# model: part of Qucs, its pins from its middle in steps of the grid and in the order of Genesys, their numbers in Qucs
QUCS = {"MLI": ("MLIN", [(-3, 0), (3, 0)], (1, 2)), "R": ("R", [(-3, 0), (3, 0)], (1, 2)),
        "MCP": ("MCOUPLED", [(-3, -3), (-3, 3), (3, 3), (3, -3)], (1, 4, 3, 2)), "MTE": ("MTEE", [(-3, 0), (3, 0), (0, 3)], (1, 2, 3)),
        "MBN": ("MMBEND", [(-3, 0), (0, 3)], (1, 2)), "MST": ("MSTEP", [(-3, 0), (3, 0)], (1, 2)), "MEN": ("MOPEN", [(-3, 0)], (1,)),
        "TLE": ("TLIN", [(-3, 0), (3, 0)], (1, 2)), "TLP": ("TLIN", [(-3, 0), (3, 0)], (1, 2)),       # one part, with a length in air
        "CPL": ("CTLIN", [(-3, -1), (-3, 1), (3, 1), (3, -1)], (1, 4, 3, 2)),
        "L": ("L", [(-3, 0), (3, 0)], (1, 2)), "C": ("C", [(-3, 0), (3, 0)], (1, 2)), "MVH": ("MVIA", [(-2, 0)], (1,)),
        "MCR": ("MCROSS", [(-3, 0), (3, 0), (0, -3), (0, 3)], (1, 3, 2, 4))}
TAKEN = {"e", "i", "j", "pi", "q", "kb", "s", "t", "frequency", "db", "c0",       # names that mean something else in Qucs
         "lin", "log", "list", "const", "no", "yes", "none", "npn", "pnp"}      # and words of its settings: with a formula `lin`, Type="lin" crashes qucsator
MODEL = '"Hammerstad" 0 "Kirschning" 0'


PLAIN = "".join(map(chr, range(32, 127))).translate({ord(c): None for c in '%"<>\\,'})      # what a text of Qucs can hold as it is


def placeholder(model, says, names, pins):
    """A subcircuit with the symbol of a box. Inside is a resistor to ground at each pin, whose value nobody defines: no simulator takes it."""
    safe = lambda t: quote(str(t), safe=PLAIN)
    w, h, lead = box_shape(pins)
    beside = (10 * w + 6, 2) if h > w else (-10 * w, -10 * h - 20)
    symbol = ['<Line %d %d %d %d #aa0000 2 2>' % x for x in ((-10 * w, -10 * h, 20 * w, 0), (-10 * w, 10 * h, 20 * w, 0), (-10 * w, -10 * h, 0, 20 * h), (10 * w, -10 * h, 0, 20 * h))]
    symbol += ['<Line %d %d %d %d #000080 2 1>' % (10 * a[0], 10 * a[1], 10 * (b[0] - a[0]), 10 * (b[1] - a[1])) for a, b in lead if a != b]
    symbol += ['<.PortSym %d %d %d 0>' % (10 * x, 10 * y, i + 1) for i, (x, y) in enumerate(pins)]
    symbol += ['<Text %d %d 9 #aa0000 0 "%s">' % (*beside, safe(model)), '<.ID %d %d X>' % ((10 * w + 6, -22) if h > w else (-10 * w, 10 * h + 4))]
    comps, wires = [], []
    for i in range(len(pins)):
        y = 100 * i
        comps += ['<Port P%d 1 0 %d -23 12 0 0 "%d" 1 "analog" 0>' % (i + 1, y, i + 1), '<R R%d 1 90 %d -26 15 0 0 "%s" 1 "26.85" 0 "0.0" 0 "0.0" 0 "26.85" 0 "US" 0>' % (i + 1, y, NO_MODEL), "<GND * 1 120 %d 0 0 0 0>" % y]
        wires.append('<0 %d 60 %d "" 0 0 0 "">' % (y, y))
    lines = ["placeholder = " + safe(model), "pins = " + ",".join(map(safe, names))] + ["%s = %s" % (safe(k), safe(t)) for k, t in says.items()]
    texts = ['<Text 300 -40 12 #aa0000 0 "A box for a part without a model. It cannot be simulated: put a model in its place.">'] + [
        '<Text 300 %d 12 #000000 0 "%s">' % (25 * i, t) for i, t in enumerate(lines)]
    part = lambda name, items: ["<%s>" % name, *("  " + x for x in items), "</%s>" % name]
    return "\n".join(["<Qucs Schematic 0.0.19>", *part("Properties", []), *part("Symbol", symbol), *part("Components", comps), *part("Wires", wires), *part("Diagrams", []), *part("Paintings", texts), ""])


def one_name(cut):
    """Every net with one name only: Qucs-S takes one of two names on a net and does not join the places that have the other."""
    net = Wiring(list(cut), [(w[0], t) for w, t in cut.items() if t])
    chosen, taken = {}, set()

    def name(place, t):
        if place not in chosen:
            t = re.sub(r"\W", "_", t)                                       # with a space in a name Qucs-S opens a window and waits
            while t.lower() in taken:
                t += "_"
            taken.add(t.lower())
            chosen[place] = t
        return chosen[place]
    return {w: t and name(net.root(w[0]), t) for w, t in cut.items()}


def turned(p, turns, mirror):
    """Where a pin is, from the middle: Qucs mirrors first, then turns against the clock. y down."""
    x, y = p[0], -p[1] if mirror else p[1]
    for _ in range(turns):
        x, y = y, -x
    return x, y


def write(sch, path, steps=3):
    """steps: how many lines a taper becomes in Qucs-S, which has none. Each is as wide as the taper at its middle."""
    """Write the schematic. Returns (notes, {name in Qucs: (net of Genesys at each pin of Qucs)})."""
    board, more = one_dielectric(sch.board or NONE, "Qucs-S")            # a circuit of R, L and C only has none
    diel, substrate = board.under, board.formulas
    d, val, comps, expect = Drawing(sch, SCALE, GRID), Values(sch.formulas, TAKEN), [], {}
    if sch.source == FROM_LAYOUT:                                           # nobody typed these values
        val.scaled = lambda v, kind: scaled(v, {"R": "Ohm", "L": "H", "C": "F"}[kind])
    boxes, told, remarks = Boxes(), [], []
    notes = d.notes
    notes += more
    subst = re.sub(r"\W", "_", board.name)
    subst = subst if re.match(r"[A-Za-z]", subst) else "Subst1"

    def add(kind, name, at, deg, text, *prop):                          # 5: active, its name is not shown
        comps.append('  <%s %s %d %d %d %s 0 %d %s>' % (
            kind, name, 5 if "_open" in name else 1, at[0] * GRID, at[1] * GRID, text, int(-deg / 90) % 4, " ".join(x for x in prop if x)))

    for p in d.parts:
        n, kind, deg, net = p.name, p.kind, p.deg, p.nets
        if kind == "PORT":
            at, end = p.at, {0: (6, 0), 90: (0, 6), 180: (-6, 0), 270: (0, -6)}[deg]
            end = (at[0] + end[0], at[1] + end[1])
            d.wire(at, end)
            if deg == 270:                                              # a line goes down from here: the source stands beside it
                d.wire(end, (end[0] + 6, end[1]))
                end = (end[0] + 6, end[1])
            x, y = end[0] * GRID, end[1] * GRID
            comps.append('  <Pac P%d 1 %d %d 18 -26 0 1 "%d" 1 "%g Ohm" 1 "0 dBm" 0 "1 GHz" 0 "26.85" 0>' % (p.num, x, y + 30, p.num, p.ohm))
            comps.append("  <GND * 1 %d %d 0 0 0 0>" % (x, y + 60))
            expect["P%d" % p.num] = (net[0],)
            continue
        if kind == "GND":
            comps.append("  <GND * 1 %d %d 0 0 0 0>" % (p.at[0] * GRID, p.at[1] * GRID))
            continue
        if kind == "BOX":
            w, h, _ = box_shape([(x - p.at[0], y - p.at[1]) for x, y in p.pins])
            comps.append('  <Sub %s 1 %d %d %d %d 0 0 "%s.sch" 0>' % (n, p.at[0] * GRID, p.at[1] * GRID, *((10 * w + 6, -22) if h > w else (-10 * w, 10 * h + 4)), boxes.name(p, val)))
            d.join(p, [(x - p.at[0], y - p.at[1]) for x, y in p.pins])
            expect[n] = tuple(net)
            told.append("%s = %s" % (n, ", ".join([p.model[0]] + ["%s=%s" % x for x in p.model[1].items()])))
            continue
        if kind in devices.QUCS:
            name, symbol, order, properties = devices.QUCS[kind]
            (turns, mirror), own = d.settle(p, symbol, turned)
            prop = []
            for k, _, fixed in (x.partition("=") for x in properties.split()):
                if k == "Tox" and p.device[k][1] == 0:                      # Qucs takes no 0. An oxide 1 m thick has no capacitance either
                    fixed = devices.NO_OXIDE
                if fixed:
                    prop.append('"%s" 0' % fixed)
                else:
                    prop.append('"%s" %d' % (val.lumped("%s_%s" % (n, k), p.device[k], "%.9g") + {"V": " V", "I": " A"}.get(k, "") * (number(p.device[k][0], {}) is not None), k in ("Is", "N", "Bf", "V", "I")))
            side = (20, -10) if any(y < 0 for _, y in own) else (-20, 20)
            comps.append("  <%s %s 1 %d %d %d %d %d %d%s>" % (name, n, p.at[0] * GRID, p.at[1] * GRID, *side, mirror, turns, "".join(" " + x for x in prop)))
            expect[n] = tuple(x for _, x in sorted(zip(order, net)))
            more, said = devices.remarks(p, devices.lost(p, properties.split()))
            remarks += more
            notes += said
            continue
        up = deg % 180 == 90
        text = ("34 -13" if kind == "MVH" else "15 -26") if up else "-26 15"
        v = {k: val.get(*own) for k, own in p.sizes.items()}
        q = {k: '"%s" 1' % x for k, x in v.items()}
        if kind == "MTAPER":                                            # Qucs has no taper: three lines, each as wide as the taper in its middle
            w1, w2, length = (p.sizes[k][3] for k in ("W1", "W2", "LEN"))
            notes.append("%s: Qucs-S has no taper, so it is %d lines, each as wide as the taper in its middle" % (n, steps))
            for i, f in enumerate(((i + 0.5) / steps for i in range(steps))):
                k = "%s_section%d" % (n.lower(), i + 1)
                live = not (v["W1"].endswith("mm") or v["W2"].endswith("mm"))
                val.used.update({k: "%s+(%s-%s)*%.6g" % (v["W1"], v["W2"], v["W1"], f)} if live else {})
                ln = "%s_section" % n.lower()
                val.used.update({ln: "%s/%d" % (v["LEN"], steps)} if not v["LEN"].endswith("mm") else {})
                w = k if live else "%.6g mm" % (w1 + (w2 - w1) * f)
                a, b = p.pins
                c = tuple(round(a[j] + (b[j] - a[j]) * f) for j in (0, 1))
                at = lambda g: tuple(round(a[j] + (b[j] - a[j]) * g) for j in (0, 1))
                seg_nets = [net[0] if i == 0 else "%s_k%d" % (n, i), net[1] if i == steps - 1 else "%s_k%d" % (n, i + 1)]   # the ends of the taper, and the joints between sections
                d.join(replace(p, at=c, pins=[at(i / steps), at((i + 1) / steps)], nets=seg_nets), QUCS["MLI"][1])          # wired as any line, to where its ends are
                add("MLIN", "%s_%d" % (n, i + 1), c, deg, text, '"%s" 0 "%s" 0 "%s" 0' % (subst, w, ln if not v["LEN"].endswith("mm") else "%.6g mm" % (
                    length / steps)), MODEL, '"26.85" 0')
            expect[n + "_1"], expect[n + "_%d" % steps] = (net[0], None), (None, net[1])
        else:
            name, qp, order = QUCS[kind]
            name = "MCORN" if p.square else name
            tail = {"MLI": '%s %s "26.85" 0' % (q.get("L"), MODEL), "MCP": '%s %s "Kirschning" 0 "Kirschning" 0 "26.85" 0' % (q.get("L"), q.get("S")),
                    "MTE": '%s %s %s "26.85" 0 "showNumbers" 0' % (q.get("W2"), q.get("WS"), MODEL), "MBN": "", "R": "",
                    "MST": "%s %s" % (q.get("W2"), MODEL), "MEN": MODEL + ' "Kirschning" 0', "L": "", "C": "",
                    "TLE": "", "TLP": "", "CPL": "", "MVH": '"26.85" 0', "MCR": '%s %s %s %s "showNumbers" 0' % (q.get("W2"), q.get("W1"), q.get("W2"), MODEL)}[kind]
            if kind == "R":
                add(name, n, p.at, deg, text, '"%s" 1 "26.85" 0 "0.0" 0 "0.0" 0 "26.85" 0 "US" 0' % val.lumped(p.name, p.value, "%g Ohm"))
            elif kind == "CPL":
                x = {k: val.lumped("%s_%s" % (n, k), p.line[k], {"Z": "%.9g Ohm", "L": "%.9g", "K": "%.9g"}[k[0]]) for k in p.line}
                add(name, n, p.at, deg, "38 -26" if up else "-10 37", '"%s" 1 "%s" 1 "%s" 1 "%s" 1 "%s" 1 "0 dB" 0 "0 dB" 0 "26.85" 0' % tuple(x[k] for k in ("ZE", "ZO", "L", "KE", "KO")))
            elif kind in IDEAL:
                text_of, m = in_air(p.line)
                length = "%.9g mm" % (1e3 * m) if number(text_of, {}) is not None else val.lumped(n + "_L", (text_of, m), "%.9g")
                add(name, n, p.at, deg, text, '"%s" 1 "%s" 1 "0 dB" 0 "26.85" 0' % (val.lumped(n + "_Z", p.line["Z"], "%.9g Ohm"), length))
            elif kind in "LC":
                add(name, n, p.at, deg, text, '"%s" 1 "" 0' % val.lumped(p.name, p.value), '"neutral" 0' if kind == "C" else "")
            else:
                add(name, n, p.at, deg, "38 -26" if kind == "MCP" and up else "-10 37" if kind == "MCP" else text, '"%s" 0' % subst, q.get("W") or q.get("W1") or q["D"], tail)
            d.join(p, qp)
            e = [None] * len(order)
            for k, x in zip(order, net):
                e[k - 1] = x
            expect[n] = tuple(e)
        for i, a, to in d.open_ends(p):
            o = {0: (3, 0), 90: (0, 3), 180: (-3, 0), 270: (0, -3)}[to]
            add("MOPEN", "%s_open%d" % (n, i), (a[0] + o[0], a[1] + o[1]), to, "-20 -40", '"%s" 0' % subst, '"%s" 0' % v["W"], MODEL, '"Kirschning" 0')

    cut = {tuple((x * GRID, y * GRID) for x, y in w): t for w, t in one_name(d.cut()).items()}
    ends = {(x * GRID, y * GRID) for w in d.wires for x, y in w}
    lines = ['  <%d %d %d %d "%s" %d %d %d "">' % (*a, *b, t, a[0] + 10 if t else 0, a[1] - 30 if t else 0, 10 if t else 0) for (a, b), t in cut.items()]

    xs, ys = [p[0] for p in ends] or [0], [p[1] for p in ends] or [0]
    x0, y1 = min(xs), max(ys) + 260
    sub = {k: str(substrate.get(k) or "") for k in ("Er", "Height", "Tand", "Thick", "Sr")}
    own = lambda k, mm: val.get(subst, k, sub[k], mm)
    er = val.text(sub["Er"]) if sub["Er"] and math.isclose(number(sub["Er"], val.values) or 0, diel[0][1], rel_tol=1e-5) else None
    td = val.text(sub["Tand"]) if sub["Tand"] and math.isclose(number(sub["Tand"], val.values) or 0, diel[0][2], rel_tol=1e-5) else None
    comps += [] if not sch.board else ['  <SUBST %s 1 %d %d -30 24 0 0 "%s" 1 "%s" 1 "%s" 1 "%s" 1 "1.72e-08" 1 "%s" 1>' % (
        subst, x0 + 30, y1 + 30, er or "%g" % diel[0][1], own("Height", diel[0][0]), own("Thick", board.copper), td or "%g" % diel[0][2], own("Sr", board.rough))]
    lo, hi = sch.band
    comps.append('  <.SP SP1 1 %d %d 0 61 0 0 "lin" 1 "%.6g GHz" 1 "%.6g GHz" 1 "401" 1 "no" 0 "1" 0 "2" 0 "no" 0 "no" 0>' % (x0 + 260, y1, lo, hi))
    outer = [p.name for p in d.parts if p.kind in ("NPN", "PNP") and p.device["Cjc"][1] and p.device["Xcjc"][1] < 1]
    if outer:
        notes.append("%s: Qucs takes the outer part of the base-collector capacitance, Cjc (1 - Xcjc), at 0 V and not at the bias. That is too much, and changes the "
                     "S-parameters by some percent" % ", ".join(outer))
    if any(p.kind in devices.ACTIVE for p in d.parts):                       # the S-parameters are those at the operating point
        comps.append('  <.DC DC1 1 %d %d 0 46 0 0 "26.85" 0 "1e-6" 0 "1 pA" 0 "1 uV" 0 "no" 0 "150" 0 "no" 0 "none" 0 "CroutLU" 0>' % (x0 + 260, y1 + 130))
    nports = sum(1 for k in expect if re.fullmatch(r"P\d+", k))
    shown = ["S11"] + ["S%d1" % k for k in range(2, nports + 1)]
    comps.append('  <Eqn Results 1 %d %d -31 16 0 0 %s "yes" 0>' % (x0 + 520, y1 + 20, " ".join('"dB_%s=dB(S[%s,1])" 1' % (k, k[1:-1]) for k in shown)))
    if val.used:
        comps.append('  <Eqn Sizes 1 %d %d -31 16 0 0 %s "no" 0>' % (x0 + 760, y1 + 20, " ".join('"%s=%s" 1' % (val.name(k), t) for k, t in val.used.items())))
    colours = ("#0000ff", "#ff0000", "#00aa00", "#aa00aa")
    text = "%s, from %s\\nMicrostrip models without cover and walls. Lengths in the equations are in m." % (path.stem, sch.origin)
    if told:
        text += "\\n\\nPlaceholders: the pins and nets of the source, without a model. Every simulation stops at them.\\n" + "\\n".join(quote(t, safe=PLAIN + ",") for t in devices.sheet(told))
    more, said = devices.of_ports(d.parts)
    remarks += more
    notes += said
    if remarks:
        text += "\\n\\n" + "\\n".join(quote(t, safe=PLAIN + ",") for t in devices.sheet(remarks))
    for (model, says, names, pins), name in boxes.items():
        path.with_name(name + ".sch").write_text(placeholder(model, dict(says), names, pins), encoding="utf-8")
    path.write_text("\n".join([
        "<Qucs Schematic 0.0.19>", "<Properties>", "  <View=%d,%d,%d,%d,0.6,0,0>" % (x0 - 200, min(ys) - 260, max(xs) + 300, y1 + 700), "  <Grid=10,10,1>",
        "  <DataSet=%s.dat>" % path.stem, "  <DataDisplay=%s.dpl>" % path.stem, "  <OpenDisplay=0>", "  <Script=%s.m>" % path.stem, "  <RunScript=0>",
        "  <showFrame=0>", "</Properties>", "<Symbol>", "</Symbol>", "<Components>", *comps, "</Components>", "<Wires>", *lines, "</Wires>", "<Diagrams>",
        '  <Rect %d %d 640 320 3 #c0c0c0 1 00 0 %g %g %g 0 -50 10 0 1 -1 1 1 315 0 225 1 0 0 "Frequency (Hz)" "dB" "">' % (
            x0 + 1200, y1 + 380, lo * 1e9, (hi - lo) * 1e8, hi * 1e9),
        *['\t<"dB_%s" %s 2 3 0 0 0>' % c for c in zip(shown, colours)], "  </Rect>", "</Diagrams>", "<Paintings>",
        '  <Text %d %d 14 #000000 0 "%s">' % (x0, min(ys) - 200 - 22 * text.count("\\n"), text),
        *['  <Text %d %d 12 #aa0000 0 "%s">' % (a[0] * GRID, a[1] * GRID, t) for t, a in d.missing], "</Paintings>", ""]), encoding="utf-8")
    return list(dict.fromkeys(notes + val.notes)), expect


def compare(path, expect):
    """Notes on connections that differ from the netlist that Qucs-S makes; None if there is no Qucs-S."""
    exe = shutil.which("qucs-s") or shutil.which("qucs")
    if not exe:
        return None
    with tempfile.TemporaryDirectory() as t:
        for f in (path, *path.parent.glob(PREFIX + "*.sch")):
            shutil.copy(f, t)
        env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
        net = Path(t) / "out.net"
        subprocess.run([exe, "-n", "-i", str(Path(t) / path.name), "-o", str(net)], env=dict(env, QT_QPA_PLATFORM="offscreen"), capture_output=True, cwd=t, timeout=60)
        if not net.exists():
            return ["Qucs-S could not read the schematic"]
        got = {m[1]: m[2].split() for m in re.finditer(r"^\.?\w+:(\w+)((?: +[\w.]+(?![\w.]*=))+)", re.sub(r"(?ms)^\.Def:(?!End).*?^\.Def:End$", "", net.read_text(encoding="utf-8")), re.M)}
    return same_nets(expect, got, "Qucs-S", "gnd")
