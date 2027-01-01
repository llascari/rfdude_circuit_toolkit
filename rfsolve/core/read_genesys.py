"""Genesys workspaces (.wsg, the XML kind) for from-genesys: equations, parts, layouts with stackup and box, and all stored results.

The format is not published. It was worked out from two workspaces of Genesys 2020; docs/genesys-format.md says what is known and how sure it is.
Whatever is not understood is named in the notes, never guessed in silence.
"""
import math
import re
import string
import struct
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

try:
    import numpy as np
except ImportError:                                                         # translate.py runs without it, for the other programs
    np = None

import settings_file
from formulas import assignments, number
from schematic import no_line

# Numbers are written in base 64, lowest digit first. R and S really are in this order.
DIGITS = (string.digits + string.ascii_uppercase + string.ascii_lowercase + "{}").replace("RS", "SR")
VALUE = {c: i for i, c in enumerate(DIGITS)}
SILK, MASK, METAL, SUBSTRATE = 1, 2, 3, 4                   # kinds of layers
MASKED = 0.1                                                # mm: a thicker dielectric on the copper is no solder mask


# ---- values

def integer(s):
    n = sum(VALUE[c] << (6 * k) for k, c in enumerate(s.lstrip("-")))
    return -n if s.startswith("-") else n


def double(s):
    """The 64 bits of a number in 11 digits. Zeros at the start, its lowest digits, are left out."""
    return struct.unpack("<d", struct.pack("<Q", integer(s.rjust(11, "0")) & (2 ** 64 - 1)))[0] if s else 0.0


def array(kind, text):
    """'2;3;4;a;b;...' is 2 dimensions, 3 and 4 long, the first one running fastest. Returned with the last one fastest, as NumPy does."""
    p = text.split(";")
    n = int(p[0])
    shape = [int(x) for x in p[1:1 + n]]
    size = math.prod(shape)
    v = p[1 + n:][:size]
    v += [""] * (size - len(v))
    if kind == "Array_I64":
        return np.array([integer(x) for x in v], dtype=object).reshape(shape[::-1])
    if kind == "Array_Int":                                                  # an older form of the same words
        return np.array([int(x or 0) for x in v], dtype=object).reshape(shape[::-1])
    if kind == "Array_BString":
        return np.array(v, dtype=object).reshape(shape[::-1])
    plain = any("." in x for x in v)                                         # older files have some arrays as decimal numbers
    a = np.array([float(x or 0) if plain else double(x) for x in v], dtype=float).reshape(shape[::-1])
    return a[..., 0::2] + 1j * a[..., 1::2] if kind == "Array_Cplx64" else a


def field(e, name):
    """A field of an item: a number, an array, or text; None if it is not there."""
    x = e.find(name)
    if x is None:
        return None
    kind, text = x.findtext("T"), x.findtext("D") or ""
    if kind is None:
        return (x.text or "").strip()
    if kind.startswith("Array_"):
        return array(kind, text)
    return float(text) if kind == "Double" and text else int(text) if kind in ("Int", "Bool") and text else text


def items(e, kind):
    return [x for x in e.iter("Item") if x.get("Type") == kind]


# ---- layout: a binary block, packed in an array of 32-bit words behind its length

class Block:
    def __init__(self, b, at=0):
        self.b, self.at, self.done = b, at, 0

    def take(self, form):
        v = struct.unpack_from("<" + form, self.b, self.at)
        self.at += struct.calcsize("<" + form)
        return v if len(v) > 1 else v[0]

    def text(self):
        n = self.take("H")
        s = self.b[self.at:self.at + n]
        if len(s) < n or not all(32 <= c < 127 for c in s):
            raise ValueError("no text at byte %d" % self.at)
        self.at += n
        return s.decode()


TABLE = re.compile(rb"(?i)[ -~]*default\.tbl")                               # the text after the last shape


def ahead(b, at):
    """The text at this place: empty where the length is 0, None where there is no text."""
    n = struct.unpack_from("<H", b, at)[0] if at + 2 <= len(b) else 1
    t = b[at + 2:at + 2 + n]
    return t if len(t) == n and all(32 <= c < 127 for c in t) else None


def owner(b, at):
    """Where the text 'design.part' that ends a shape begins. Before it, some library parts have a record that is not understood."""
    if b[at:at + 6] == b"\0\0\0\0\1\0" and ahead(b, at + 6) is not None:      # the usual case. The text is empty if no schematic belongs to the shape
        return at + 6
    m = re.compile(rb"\x01\0{13}(?:\x01\0){3}").match(b, at)                       # chips from a library
    if m and ahead(b, m.end()) is not None:
        return m.end()
    for i in range(at, min(at + 80, len(b) - 2)):
        t = ahead(b, i) or b""
        end = i + 2 + len(t)
        if len(t) > 2 and re.fullmatch(rb"[^.]+\.[ -~]+", t) and (b[end:end + 1] in (b"\1", b"\4", b"\x08", b"\x0b", b"") or TABLE.fullmatch(ahead(b, end) or b"")):
            return i
    raise ValueError("no name of a part after byte %d" % at)


def records(r, count):
    """The shapes of a layout from here on, and the ports of the field solver. An error if they do not end where the next part of the block begins."""
    shapes, ports, lines, areas, points = [], [], [], [], 0
    for r.done in range(count):
        kind, layer, _ = r.take("BBH")
        if kind == 1:
            x, y, angle, scale = r.take("4f")
            name, size = r.text(), r.text()
            r.at = owner(r.b, r.at)
            if not name.startswith("*"):                                     # from a library, not drawn by Genesys from its numbers
                name, size = "%s of %s" % (size, name), ""
            shapes.append(dict(shape=name, layer=layer, x=x, y=y, angle=angle, scale=scale, size=[float(v) for v in size.split()], part=r.text().split(".")[-1]))
        elif kind == 4:
            lines.append(dict(layer=layer, ends=r.take("4f"), width=r.take("f8x")))       # drawn by hand, without a part
        elif kind == 5:                                                      # a polygon drawn by hand
            n = r.take("H")
            v = r.take("%df" % (2 * n)) if n > 2 else ()
            if not v or r.take("H") > 1:
                raise ValueError("a polygon that is not understood")
            areas.append(dict(layer=layer, points=list(zip(v[::2], v[1::2]))))
        elif kind == 8:
            r.at += 26                                                       # a point with a place and small sizes: what it means is not known
            points += 1
        elif kind == 11:
            x, y, _, _, angle, width, _, number, sort = r.take("6fI2H")
            ports.append(dict(layer=layer, x=x, y=y, angle=angle, width=width, number=number + 1, sort=sort))
        else:
            raise ValueError("a shape of kind %d, which is not known here" % kind)
    if not TABLE.fullmatch(ahead(r.b, r.at) or b""):
        raise ValueError("the shapes do not end at byte %d" % r.at)
    return dict(shapes=shapes, ports=ports, lines=lines, areas=areas, points=points)


def in_mm(v, unit, limit):
    """A length of a layer in mm. The block has the bare number in the unit of the drawing: mm, mil or m. Where that is mm, some files have it in m all
    the same: the unit of the substrate was changed since. No board is 10 um thick and no copper 1 um, so a number below such a limit is in m."""
    return v * (1e3 if unit == 1 and v < limit else unit)


def layout(words):
    """{layers, box, shapes} of a layout block. Lengths are mm; y points down and angles turn the other way, as on the screen of KiCad."""
    words = [int(w) for w in words.ravel()]
    b = b"".join(struct.pack("<I", w & 0xFFFFFFFF) for w in words[1:])[:words[0]]
    if b"LOD\0" not in b:
        raise ValueError("it is empty")
    r = Block(b, b.index(b"LOD\0") + 9)
    own, layers = r.take("H"), []
    while ahead(b, r.at):                                                    # after the last layer comes the unit of the drawing: 1, 0.0254, 1000 mm
        name = r.text()
        kind, look = r.take("B10s")                                          # a colour and flags
        r.text()                                                             # the thickness as it was typed
        _, thick, rough, _, er, _, h, tand = r.take("3fI4f")
        layers.append(dict(name=name, kind=kind, copper=thick, rough=rough, er=er, h=h, tand=tand, substrate=r.text(), slot=kind == METAL and look[4] > 127, off=bool(look[4] & 8)))
        r.at += 4
    unit = r.take("d")
    for l in layers:
        metal = in_mm(l["copper"], unit, 1e-3)
        l.update(rough=l["rough"] * (metal / l["copper"] if l["copper"] else unit), copper=metal, h=in_mm(l["h"], unit, 1e-2))
    box = r.take("2f")
    # The settings that follow are not understood. They end with a number, two names of substrates and the number of shapes. It is the right place if
    # reading so many shapes from there ends at the right text.
    fault = (0, 0, "")
    for i in range(r.at, len(b) - 6):
        r.at, r.done = i + 4, 0
        if b[i + 3] > 0x4F or ahead(b, i + 4) is None:                       # no positive number of a usual size, no text
            continue
        r.text()
        if ahead(b, r.at) is None:
            continue
        r.text()
        try:
            mark, count = r.take("xBH")
            if not count and not mark:                                       # zeros at the end of a record that is not known: not an empty layout
                continue
            return dict(layers=layers[:own], box=box, unit=unit, **records(r, count))
        except (ValueError, struct.error) as e:
            fault = max(fault, (r.done, r.at, str(e)))
    raise ValueError("its shapes were not found. The best try ended after %d of them, at byte %d: %s" % fault)


UNKNOWN = "not drawn: this shape is not known here"


def outline(s):
    """Corner points of one shape along +x from its origin, or None if it carries no copper; and a remark."""
    kind, v = s["shape"].rstrip("+A "), s["size"]
    strip = lambda y, w, length: [(0, y - w / 2), (length, y - w / 2), (length, y + w / 2), (0, y + w / 2)]
    if kind == "*Line":
        return [strip(0, *v[2:4])], None
    if kind == "*Taper":
        a, b, length = v[2:5]
        return [[(0, -a / 2), (length, -b / 2), (length, b / 2), (0, a / 2)]], None
    if kind == "*CPN" and v[1] == 2:
        return [strip(y, v[3], v[4]) for y in strips(v)], None
    if kind == "*Bend" and abs(v[4] - math.pi / 2) < 1e-3:
        w = v[6]                                                             # cut from end to end, as in the DXF export
        return [[(0, -w / 2), (w, w / 2), (0, w / 2)]], None
    if kind == "*Tee3" and v[:2] == [1, 2]:
        a, b, stub = v[2:5]
        return [[(0, -a / 2), (stub, -b / 2), (stub, b / 2), (0, a / 2)]], None if a == b == stub else "a tee of unequal lines: its shape is assumed"
    if kind == "*Cross" and v[:2] == [2, 2]:                                 # as long as the line that crosses is wide
        return [strip(0, v[2], v[3])], None
    if kind in ("*Curve", "*NewRadStub"):
        turn = max(8, math.ceil(v[3] / math.radians(3)))
        steps = [v[3] * i / turn for i in range(turn + 1)]
        if kind == "*Curve":                                                 # around (0, radius): it turns to +y
            w, r = v[2], v[4]
            arc = lambda r1: [(r1 * math.sin(t), r - r1 * math.cos(t)) for t in steps]
            return [arc(r + w / 2) + (arc(r - w / 2)[::-1] if r > w / 2 else [(0, r)])], None
        return [[(0, 0)] + [(v[2] * math.cos(t - v[3] / 2), v[2] * math.sin(t - v[3] / 2)) for t in steps]], (
            None if v[4] < 0.01 * v[2] else "a radial stub that begins with a width: its shape is assumed")
    if kind == "*Via":
        r = v[5] / 2
        return [[(r * math.cos(t * math.pi / 8), r * math.sin(t * math.pi / 8)) for t in range(16)]], None
    if kind in ("*Gap", "*Port"):
        return [], None
    return None, UNKNOWN


def strips(v):
    """The middle of each strip of coupled lines, from their sizes: 1 2 number width length and the gaps."""
    return [sum(v[5:5 + i]) + i * v[3] for i in range(int(v[2]))]


def ends(s):
    """Where the pins of a drawn shape are, in the order of its part and in mm of the layout."""
    kind, v = s["shape"].rstrip("+A "), s["size"]
    local = {"*Line": lambda: [(0, 0), (v[3], 0)], "*Taper": lambda: [(0, 0), (v[4], 0)], "*Via": lambda: [(0, 0)] * 2, "*Port": lambda: [(0, 0)],
             "*CPN": lambda: [(0, y) for y in strips(v)] + [(v[4], y) for y in strips(v)[::-1]], "*Bend": lambda: [(0, 0), (v[6] / 2, v[6] / 2)],
             "*Curve": lambda: [(0, 0), (v[4] * math.sin(v[3]), v[4] * (1 - math.cos(v[3])))], "*NewRadStub": lambda: [(0, 0)],
             "*Tee3": lambda: [(0, 0), (v[4], 0), (v[4] / 2, v[2] / 2)],
             "*Cross": lambda: [(0, 0), (v[3], 0), (v[3] / 2, -v[2] / 2), (v[3] / 2, v[2] / 2)]}.get(kind, lambda: [])()
    c, d = math.cos(s["angle"]), math.sin(s["angle"])
    return [(s["x"] + s["scale"] * (p * c + q * d), s["y"] + s["scale"] * (q * c - p * d)) for p, q in local]


def fitted(lay, design, names):
    """(parts for the board, notes): resistors, inductors and capacitors, [(reference, value, package, two pads)] with y up.

    The workspace has no pads. Each pin is where the copper with its net ends; the pads get the sizes that the model names."""
    raw, places, out, told = {p.get("XName"): p for p in items(design, "Part")}, {}, [], {}
    tell = lambda text, n: told.setdefault(text, []).append(n)
    for s in lay["shapes"]:
        if s["part"] in raw:
            for net, at in zip(pins(raw[s["part"]]), ends(s)):
                places.setdefault(net, []).append(at)
    for s in lay["shapes"]:
        p = raw.get(s["part"])
        if s["shape"].startswith("*") and not s["shape"].startswith("*2Pad") or p is None or field(p, "Model") == "*GND":
            continue
        n, entry, net = s["part"], entries(p), pins(p)
        what = lumped(field(p, "Model"), entry, names)
        if what is None or len(net) != 2:
            if len(net) == 2 and valueless(field(p, "Model"), entry):
                tell("(%s): not on the board%s" % (field(p, "Model"), valueless(field(p, "Model"), entry)), n)
                continue
            tell("(%s): not on the board, which can hold resistors, inductors and capacitors only. The copper is open there" % (field(p, "Model") or "no model"), n)
            continue
        near = [min(places.get(k, []), key=lambda q: math.dist(q, (s["x"], s["y"])), default=None) for k in net]
        if None in near or max(math.dist(q, (s["x"], s["y"])) for q in near) > 4 or math.dist(*near) < 0.1:
            tell("not on the board: its pins do not touch copper with their nets, so it was not placed in Genesys", n)
            continue
        a, b = near
        d = math.dist(a, b)
        along, wide, gap = (1e3 * (number(entry.get(k, ""), names) or 0) for k in ("PADL", "PADW", "PADG"))
        along, wide, gap = (x / 1e3 if along > 20 else x for x in (along, wide, gap))        # some have mm
        if not along or not wide:
            along = wide = min(0.5, 0.4 * d)
            tell("its pads are not in the workspace: squares of %.3g mm are drawn at its pins" % along, n)
        elif abs(d - 2 * along - gap) < 0.1:                                 # the pins are the outer edges of the pads
            t = along / 2 / d
            a, b = tuple(p + t * (q - p) for p, q in zip(a, b)), tuple(q + t * (p - q) for p, q in zip(a, b))
        elif abs(d - along - gap) > 0.1:
            tell("its pins are %.3g mm apart, which does not fit its pads of %.3g mm with a gap of %.3g mm. Look at them" % (d, along, gap), n)
        size = (along, wide) if abs(a[0] - b[0]) > abs(a[1] - b[1]) else (wide, along)
        code = re.search(r"(?<!\d)(0402|0603|0805)(?!\d)", field(p, "Model") + s["shape"])
        ref = n if n[0].upper() == what[0] else "%s_%s" % (what[0], n)
        out.append((ref, what[1], code[1] if code else "", [(x, -y, *size) for x, y in (a, b)]))
    return out, ["%s %s" % (", ".join(n), t) if t[0] == "(" else "%s: %s" % (", ".join(n), t) for t, n in told.items()]


# `sort` of a port of the field solver: 0 at the edge, 2 inside. These go from the copper to the ground below. The others are not read yet: 1 (without its line taken out) is in none
# of the maintainer's own layouts; 5 (ground reference) is in some, but is refused as before
NOT_TO_GROUND = {1: "without its line taken out", 3: "differential", 4: "common mode", 5: "ground reference", 6: "coplanar"}


def copper(lay):
    """(copper in mm with y up, [(x, y) of ports 1, 2, ...], [(x, y, drill) of vias], conductor layer, [dielectrics from the top], notes)."""
    from shapely import make_valid, set_precision
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union
    notes, polys, ports, vias, used = [], [], {}, [], set()
    if any(s["layer"] >= len(lay["layers"]) for k in ("shapes", "lines", "areas", "ports") for s in lay.get(k, ())):
        raise ValueError("a shape is on a layer that the layout does not have")
    for s in lay["shapes"]:
        base = lay["layers"][s["layer"]]
        if not s["shape"].startswith("*") or s["shape"].startswith("*2Pad"):       # a part of a library: `fitted` has it
            continue
        rings, remark = outline(s)
        if remark:
            notes.append("%s (%s): %s" % (s["part"], s["shape"], remark))
        c, d = math.cos(s["angle"]), math.sin(s["angle"])
        if s["shape"].startswith("*Port"):
            ports[int(s["size"][2]) + 1] = (s["x"], -s["y"])
        if not rings:
            continue
        if s["shape"].startswith("*Via"):
            vias.append((s["x"], -s["y"], s["size"][4]))
        if base["kind"] != METAL:
            notes.append("%s: not on a metal layer but on %s, left out" % (s["part"], base["name"]))
            continue
        used.add(s["layer"])
        # y down: along the shape is (cos, -sin), across it (sin, cos). Then mirrored to y up.
        polys += [Polygon([(s["x"] + s["scale"] * (p * c + q * d), -(s["y"] + s["scale"] * (q * c - p * d))) for p, q in r]) for r in rings]
    drawn = 0
    for l in lay.get("lines", ()):
        x, y, u, v = l["ends"]
        long = math.hypot(u - x, v - y)
        if lay["layers"][l["layer"]]["kind"] == METAL and l["width"] > 0 and long > 0:
            p, q = l["width"] / 2 * (v - y) / long, l["width"] / 2 * (x - u) / long
            polys.append(Polygon([(x + p, -y - q), (u + p, -v - q), (u - p, -v + q), (x - p, -y + q)]))
            used.add(l["layer"])
            drawn += 1
    if drawn:
        notes.append("%d lines were drawn by hand, without a part: they are copper with straight ends" % drawn)
    for l in lay.get("areas", ()):
        if lay["layers"][l["layer"]]["kind"] == METAL:                      # copper drawn by hand: no such layout in the maintainer's own files, so not read yet
            raise ValueError("it has copper drawn as a polygon by hand, which rfsolve does not read yet. Draw it as lines in Genesys, or give the board as a DXF")
    if lay.get("points"):
        notes.append("%d small points in the layout are not understood and left out" % lay["points"])
    if not polys:
        raise ValueError("it has no copper that is understood")
    if len(used) > 1:
        raise ValueError("it has copper on %d layers; one layer over its ground is all that can be read" % len(used))
    top = used.pop()
    if lay["layers"][top].get("slot"):
        raise ValueError("%s is marked as a slot layer: what is drawn there can be the holes and not the copper. That is not translated" % lay["layers"][top]["name"])
    over = [l for l in lay["layers"][:top] if l["kind"] == SUBSTRATE and l["er"] >= 1.01 and l["h"] > 0]
    notes += ["%s (%.4g mm of er %.4g) lies on the copper, but it is switched off for the field solver of Genesys: left out" % (l["name"], l["h"], l["er"]) for l in over if l.get("off")]
    over = [l for l in over if not l.get("off")]
    if sum(l["h"] for l in over) > MASKED:
        raise ValueError("it has a dielectric above its copper (%s); only air or a thin solder mask can be there" % ", ".join("%s, er %.4g" % (l["name"], l["er"]) for l in over))
    lay["mask"] = [(round(l["h"], 6), float("%.6g" % l["er"]), float("%.6g" % l["tand"])) for l in over]
    diel = []
    for l in lay["layers"][top + 1:]:
        if l["kind"] == METAL:
            break
        if l["kind"] == SUBSTRATE:
            diel.append((round(l["h"], 6), float("%.6g" % l["er"]), float("%.6g" % l["tand"])))
    if not diel:
        raise ValueError("there is no substrate under its copper")
    whole = set_precision(unary_union([set_precision(p, 1e-4) for p in polys]), 0)      # rounded, but no longer bound to the grid
    other = {NOT_TO_GROUND[p["sort"]] for p in lay.get("ports", ()) if p.get("sort") in NOT_TO_GROUND}
    if other:
        raise ValueError("it has ports of the kind %s. Here a port is between its line and the ground below, so that would be another circuit" % " and ".join(sorted(other)))
    solver = {p["number"]: (p["x"], -p["y"]) for p in lay.get("ports", ())}
    off = lambda found: any(whole.distance(Point(p)) > 0.05 for p in found.values())
    if solver and (not ports or off(ports) and not off(solver)):
        if ports:
            notes.append("its schematic ports are not on the copper: the ports of its field solver are used")
        ports = solver
    return whole, [ports[k] for k in sorted(ports)], vias, lay["layers"][top], diel, notes


# ---- results

def cases(ds):
    """(name of the case, network) for every S-parameter result: one, or one for each combination of the swept values."""
    import skrf
    v = {x.get("XName"): x for x in items(ds, "Variable")}
    f, s = (field(v[k], "Data") if k in v else None for k in ("F", "S"))
    if not isinstance(f, np.ndarray) or not isinstance(s, np.ndarray) or s.ndim != 3 or len(s) != f.size or s.shape[1] != s.shape[2]:
        return []
    f = f.ravel()
    z0 = field(v["ZPORT"], "Data") if "ZPORT" in v else None
    z0 = z0 if isinstance(z0, np.ndarray) and z0.shape == s.shape[:2] else np.full(s.shape[:2], 50.0)
    swept = {k[:-6].replace("Equation_", ""): field(x, "Data").ravel() for k, x in v.items() if k.endswith("_Swp_F")}
    swept = {k: a for k, a in swept.items() if a.size == f.size}
    out = []
    for combo in dict.fromkeys(zip(*swept.values())) if swept else [()]:
        rows = np.all([a == c for a, c in zip(swept.values(), combo)], axis=0) if swept else np.ones(f.size, bool)
        if (np.diff(f[rows]) <= 0).any():
            raise ValueError("%s: its frequencies do not rise, so a sweep is not understood" % ds.get("XName"))
        n = skrf.Network(f=f[rows], s=s[rows], z0=z0[rows], f_unit="hz")
        n.stored_z0 = [] if np.abs(n.z0 - 50).max() <= 1e-6 else ["%.4g" % abs(z) for z in n.z0[0]]
        if n.stored_z0:
            n.renormalize(50)
        out.append((",".join("%s=%.6g" % (k, c) for k, c in zip(swept, combo)), n))
    return out


def readable(ds):
    """`cases`, or nothing. The list of results in the summary says why one is not read."""
    try:
        return cases(ds)
    except ValueError:
        return []


# ---- the workspace

def load(file):
    file = Path(file)
    if not file.is_file():
        raise SystemExit("%s does not exist." % file)
    with open(file, "rb") as f:
        head = f.read(200)
    if b"GENESYSV1" not in head:
        raise SystemExit("%s is not a Genesys workspace in XML. Older ones are binary: open it in Genesys and save it again." % file.name)
    # Genesys 2012 has tags that begin with a digit, which XML does not allow. The bytes stay as they are where nothing is wrong
    text = re.sub(rb"<(/?)(?=\d)", rb"<\1_", file.read_bytes())
    try:
        return ET.fromstring(text)
    except ET.ParseError as e:
        raise SystemExit("%s is damaged: it is not XML that can be read (%s). Open it in Genesys and save it again." % (file.name, e))


def equations(root, uses=False):
    """[(path, text)] of the equation blocks that somebody wrote; not those behind plots and results. `uses`: [(text, are its numbers in SI?)]"""
    out = []

    def walk(e, path, hidden):
        for c in e.findall("Item"):
            kind, here = c.get("Type"), path + [c.get("XName") or ""]
            text = field(c, "Text") if kind == "Equation" else None
            if text and not hidden:
                text = text.replace("\r\n", "\n")
                out.append((text, str(field(c, "UnitUse")) != "2") if uses else ("/".join(here[1:]) or here[0], text))
            walk(c, here, hidden or kind in ("DataSet", "PageMgr"))
    walk(root, [], False)
    return out


def pins(part):
    """Nets of the pins of a part, in the order of its pins. A pin is 'name,net?what it touches'."""
    return re.findall(r"(?:^|\|)[^,|]*,(\w*)", field(part, "Netlist") or "")


def entries(part):
    both = lambda q: [v for v in (field(q, k) for k in ("DataEntry", "Data")) if v is not None and not isinstance(v, np.ndarray)]       # a table has no place here
    return {q.get("XName"): str(next((v for v in both(q) if v), "")) for q in items(part, "PartParam")}


# parts of the Modelithics and basic libraries, by the start of their model: letter, parameter with the value
LUMPED = {"CAP": ("C", "C"), "IND": ("L", "L"), "RES": ("R", "R")}


def lumped(model, entry, names):
    """(letter, value in ohm, H or F) of a resistor, inductor or capacitor; None for all else. `entry` is in SI units, see `to_si`."""
    letter, par = LUMPED.get((model or "")[:3], (None, None))
    v = number(entry.get(par, ""), names) if letter else None
    return None if v is None else (letter, v)


# Unit codes of a parameter: thousands for the quantity, the rest for the unit. 32768 more is a flag without influence on the value.
# Each factor is measured: Genesys keeps its own SI value beside many typed ones, and prints value and unit beside each part.
UNITS = {2001: (1, "ohm"), 2002: (1e3, "kohm"), 4001: (1e-9, "nH"), 4003: (1, "H"), 4004: (1e-6, "uH"),
         5001: (1e-12, "pF"), 5002: (1e-6, "uF"), 5004: (1e-9, "nF"), 5006: (1, "F"), 6001: (1e-3, "mm"), 6002: (25.4e-6, "mil"), 6003: (25.4e-3, "in"), 6004: (1, "m"),
         1001: (1, "Hz"), 1002: (1e3, "kHz"), 1003: (1e6, "MHz"), 1004: (1e9, "GHz"), 8001: (1, "deg"), 8002: (180 / math.pi, "rad")}      # frequencies and angles only of ideal lines
SI = {1: 1001, 8: 8001, 2: 2001, 4: 4003, 5: 5006, 6: 6004}
# The last resort for a value whose unit is found nowhere: below the limit it is in SI, else in the usual small unit. No board is 10 mm thick, no copper 1 mm.
LIMITS = {4: 1e-3, 5: 1e-3, 6: 0.02, "Height": 1e-2, "Thick": 1e-3, "Sr": 1e-4}
SMALL = {4: 4001, 5: 5001, 6: 6001}
LINES = ("MLI", "MTAPER", "MCP", "MTE")
LENGTHS = ("W", "L", "S", "W1", "W2", "WS", "LEN", "Height")


def unit_code(q):
    try:
        return int(field(q, "Unit") or 0) & 0x7FFF
    except ValueError:
        return 0


def fits(kind, ratio):
    """The code of a unit by its factor to SI, or None."""
    return next((c for c, (f, _) in UNITS.items() if c // 1000 == kind and abs(ratio / f - 1) < 2e-3), None)


class Evidence:
    """Finds the unit of a value whose code names none (x000, the default of the program at that time), from what else the workspace has."""

    def __init__(self, root, names):
        self.root, self.names, self.default, self.by_name, self.sizes = root, names, {}, {}, None
        units = {}                                                           # variables with a unit of their own, from setunits(): their value is in SI
        for v in root.iter("Item"):
            if v.get("Type") == "Variable" and v.find("Creator") is not None:
                units.setdefault((v.get("XName") or "").lower(), []).append(unit_code(v) // 1000)
        self.own = {(k, u[0]) for k, u in units.items() if len(set(u)) == 1}
        # `UnitUse` of an equation block: 2, its numbers are in the unit of the field that uses them; 1, or not there (older files), they are in SI and that unit is only shown
        use = {}
        for text, si in equations(root, uses=True):
            for k in re.findall(r"(?m)^\s*(\w+)\s*=[^=]", text):
                use.setdefault(k.lower(), set()).add(si)
        self.in_si = {k for k, u in use.items() if u == {True}}
        for q in root.iter("Item"):
            e = q.find("DataEntry") if q.get("Type") in ("PartParam", "Param") else None
            code = unit_code(q) if e is not None else 0
            if code // 1000 not in SI:
                continue
            if code not in UNITS:
                own = self.stored(q, code)
                if own:
                    self.default.setdefault(code, set()).add(own)
            elif re.fullmatch(r"=?\s*[A-Za-z_]\w*", (e.text or "").strip()):
                self.by_name.setdefault((code // 1000, e.text.strip().lstrip("= ").lower()), set()).add(code)

    def stored(self, q, code):
        """By the SI value that Genesys keeps beside the entry."""
        data, v = field(q, "Data"), number(q.find("DataEntry").text or "", self.names)
        return fits(code // 1000, (math.degrees(data) if code // 1000 == 8 else data) / v) if isinstance(data, (int, float)) and data and v else None

    def drawn(self, owner, par, v):
        """By the size that the part has in the layout."""
        if self.sizes is None:
            from schematic import SIZES
            self.sizes = {}
            for d in items(self.root, "Design"):
                models = {id(p): p for p in items(d, "Part")}
                for b in (field(l, "OLDDATA") for l in items(d, "Layout")):
                    try:
                        shapes = {s["part"]: s["size"] for s in layout(b)["shapes"]} if isinstance(b, np.ndarray) else {}
                    except (ValueError, IndexError, struct.error):
                        continue
                    for k, p in models.items():
                        for name, i in SIZES.get(field(p, "Model"), {}).items():
                            if len(shapes.get(p.get("XName"), ())) > i:
                                self.sizes.setdefault((k, name), shapes[p.get("XName")][i])
        mm = self.sizes.get((id(owner), par))
        return fits(6, mm * 1e-3 / v) if mm and v else None

    def find(self, owner, q, code, v):
        """(code of the unit, how it was found) or (None, None)."""
        kind, name = code // 1000, q.find("DataEntry").text.strip().lstrip("= ").lower()
        only = lambda s: next(iter(s)) if s and len(s) == 1 else None
        for got, how in ((self.stored(q, code), "the SI value that Genesys stored beside it"), (only(self.by_name.get((kind, name))), "another field with the same equation"),
                         (self.drawn(owner, q.get("XName"), v) if kind == 6 else None, "its size in the layout"),
                         (only(self.default.get(code)), "other fields with the same default unit")):
            if got:
                return got, how
        return (2001, "experience: no other default was seen") if kind == 2 else (None, None)


def to_si(root, names, formulas=None, scale=None):
    """Turn each length, L, C and R of parts and substrates into metres, henries, farads and ohms, by the unit that the workspace has for it.

    `Data`, a value without a formula, is in SI already. The text that was there stays in the attribute `As`, for people. Returns notes and warnings.

    Only where the unit is found nowhere, or the size is odd, the value is multiplied by a constant with a name, such as `scale_mm`. It is one more equation: put
    into `names` and `formulas`, so it can be changed in the new schematics. `scale` {name: number} gives it another value from the start."""
    guessed, odd, derived, scale = {}, {}, {}, {k.lower(): v for k, v in (scale or {}).items()}
    evidence = Evidence(root, dict(names))

    def constant(k, usual):
        k = k.lower()
        names[k] = scale.get(k, usual)
        if formulas is not None:
            formulas[k] = ("%.12g" % names[k], names[k])
        return k
    todo, unsupported, nounit = [], {}, {}                                   # first all that is needed is read, then it is changed
    for owner in items(root, "Part") + items(root, "Substrate"):
        model = str(field(owner, "Model") or "")
        letter = LUMPED.get(model[:3], (None, None))[0]
        read = letter or model in LINES or model in IDEAL_NAMES or model in ("MVH", "MBN", "MCR") or owner.get("Type") == "Substrate"      # of other parts no size is used
        params = [q for kind in ("PartParam", "Param") for q in items(owner, kind)]
        last = {q.get("XName"): q for q in params}                           # those before it with the same name are left from another model
        for q in params:
            par, e, code = q.get("XName"), q.find("DataEntry"), unit_code(q)
            if e is None or not (e.text or "").strip() or q.get("As"):
                continue
            if not code and not model.startswith("TRF"):                     # none at all: only where the name says what it is
                code = {"L": 4000, "C": 5000}.get(letter, 0) if par == letter else 6000 if par in ("Height", "Thick", "Sr") or letter is None and par in LENGTHS else 0
            kind, v = code // 1000, number(e.text.strip(), names)
            if kind not in SI or kind in (1, 8) and model not in IDEAL_NAMES:
                continue
            if code % 1000 and code not in UNITS:                                         # not read: the unit is named in the value, which then cannot be worked out
                unsupported.setdefault(code, []).append("%s %s=%s" % (owner.get("XName"), par, e.text.strip()))
                e.text = "%s in unit %d" % (e.text.strip(), code)
                for d in q.findall("Data"):
                    q.remove(d)
                continue
            how = None
            if (e.text.strip().lstrip("= ").lower(), kind) in evidence.own or {w.lower() for w in re.findall(r"[A-Za-z_]\w*", e.text)} & evidence.in_si:  # the unit of the part is only the one that is shown
                code = 8002 if kind == 8 else SI[kind]
            elif code not in UNITS:
                got, how = evidence.find(owner, q, code, v)
                if not got and (v is None or kind not in SMALL):
                    continue
                if not got:                                                 # the unit is nowhere in the file: no guess from the size of the number
                    nounit.setdefault(par, []).append("%s %s=%s" % (owner.get("XName"), par, e.text.strip()))
                    e.text = "%s (unit not in the file)" % e.text.strip()
                    for d in q.findall("Data"):
                        q.remove(d)
                    continue
                code = got
                how = how or "?"
            todo.append((owner, q, e, par, kind, v, code, how, read and q is last[par]))
    for owner, q, e, par, kind, v, code, how, counts in todo:
        shown, by, (factor, unit) = e.text.strip(), None, UNITS[code]
        line = kind == 6 and par in LENGTHS and (owner.get("Type") == "Substrate" or field(owner, "Model") in LINES)              # a length that must make sense
        size = None if v is None else abs(v * factor)
        big = v and (kind in (4, 5) and size >= 1e-3 or line and size > (0.02 if par == "Height" else 0.5))
        text = "%s %s=%s" % (owner.get("XName"), par, shown)
        if how == "?" and v and counts:
            by = constant("scale_" + unit, factor)
            guessed.setdefault((by, unit), []).append(text)
        elif counts and (big or v and line and size < 2e-6):
            by = constant("scale_large" if big else "scale_small", 1.0)
            odd.setdefault(by, []).append("%s is %.4g %s" % (text, size, UNITS[SI[kind]][1]))
            by = "%g*%s" % (factor, by) if factor != 1 else by
        elif how and how != "?" and counts and v:
            derived.setdefault((unit, how), []).append(text)
        q.set("As", "%s %s%s" % (shown, unit, "?" if by else ""))
        if by:
            e.text = "(%s)*%s" % (shown.lstrip("="), by)
        elif factor != 1:
            e.text = "%.12g" % (v * factor) if re.fullmatch(r"=?[-+\d.eE]+", shown) and v is not None else "(%s)*%.12g" % (shown.lstrip("="), factor)
        for u in q.findall("Unit"):
            q.remove(u)
        ET.SubElement(q, "Unit").text = str(SI[kind])
    some = lambda x: ", ".join(list(dict.fromkeys(x))[:6]) + (" and %d more" % (len(set(x)) - 6) if len(set(x)) > 6 else "")
    return (["WARNING: %s: %s for an RF board. Taken as the file says; does the unit of the part fit its number or equation? The constant %s = %g is there to correct it"
             % (some(x), "very " + k.split("_")[1], k, names[k]) for k, x in odd.items()]
            + ["NOTE: the unit of %s is nowhere in the file. Taken as %s, because of the size. The constant %s = %g is there to change it" % (some(x), unit, k, names[k])
               for (k, unit), x in guessed.items()]
            + ["%s: in %s, by %s" % (some(x), unit, how) for (unit, how), x in derived.items()]
            + ["NOT READ: %s: its unit, number %d of Genesys, is not known here, so the value is left out. Type it in another unit in Genesys, for example nH, pF, ohm or mm, and solve again" % (some(x), u) for u, x in unsupported.items()]
            + ["NO UNIT: %s: the unit of %s is nowhere in the file, so the value is left out and not guessed. Type it with its unit in Genesys and solve again" % (some(x), par) for par, x in nounit.items()])


def millimetres(part, par, names):
    """A length of a part in mm, or None. `Data` is in m. `DataEntry` has a unit code: 6004 m, 6001 mm, the same with 32768 added; others are told by their size."""
    q = [q for q in items(part, "PartParam") if q.get("XName") == par][-1:]                      # an earlier one is left from another model
    if not q:
        return None
    q = q[0]
    entry, data = field(q, "DataEntry"), field(q, "Data")
    v = number(str(data if entry in (None, "") else entry), names)
    if v is None:
        return None
    code = int(field(q, "Unit") or 0) & 0x7FFF
    if entry not in (None, "") and code in (0, 6000):                           # a formula with no unit in the file: not taken as mm from its size
        return None
    return v * (1e3 if entry in (None, "") or code == 6004 or code != 6001 and abs(v) < 0.02 else 1.0)


def sized(design, names):
    """The shapes of a design that has no layout, with the sizes of its schematic, in the form of `layout`; they have no places."""
    raw, size, wide = {p.get("XName"): p for p in items(design, "Part")}, {}, {}
    for n, p in raw.items():
        kind, mm = field(p, "Model"), lambda par: millimetres(p, par, names)
        get = {"MLI": ("*Line", lambda: [1, 1, mm("W"), mm("L")], ("W", "W")), "MTAPER": ("*Taper", lambda: [1, 1, mm("W1"), mm("W2"), mm("LEN")], ("W1", "W2")),
               "MCP": ("*CPN", lambda: [1, 2, 2, mm("W"), mm("L"), mm("S")], ("W",) * 4), "MTE": ("*Tee3", lambda: [1, 2, mm("W1"), mm("W2"), mm("WS"), 0], ("W1", "W2", "WS")),
               "MVH": ("*Via", lambda: [1, 6, 0, 249, 2 * mm("R"), 2 * mm("R") + 0.2], ())}.get(kind)
        try:
            if get:
                v = get[1]()
                if None not in v:
                    size[n] = (get[0], v)
                    wide.update({k: mm(w) for k, w in zip(pins(p), get[2])})
            elif is_port(kind, entries(p)):
                size[n] = ("*Port", [1, 1, int(entries(p).get("PORT") or re.sub(r"\D", "", n) or 1) - 1])
        except (TypeError, ValueError):
            continue
    # discontinuities take a width that they do not have from the parts that they join, also through a bend
    before = -1
    while before != len(wide):
        before = len(wide)
        for n, p in raw.items():
            kind, net = field(p, "Model"), pins(p)
            if kind == "MBN":
                w = millimetres(p, "W", names) or next((wide[x] for x in net if wide.get(x)), None)
                if w:
                    size[n] = ("*Bend", [2, 2, 1, 0, math.pi / 2, 0, w, 0])
                    [wide.setdefault(x, w) for x in net]
            elif kind == "MTE" and n not in size and len(net) == 3:
                w = [millimetres(p, a, names) if entries(p).get(a) else wide.get(x) for a, x in zip(("W1", "W2", "WS"), net)]
                if None not in w:
                    size[n] = ("*Tee3", [1, 2, *w, 0])
                    [wide.setdefault(x, v) for x, v in zip(net, w)]
            elif kind == "MCR" and len(net) == 4:
                w = [wide.get(x) for x in net]
                w = [millimetres(p, "WT", names) or w[0], w[1], millimetres(p, "WC", names) or w[2], w[3]]
                if (w[0] or w[1]) and (w[2] or w[3]):
                    size[n] = ("*Cross", [2, 2, w[0] or w[1], w[2] or w[3]])
    return dict(shapes=[dict(part=n, shape=s, size=v) for n, (s, v) in size.items()])


# ideal lines: the parameter of Genesys for each value here, and those for loss
IDEAL_NAMES = {"TLE": ({"Z": "Z", "E": "L", "F": "F"}, ("A",)), "TLP": ({"Z": "Z", "L": "L", "K": "K"}, ("A",))}


def ideal(part, names):
    """{name in IDEAL: (formula, number)} of an ideal line, or in words why it cannot be taken. The workspace is in SI units and degrees, see `to_si`."""
    own, losses = IDEAL_NAMES[field(part, "Model")]
    last, out = {q.get("XName"): q for q in items(part, "PartParam")}, {}
    for k in (*losses, *own):
        q, kind = last.get(own.get(k, k)), k[0]
        text, data = (field(q, "DataEntry"), field(q, "Data")) if q is not None else (None, None)
        if text in (None, ""):                                              # without a formula it is the number of Genesys, in radians
            v = data if isinstance(data, (int, float)) else 0.0 if kind == "A" else 1.0 if kind == "K" else None
            text, v = ("", None) if v is None else ("%.12g" % (math.degrees(v) if k == "E" else v), math.degrees(v) if k == "E" else v)
        else:
            v = number(str(text), names) if kind in "AK" or unit_code(q) == {"Z": 2001, "E": 8001, "F": 1001, "L": 6004}[kind] else None
        out[k] = (str(text), v)
    return "it has loss, and the programs mean different things by it" if any([out.pop(k)[1] != 0 for k in losses]) else no_line(out) or out


def valueless(model, entry):
    """'its value ... is not defined' for a resistor, inductor or capacitor that `lumped` did not take."""
    letter, par = LUMPED.get((model or "")[:3], (None, None))
    return ", its value %s=%s cannot be worked out from the workspace" % (letter, entry[par]) if entry.get(par) else ""


def parts(design, names):
    """One line for each part: name, model, nets and parameters, with the value of each formula that can be worked out."""
    out = []
    for p in items(design, "Part"):
        chosen = next((m for m in items(p, "ModelListEntry") if field(m, "ModelName") == field(p, "Model")), p)
        values = []
        for q in items(chosen, "PartParam"):
            t = field(q, "DataEntry")
            t = field(q, "Data") if t in (None, "") else t
            if t is None or isinstance(t, np.ndarray) or t == "":
                continue
            v = number(str(t), names)
            values.append("%s=%s" % (q.get("XName"), q.get("As") or t) + (" (%.6g)" % v if v is not None and not re.fullmatch(r"[-+.\deE]+", str(t)) else ""))
        nets = " ".join(pins(p))
        out.append("%-8s %-18s nets %-8s %s" % (p.get("XName"), field(p, "Model") or "-", nets or "-", "  ".join(values)))
    return out


# ---- everything into a folder

def safe(name):
    return re.sub(r"[^\w.,=+-]", "_", name).strip(".") or "_"


def substrates(root):
    """{name: {parameter: formula or number as text}} of the substrates of a workspace."""
    text = lambda p: field(p, "DataEntry") or field(p, "Data")
    return {s.get("XName"): {p.get("XName"): str(text(p)) for p in items(s, "Param") if text(p) is not None} for s in items(root, "Substrate")}


def renew(layers, subs, names):
    """A layout has its own copy of each substrate, and the copy can be old. Put in what the substrate says now. Returns what was different."""
    notes = []
    for l in layers:
        for key, par, length in (("er", "Er", False), ("tand", "Tand", False), ("h", "Height", True), ("copper", "Thick", True), ("rough", "Sr", True)):
            if l["kind"] != SUBSTRATE and key in ("er", "tand", "h") or l["kind"] != METAL and key in ("copper", "rough"):
                continue
            v = number(subs.get(l["substrate"], {}).get(par, ""), names)
            if v is None:
                continue
            v = v * 1e3 if length else v
            if abs(v - l[key]) > 5e-4 * abs(v) + 1e-7:
                notes.append("%s: the layout has an old %s %.4g, the substrate %s says %.4g now. The board has the new one" % (l["name"], par, l[key], l["substrate"], v))
                l[key] = v
    return notes


ASSUMED = "  NOTE: no stored result of this design tells its band. The schematics have %g to %g GHz, which is only a guess"


def failures(text):
    """The lines of a summary that say that something was not translated, each with its design. A design without copper or ports has nothing to lose."""
    name, out = "", []
    for line in text.splitlines():
        if line and not line.startswith(" "):
            name = line[7:].rsplit(":", 1)[0] + ": " if line.startswith("Design ") else ""
        if re.search(r"^  (\S.*: not (read|drawn|translated), |\S+ schematic: .*NOT (connected|COMPLETE))", line) and not re.search("it has no copper|the design has no ports", line):
            out.append("  " + name + line.strip())
    return out


def schematics(d, lay, top, diel, formulas, substrate, board, band, ref, copper, em=None):
    """The design as a schematic for Qucs-S and KiCad beside the board, and for circuitRF in a workspace of its own. Lines about them."""
    import genesys_drawing
    import write_circuitrf
    import write_kicad
    import write_qucs
    qucs, kicad, room = board.with_suffix(".sch"), board.with_suffix(".kicad_sch"), board.parent.parent / "circuitrf"
    cell = room / board.stem / "schematic" / (board.stem + ".csch")
    lines, told, good = [], {}, {}

    def drawn():
        sch = genesys_drawing.read(d, lay, top, diel, formulas, substrate, band)
        genesys_drawing.lift_all(sch)
        return sch
    for program, file, module, make in (
            ("Qucs-S", qucs, write_qucs, lambda: write_qucs.write(drawn(), qucs)),
            ("KiCad", kicad, write_kicad, lambda: write_kicad.write(drawn(), kicad)),
            ("circuitRF", cell, write_circuitrf, lambda: write_circuitrf.write(drawn(), room, board.stem)[1:])):
        try:
            more, expect = make()
        except (ValueError, KeyError, TypeError, IndexError, AttributeError) as e:      # never lose the board for a schematic
            lines.append("  %s schematic: not drawn, %s: %s" % (program, type(e).__name__, e))
            continue
        try:
            wrong = module.compare(file, expect)
        except (subprocess.TimeoutExpired, OSError) as e:                       # one program that hangs must not end the whole workspace
            wrong = None
            lines.append("  NOTE: %s did not read its schematic, %s" % (program, type(e).__name__))
        lines.append("  %s schematic: %s, %s" % (program, file.relative_to(board.parent.parent), "connections NOT CHECKED: no answer from %s here" % program if wrong is None else
                                                 "NOT connected as in Genesys" if wrong else
                                                 "NOT COMPLETE, see the notes" if any("not complete" in x for x in more) else "connected as in Genesys"))
        lines += ["  NOTE: %s, %s" % (program, x) for x in wrong or []]
        whole = not wrong and not any("not complete" in x for x in more)
        if whole and program != "KiCad":
            good["qucs" if program == "Qucs-S" else "circuitrf-model"] = file
        for x in more:
            told.setdefault(x, []).append(program)
    if ref is None:
        lines.append("  no check: the workspace has no linear result of this design")
    elif not good:
        lines.append("  no check against %s: the schematics are not complete" % ref[0])
    else:
        import check_genesys
        lines += check_genesys.check(ref, good, "%s: schematics against the linear result of Genesys" % board.stem, board.parent.parent / "check" / (board.stem + ".png"), copper, em, list(told))
    return lines + ["  NOTE: schematic%s, %s" % ("" if len(p) == 3 else " (%s)" % ", ".join(p), x) for x, p in told.items()]


def values(root, scale=None):
    """({name: value}, {name: (formula, value)}) of the equations, for `layouts`. `extract` also tells the notes about them."""
    names, formulas = {}, {}
    for _, text in equations(root):
        names = assignments(text, names, formulas, {})
    to_si(root, names, formulas, scale)
    return {k: v for k, (_, v) in formulas.items()}, formulas


def own_values(d, root, formulas):
    """`values` as one design sees them: an equation block inside a design holds in that design only."""
    blocks = lambda e: [t for _, t in equations(e)]
    mine, others = blocks(d), [t for o in items(root, "Design") if o is not d for t in blocks(o)]
    theirs, names, own = {k.lower() for t in others + mine for k in re.findall(r"(?m)^\s*(\w+)\s*=[^=]", t)}, {}, {}
    for _, t in equations(root):
        if t in mine or t not in others:
            names = assignments(t, names, own, {})
    formulas = {**{k: v for k, v in formulas.items() if k not in theirs}, **own}
    return {k: v for k, (_, v) in formulas.items()}, formulas


def is_port(model, entry):
    """Is a part a port? Also a source of a pulse, a direct current and so on, if it has the number of a port."""
    return model in ("*INP", "*OUT", "INP_PAC") or ((model or "").startswith("INP_") or model == "PORT") and bool(entry.get("PORT"))


def layouts(d, root, names):
    """The layouts of a design: a dict for each one, or the reason why it is not read. In mm, y up, with (0, 0) at the upper left corner of the box."""
    subs = substrates(root)
    for b in [b for b in (field(l, "OLDDATA") for l in items(d, "Layout")) if isinstance(b, np.ndarray)]:
        try:
            lay = layout(b)
            if not lay["shapes"] and not lay["lines"] and not lay["areas"]:                       # Genesys makes an empty one with a design
                continue
            old = renew(lay["layers"], subs, names)
            metal, ports, vias, top, diel, notes = copper(lay)
            lumps, more = fitted(lay, d, names)
        except (ValueError, IndexError, struct.error) as e:
            yield e
            continue
        cover = sum(l["h"] for l in lay["layers"][:lay["layers"].index(top)] if l["kind"] == SUBSTRATE and l["er"] < 1.01 and not l["off"])
        yield dict(drawing=lay, copper=metal, ports=ports, vias=vias, top=top, diel=diel, parts=lumps, cover=cover, size=lay["box"], notes=old + notes + more)


def em_results(name, root):
    """The stored results of the field solver for the layout of a design, without those of sweeps."""
    em = {n for a in root.iter("Item") if field(a, "LayoutEM") == name for n in (
        field(a, "DataName"), a.get("XName") + "_Data", "%s_%s_Data" % (a.get("XName"), name))}
    return [c for ds in items(root, "DataSet") if ds.get("XName") in em for c in [readable(ds)] if len(c) == 1 and len(c[0][1]) > 20]


def band(name, root):
    """(start, stop) in GHz of a stored result of a design, or None."""
    import check_genesys
    linear, found = check_genesys.stored(root, name), em_results(name, root)
    n = found[0][0][1] if found else linear[1] if linear else None
    return (n.f[0] / 1e9, n.f[-1] / 1e9) if n else None


def asked_band(name, root, names):
    """(start, stop) in GHz that a linear analysis of a design asks for, whether it was run or not, or None."""
    for a in root.iter("Item"):
        par = {p.get("XName"): field(p, "DataEntry") or field(p, "Data") for p in a.findall("Item")} if a.get("Type") == "Linear Analysis" else {}
        f = [number(str(par.get(k) or ""), names) for k in ("Start", "Stop")]
        if par.get("DesignName") == name and None not in f and 0 <= f[0] < f[1]:
            return max(f[0], f[1] / 1000) / 1e9, f[1] / 1e9
    return None


def design(d, root, out, draw, formulas):
    """Lines about one design. Its layout becomes a circuit folder: board, circuit.toml with the box, and the stored EM result as its reference."""
    name, lines, subs = d.get("XName"), [], substrates(root)
    for l in layouts(d, root, {k: v for k, (_, v) in formulas.items()}):
        if isinstance(l, Exception):
            lines.append("  layout: not read, %s" % l)
            continue
        if l["drawing"]["mask"]:
            lines.append("  layout: not read, it has a solder mask on its copper. rfsolve convert --allow mask leaves it out")
            continue
        lay, metal, ports, vias, top, diel, lumps, cover = (l[k] for k in ("drawing", "copper", "ports", "vias", "top", "diel", "parts", "cover"))
        lines.append("  layout: %d shapes in %d pieces of copper, %d ports, box %g x %g mm%s" % (
            len(lay["shapes"]), len(getattr(metal, "geoms", [metal])), len(ports), *lay["box"], ", cover %.6g mm" % cover if cover else ""))
        lines.append("  board: " + " + ".join("%g mm of er %g, tan d %g" % l for l in diel) + ", copper %.3g um, roughness %.3g um" % (
            1e3 * top["copper"], 1e3 * top["rough"]))
        if vias or lumps:
            lines.append("  %d vias; parts: %s" % (len(vias), ", ".join("%s %.4g" % p[:2] for p in lumps) or "none"))
        lines += ["  NOTE: " + n for n in l["notes"]]
        if not draw:
            continue
        import read_dxf
        folder = out / safe(name)
        folder.mkdir(exist_ok=True)
        board = folder / (safe(name) + ".kicad_pcb")
        try:
            draw(metal, [read_dxf.port(metal, x, y) for x, y in ports], vias, diel, top["copper"], board, lumps)
        except SystemExit as e:
            lines.append("  board: not drawn, %s" % e)
            continue
        found = em_results(name, root)
        text = settings_file.head("circuit") + ['title     = "%s, from a Genesys workspace"' % safe(name), 'board     = "%s"' % board.name]
        ref = ""
        if found:
            n = found[0][0][1]
            ref = "genesys.s%dp" % n.nports
            n.write_touchstone(ref.rsplit(".", 1)[0], dir=str(folder))
            text.append('band      = "%.6g:%.6g"' % (n.f[0] / 1e9, n.f[-1] / 1e9))
            lines.append("  its stored EM result: %s/%s" % (folder.name, ref))
        text += ['source    = "Genesys"', 'licence   = "not known"', "roughness = %.4g" % (1e3 * top["rough"])]
        if ref and not cover:
            text.append('measured  = "%s"      # not measured: the stored result of Genesys' % ref)
        if cover:                                                              # the same move as in main.draw_board
            x0, _, _, y1 = metal.bounds
            m = max(10 * sum(l[0] for l in diel), 5)
            text += ["", "[box]", "walls     = [%.4f, %.4f, %.4f, %.4f]" % (m - x0, y1 + m, lay["box"][0] - x0 + m, y1 + lay["box"][1] + m),
                     "cover     = %.6g" % cover] + (['reference = "%s"' % ref] if ref else [])
        (folder / "circuit.toml").write_text("\n".join(text) + "\n", encoding="utf-8")
        import check_genesys
        linear = check_genesys.stored(root, name)
        n = linear[1] if linear else found[0][0][1] if found else None
        band = (n.f[0] / 1e9, n.f[-1] / 1e9) if n else (1, 40)
        if not n:
            lines.append(ASSUMED % band)
        lines += schematics(d, lay, top, diel, formulas, subs.get(top["substrate"], {}), board, band, linear, metal, found[0][0][1] if found else None)
    return lines if any("schematic: " in x for x in lines) else lines + schematic_only(d, root, out, draw, formulas)


def named_board(d, subs, names):
    """(top, dielectrics, {parameter: formula}, whether a part names it) of the substrate that most parts of a schematic name. A reason in words if it has no numbers."""
    used = [e["SUBST"] for e in map(entries, items(d, "Part")) if e.get("SUBST") in subs]
    key = max(used, key=used.count) if used else next(iter(subs), None)
    s = subs.get(key, {})
    v = {k: number(s.get(k, ""), names) for k in ("Er", "Height", "Tand", "Thick", "Sr")}          # in m
    if None in v.values():
        if used:
            return "substrate %s has a value that is not known" % key
        key, s, v = "none", {}, dict(Er=1.0, Height=1e-3, Tand=0.0, Thick=18e-6, Sr=0.0)
    return dict(substrate=key, copper=v["Thick"] * 1e3, rough=v["Sr"] * 1e3), [(v["Height"] * 1e3, v["Er"], v["Tand"])], s, bool(used)


def drawable(d, names, root):
    """"" if the design has a schematic that can be drawn, "nothing" if it has none, else the reason. `root`: where the designs are that its parts can name."""
    from schematic import SHAPE
    known = lambda kinds: any(k in SHAPE or lumped(k, e, names) or k in ("BIPNPN", "BIPNPN4", "TRF", "TRFCT") for k, e in kinds)
    kinds = [(field(p, "Model"), entries(p)) for p in items(d, "Part")]
    held = {(k or "").split("@")[0] for k, _ in kinds}
    if not items(d, "SchPart") or not (known(kinds) or any(known([(field(p, "Model"), entries(p)) for p in items(x, "Part")]) for x in items(root, "Design") if x.get("XName") in held)):
        return "nothing"
    return "" if any(is_port(k, e) for k, e in kinds) else "the design has no ports"


def schematic_only(d, root, out, draw, formulas):
    """Lines about a design without a layout that can be read: its schematics, with the sizes and the substrate that they name."""
    import check_genesys
    names, name = {k: v for k, (_, v) in formulas.items()}, d.get("XName")
    why = drawable(d, names, root)
    board = named_board(d, substrates(root), names) if not why else ""
    if why or isinstance(board, str):
        return [] if why == "nothing" else ["  schematics: not drawn, " + (why or board)]
    top, diel, s, known = board
    lines = ["  schematics only: there is no layout that can be read, so the sizes are those of the schematic"]
    lines += [] if s else ["  NOTE: no part names a substrate; the one in the schematics means nothing"]
    if not draw:
        return lines
    (out / safe(name)).mkdir(exist_ok=True)
    linear = check_genesys.stored(root, name)
    band = (linear[1].f[0] / 1e9, linear[1].f[-1] / 1e9) if linear else (0.1, 10)
    if not linear:
        lines.append(ASSUMED % band)
    return lines + schematics(d, dict(shapes=[]), top, diel, formulas, s, out / safe(name) / (safe(name) + ".kicad_pcb"), band, linear, None)


def extract(file, out=None, draw=None, arrays=False, scale=None):
    """Read a workspace, write what it holds into the folder `out` (None: nothing), and return a summary."""
    root = load(file)
    if out:
        out.mkdir(parents=True, exist_ok=True)
    eq = equations(root)
    names, formulas, chosen = {}, {}, {}
    for _, text in eq:
        names = assignments(text, names, formulas, chosen)
    units = to_si(root, names, formulas, scale)
    lost = set(k.lower() for k in scale or {}) - set(names)
    if lost:
        raise SystemExit("This workspace needs no constant %s. The summary names those that it has." % ", ".join(sorted(lost)))
    lines = ["Genesys workspace %s" % Path(file).name, "", "Equations: %d blocks, %d plain values" % (len(eq), len(names))]
    lines += ["  %s, %d lines" % (p, len(t.splitlines())) for p, t in eq]
    if chosen:
        lines.append("  NOTE: an `if` decides %s. They hold for the values that are in the workspace now, and are plain numbers in the schematics" % ", ".join(chosen))
    lines += ["", "Units: each part and substrate is read in the unit that the file has for it"] + ["  " + n for n in units]
    lines += ["", "Substrates"] + ["  %s: %s" % (s.get("XName"), ", ".join("%s=%s" % (p.get("XName"), p.get("As") or field(p, "DataEntry") or field(p, "Data"))
                                                                         for p in items(s, "Param"))) for s in items(root, "Substrate")]
    lines += ["  NOTE: %s has Rho=%s, where copper has 1. The boards and schematics have copper" % (k, s["Rho"]) for k, s in substrates(root).items()
              if "Rho" in s and abs((number(s["Rho"], names) or 0) - 1) > 0.05]
    listing = []
    for d in items(root, "Design"):
        p = parts(d, own_values(d, root, formulas)[0])
        listing += ["%s, %d parts" % (d.get("XName"), len(p)), *["  " + x for x in p], ""]
        lines += ["", "Design %s: %d parts" % (d.get("XName"), len(p))]
        try:
            lines += design(d, root, out, draw if out else None, own_values(d, root, formulas)[1])
        except Exception as e:                                                  # the other designs of the workspace still come
            lines.append("  design: not translated, %s: %s" % (type(e).__name__, e))
    lines += ["", "Analyses"]
    for a in root.iter("Item"):
        kind = a.get("Type") or ""
        if "Analysis" in kind or kind == "Sweep":
            get = {p.get("XName"): field(p, "DataEntry") or field(p, "Data") for p in a if p.tag == "Item"}
            over = "%s from %s to %s of %s" % (str(field(a, "ParmName")).split("\\")[-1], get.get("Start"), get.get("End"), field(a, "BaseAnalysis"))
            lines.append("  %s (%s)%s" % (a.get("XName"), kind, ": " + over if kind == "Sweep" else ""))
    lines += ["", "Results"]
    for ds in items(root, "DataSet"):
        name = safe(ds.get("XName"))
        try:
            c = cases(ds)
        except ValueError as e:
            lines.append("  %s: not read, %s" % (name, e))
            continue
        if not c:
            lines.append("  %s: no S-parameters" % name)
        else:
            n = c[0][1]
            top = max(float((np.abs(x.s) ** 2).sum(axis=1).max()) for _, x in c)
            lines.append("  %s: %d ports, %g to %g GHz, %d frequencies%s, power %.3f" % (
                name, n.nports, n.f[0] / 1e9, n.f[-1] / 1e9, len(n), ", %d cases of %s" % (len(c), " and ".join(
                    k.split("=")[0] for k in c[0][0].split(","))) if c[0][0] else "", top))
            if n.stored_z0:
                lines.append("    NOTE: stored with ports of %s ohm, changed to 50 ohm" % ", ".join(n.stored_z0))
            if any(np.abs(x.s - x.s.transpose(0, 2, 1)).max() > 1e-6 for _, x in c):
                lines.append("    NOTE: not reciprocal. Check that S21 and S12 are not exchanged: only reciprocal results were there to test the order")
        if out:
            folder = out / "results"
            folder.mkdir(exist_ok=True)
            for case, x in c:
                x.write_touchstone("%s.s%dp" % (safe(name + ("__" + case if case else "")), x.nports), dir=str(folder))
            if arrays:
                a = {v.get("XName"): field(v, "Data") for v in items(ds, "Variable")}
                np.savez_compressed(folder / (name + ".npz"), **{k: v for k, v in a.items() if isinstance(v, np.ndarray) and v.dtype != object})
    text = "\n".join(lines) + "\n"
    if out:
        (out / "equations.txt").write_text("\n".join("%% ---- %s\n%s\n" % e for e in eq), encoding="utf-8")
        (out / "parts.txt").write_text("\n".join(listing), encoding="utf-8")
        (out / "summary.txt").write_text(text, encoding="utf-8")
    return text


def by_type(out, text):
    """Sort a new folder of `extract` by the kind of its files. Returns the summary with the new places."""
    def move(files, folder):
        for f in files:
            (out / folder).mkdir(exist_ok=True)
            f.rename(out / folder / f.name)
    for folder in sorted({f.parent for end in ("kicad_pcb", "kicad_sch", "sch") for f in out.glob("*/*." + end)}):
        move(folder.glob("*.sch"), "qucs")
        (out / "kicad").mkdir(exist_ok=True)
        folder.rename(out / "kicad" / folder.name)
    move((out / "results").glob("*.s*p"), "touchstone")
    move((out / "results").glob("*.npz"), "numpy")
    if (out / "results").is_dir() and not any((out / "results").iterdir()):
        (out / "results").rmdir()
    text = re.sub(r"(?m)^(  Qucs-S schematic: )[^/]+/", r"\1qucs/", text)
    text = re.sub(r"(?m)^(  KiCad schematic: |  its stored EM result: )", r"\1kicad/", text)
    (out / "summary.txt").write_text(text, encoding="utf-8")
    move([out / n for n in ("summary.txt", "equations.txt", "parts.txt")], "text")
    return text
