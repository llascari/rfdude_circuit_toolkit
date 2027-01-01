"""A design of a Genesys workspace as a KiCad schematic, drawn as in Genesys, with symbols for the microstrip parts.

KiCad has no such symbols. These have real pins, so the nets, the checks and the fields of KiCad work; they are not on the board and not in the list
of parts. KiCad does not calculate with them: the sizes are the numbers of the layout, the formulas are kept beside them.
`python3 write_kicad.py` writes the library rfsolve/kicad/RF_Microstrip.kicad_sym.
"""
import math
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

import devices

if __name__ != "__main__":
    from formulas import number
    from schematic import IDEAL, Drawing, Values, box_shape, same_nets, turn

SCALE, GRID = 0.018, 1                                      # steps of 1.27 mm
MM = 1.27
LIB, BOXES = "RF_Microstrip", "Placeholders"
VERSION, PROGRAM = "20250114", "9.0"                        # KiCad 9 and 10 read this
HOME = Path(__file__).resolve().parent.parent / "kicad"
W = 0.762                                                   # half the drawn width of a strip
STRIP = [(-2.54, W), (2.54, W), (2.54, -W), (-2.54, -W)]
# name: (letter, text, polygons, pins (x, y, direction to the body) in the order of Genesys); y up, mm
SYMBOLS = {
    "Line": ("TL", "Microstrip line: W, L", [STRIP], [(-3.81, 0, 0), (3.81, 0, 180)]),
    "Taper": ("TP", "Linear microstrip taper: W1 at pin 1, W2 at pin 2, L", [[(-2.54, 1.27), (2.54, 0.508), (2.54, -0.508), (-2.54, -1.27)]],
              [(-3.81, 0, 0), (3.81, 0, 180)]),
    "Coupled": ("TL", "Two coupled microstrip lines: W, S, L. Pins 1 and 4 are one line, 2 and 3 the other",
                [[(x, y + 1.27) for x, y in STRIP], [(x, y - 1.27) for x, y in STRIP]], [(-3.81, 1.27, 0), (-3.81, -1.27, 0), (3.81, -1.27, 180), (3.81, 1.27, 180)]),
    "Tee": ("TE", "Microstrip tee: W1 and W2 at pins 1 and 2, W3 at the side line, pin 3",
            [[(-2.54, W), (2.54, W), (2.54, -W), (W, -W), (W, -2.54), (-W, -2.54), (-W, -W), (-2.54, -W)]], [(-3.81, 0, 0), (3.81, 0, 180), (0, -3.81, 90)]),
    "Bend": ("BN", "Microstrip bend of 90 degrees with its corner cut: W", [[(-2.54, W), (-W, W), (W, -W), (W, -2.54), (-W, -2.54), (-W, -W), (-2.54, -W)]],
             [(-3.81, 0, 0), (0, -3.81, 90)]),
    "Step": ("ST", "Step between microstrip lines of widths W1 and W2", [[(-2.54, 1.27), (0, 1.27), (0, 0.508), (2.54, 0.508), (2.54, -0.508), (0, -0.508), (0, -1.27), (-2.54, -1.27)]],
             [(-3.81, 0, 0), (3.81, 0, 180)]),
    "Cross": ("X", "Microstrip cross: W1 at pins 1 and 2, W2 at pins 3 and 4", [[(-2.54, W), (-W, W), (-W, 2.54), (W, 2.54), (W, W), (2.54, W), (2.54, -W), (W, -W), (W, -2.54),
              (-W, -2.54), (-W, -W), (-2.54, -W)]], [(-3.81, 0, 0), (3.81, 0, 180), (0, 3.81, 270), (0, -3.81, 90)]),
    "Via": ("VH", "Via from a microstrip line to the ground plane: D, its hole", [[(1.27 * x, 1.27 * y) for x, y in (
        (1, 0), (.707, .707), (0, 1), (-.707, .707), (-1, 0), (-.707, -.707), (0, -1), (.707, -.707))]], [(-2.54, 0, 0)]),
    "Ideal": ("TL", "Ideal transmission line without loss: Z, and E degrees at F, or the length L with the effective permittivity K",
              [[(-2.54, 0.508), (2.54, 0.508), (2.54, -0.508), (-2.54, -0.508)]], [(-3.81, 0, 0), (3.81, 0, 180)]),
    "IdealCoupled": ("TL", "Two ideal coupled lines without loss: ZE and ZO of the even and the odd mode, the length L and the effective permittivities KE and KO. Pins 1 and 4 are one line, 2 and 3 the other",
                     [[(x, y * 2 / 3 + s) for x, y in STRIP] for s in (1.27, -1.27)], [(-3.81, 1.27, 0), (-3.81, -1.27, 0), (3.81, -1.27, 180), (3.81, 1.27, 180)]),
    "Port": ("P", "Port of a planar circuit, to the ground plane below it", [[(-2.54, 1.27), (0, 1.27), (1.27, 0), (0, -1.27), (-2.54, -1.27)]], [(2.54, 0, 180)])}
KIND = {"MLI": "Line", "MTAPER": "Taper", "MCP": "Coupled", "MTE": "Tee", "MBN": "Bend", "MST": "Step", "MCR": "Cross", "MVH": "Via", "TLE": "Ideal", "TLP": "Ideal", "CPL": "IdealCoupled"}
FIELD = {"LEN": "L", "WS": "W3"}


def q(text):
    return '"%s"' % str(text).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def prop(name, value, x=0, y=0, angle=0, shown=False, justify=""):
    return "(property %s %s (at %.4g %.4g %d) (effects (font (size 1.27 1.27))%s%s))" % (
        q(name), q(value), x, y, angle, " (justify %s)" % justify if justify else "", "" if shown else " (hide yes)")


def symbol(name, prefix=""):
    letter, text, shapes, pins = SYMBOLS[name]
    o = ["(symbol %s (pin_numbers (hide yes)) (pin_names (offset 0) (hide yes)) (exclude_from_sim yes) (in_bom no) (on_board no)" % q(prefix + name),
         prop("Reference", letter, 0, 2.54, shown=True), prop("Value", name, 0, -2.54 if name != "Tee" else -5.08, shown=True), prop("Footprint", ""),
         prop("Datasheet", ""), prop("Description", text), "(symbol %s" % q(name + "_0_1")]
    o += ["(polyline (pts %s) (stroke (width 0.1524) (type default)) (fill (type background)))" % " ".join("(xy %g %g)" % p for p in s + s[:1]) for s in shapes]
    o += [")", "(symbol %s" % q(name + "_1_1")]
    o += ['(pin passive line (at %g %g %d) (length 1.27) (name "~" (effects (font (size 1.27 1.27)))) (number "%d" (effects (font (size 1.27 1.27)))))' % (*p, i + 1)
          for i, p in enumerate(pins)]
    return "\n".join(o + [")", ")"])


def library():
    return "(kicad_symbol_lib (version 20241209) (generator %s) (generator_version %s)\n%s\n)\n" % (q("rfsolve"), q(PROGRAM), "\n".join([*(symbol(n) for n in SYMBOLS), active("TR").replace(LIB + ":", "", 1)]))


def device(k):
    """R, L or C of KiCad's own library, so that a footprint and a part number can be given to it."""
    line = lambda *p, w=0.254: "(polyline (pts %s) (stroke (width %g) (type default)) (fill (type none)))" % (" ".join("(xy %g %g)" % q for q in p), w)
    body, reach = {"R": (["(rectangle (start -1.016 -2.54) (end 1.016 2.54) (stroke (width 0.254) (type default)) (fill (type none)))"], 1.27),
                   "C": ([line((-2.032, 0.762), (2.032, 0.762), w=0.508), line((-2.032, -0.762), (2.032, -0.762), w=0.508)], 2.794),
                   "L": (["(arc (start 0 %g) (mid 0.6323 %g) (end 0 %g) (stroke (width 0) (type default)) (fill (type none)))" % (y, y + 0.635, y + 1.27)
                          for y in (-2.54, -1.27, 0, 1.27)], 1.27)}[k]
    name = {"R": "Resistor", "L": "Inductor", "C": "Unpolarized capacitor"}[k]
    o = ['(symbol "Device:%s" (pin_numbers (hide yes)) (pin_names (offset 0)) (exclude_from_sim no) (in_bom yes) (on_board yes)' % k, prop("Reference", k, 2.032, 0, 90, True),
         prop("Value", k, 0, 0, 90, True), prop("Footprint", "", -1.778, 0, 90), prop("Datasheet", "~"), prop("Description", name),
         '(symbol "%s_0_1"' % k, *body, ")", '(symbol "%s_1_1"' % k]
    o += ['(pin passive line (at 0 %g %d) (length %g) (name "~" (effects (font (size 1.27 1.27)))) (number "%d" (effects (font (size 1.27 1.27)))))' % p
          for p in ((3.81, 270, reach, 1), (-3.81, 90, reach, 2))]
    return "\n".join(o + [")", ")"])


LETTER = {"D": "D", "VSRC": "V", "ISRC": "I", "AMP": "MES", "TR": "T", "NJF": "J", "NMOS": "M"}


def active(kind):
    """A diode, transistor or source, with the names and pins of KiCad's own library, so that it can be exchanged for that one and simulated."""
    lib, pins, order, sim = devices.KICAD[kind]
    line = lambda *p: "(polyline (pts %s) (stroke (width 0.254) (type default)) (fill (type none)))" % " ".join("(xy %g %g)" % q for q in p)
    ring = lambda r, x=0: "(circle (center %g 0) (radius %g) (stroke (width 0.254) (type default)) (fill (type background)))" % (x, r)
    arrow = {"NPN": [(1.27, -2.54), (2.54, -2.54), (2.54, -1.27)], "PNP": [(1.9, -0.7), (0.63, -0.7), (0.63, -1.97)]}
    body = {"D": lambda: [line((1.27, 1.27), (-1.27, 0), (1.27, -1.27), (1.27, 1.27)), line((-1.27, 1.27), (-1.27, -1.27)), line((-1.27, 0), (1.27, 0))],
            "VSRC": lambda: [ring(2.54), line((-0.6, 1.27), (0.6, 1.27)), line((0, 0.67), (0, 1.87)), line((-0.6, -1.27), (0.6, -1.27))],
            "ISRC": lambda: [ring(2.54), line((0, 1.5), (0, -1.5)), line((-0.6, -0.6), (0, -1.5), (0.6, -0.6))],
            "TR": lambda: ["(arc (start %g %g) (mid %g %g) (end %g %g) (stroke (width 0.254) (type default)) (fill (type none)))" % (1.27 * s, y, 0.4 * s, y - 1.27, 1.27 * s, y - 2.54)
                           for s in (-1, 1) for y in (3.81, 1.27, -1.27)] + ["(circle (center %g 2.8) (radius 0.25) (stroke (width 0) (type default)) (fill (type outline)))" % x for x in (-1.9, 1.9)],
            "NJF": lambda: [ring(2.8, 1.27), line((0, 1.9), (0, -1.9)), line((-2.54, 0), (0, 0)), line((-1.3, 0.6), (0, 0), (-1.3, -0.6)), line((0, 1.27), (2.54, 1.27), (2.54, 2.54)), line((0, -1.27), (2.54, -1.27), (2.54, -2.54))],
            "NMOS": lambda: [ring(2.8, 1.27), line((-1.27, 0), (-0.5, 0)), line((-0.5, 1.9), (-0.5, -1.9)), *(line((0.2, y + 0.5), (0.2, y - 0.5)) for y in (1.4, 0, -1.4)), line((0.2, 1.4), (2.54, 1.4), (2.54, 2.54)),
                             line((0.2, -1.4), (2.54, -1.4), (2.54, -2.54)), line((0.2, 0), (5.08, 0), (5.08, -2.54)), line((1.3, 0.5), (0.2, 0), (1.3, -0.5))],
            "AMP": lambda: [ring(2.54), line((-0.9, -1), (0, 1.2), (0.9, -1)), line((-0.5, 0), (0.5, 0))]}.get(
        kind, lambda: [ring(2.8, 1.27), line((0, 1.9), (0, -1.9)), line((-2.54, 0), (0, 0)), line((0, 0.63), (2.54, 2.54)), line((0, -0.63), (2.54, -2.54)), line(*arrow[kind])])()
    name, letter = lib.split(":")[1], LETTER.get(kind, "Q")
    o = ["(symbol %s (pin_numbers (hide yes)) (pin_names (offset 0) (hide yes)) (exclude_from_sim no) (in_bom yes) (on_board yes)" % q(lib), prop("Reference", letter, 0, 5.6 if kind == "TR" else 3.81, shown=True), prop("Value", name, 0, -5.6 if kind == "TR" else -3.81, shown=True),
         prop("Footprint", ""), prop("Datasheet", ""), prop("Description", ""), "(symbol %s" % q(name + "_0_1"), *body, ")", "(symbol %s" % q(name + "_1_1")]
    for (x, y), n in sorted(zip(pins, order), key=lambda v: v[1]):
        x, y = MM * x, -MM * y
        side = (0 if x < 0 else 180) if kind == "TR" else 0 if x < 0 else 270 if y > 0 else 90 if y < 0 else 180
        o.append('(pin passive line (at %g %g %d) (length %g) (name "~" (effects (font (size 1.27 1.27)))) (number "%d" (effects (font (size 1.27 1.27)))))' % (x, y, side, 1.27 if kind == "TR" else 2.54, n))
    return "\n".join(o + [")", ")"])


def turned(p, turns, mirror):
    """Where a pin is, from the middle: KiCad turns against the clock, then mirrors left to right."""
    x, y = turn(p, -90 * turns)
    return (-x if mirror else x), y


def simulation(p):
    """The fields for the simulator of KiCad. A value that is the usual one of SPICE, or no effect at all, is not stated."""
    v = {k: x for k, (_, x) in p.device.items()}
    if p.kind == "TR":
        return {**devices.KICAD[p.kind][3], "Sim.Params": 'type="X" model="ideal_transformer n=%.9g" lib=""' % v["N"]}
    if p.kind in ("VSRC", "ISRC", "AMP"):
        said = {"dc": v.get("V", v.get("I", 0))}
    else:
        said = {k.lower(): x for k, x in v.items() if k in ("Is", "Area", "Vto", "Beta", "Kp", "W", "L") or k not in ("Temp", *devices.KICAD_LACKS.get(p.kind, ())) and not math.isclose(x, devices.USUAL[p.kind][k], rel_tol=1e-12)}
    return {**devices.KICAD[p.kind][3], "Sim.Params": " ".join("%s=%.9g" % x for x in said.items())}


def placeholder(name, model, pins, names, prefix=""):
    """A box with its pins, given in steps from its middle with y down, wherever the source had them. Lines lead from them to the box."""
    w, h, lead = box_shape(pins)
    w, h = MM * w, MM * h
    line = lambda pts, fill, style: "(polyline (pts %s) (stroke (width 0.1524) (type %s)) (fill (type %s)))" % (" ".join("(xy %g %g)" % p for p in pts), style, fill)
    ends = [(MM * x, -MM * y) for x, y in pins]
    o = ["(symbol %s (pin_numbers (hide yes)) (pin_names (offset 0)) (exclude_from_sim yes) (in_bom yes) (on_board yes)" % q(prefix + name), prop("Reference", "X", 0, h + MM, shown=True),
         prop("Value", model, 0, -h - MM, shown=True), prop("Footprint", ""), prop("Datasheet", ""), prop("Description", "Placeholder for %s: its pins and nets, no model" % model), "(symbol %s" % q(name + "_0_1"),
         line([(-w, h), (w, h), (w, -h), (-w, -h), (-w, h)], "background", "dash")]
    o += [line([(MM * x, -MM * y) for x, y in ab], "none", "default") for ab in lead if ab[0] != ab[1]]
    o += [")", "(symbol %s" % q(name + "_1_1")]
    o += ['(pin passive line (at %g %g %d) (length 0) (name %s (effects (font (size 0.8 0.8)))) (number "%d" (effects (font (size 0.8 0.8)))))' % (*e, 180 if e[0] > 0 else 0, q(n or "~"), i + 1)
          for i, (e, n) in enumerate(zip(ends, names))]
    return "\n".join(o + [")", ")"])


def ground():
    return "\n".join(['(symbol "power:GND" (power) (pin_numbers (hide yes)) (pin_names (offset 0) (hide yes)) (exclude_from_sim no) (in_bom yes) (on_board yes)',
                      prop("Reference", "#PWR", 0, -6.35), prop("Value", "GND", 0, -3.81, shown=True), prop("Footprint", ""), prop("Datasheet", ""), prop("Description", "Ground"),
                      '(symbol "GND_0_1" (polyline (pts (xy 0 0) (xy 0 -1.27) (xy 1.27 -1.27) (xy 0 -2.54) (xy -1.27 -1.27) (xy 0 -1.27)) (stroke (width 0) (type default)) (fill (type none))))',
                      '(symbol "GND_1_1" (pin power_in line (at 0 0 270) (length 0) (name "~" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27))))))', ")"])


def short(v):
    """1.5e-11 -> 15p, as KiCad writes values."""
    if not v:
        return "0"
    i = min(max(math.floor(math.log10(abs(v)) / 3 + 1e-9), -5), 3)
    return "%.6g%s" % (v / 10 ** (3 * i), {-5: "f", -4: "p", -3: "n", -2: "u", -1: "m", 0: "", 1: "k", 2: "M", 3: "G"}[i])


def write(sch, path):
    """Write the schematic and the library beside it. Returns (notes, {part: net of Genesys at each pin})."""
    formulas = sch.formulas
    d, val, out, expect = Drawing(sch, SCALE, GRID), Values(formulas), [], {}
    used = {}
    for p in d.parts:
        if p.kind != "MEN":
            for k in p.nets:
                used[k] = used.get(k, 0) + 1
    top, crosses, seen, boxes = uuid.uuid5(uuid.NAMESPACE_URL, "rfsolve/" + path.stem), [], set(), {}      # boxes: {(model, pins, their names): symbol}
    uid = lambda *a: uuid.uuid5(top, "/".join(map(str, a)))
    numbers, told, remarks = {k: v for k, (_, v) in formulas.items()}, [], []

    def place(lib, ref, at, angle, value, fields, spread, listed="no", name="", far=0, mirror=False, beside=0):
        """`spread`: the pins from the middle at 0 degrees, y down."""
        x, y = at
        sides = {(a > 0) - (a < 0) or (b > 0) * 2 - (b < 0) * 2 for a, b in (turn(p, -angle) for p in spread)}       # 1 right, -1 left, 2 below, -2 above
        far = far or (4 if lib.endswith("Coupled") else 2)
        if beside:                                                      # a transistor: on the side where its collector and emitter are, between their wires
            spots = [(x + 3.6 * beside, y + v, "left" if (beside > 0) != mirror else "right") for v in (-.8, .8)]
        elif not sides & {2, -2}:                                         # text goes where no pin is
            spots = [(x, y - far, ""), (x, y + far, "")]
        elif 1 not in sides:
            spots = [(x + 2, y - .8, "left"), (x + 2, y + .8, "left")]
        elif -1 not in sides:
            spots = [(x - 2, y - .8, "right"), (x - 2, y + .8, "right")]
        elif -2 not in sides:
            spots = [(x, y - 3.3, ""), (x, y - 1.7, "")]
        else:
            spots = [(x, y + 1.7, ""), (x, y + 3.3, "")]
        if angle in (90, 180):                                          # KiCad turns the alignment with the symbol
            spots = [(a, b, {"left": "right", "right": "left"}.get(j, j)) for a, b, j in spots]
        turned = 90 if angle % 180 else 0
        while ref in seen:
            ref += "A"
        seen.add(ref)
        o = ["(symbol (lib_id %s) (at @%g @%g %d)%s (unit 1) (exclude_from_sim %s) (in_bom %s) (on_board %s) (dnp no) (uuid %s)" % (
            q(lib), x, y, angle, " (mirror y)" * mirror, "no" if listed == "yes" and not lib.startswith(BOXES) or lib == LIB + ":Port" else "yes", listed, listed, q(uid("part", ref)))]
        for (n, v), (a, b, j) in zip((("Reference", ref), ("Value", value)), spots):
            o.append(prop(n, v, 0, 0, turned, True, j).replace("(at 0 0 ", "(at @%g @%g " % (a, b)))
        for n, v in [("Footprint", ""), ("Datasheet", ""), ("Description", ""), *fields] + ([("Name", name)] if name and name != ref else []):
            o.append(prop(n, v).replace("(at 0 0 ", "(at @%g @%g " % (x, y)))
        o += ['(pin "%d" (uuid %s))' % (i + 1, q(uid("pin", ref, i))) for i in range(len(spread))]
        o.append('(instances (project %s (path "/%s" (reference %s) (unit 1)))))' % (q(path.stem), top, q(ref)))
        out.append("\n".join(o))
        return ref

    for p in d.parts:
        up = p.deg % 180 == 90
        if p.kind == "PORT":
            o = {0: (4, 0), 90: (0, 4), 180: (-4, 0), 270: (0, -4)}[p.deg]
            end = (p.at[0] + o[0], p.at[1] + o[1])
            d.wire(p.at, end)
            d.held.add(end)
            f = {0: 2, 90: 2, 180: -2, 270: -2}[p.deg]
            at = (end[0], end[1] + f) if up else (end[0] + f, end[1])
            ref = place(LIB + ":Port", "P%d" % p.num, at, (180 - p.deg) % 360, "%g Ohm" % p.ohm, [("Z0", "%g Ohm" % p.ohm), ("Sim.Device", "SPICE"), ("Sim.Params", 'type="R" model="0 %.9g" lib=""' % p.ohm), ("Sim.Pins", "1=1")], [(2, 0)])
            expect[ref] = (p.nets[0],)
            continue
        if p.kind == "MEN":
            continue                                                    # a line that ends has a "not connected" mark
        if p.kind == "GND":
            place("power:GND", "#PWR%s" % re.sub(r"\D", "", p.name).zfill(3), p.at, 0, "GND", [], [(0, 0)])
            d.held.add(p.at)
            continue
        ref = p.name if re.fullmatch(r"[A-Za-z_]\w*\d", p.name) else re.sub(r"\W", "_", p.name) + "1"
        if p.kind == "BOX":
            model, says, names = p.model
            symbol_pins = [(b[0] - p.at[0], b[1] - p.at[1]) for b in p.pins]
            same = (model, tuple(symbol_pins), tuple(names))
            base = "Box_" + re.sub(r"\W", "_", model)
            boxes.setdefault(same, base if base not in boxes.values() else "%s_%d" % (base, len(boxes) + 1))
            for t in says.values():
                if number(t, val.values) is not None:
                    val.text(t)                                         # the names in it are listed on the sheet
            taken = {"reference", "value", "footprint", "datasheet", "description", "name"}
            ref = place("%s:%s" % (BOXES, boxes[same]), ref, p.at, 0, model, [("Placeholder", "yes: pins and nets of the source, no model")] + [(k + "_" * (k.lower() in taken), t) for k, t in says.items()],
                        symbol_pins, "yes", p.name, far=max(1, *(abs(y) for _, y in symbol_pins)) + 1)
            told.append("%s = %s%s" % (ref, model, "".join(", %s=%s" % x for x in says.items())))
        elif p.kind in devices.KICAD:
            lib, own, order, _ = devices.KICAD[p.kind]
            letter = LETTER.get(p.kind, "Q")
            (turns, mirror), symbol_pins = d.settle(p, own, turned)
            for k, x in p.device.items():
                val.lumped("%s_%s" % (p.name, k), x)
            value = "%s%s" % (short(p.device["V" if p.kind == "VSRC" else "I"][1]), p.kind[0].replace("I", "A")) if p.kind in ("VSRC", "ISRC") else "%.4g:1" % p.device["N"][1] if p.kind == "TR" else p.model[0] if p.model else p.kind
            formulas_of = [(k + "_formula", t.strip()) for k, (t, _) in p.device.items() if number(t, {}) is None]
            ref = place(lib, ref if ref.startswith(letter) else letter + "_" + ref, p.at, 90 * turns, value, list(simulation(p).items()) + formulas_of,
                        [turn(a, 90 * turns) for a in symbol_pins], "yes", p.name, 3 if len(own) == 2 and p.kind != "D" else 5 if len(own) == 3 else 4 if p.kind == "TR" else 0, mirror,
                        (symbol_pins[1][0] > 0) - (symbol_pins[1][0] < 0) if len(own) == 3 and symbol_pins[0][1] == 0 else 0)
            more, said = devices.remarks(p, devices.lost(p, [k for k in p.device if k not in ("Temp", *devices.KICAD_LACKS.get(p.kind, ()))]))
            remarks += more
            d.notes += said
            crosses += [b for b, k in zip(p.pins, p.nets) if used[k] < 2]
            expect[ref] = tuple(k for _, k in sorted(zip(order, p.nets)))
            continue
        elif p.kind in "RLC":
            symbol_pins = [(-3, 0), (3, 0)]
            formula = p.value[0].strip()
            more = [] if re.fullmatch(r"=?[-+\d.eE]+", formula) else [("Value_formula", formula)]
            val.lumped(p.name, p.value)
            ref = place("Device:" + p.kind, ref if ref[0] == p.kind else p.kind + "_" + ref, p.at, (90 - p.deg) % 360, short(p.value[1]), more, [(0, -3), (0, 3)], "yes", p.name)
        else:
            kind, sizes, fields = KIND[p.kind], {}, []
            for k, own in p.sizes.items():
                val.get(*own)                                           # collects the names, and the notes where the layout differs
                mm = own[3] if own[3] is not None else 1e3 * number(own[2], numbers)
                sizes[FIELD.get(k, k)] = mm
                fields.append((FIELD.get(k, k), "%.6g mm" % mm))
                if own[2] and not re.fullmatch(r"=?[-+\d.eE]+", own[2].strip()):
                    fields.append((FIELD.get(k, k) + "_formula", own[2].strip()))
            symbol_pins = [(round(x / MM), round(-y / MM)) for x, y, _ in SYMBOLS[kind][3]]
            if p.kind in IDEAL:
                for k, (t, x) in p.line.items():
                    val.lumped("%s_%s" % (p.name, k), (t, x))
                    fields.append((k, {"Z": "%.9g Ohm", "E": "%.9g deg", "F": "%.9g GHz", "L": "%.9g mm", "K": "%.9g"}[k[0]] % (x * {"F": 1e-9, "L": 1e3}.get(k, 1))))
                text = " ".join("%s=%s" % (k, re.sub(r"^[\d.e+-]+", lambda m: "%.4g" % float(m[0]), x).replace(" ", "")) for k, x in fields)
                fields += [(k + "_formula", t.strip()) for k, (t, _) in p.line.items() if not re.fullmatch(r"=?[-+\d.eE]+", t.strip())]
            same = len({"%.6g" % sizes[k] for k in sizes if k[0] == "W"}) == 1
            text = text if p.kind in IDEAL else " ".join("%s=%.4g" % (k, v) for k, v in ({"W": sizes.get("W", sizes.get("W1")), **{k: v for k, v in sizes.items() if k[0] != "W"}} if same else sizes).items())
            ref = place("%s:%s" % (LIB, kind), ref, p.at, -p.deg % 360, text, fields + [("Corner", "square")] * p.square, symbol_pins if p.kind not in ("MCP", "CPL") else [(-3, 0), (3, 0)], name=p.name)
        d.join(p, symbol_pins)
        crosses += [b for b, k in zip(p.pins, p.nets) if used[k] < 2]
        expect[ref] = tuple(p.nets)

    d.held.update(crosses)
    cut = d.cut(loose=False)
    ends = [e for w in cut for e in w] or [(0, 0)]
    x0, y0, x1, y1 = min(x for x, _ in ends), min(y for _, y in ends), max(x for x, _ in ends), max(y for _, y in ends)
    table = ["%s = %.6g%s" % (k, val.values[k], "" if re.fullmatch(r"[-+\d.eE]+", t) else "  = " + t) for k, t in val.used.items() if k in val.values]
    rows = 45
    columns = [table[i:i + rows] for i in range(0, len(table), rows)] or [[]]
    wide, high = (x1 - x0) * MM + 60, (y1 - y0) * MM + 90 + 2.2 * max(len(c) for c in columns)
    paper = next((n for n, a, b in (("A4", 297, 210), ("A3", 420, 297), ("A2", 594, 420), ("A1", 841, 594)) if wide <= a and high <= b), "A0")
    dx, dy = 25 - x0, 30 - y0                                           # steps
    sheet = lambda t: re.sub(r"@(-?[\d.eE+-]+) @(-?[\d.eE+-]+)", lambda m: "%.6g %.6g" % ((float(m[1]) + dx) * MM, (float(m[2]) + dy) * MM), t)
    count, body = {}, []
    for w in cut:
        for e in w:
            count[e] = count.get(e, 0) + 1
        body.append("(wire (pts (xy @%d @%d) (xy @%d @%d)) (stroke (width 0) (type default)) (uuid %s))" % (*w[0], *w[1], q(uid("wire", w))))
    body += ["(junction (at @%d @%d) (diameter 0) (color 0 0 0 0) (uuid %s))" % (*e, q(uid("dot", e))) for e, n in count.items() if n > 2]
    body += ["(no_connect (at @%d @%d) (uuid %s))" % (*e, q(uid("open", e))) for e in dict.fromkeys(crosses)]
    body += ["(label %s (at @%d @%d 0) (effects (font (size 1.27 1.27)) (justify left bottom)) (uuid %s))" % (q(t), *a, q(uid("label", a))) for (a, _), t in cut.items() if t]

    def text(t, x, y, size=1.27):
        body.append("(text %s (exclude_from_sim yes) (at @%d @%d 0) (effects (font (size %g %g)) (justify left top)) (uuid %s))" % (q(t), x, y, size, size, q(uid("text", x, y))))
    text("%s, from %s" % (path.stem, sch.origin), x0, y0 - 18, 3)
    if any(p.kind == "TR" for p in d.parts):                                # KiCad hands a text that begins like this to its simulator
        body.append("(text %s (exclude_from_sim no) (at @%d @%d 0) (effects (font (size 1.27 1.27)) (justify left top)) (uuid %s))" % (q(devices.SUBCIRCUIT), x1 + 6, y0, q(uid("text", "TR"))))
    if sch.board:
        text("Sizes in mm. Board: %s, copper %.3g um. A cross is an open end of a line.\nThe microstrip symbols are not parts: they show the copper that is on the board." % (
            " + ".join("%g mm of er %g, tan d %g" % l for l in sch.board.under), 1e3 * sch.board.copper), x0, y0 - 14)
    for t, a in d.missing:
        text(t, *a)
    for i, c in enumerate(columns):
        if c:
            text(("Names, lengths in m\n" if i == 0 else "\n") + "\n".join(c), x0 + 60 * i, y1 + 10)
    more, said = devices.of_ports(d.parts)
    remarks += more
    d.notes += said
    if told or remarks:
        text("\n".join((["Placeholders: the pins and nets of the source, without a model. Not to be simulated."] if told else []) + devices.sheet(told + remarks)), x0, y1 + 14 + round(2.2 * max(len(c) for c in columns) / MM))
    names = dict.fromkeys(m for o in out for m in re.findall(r'lib_id "%s:(\w+)"' % LIB, o) if m in SYMBOLS)
    drawn = lambda prefix="": [placeholder(n, m, pins, called, prefix) for (m, pins, called), n in boxes.items()]
    libs = [symbol(n, LIB + ":") for n in names] + drawn(BOXES + ":") + [device(k) for k in "RLC" if any('"Device:%s"' % k in o for o in out)] + [active(k) for k in devices.KICAD if any("(lib_id %s)" % q(devices.KICAD[k][0]) in o for o in out)] + (
        [ground()] if any('"power:GND"' in o for o in out) else [])
    path.write_text("(kicad_sch (version %s) (generator %s) (generator_version %s) (uuid %s) (paper %s)\n(lib_symbols\n%s\n)\n%s\n(sheet_instances (path \"/\" (page \"1\")))\n)\n" % (
        VERSION, q("rfsolve"), q(PROGRAM), q(top), q(paper), "\n".join(libs), "\n".join(sheet(b) for b in body + out)), encoding="utf-8")
    (path.parent / (LIB + ".kicad_sym")).write_text(library(), encoding="utf-8")
    (path.parent / "sym-lib-table").write_text('(sym_lib_table\n  (version 7)\n  (lib (name "%s")(type "KiCad")(uri "${KIPRJMOD}/%s.kicad_sym")(options "")(descr "Microstrip parts, from rfsolve"))\n%s)\n' % (
        LIB, LIB, '  (lib (name "%s")(type "KiCad")(uri "${KIPRJMOD}/%s.kicad_sym")(options "")(descr "Placeholders of this schematic, from rfsolve"))\n' % (BOXES, BOXES) if boxes else ""), encoding="utf-8")
    if boxes:
        (path.parent / (BOXES + ".kicad_sym")).write_text("(kicad_symbol_lib (version 20241209) (generator %s) (generator_version %s)\n%s\n)\n" % (q("rfsolve"), q(PROGRAM), "\n".join(drawn())), encoding="utf-8")
    return list(dict.fromkeys(d.notes + val.notes)), expect


def compare(sch, expect):
    """Notes on connections that differ from the netlist of KiCad; None if there is no kicad-cli."""
    if not shutil.which("kicad-cli"):
        return None
    with tempfile.TemporaryDirectory() as t:
        out, copy = Path(t) / "n.net", Path(t) / sch.name
        copy.write_text(sch.read_text(encoding="utf-8").replace("(on_board no)", "(on_board yes)"), encoding="utf-8")        # KiCad leaves the others out of a netlist
        p = subprocess.run(["kicad-cli", "sch", "export", "netlist", "-o", str(out), str(copy)], capture_output=True, encoding="utf-8", errors="replace", timeout=120)
        if p.returncode or not out.exists():
            return ["KiCad could not read the schematic: " + (p.stderr.strip().splitlines() or ["?"])[-1][:200]]
        got = {}
        for net in re.split(r"\(net\s", out.read_text(encoding="utf-8").split("(nets", 1)[-1])[1:]:
            name = re.search(r'\(name "([^"]*)"\)', net)[1]
            for ref, pin in re.findall(r'\(node\s+\(ref "([^"]+)"\)\s+\(pin "(\d+)"\)', net):
                got.setdefault(ref, {})[int(pin)] = name
    return same_nets(expect, {r: [v[k] for k in sorted(v)] for r, v in got.items()}, "KiCad", "GND")


if __name__ == "__main__":
    f = HOME / (LIB + ".kicad_sym")
    f.write_text(library(), encoding="utf-8")
    print(f)
    sys.exit(0)
