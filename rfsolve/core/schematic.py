"""Drawn schematics between programs: the pins of each kind of part, values with their formulas, and a drawing on the grid of the next program.

The record itself is `Schematic` in formats/records.py. `genesys_drawing`, `qucs_drawing` and `circuitrf_drawing` read one; `write_qucs`, `write_circuitrf`,
`write_kicad` and `write_genesys` draw it again. The kinds of parts have their names from Genesys.
"""
import math
import re
from collections import Counter
from dataclasses import replace

import devices
import microstrip
from formats.records import Board, Element, Schematic
from formulas import number
from wiring import plain_names

EDGE = "_common_edge"       # end of the name of the inductor beside a step whose lines share an edge. `from_qucs` leaves it out of the board
LINE = [(0, 0), (1000, 0)]
# model: pins from the point that a part turns around, y down; middle of the symbol
SHAPE = {"MLI": (LINE, (500, 0)), "MTAPER": (LINE, (500, 0)), "R": (LINE, (500, 0)),
         "MCP": ([(0, 0), (0, 1000 / 3), (1000, 1000 / 3), (1000, 0)], (500, 500 / 3)),
         "CPL": ([(0, 0), (0, 1000 / 3), (1000, 1000 / 3), (1000, 0)], (500, 500 / 3)),
         "MTE": ([(0, 0), (2000 / 3, 0), (1000 / 3, 1000 / 3)], (1000 / 3, 0)),
         "MBN": ([(0, 0), (1000 / 3, 1000 / 3)], (1000 / 3, 0)), "MST": ([(0, 0), (2000 / 3, 0)], (1000 / 3, 0)),
         "MEN": ([(0, 0)], (500 / 3, 0)),
         "C": (LINE, (500, 0)), "L": (LINE, (500, 0)), "TLE": (LINE, (500, 0)), "TLP": (LINE, (500, 0)), "GND": ([(0, 0)], (0, 0)), "MVH": ([(0, 0)], (1000 / 3, 0)),
         **{k: (LINE, (500, 0)) for k in ("D", "VSRC", "ISRC", "AMP")}, "TR": ([(0, 0), (2000 / 3, 0), (0, 1000), (2000 / 3, 1000)], (1000 / 3, 500)), **{k: ([(0, 0), (2000 / 3, -1000 / 3), (2000 / 3, 1000 / 3)], (1000 / 3, 0)) for k in ("NPN", "PNP", "NJF")},
         "NMOS": ([(0, 0), (2500 / 3, -1000 / 3), (2500 / 3, 1000 / 3), (1000, 0)], (500, 0)),
         "MCR": ([(0, 0), (2000 / 3, 0), (1000 / 3, -1000 / 3), (1000 / 3, 1000 / 3)], (1000 / 3, 0))}
SIZES = {"MLI": dict(W=2, L=3), "MTAPER": dict(W1=2, W2=3, LEN=4), "MCP": dict(W=3, L=4, S=5), "MTE": dict(W1=2, W2=3, WS=4), "MBN": dict(W=6), "MCR": dict(W1=2, W2=3), "MVH": dict(D=4)}
# ideal lines, without loss: impedance and an angle at a frequency, or a length and the effective permittivity; two coupled ones have those of the even and the odd mode
IDEAL = {"TLE": ("Z", "E", "F"), "TLP": ("Z", "L", "K"), "CPL": ("ZE", "ZO", "L", "KE", "KO")}
C0 = 299792458
UNIT = {"R": "ohm", "L": "H", "C": "F"}

EARTH = "ground"
NONE = Board("none", [(1.0, 1.0, 0.0)], 0.018, 0.0)         # for a circuit without lines, where a writer needs a number


def no_line(line):
    """Why these are not the values of an ideal line, or "". `line`: {name: (formula, number or None)}."""
    gone = [k for k, (_, v) in line.items() if v is None]
    if gone:
        return "its %s cannot be worked out" % " and ".join(gone)
    bad = [k for k, (_, v) in line.items() if v < {"K": 1, "E": 0, "L": 0, "KE": 1, "KO": 1}.get(k, 1e-9)]
    return "its %s = %g makes no line" % (bad[0], line[bad[0]][1]) if bad else ""


def in_air(line):
    """(formula, number) of the length in m that a line in air has with the same delay."""
    v = {k: x for k, (_, x) in line.items()}
    m = C0 * v["E"] / (360 * v["F"]) if "E" in v else v["L"] * math.sqrt(v["K"])
    if all(re.fullmatch(r"=?[-+\d.eE]+", t.strip()) for k, (t, _) in line.items() if k != "Z"):
        return "%.12g" % m, m
    t = {k: x.strip().lstrip("=") for k, (x, _) in line.items()}
    return ("%d*(%s)/(360*(%s))" % (C0, t["E"], t["F"]) if "E" in v else "(%s)*sqrt(%s)" % (t["L"], t["K"])), m


def mode(line, m):
    """The even ("E") or odd ("O") mode of two coupled lines, as an ideal line."""
    return {"Z": line["Z" + m], "L": line["L"], "K": line["K" + m]}


def angle_at_1_ghz(line):
    """(formula, number) in degrees of an ideal line."""
    text, m = in_air(line)
    v = 360e9 * m / C0
    return ("%.12g" % v if number(text, {}) is not None else "360e9*%s/%d" % (text, C0)), v


def told(line):
    """[(name, unit, number)]: what must be the same in every program, however it states the line."""
    if "ZE" in line:
        return [(w + " " + k, u, v) for w, m in (("an even", "E"), ("an odd", "O")) for k, u, v in told(mode(line, m))]
    return [("Z", "ohm", line["Z"][1]), ("length in air", "mm", 1e3 * in_air(line)[1])]


def turn(p, deg):
    c, s = round(math.cos(math.radians(deg))), round(math.sin(math.radians(deg)))
    return p[0] * c - p[1] * s, p[0] * s + p[1] * c


class Values:
    """Values for the other program: a name or formula where the layout agrees with it, else the number of the layout."""

    def __init__(self, formulas, taken=(), plain="%.6g mm"):
        self.taken, self.plain = set(taken), plain                      # names that mean something else there; how it wants a length in mm
        self.formulas, self.values, self.used, self.notes = {}, {}, {}, []
        self.scaled = None                                              # how to write a plain R, L or C: 8.2 nH; else as a number in ohm, H, F
        self.inside = []                                                # names whose formula is being written: one of them again would define itself
        for k, (text, v) in formulas.items():
            self.formulas[k], self.values[k] = text, v

    def name(self, k):
        return k + "_" if k in self.taken else k

    def text(self, formula):
        """The formula with the names of the other program, and all that it needs put in `used`; None if that would give another value."""
        t = re.sub(r"\btune\s*\(", "(", formula.strip().lstrip("="), flags=re.I)
        for w in dict.fromkeys(re.findall(r"(?<![\w.])[A-Za-z_]\w*", t)):
            k = w.lower()
            if k in ("sqrt", "abs"):
                continue
            if k not in self.values or k in self.inside:
                return None
            if k not in self.used:
                self.used[k] = "%.9g" % self.values[k]             # a number, unless its own formula gives the same with the final values
                v = number(self.formulas[k], self.values)
                if v is not None and math.isclose(v, self.values[k], rel_tol=1e-9, abs_tol=1e-15):
                    self.inside.append(k)
                    self.used[k] = self.text(self.formulas[k]) or self.used[k]
                    self.inside.pop()
            t = re.sub(r"(?<![\w.])%s\b" % w, self.name(k), t)
        return re.sub(r"^\(([^()]*)\)$", r"\1", t.strip())

    def fresh(self, k, text):
        """A new name for a formula: never one that the source has, which would then define itself or change its value."""
        while k in self.values or self.used.get(k, text) != text:
            k += "_"
        self.used[k] = text
        return k

    def lumped(self, part, value, plain="%.6g"):
        """Text of a value in ohm, H or F: its name, a new name for its formula, or the number."""
        formula, v = value
        w = number(formula, self.values)
        t = None if re.fullmatch(r"=?[-+\d.eE]+", formula.strip()) or w is None or not math.isclose(w, v, rel_tol=1e-9) else self.text(formula)
        if t and not re.fullmatch(r"[A-Za-z_]\w*", t):
            return self.fresh(re.sub(r"\W", "_", part.lower()) + "_value", t)
        return t or (self.scaled(v, part[0]) if self.scaled and v > 0 and part[0] in "RLC" else plain % v)

    def get(self, part, par, formula, mm):
        """Property text of a length. `mm` is what the layout has, or None."""
        v = number(formula, self.values) if formula else None
        if mm is None:
            return None if v is None else "%.6g" % v
        plain = self.plain % mm
        if v is None:
            return plain
        for factor in (1, 1e-3):
            if abs(v * factor * 1e3 - mm) < 2e-6 + 1e-6 * abs(mm):
                if re.fullmatch(r"=?[-+\d.eE]+", formula.strip()):
                    return plain
                t = self.text(formula)
                if t is None:
                    return plain
                if factor == 1 and re.fullmatch(r"\w+", t):
                    return t
                return self.fresh("%s_%s" % (part.lower(), par.lower()), t if factor == 1 else "(%s)*1e-3" % t)
        self.notes.append("%s: %s=%s gives %.6g, but the layout has %.6g mm. The schematic has the number of the layout" % (part, par, formula, v, mm))
        return plain


class Drawing:
    """A schematic on the grid of another program. `scale`: the size of one unit of the record there, `grid`: the grid."""

    def __init__(self, sch, scale, grid):
        self.scale, self.grid, self.count = scale, grid, sch.count
        self.wires, self.labels, self.notes, self.known = [], {}, list(sch.notes), []
        self.held = set()                                                   # ends of wires that a pin of the new drawing holds
        for points, label in sch.wires:
            q = [self.px(p) for p in points]
            for a, b in zip(q, q[1:]):
                self.wire(a, b, label)
        self.parts, self.missing = [], []                                   # missing: (text, place) of parts that are left out
        for p in sch.parts:
            if isinstance(p, tuple):
                self.missing.append((p[0], self.px(p[1])))
            else:
                self.parts.append(replace(p, at=self.px(p.at), pins=[self.px(q) for q in p.pins]))

    def px(self, p):
        for q, r in self.known:                                             # points a hair apart in Genesys are one point here
            if abs(q[0] - p[0]) < 12 and abs(q[1] - p[1]) < 12:
                return r
        self.known.append((p, tuple(int(round(v * self.scale / self.grid)) for v in p)))
        return self.known[-1][1]

    def wire(self, a, b, label=""):
        if a[0] != b[0] and a[1] != b[1]:
            self.wire(a, (b[0], a[1]), label)
            a = (b[0], a[1])
        if a != b:
            self.wires.append((a, b))
            if label:
                self.labels[(a, b)] = label

    def settle(self, part, symbol, placed):
        """Lay the symbol of a diode, transistor or source on its pins, and wire it. Returns ((turns, mirror), where its pins are from its middle)."""
        way, own = devices.fit(symbol, part, placed)
        own = [tuple(round(v) for v in q) for q in own]
        self.join(replace(part, deg=0), own)
        return way, own

    def join(self, part, symbol):
        """Wires from the pins of the new symbol, given from its middle at 0 degrees, to where the pins were."""
        ends = [(part.at[0] + x, part.at[1] + y) for x, y in (turn(a, part.deg) for a in symbol)]
        self.held.update(ends)
        on = lambda p, a, b: min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])
        for i, (a, b) in enumerate(zip(ends, part.pins)):
            others = [p for k, q in enumerate(zip(ends, part.pins)) if part.nets[k] != part.nets[i] for p in q]
            ways = [((b[0], a[1]), 0), ((a[0], b[1]), 1)]                   # round the other corner, if a pin of another net is on the usual way
            corner = min(ways, key=lambda w: (sum(on(p, a, w[0]) or on(p, w[0], b) for p in others), w[1]))[0]
            self.wire(a, corner)
            self.wire(corner, b)

    def open_ends(self, part):
        """[(pin from 1, place, direction)] of the ends of lines that nothing is joined to."""
        if part.kind not in ("MLI", "MCP"):
            return []
        return [(i + 1, a, (part.deg if SHAPE[part.kind][0][i][0] else part.deg + 180) % 360)
                for i, (k, a) in enumerate(zip(part.nets, part.pins)) if self.count[k] < 2]

    def cut(self, loose=True):
        """{(a, b): label}: the wires, cut where another one or a pin ends on them. Without `loose`, ends that go nowhere are taken off."""
        ends, cut = {p for w in self.wires for p in w}, {}
        for a, b in self.wires:
            on = sorted({p for p in ends if min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])})
            for k, w in enumerate(zip(on, on[1:])):
                cut[w] = cut.get(w) or (self.labels.get((a, b), "") if k == 0 else "")
        while not loose:
            n = Counter(p for w in cut for p in w)
            free = [w for w in cut if not cut[w] and any(n[p] == 1 and p not in self.held for p in w)]       # a name can join it to another place
            if not free:
                break
            for w in free:
                del cut[w]
        return cut


def with_common_edges(sch):
    """The schematic with an inductor beside each step whose lines share an edge: what that edge adds to a centred step, the only kind that Qucs-S has.
    B. C. Wadell, 1991 [Wad91], section 5.5.13, corrected, at low frequency (docs/literature.md)."""
    if not any(isinstance(p, Element) and p.common_edge for p in sch.parts):
        return sch
    parts, count, notes = [], Counter(sch.count), list(sch.notes)
    (h, er, _), = one_dielectric(sch.board, "")[0].under
    for p in sch.parts:
        if isinstance(p, Element) and p.common_edge:
            w = p.sizes["W1"][3], p.sizes["W2"][3]
            more = microstrip.step_inductance(*w, h, er, True) - microstrip.step_inductance(*w, h, er, False)
            (a, b), between = p.pins, p.nets[1] + "_edge"
            m = tuple((u + v) / 2 for u, v in zip(a, b))                     # the step takes the first half of its room, the inductor the second
            half = lambda u, v: tuple((x + y) / 2 for x, y in zip(u, v))
            parts += [replace(p, nets=[p.nets[0], between], at=half(a, m), pins=[a, m], common_edge=False),
                      Element(p.name + EDGE, "L", [between, p.nets[1]], p.deg, half(m, b), [m, b], {}, value=("%.4g" % more, float("%.4g" % more)))]
            count[between] = 2
            notes.append("%s: its lines share an edge. %s of %.3g pH is what that adds to the centred step of Qucs-S, at low frequency (Wadell 1991, eq. 5.5.13.4, corrected)" % (
                p.name, p.name + EDGE, more * 1e12))
        else:
            parts.append(p)
    return replace(sch, parts=parts, count=count, notes=notes)


def one_dielectric(board, program):
    """(the board with one dielectric that gives a wide line the same capacitance, [a note about it])."""
    if len(board.under) == 1:
        return board, []
    high = sum(h for h, *_ in board.under)
    er = high / sum(h / e for h, e, _ in board.under)
    one = (high, er, sum(h / e * t for h, e, t in board.under) * er / high)
    return replace(board, under=[one], formulas={}), ["the board has %d dielectrics, %s can have one: %.6g mm of er %.4g, tan d %.3g in their place" % (len(board.under), program, *one)]


NO_MODEL = "placeholder_without_a_model"      # the value of every resistor inside a placeholder of Qucs-S and circuitRF. Nothing defines it, so each simulator stops and names it
PREFIX = "Placeholder_"                       # their files and cells


def box_shape(pins):
    """(half its width, half its height, [(pin, where its line meets the box)]) of a placeholder, in steps from its middle, wherever the source had the pins."""
    reach = lambda k: min(2 if len(pins) < 3 else 99, max(1, max(abs(p[k]) for p in pins) - 2))
    w, h = reach(0), reach(1)
    into = lambda v, r: max(-r, min(r, v))
    return w, h, [(p, (into(p[0], w), into(p[1], h))) for p in pins]


class Boxes(dict):
    """{(model, its values, names of the pins, their places from the middle): name of its file or cell}: equal parts share one."""

    def name(self, p, val):
        model, says, names = p.model
        for t in says.values():
            if number(t, val.values) is not None:
                val.text(t)                                                 # the names in it are listed on the sheet
        same = (model, tuple(says.items()), tuple(names), tuple((q[0] - p.at[0], q[1] - p.at[1]) for q in p.pins))
        base = PREFIX + re.sub(r"\W", "_", model, flags=re.ASCII)
        free = (n for n in [base] + ["%s_%d" % (base, i) for i in range(2, len(self) + 3)] if n not in self.values())
        return self.setdefault(same, next(free))


def without_boxes(sch):
    """A schematic that was read, with its placeholders among the parts that are left out: they count as parts without a model, whatever file they come from."""
    parts, notes, unknown = [], list(sch.notes), list(sch.unknown)
    for p in sch.parts:
        if isinstance(p, Element) and p.kind == "BOX":
            text = ("%s %s: left out" % (p.name, p.model[0]), p.at)
            notes.append("%s (%s): left out, a placeholder without a model. The circuit is not complete without it" % (p.name, p.model[0]))
            unknown.append((p, notes[-1], text))
            p = text
        parts.append(p)
    return replace(sch, parts=parts, notes=notes, unknown=unknown)


def with_placeholders(sch):
    """The same schematic with a box for every part that was left out, if the source could tell its pins."""
    boxes = {note for _, note, _ in sch.unknown}
    texts = [t for _, _, t in sch.unknown if t]
    return replace(sch, parts=[p for p in sch.parts if p not in texts] + [p for p, _, _ in sch.unknown], notes=[n for n in sch.notes if n not in boxes], unknown=[])


def pins_of(p):
    """(places of the pins, middle) of a part that is laid out anew. A placeholder has them in two columns."""
    if p.kind != "BOX":
        return SHAPE.get(p.kind, ([(0, 0)], (0, 0)))
    rows = (len(p.nets) + 1) // 2
    return [(1000 * (i // rows), 1000 / 3 * (i % rows)) for i in range(len(p.nets))], (500, 500 / 3 * (rows - 1))


def with_names(sch):
    """The same circuit laid out anew: the parts in rows, every pin with the name of its net and no wires between them. For a source whose drawing does not
    tell its connections, for example because its symbols have their pins at other places."""
    parts, wires, k = [], [], 0
    clean = plain_names(n for p in sch.parts if isinstance(p, Element) for n in p.nets)
    real = [p for p in sch.parts if isinstance(p, Element) and p.kind not in ("GND", "MEN")]
    across = max(4, math.ceil(math.sqrt(2 * len(real))))
    high = max([3000] + [1500 + max(y for _, y in pins_of(p)[0]) for p in real])
    for i, p in enumerate(real):
        places, middle = pins_of(p)
        ox, oy = 3000 * (i % across), high * (i // across)
        pins = [(ox + a, oy + b) for a, b in places]
        deg = 180 if p.kind == "PORT" else 0
        parts.append(replace(p, deg=deg, at=(ox + middle[0], oy + middle[1]), pins=pins))
        for (x, y), n in zip(pins, p.nets):
            dx, dy = x - ox - middle[0], y - oy - middle[1]
            way = (500, 0) if p.kind == "PORT" else (0, 500 if dy > 0 else -500) if dx == 0 else (500 if dx > 0 else -500, 0)
            end = (x + way[0], y + way[1])
            if n != EARTH and sch.count[n] < 2:                             # an open end stays one
                continue
            wires.append(([(x, y), end], "" if n == EARTH else "net_" + clean[n]))
            if n == EARTH:
                k += 1
                parts.append(Element("GND%d" % k, "GND", [EARTH], 0, end, [end], {}))
    count = Counter(n for p in parts for n in p.nets)
    return Schematic(sch.name, parts, wires, count, sch.formulas, sch.board, sch.band, sch.notes, sch.source)


def in_a_row(sch):
    """The same circuit drawn as a ladder: parts from port to port in a row, branches hanging down from it to ground or to an open end, parallel parts above each other.
    None for a circuit that is not of this kind."""
    real = [p for p in sch.parts if isinstance(p, Element) and p.kind != "GND"]
    ports = sorted((p for p in real if p.kind == "PORT"), key=lambda p: p.num)
    rest = [p for p in real if p.kind != "PORT"]
    if not 1 <= len(ports) <= 2 or any(p.nets[0] == EARTH for p in ports) or any(SHAPE.get(p.kind, ((),))[0] != LINE or p.nets[0] == p.nets[1] for p in rest):
        return None
    at = lambda n: [p for p in rest if n in p.nets]
    other = lambda p, n: p.nets[1] if p.nets[0] == n else p.nets[0]
    way, todo = {ports[0].nets[0]: [ports[0].nets[0]]}, [ports[0].nets[0]]   # the shortest way to each net, not through ground
    for n in todo:
        for m in (other(p, n) for p in at(n)):
            if m != EARTH and m not in way:
                way[m] = way[n] + [m]
                todo.append(m)
    main = way.get(ports[-1].nets[0])
    if not main or len(ports) == 2 and len(main) < 2 and ports[0].nets == ports[1].nets and not rest:
        return None
    parts, wires, left, x = [], [], list(rest), 0

    def put(p, first, a, deg):
        """The part from the place `a`, with the pin of the net `first` there; `deg`: 0 to the right, 90 down."""
        step = (1000, 0) if deg == 0 else (0, 1000)
        b = (a[0] + step[0], a[1] + step[1])
        same = p.nets[0] == first
        parts.append(replace(p, deg=deg if same else deg + 180, at=((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), pins=[a, b] if same else [b, a]))
        left.remove(p)
        return b

    def ground(a):
        parts.append(Element("GND%d" % (len(parts) + 1), "GND", [EARTH], 0, a, [a], {}))
    parts.append(replace(ports[0], deg=180, at=(0, 0), pins=[(0, 0)]))
    for i, n in enumerate(main):
        start, x = x, x + 1000
        for p in [p for p in at(n) if p in left and other(p, n) not in main[i + 1:i + 2]]:
            chain, here = [p], other(p, n)
            while here != EARTH and sch.count[here] > 1:
                more = [q for q in at(here) if q not in chain]
                if len(more) != 1 or sch.count[here] != 2 or here in main:
                    return None
                chain.append(more[0])
                here = other(more[0], here)
            a, k = (x, 500), n
            wires.append(([(x, 0), a], ""))
            for q in chain:
                a, k = put(q, k, a, 90), other(q, k)
            if k == EARTH:
                ground(a)
            x += 1500
        if i + 1 < len(main):
            wires.append(([(start, 0), (x, 0)], ""))
            for j, p in enumerate([p for p in at(n) if p in left and other(p, n) == main[i + 1]]):
                b = put(p, n, (x, -1000 * j), 0)
                wires += [([(x, -1000 * j), (x, 1000 - 1000 * j)], ""), ([b, (b[0], b[1] + 1000)], "")] if j else []
            x += 1000
    if left:
        return None
    if len(ports) == 2:
        parts.append(replace(ports[1], deg=0, at=(x, 0), pins=[(x, 0)]))
    if x > start:
        wires.append(([(start, 0), (x if len(ports) == 2 else x - 1500, 0)], ""))
    return replace(sch, parts=parts, wires=[w for w in wires if w[0][0] != w[0][1]], count=Counter(n for p in parts for n in p.nets))


def upright(kind, nets, pins, sizes, deg, mirror):
    """The same part without a mirror: only the order of its pins and its angle change."""
    if mirror and kind == "MTE":
        return [nets[1], nets[0], nets[2]], [pins[1], pins[0], pins[2]], dict(sizes, W1=sizes["W2"], W2=sizes["W1"]), (deg + 180) % 360
    if mirror and kind in ("MCP", "CPL"):
        return [nets[i] for i in (1, 0, 3, 2)], [pins[i] for i in (1, 0, 3, 2)], sizes, deg
    if mirror and kind == "MBN":
        return nets[::-1], pins[::-1], sizes, (deg + 90) % 360
    if mirror and kind == "MCR":
        return [nets[i] for i in (0, 1, 3, 2)], [pins[i] for i in (0, 1, 3, 2)], sizes, deg
    return nets, pins, sizes, deg


def as_drawn(p):
    """The nets of a part in the order of its pins in the file that it comes from."""
    return upright(p.kind, p.nets, p.pins, p.sizes, 0, True)[0] if p.mirrored else p.nets


def same_nets(expect, got, program, ground=None):
    """Notes on connections that differ. Both are {part: its nets, in one order}; None in `expect` is a pin that the source does not have."""
    there, back, bad = {EARTH: ground} if ground else {}, {ground: EARTH} if ground else {}, []       # one ground that floats is seen only by its name
    for name, nets in expect.items():
        if name not in got:
            bad.append("%s is missing in the netlist of %s" % (name, program))
            continue
        for a, b in zip(nets, got[name]):
            if a is not None and (there.setdefault(a, b) != b or back.setdefault(b, a) != a):
                bad.append("%s is not connected as in the source (net %s)" % (name, a))
    return bad
