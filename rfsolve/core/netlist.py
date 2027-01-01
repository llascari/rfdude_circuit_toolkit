"""The neutral netlist, `.rfnet`: one JSON file with the parts, nets and values of a circuit, for programs that have no translator of their own.

It is made for a program to write without knowing anything about Genesys, KiCad, Qucs-S, circuitRF or LTspice, and to read what came from them. All values are numbers
in SI units; formulas stand beside them for those who want them. A drawing is optional. Its reference: docs/rfnet.md. How old and new versions go together: docs/releases.md.

`python3 netlist.py` prints the JSON Schema, docs/schemas/rfnet-1.schema.json.
"""
import difflib
import json
import math
import re
from collections import Counter
from pathlib import Path

import devices
from formats.records import Board, Element, Refused, Schematic
from formulas import number
from schematic import EARTH, IDEAL, SHAPE, SIZES, as_drawn, in_a_row, with_names

VERSION = 1                                                                 # goes up only when an old entry gets another meaning; then `read` must still read the old one
NEEDS = frozenset()                                                         # words of "needs" that `read` knows
KINDS = {"port": "PORT", "R": "R", "L": "L", "C": "C", "via": "MVH", "microstrip": "MLI", "taper": "MTAPER", "coupled-lines": "MCP", "tee": "MTE", "cross": "MCR", "bend": "MBN", "step": "MST", "open-end": "MEN",
         "ideal-line": "TLE", "ideal-coupled-lines": "CPL", "diode": "D", "npn": "NPN", "pnp": "PNP", "jfet-n": "NJF", "mosfet-n": "NMOS", "dc-voltage": "VSRC", "dc-current": "ISRC", "ammeter": "AMP", "transformer": "TR",
         "placeholder": "BOX"}
NAMES = {**{v: k for k, v in KINDS.items()}, "TLP": "ideal-line"}
REQUIRED = {"VSRC": ("V",), "ISRC": ("I",)}                                 # of the kinds whose other values have a default
WIDTHS = {"MLI": ("W", "W"), "MTAPER": ("W1", "W2"), "MCP": ("W",) * 4, "MTE": ("W1", "W2", "WS"), "MCR": ("W1", "W1", "W2", "W2"), "MBN": ("W", "W")}      # at each pin
OWN = "x_"                                                                  # begins the entries of other programs. No entry of ours will ever begin so
NAME = r"[^\W\d]\w*"                                                   # what a formula can use as a name
GROUND = {"0", "gnd", "ground", EARTH.lower()}
PART = {"name", "kind", "nets", "values", "formulas", "number", "square", "common_edge", "model", "says", "pins"}
TOP = {"rfnet", "name", "band", "names", "board", "parts", "drawing", "from", "made_by", "needs"}
plain = lambda t: bool(re.fullmatch(r"\s*=?\s*[-+\d.eE]+\s*", str(t)))


def of(p):
    """{name: (formula or None, value in SI units)} of a part."""
    if p.kind == "PORT":
        return {"R": (None, p.ohm)}
    if p.kind in ("R", "L", "C"):
        return {p.kind: p.value}
    if p.kind in IDEAL:
        return dict(p.line)
    if p.kind in devices.USUAL:
        return dict(p.device)
    return {"W" if p.kind == "MEN" else k: (own[2], own[3] / 1e3) for k, own in p.sizes.items() if own[3] is not None}


def write(sch, file):
    """(notes, {part: its nets})."""
    names = {k: v for k, (_, v) in sch.formulas.items()}
    same = lambda t, v: t and not plain(t) and (w := number(str(t), names)) is not None and math.isclose(w, v, rel_tol=1e-9, abs_tol=1e-30)
    parts, places, grounds = [], {}, []
    for p in sch.parts:
        if not isinstance(p, Element):
            continue
        at = {"at": [float(v) for v in p.at], "turn": int(p.deg)}
        if p.kind == "GND":
            grounds.append(at)
            continue
        given = of(p)
        x = {"name": p.name, "kind": NAMES[p.kind], "nets": ["ground" if n == EARTH else n for n in p.nets]}
        x.update({"number": p.num} if p.kind == "PORT" else {}, **({"square": True} if p.square else {}), **({"common_edge": True} if p.common_edge else {}))
        x["values"] = {k: float(v) for k, (_, v) in given.items()}
        x["formulas"] = {k: t if same(t, v) else "(%s)*1e-3" % t for k, (t, v) in given.items() if same(t, v) or t and not plain(t) and same("(%s)*1e-3" % t, v)}
        if p.model:
            x.update(model=p.model[0], says=dict(p.model[1]), pins=list(p.model[2]))
        parts.append({k: v for k, v in x.items() if v not in ({}, [])})
        places[p.name] = {**at, "pins": [[float(v) for v in q] for q in p.pins]}
    b, lo_hi = sch.board, sch.band
    out = {"rfnet": VERSION, "made_by": "rfsolve " + Path(__file__).with_name("VERSION").read_text(encoding="utf-8").strip(), "name": sch.name, "from": sch.source, "band": [1e9 * v for v in lo_hi] if lo_hi else None,
           "names": {k: t.strip().lstrip("=") if same(t, v) else float(v) for k, (t, v) in sch.formulas.items() if v is not None},
           "board": {"dielectrics": [dict(height=h / 1e3, er=e, tand=t) for h, e, t in b.under], "copper": b.copper / 1e3, "roughness": (b.rough or 0) / 1e3} if b else None,
           "parts": parts, "drawing": {"parts": places, "grounds": grounds, "wires": [{"points": [[float(v) for v in q] for q in w], "net": n} for w, n in sch.wires]}}
    Path(file).write_text(json.dumps({k: v for k, v in out.items() if v}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return list(sch.notes), {p.name: tuple(p.nets) for p in sch.parts if isinstance(p, Element) and p.kind not in ("GND", "MEN")}


def expected(sch):
    return {p.name: tuple(as_drawn(p)) for p in sch.parts if isinstance(p, Element) and p.kind not in ("GND", "MEN")}


def _once(pairs):
    """An object of JSON. One with two entries of the same name would lose the first without a word."""
    d = dict(pairs)
    if len(d) < len(pairs):
        raise ValueError("an object has the entry %s twice" % json.dumps(next(k for i, (k, _) in enumerate(pairs) if k in dict(pairs[:i]))))
    return d


def read(path):
    path = Path(path)
    try:
        d = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_once)
    except (ValueError, RecursionError) as e:
        raise Refused("%s cannot be read: %s." % (path.name, e))
    try:
        return _schematic(d, path)
    except (TypeError, ValueError, KeyError, AttributeError, IndexError, OverflowError) as e:      # a wrong type at a place where nothing better is said
        raise Refused("%s: it is not built as docs/rfnet.md says (%s: %s)." % (path.name, type(e).__name__, e))


def _schematic(d, path):
    if not isinstance(d, dict) or type(d.get("rfnet")) not in (int, float) or d["rfnet"] < 1 or d["rfnet"] % 1:
        raise Refused('%s: "rfnet": %d must be in it, the version of this format.' % (path.name, VERSION))
    by = " (%s)" % d["made_by"] if d.get("made_by") else ""
    if d["rfnet"] > VERSION:
        raise Refused("%s: it has version %d of the format%s. This rfsolve reads up to version %d. A newer one can read it: rfsolve update." % (path.name, d["rfnet"], by, VERSION))
    notes = []

    def wrong(what):
        raise Refused("%s: %s." % (path.name, what))

    def value(v, what):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            wrong("%s = %s must be a number, in SI units" % (what, json.dumps(v)))
        return float(v)

    def numbers(v, count, what):
        if not isinstance(v, list) or len(v) != count:
            wrong("%s must be a list of %d numbers" % (what, count))
        return tuple(value(x, what) for x in v)

    def table(v, what, known=None):
        if not isinstance(v, dict):
            wrong("%s must be an object, {...}" % what)
        for k in sorted(set(v) - set(known or v)):
            if k.startswith(OWN):
                continue
            if like := difflib.get_close_matches(k, known, 1, 0.8):         # mistyped
                wrong("%s has the entry %s, which is not known. Is %s meant? An entry of your own begins with %s" % (what, json.dumps(k), like[0], OWN))
            if (text := "%s: its entry %s is not known here and was not used" % (what, json.dumps(k))) not in notes:
                notes.append(text)                                          # of a newer program, or somebody's own
        return v
    needs = d.get("needs", [])
    if not isinstance(needs, list) or not all(isinstance(n, str) for n in needs):
        wrong("needs must be a list of words")
    if set(needs) - NEEDS:
        wrong("it needs %s%s, which this rfsolve does not know. A newer one may: rfsolve update" % (", ".join(sorted(set(needs) - NEEDS)), by))
    table(d, "the file", TOP)
    typed = {k.lower(): v for k, v in table(d.get("names", {}), "names").items()}
    if len(typed) < len(d.get("names", {})):
        wrong("names: two of them differ only in upper and lower case")
    for k in typed:
        if not re.fullmatch(NAME, k):
            wrong("names: %s must be letters, digits and _, and not begin with a digit" % json.dumps(k))
    names = {k: value(v, "names." + k) for k, v in typed.items() if not isinstance(v, str)}
    for _ in typed:                                                         # one name can need another
        names.update({k: w for k, v in typed.items() if k not in names and (w := number(v, names)) is not None})
    if set(typed) - set(names):
        wrong("names: %s cannot be worked out" % ", ".join(sorted(set(typed) - set(names))))
    formulas = {k: (v if isinstance(v, str) else repr(float(v)), names[k]) for k, v in typed.items()}

    drawing = d.get("drawing")
    where = table(table(drawing, "drawing", ("parts", "grounds", "wires")).get("parts", {}), "drawing.parts") if drawing else {}

    def net(n, name):
        """The text of a net. A program can write every number as 1.0."""
        n = int(n) if isinstance(n, float) and n.is_integer() else n
        if isinstance(n, bool) or not isinstance(n, (str, int)) or not str(n).strip():
            wrong("%s: a net must be a text or a whole number, not %s" % (name, json.dumps(n)))
        return EARTH if str(n).lower() in GROUND else str(n)

    def yes(x, k, name):
        if not isinstance(x.get(k, False), bool):
            wrong("%s: %s must be true or false" % (name, k))
        return x.get(k, False)
    parts, seen = [], set()
    if not isinstance(d.get("parts"), list) or not d["parts"]:
        wrong("parts must be a list with at least one part")
    for i, x in enumerate(d["parts"]):
        name = table(x, "part %d" % (i + 1)).get("name", "")
        if not isinstance(name, str):
            wrong("part %d: its name must be a text" % (i + 1))
        table(x, name or "part %d" % (i + 1), PART)
        if not re.fullmatch(r"\w[\w .+-]*", name):
            wrong("part %d: its name %s must begin with a letter, digit or _, then also space . + -" % (i + 1, json.dumps(name)))
        if re.sub(r"\W", "_", name).lower() in seen:
            wrong("part %d: the name %s, or one that differs only in case or signs, is there twice" % (i + 1, json.dumps(name)))
        seen.add(re.sub(r"\W", "_", name).lower())
        if not isinstance(x.get("kind"), str) or x["kind"] not in KINDS:
            wrong("%s: kind %s is not known. Known: %s" % (name, json.dumps(x.get("kind")), ", ".join(KINDS)))
        kind = KINDS[x["kind"]]
        if not isinstance(x.get("nets", []), list):
            wrong("%s: nets must be a list" % name)
        nets = [net(n, name) for n in x.get("nets", [])]
        given = {k: value(v, "%s.%s" % (name, k)) for k, v in table(x.get("values", {}), name + ".values").items()}
        said = table(x.get("formulas", {}), name + ".formulas")
        if set(said) - set(given):
            wrong("%s has a formula for %s, but no such value" % (name, ", ".join(sorted(set(said) - set(given)))))
        for k, t in said.items():
            w = number(str(t), names)
            if w is None or not math.isclose(w, given[k], rel_tol=1e-6, abs_tol=1e-30):
                wrong("%s: its %s is %.9g, but the formula %s gives %s" % (name, k, given[k], t, "no number" if w is None else "%.9g" % w))
        pair = lambda k: (str(said.get(k, repr(given[k]))), given[k])
        if kind == "TLE" and "E" not in given:
            kind = "TLP"
        need = 1 if kind == "PORT" else len(nets) if kind == "BOX" else len(SHAPE[kind][0])
        if len(nets) != need or not nets:
            wrong("%s: a %s has %d nets, not %d" % (name, x["kind"], need, len(nets)))
        must = {"PORT": ("R",), "MEN": ("W",), "MST": ("W1", "W2"), "BOX": (), "R": "R", "L": "L", "C": "C"}.get(kind) or IDEAL.get(kind) or tuple(SIZES.get(kind, ()))
        usual = devices.USUAL.get(kind, {})
        gone = [k for k in REQUIRED.get(kind, ()) if k not in given]
        if gone or kind not in ("BOX", "MST") and set(must) - set(given) or set(given) - set(must) - set(usual):
            wrong("%s: a %s has the values %s, not %s" % (name, x["kind"], ", ".join(must or usual) or "none", ", ".join(given) or "none"))
        bad = [k for k in given if given[k] <= 0 and kind not in ("R", "L", "C") and k != "E"] if not usual else [k for k in ("Is", "N", "Bf", "Nf", "Br", "Nr", "Beta", "Kp", "W", "L", "Area") if k in given and given[k] <= 0]
        if bad:
            wrong("%s: its %s must be above 0" % (name, ", ".join(bad)))
        if given.get("E", 0) < 0:
            wrong("%s: its E must be 0 or more" % name)
        e = Element(name, kind, nets, 0, (0, 0), [None] * len(nets), {}, square=yes(x, "square", name), common_edge=yes(x, "common_edge", name))
        if kind == "PORT":
            e.ohm, e.num = given["R"], x.get("number")
            if type(e.num) is not int or given["R"] <= 0:
                wrong('%s: a port has a "number", 1, 2, 3, and an R above 0' % name)
        elif kind in ("R", "L", "C"):
            e.value, e.ohm = pair(kind), given[kind] if kind == "R" else 0.0
        elif kind in IDEAL:
            e.line = {k: pair(k) for k in IDEAL[kind]}
        elif usual or kind == "AMP":
            e.device = {k: pair(k) if k in given else ("%g" % u, u) for k, u in usual.items()}
            if "Rbm" in usual and "Rbm" not in given:                       # as SPICE has it
                e.device["Rbm"] = e.device["Rb"]
        elif kind != "BOX":
            e.sizes = {"W1" if kind == "MEN" else k: (name, k, pair(k)[0], 1e3 * given[k]) if k in given else (name, k, None, None) for k in must}
        if kind == "BOX" or "model" in x:
            pins = [str(v) for v in x.get("pins", [])]
            if kind == "BOX" and pins and len(pins) != len(nets):
                wrong("%s: it has %d nets, but %d names of pins" % (name, len(nets), len(pins)))
            e.model = (str(x.get("model", "unknown")), {str(k): str(v) for k, v in table(x.get("says", {}), name + ".says").items()}, pins or [str(k + 1) for k in range(len(nets))] if kind == "BOX" else pins)
        parts.append(e)

    for p in parts:                                                         # a step takes the widths that it does not have from its neighbours
        for n, k in zip(p.nets, ("W1", "W2")) if p.kind == "MST" else ():
            if p.sizes[k][3] is None:
                there = [q.sizes[w] for q in parts for m, w in zip(q.nets, WIDTHS.get(q.kind, ())) if m == n]
                if len(there) != 1:
                    wrong("%s: its %s is not given, and no single line on net %s tells it" % (p.name, k, n))
                p.sizes[k] = (p.name, k, *there[0][2:])
    b, board = d.get("board"), None
    if b:
        layers = table(b, "board", ("dielectrics", "copper", "roughness")).get("dielectrics")
        if not isinstance(layers, list) or not layers:
            wrong("board.dielectrics must be a list, from the top")
        under = [tuple(value(table(l, "board.dielectrics", ("height", "er", "tand")).get(k, 0 if k == "tand" else None), "board " + k) for k in ("height", "er", "tand")) for l in layers]
        if any(h <= 0 or e < 1 or t < 0 for h, e, t in under):
            wrong("board: height is above 0, er is 1 or more, tand is 0 or more")
        board = Board("board", [(1e3 * h, e, t) for h, e, t in under], 1e3 * value(b.get("copper", 35e-6), "board.copper"), 1e3 * value(b.get("roughness", 0), "board.roughness"))
    elif any(p.sizes for p in parts):
        wrong('microstrip parts need a "board"')
    band = tuple(v / 1e9 for v in numbers(d["band"], 2, "band")) if d.get("band") else None
    if band and not (0 <= band[0] <= band[1] and band[1] > 0):
        wrong("band is [start, stop] in Hz, the lower one first and none below 0, not %s" % json.dumps(d["band"]))
    sch = Schematic(str(d.get("name") or path.stem), parts, [], Counter(n for p in parts for n in p.nets), formulas, board, band, notes, "a neutral netlist")
    if not drawing:
        return in_a_row(sch) or with_names(sch)
    for p in parts:
        x = table(where.get(p.name, {}), "drawing.parts." + p.name, ("at", "turn", "pins"))
        if not isinstance(x.get("pins"), list) or len(x["pins"]) != len(p.nets) or x.get("turn") not in (0, 90, 180, 270):
            wrong("drawing: %s needs at, turn (0, 90, 180 or 270) and pins, one for each net" % p.name)
        p.at, p.deg, p.pins = numbers(x.get("at"), 2, p.name + ".at"), x["turn"], [numbers(q, 2, p.name + ".pins") for q in x["pins"]]
    for i, x in enumerate(drawing.get("grounds", [])):
        at = numbers(table(x, "drawing.grounds", ("at", "turn")).get("at"), 2, "drawing.grounds")
        parts.append(Element("GND%d" % (i + 1), "GND", [EARTH], x.get("turn", 0), at, [at], {}))
    sch.wires = [([numbers(q, 2, "drawing.wires") for q in table(w, "drawing.wires", ("points", "net")).get("points", [])], str(w.get("net", ""))) for w in drawing.get("wires", [])]
    sch.count = Counter(n for p in parts for n in p.nets)
    return sch


def must(kind):
    """(number of nets or None, values that must be there, values that can be there) of a kind of part, for the schema."""
    k = KINDS[kind]
    n = {"PORT": 1, "BOX": None}.get(k, 0)
    if n == 0:
        n = len(SHAPE[k][0])
    usual = tuple(devices.USUAL.get(k, ()))
    need = {"PORT": ("R",), "MEN": ("W",), "MST": (), "BOX": (), "R": ("R",), "L": ("L",), "C": ("C",), "TLE": ("Z",)}.get(k)
    need = REQUIRED.get(k) or (tuple(IDEAL.get(k) or SIZES.get(k, ())) if need is None else need)
    return n, need, tuple(dict.fromkeys(need + usual + {"MST": ("W1", "W2"), "TLE": ("E", "F", "L", "K")}.get(k, ())))


def schema():
    """JSON Schema of a file. Entries that are not in it are allowed, except values: a newer program may write them, and entries that begin with x_ belong to others."""
    number_, text, point = {"type": "number"}, {"type": "string"}, {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}
    above = lambda kind, k: number_ if kind in ("R", "L", "C") else {"type": "number", "minimum": 0} if k == "E" else {"type": "number", "exclusiveMinimum": 0} if KINDS[kind] not in devices.USUAL else number_
    values = lambda kind, need, can: dict({"type": "object", "properties": {k: above(kind, k) for k in can}, "additionalProperties": False}, **({"required": list(need)} if need else {}),
                                          **({"oneOf": [{"required": [a, b], "not": {"anyOf": [{"required": [c]}, {"required": [e]}]}} for (a, b), (c, e) in (("EF", "LK"), ("LK", "EF"))]} if kind == "ideal-line" else {}))
    on_a_board = [k for k, v in KINDS.items() if v in SIZES or v in ("MST", "MEN")]
    rules = []
    for kind in KINDS:
        n, need, can = must(kind)
        then = {"properties": {"nets": {"minItems": n or 1, **({"maxItems": n} if n else {})}, "values": values(kind, need, can)}, "required": ["nets"] + ["values"] * bool(need) + ["number"] * (kind == "port")}
        rules.append({"if": {"properties": {"kind": {"const": kind}}}, "then": then})
    turned = {"at": point, "turn": {"enum": [0, 90, 180, 270]}}
    part = {"type": "object", "required": ["name", "kind", "nets"], "properties": {
        "name": {"type": "string", "pattern": r"^\w[\w .+-]*$"}, "kind": {"enum": list(KINDS)}, "nets": {"type": "array", "items": {"type": ["string", "integer"]}}, "values": {"type": "object"},
        "formulas": {"type": "object", "additionalProperties": {"type": ["string", "number"]}}, "number": {"type": "integer", "minimum": 1}, "square": {"type": "boolean"}, "common_edge": {"type": "boolean"}, "model": text, "says": {"type": "object"},
        "pins": {"type": "array"}}, "allOf": rules}
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema", "title": "Neutral netlist of rfsolve, .rfnet, version %d" % VERSION,
        "description": "Values are in SI units: ohm, H, F, m, Hz, V, A; angles in degrees. See docs/rfnet.md and docs/releases.md.",
        "type": "object", "required": ["rfnet", "parts"],
        "if": {"properties": {"parts": {"contains": {"properties": {"kind": {"enum": on_a_board}}, "required": ["kind"]}}}}, "then": {"required": ["board"]}, "properties": {
            "rfnet": {"const": VERSION}, "made_by": text, "needs": {"type": "array", "items": {"enum": sorted(NEEDS)} if NEEDS else False, "description": "what a reader must know to use this file; it refuses the file if it does not"}, "name": text, "from": text,
            "band": dict(point, description="start and stop, Hz"), "names": {"type": "object", "additionalProperties": {"type": ["string", "number"]}},
            "board": {"type": "object", "required": ["dielectrics"], "properties": {"copper": number_, "roughness": number_, "dielectrics": {"type": "array", "minItems": 1, "items": {
                "type": "object", "required": ["height", "er"], "properties": {"height": {"type": "number", "exclusiveMinimum": 0}, "er": {"type": "number", "minimum": 1}, "tand": {"type": "number", "minimum": 0}}}}}},
            "parts": {"type": "array", "minItems": 1, "items": part},
            "drawing": {"type": "object", "description": "optional: places with y downwards, a resistor is 1000 long", "properties": {
                "parts": {"type": "object", "additionalProperties": {"type": "object", "required": ["at", "turn", "pins"], "properties": dict(turned, pins={"type": "array", "items": point})}},
                "grounds": {"type": "array", "items": {"type": "object", "required": ["at"], "properties": turned}},
                "wires": {"type": "array", "items": {"type": "object", "required": ["points"], "properties": {"points": {"type": "array", "items": point}, "net": text}}}}}}}


if __name__ == "__main__":
    print(json.dumps(schema(), indent=1, ensure_ascii=False))
