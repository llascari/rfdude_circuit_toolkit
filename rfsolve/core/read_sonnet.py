"""Sonnet project (.sonx, the XML format since version 19.5) -> copper, ports, vias, stackup and box in mm.

The format has a public schema: https://www.sonnetsoftware.com/schema/project/sonnet_project_file-1.0.xsd. Sonnet itself is not needed.
In the file y points down from the top edge of the box, and the metal of a level lies at the bottom of the level's dielectric.
"""
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import shapely
from shapely.affinity import scale
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from read_genesys import number

LENGTH = {"UM": 1e-3, "MM": 1.0, "CM": 10.0, "M": 1e3, "MIL": 0.0254, "MILS": 0.0254, "IN": 25.4, "INCH": 25.4, "FT": 304.8, "NM": 1e-6}
FREQUENCY = {"HZ": 1e-9, "KHZ": 1e-6, "MHZ": 1e-3, "GHZ": 1.0, "THZ": 1e3, "PHZ": 1e6}
COPPER = 5.8e7       # S/m, what the solvers use
AIR = 1.01


def local(e):
    return e.tag.rsplit("}", 1)[-1]


def children(e, *names):
    """The elements at the end of a path of names, without the namespace."""
    out = [e] if e is not None else []
    for n in names:
        out = [c for q in out for c in q if local(c) == n]
    return out


def first(e, *names):
    return next(iter(children(e, *names)), None)


def deep(e, name):
    return [c for c in e.iter() if local(c) == name]


def points(e):
    """Corners of a polygon in the unit of the file."""
    t = " ".join(p.text or "" for p in children(e, "Points"))
    return [tuple(float(v) for v in m) for m in re.findall(r"\(\s*([-+.\deE]+)\s*,\s*([-+.\deE]+)\s*\)", t)]


def centre(e):
    return points_of_text((first(e, "Center").text or "") if first(e, "Center") is not None else "")


def points_of_text(t):
    m = re.search(r"\(\s*([-+.\deE]+)\s*,\s*([-+.\deE]+)\s*\)", t)
    return (float(m[1]), float(m[2])) if m else None


class Project:
    def __init__(self, path):
        try:
            self.root = ET.parse(path).getroot()
        except ET.ParseError as e:
            raise SystemExit("%s is no Sonnet XML project (%s). An old .son file: open it in Sonnet 19.5 or later and save it as .sonx." % (Path(path).name, e))
        if local(self.root) != "SonnetProject":
            raise SystemExit("%s is no Sonnet project." % Path(path).name)
        self.geo = first(self.root, "Geometry")
        if self.geo is None:
            raise SystemExit("%s has no geometry: a netlist project cannot become a board." % Path(path).name)
        unit = lambda n, table: table.get((first(self.root, "Units", n).text or "").strip().upper()) if first(self.root, "Units", n) is not None else None
        self.at = []
        self.mm, self.ghz = unit("Length", LENGTH), unit("Frequency", FREQUENCY)
        if not self.mm or not self.ghz:
            raise SystemExit("The units of length or frequency of this project are not known.")
        self.names, raw = {}, {v.get("Name"): v.get("Value") for v in children(self.geo, "Variable")}
        for freq in (False, True):
            if freq and self.band():                               # FREQ in a formula: Sonnet works it out at each frequency, a board has one value
                self.names["freq"] = sum(self.band()) / 2 * 1e9
                self.at = [k for k, v in raw.items() if re.search(r"\bfreq\b", v or "", re.I)]
            for _ in range(len(raw) + 1):                          # a variable may use others
                for k, v in raw.items():
                    if k and k.lower() not in self.names and (x := number(v or "", self.names)) is not None:
                        self.names[k.lower()] = x

    def value(self, text, what):
        v = number(text or "", self.names)
        if v is None:
            raise SystemExit("%s is %r, which cannot be worked out." % (what, text))
        return float(v)

    def material(self, name, f):
        """(er, tan d, note) of a dielectric. Across the board counts in a microstrip, so z of an anisotropic one."""
        d = next((d for d in children(self.geo, "Dielectric") if name in (d.get("Name"), d.get("MacroID"))), None)
        if d is None:
            raise SystemExit("The dielectric %s is not described in this project." % name)
        notes = []

        def get(what, default):
            e = first(d, what)
            if e is None:
                return default
            z = first(e, "Z")
            if z is not None:
                if len({q.get("Value") for q in e if local(q) in "XYZ" and q.get("Value")}) > 1:
                    notes.append("%s: %s differs with the direction. The board gets the value for z" % (name, what))
                e = z
            table = [float(v) for t in deep(e, "Table") for v in re.findall(r"[-+]?[\d.]+(?:[eE][-+]?\d+)?", t.text or "")]
            if e.get("Value"):
                return self.value(e.get("Value"), "%s of %s" % (what, name))
            if table and not len(table) % 2:
                pairs = list(zip(table[::2], table[1::2]))
                factor = float(next((q.get("ValueMultiplier") for q in e.iter() if q.get("ValueMultiplier")), 1))
                near = min(pairs, key=lambda p: abs(p[0] - f * 1e9))            # tables are in Hz
                if len({p[1] for p in pairs}) > 1:
                    notes.append("%s: %s changes with the frequency. The board gets the value at %g GHz" % (name, what, near[0] * 1e-9))
                return near[1] * factor
            raise SystemExit("%s of %s is given in a way that is not understood." % (what, name))
        er, tand, mu = get("Eps", 1.0), get("Tan", 0.0), get("MuRel", 1.0)
        if abs(mu - 1) > 1e-6:
            raise SystemExit("%s is magnetic (mu %g). The solvers here cannot do that." % (name, mu))
        c = first(d, "Conductivity")
        sigma = max([number(q.get("Value") or "0", self.names) or 0 for q in c.iter()] if c is not None else [0])
        if sigma > 0:
            notes.append("%s: its conductivity of %g S/m is left out, only tan d counts" % (name, sigma))
        return er, tand, notes

    def polygons(self, level, size):
        """[(shape in mm with y down, element, tech layer)] of the planar metal of a level."""
        out = []
        for t in deep(level, "PlanarTechLayer"):
            for p in deep(t, "PlanarPolygon"):
                c = points(p)
                if len(c) > 2:
                    g = shapely.make_valid(Polygon([(x * self.mm, y * self.mm) for x, y in c]))
                    out.append((g if g.geom_type in ("Polygon", "MultiPolygon") else g.buffer(0), p, t))
        return out

    def band(self):
        """(start, stop) in GHz over the frequency sets that are switched on."""
        got = []
        for s in children(self.root, "Sweeps", "Set"):
            if s.get("On") != "FALSE":
                for w in children(s, "Frequencies", "Sweep"):
                    v = [number(w.get(k) or "", self.names) for k in ("Start", "Stop")]
                    if w.get("On") != "FALSE" and None not in v and v[1] > v[0] >= 0:
                        got.append(v)
        return (min(v[0] for v in got) * self.ghz, max(v[1] for v in got) * self.ghz) if got else None


def mirrored(g, y):
    """Symmetry on: Sonnet takes the metal above the middle of the box and its mirror image."""
    half = g.intersection(box(-1e6, -1e6, 1e6, y))
    return unary_union([half, scale(half, 1, -1, origin=(0, y))])


def load(path):
    """dict for main.draw_board, with y up and (0, 0) in the lower left corner of the box, and `box`, `band`, `rough`."""
    p = Project(path)
    b, notes, warnings = first(p.geo, "Box"), [], []
    size = [p.value(first(b, "Size").get(k), "The size of the box") * p.mm for k in "XY"]
    symmetric = first(b, "Symmetry") is not None and first(b, "Symmetry").get("On") == "TRUE"
    levels = sorted(children(p.geo, "Level"), key=lambda l: int(l.get("Number")))
    metal = [p.polygons(l, size) for l in levels]
    band = p.band()
    if p.at:
        notes.append("%s changes with the frequency in Sonnet. The board has it for the middle of the band, %.6g GHz" % (", ".join(p.at), sum(band) / 2))
    f = sum(band) / 2 if band else 1.0

    ports, on = {}, set()
    for i, shapes in enumerate(metal):
        for g, e, t in shapes:
            c = points(e)
            for q in deep(e, "Port"):
                n, kind = int(q.get("Number")), first(q, "Type").get("Type") if first(q, "Type") is not None else "BOX"
                if n < 1:
                    raise SystemExit("Port %d is the negative side of a port pair. Only ports against the ground plane can be translated." % n)
                if kind not in ("BOX", "STD", "COUPLED", "AUTOGND"):
                    raise SystemExit("Port %d is a %s port. Only ports at an edge of the metal can be translated." % (n, kind))
                k = int(q.get("Vertex"))
                a, z = (tuple(v * p.mm for v in c[j % len(c)]) for j in (k, k + 1))
                ports.setdefault(n, []).append((a, z, kind, q))
                on.add(i)
    if any(local(v) == "ViaPolygon" and deep(v, "Port") for v in p.geo.iter()):
        raise SystemExit("There is a port at a via. Only ports at an edge of the metal can be translated.")
    if not ports:
        raise SystemExit("The project has no ports.")
    if sorted(ports) != list(range(1, len(ports) + 1)):
        raise SystemExit("The ports are numbered %s. They must be 1, 2, 3 without a gap." % ", ".join(map(str, sorted(ports))))
    if len(on) > 1:
        raise SystemExit("The ports are on levels %s. Only one signal layer above its ground can be translated." % ", ".join(map(str, sorted(on))))
    if any(len(v) > 1 for v in ports.values()):
        raise SystemExit("Port %s is on more than one piece of metal. Join the pieces first." % ", ".join(str(n) for n, v in ports.items() if len(v) > 1))
    top = on.pop()
    if any(metal[i] for i in range(top)):
        raise SystemExit("There is metal above the level of the ports. Only one signal layer above its ground can be translated.")

    shape = lambda i: mirrored(unary_union([g for g, _, _ in metal[i]]), size[1] / 2) if symmetric else unary_union([g for g, _, _ in metal[i]])
    copper = shape(top)
    if symmetric and copper.symmetric_difference(unary_union([g for g, _, _ in metal[top]])).area > 1e-6 * copper.area:
        notes.append("symmetry is on and the drawing is not symmetrical: the lower half is made from the upper one, as Sonnet does")

    thick = lambda i: p.value(first(levels[i], "DielectricMaterialModel").get("Thickness"), "The thickness of level %d" % i) * p.mm
    material = lambda i: p.material(levels[i].get("MaterialName"), f)
    covers = {c.get("Type"): c for c in children(b, "BoxCover")}
    diel, low = [], None
    for i in range(top + 1, len(levels)):                          # from the signal level down to the first ground
        er, tand, more = material(i)
        diel.append((thick(i), er, tand))
        warnings += more
        if metal[i]:
            under = copper.buffer(3 * sum(l[0] for l in diel)).intersection(box(0, 0, *size))
            part = shape(i).intersection(under).area / under.area
            if part < 0.9:
                raise SystemExit("Level %d has metal that covers %.0f %% of the area under the lines: no ground plane, and a second signal layer cannot be translated." % (i, 100 * part))
            low = i
            if part < 0.998:
                warnings.append("The ground on level %d has openings, %.1f %% of the area under and beside the lines. The board gets a solid ground: wrong for a slot or an antenna that needs them" % (i, 100 * (1 - part)))
            if i + 1 < len(levels):
                notes.append("what lies below the ground on level %d is left out" % i)
            break
    if low is None:
        kind = covers["BOTTOM"].get("MaterialType") if "BOTTOM" in covers else "PERFECT_CONDUCTOR"
        if kind not in ("PERFECT_CONDUCTOR", "MATERIAL", "WG_LOAD") or not diel:
            raise SystemExit("There is no ground plane under the lines.")
        if kind == "WG_LOAD":
            raise SystemExit("The bottom of the box is a waveguide load and there is no ground plane under the lines.")
    diel = [l for l in diel if l[0] > 0]
    if not diel:
        raise SystemExit("The dielectric under the lines has no thickness.")
    air = 0.0
    for i in range(top + 1):
        er, tand, _ = material(i)
        if er > AIR and thick(i) > 0:
            raise SystemExit("There is a dielectric (%s) on top of the lines. The solvers here have air there." % levels[i].get("MaterialName"))
        air += thick(i)

    planes = {}
    for r in children(b, "RefPlane"):                              # distance of each reference plane from its wall
        side, q = r.get("Side"), first(r, "Reference")
        if r.get("RefLength") is not None:
            planes[side] = p.value(r.get("RefLength"), "A reference plane") * p.mm
        elif q is not None:
            e = next((e for s in metal for _, e, _ in s if e.get("Id") == q.get("Id")), None)
            c, k = points(e) if e is not None else [], int(first(q, "Index").get("Vertex"))
            if k < len(c):
                x, y = (v * p.mm for v in c[k])
                planes[side] = dict(LEFT=x, RIGHT=size[0] - x, TOP=y, BOTTOM=size[1] - y)[side]
            else:
                warnings.append("The reference plane at the %s wall is tied to something that is not understood. It is taken at the wall" % side.lower())
    at, cut, tol = [], [], 1e-3 * min(size) / 10
    for n in sorted(ports):
        a, z, kind, q = ports[n][0]
        x, y, w = (a[0] + z[0]) / 2, (a[1] + z[1]) / 2, math.dist(a, z)
        side = next((s for s, d in dict(LEFT=x, RIGHT=size[0] - x, TOP=y, BOTTOM=size[1] - y).items() if d < tol), None)
        if kind != "BOX" or side is None:
            notes.append("port %d has a ground of its own inside the box in Sonnet. Here it is a port against the ground plane, at the same edge" % n)
        elif planes.get(side, 0) > 0:                              # results count from the reference plane: the line up to it goes
            l = planes[side]
            x, y = dict(LEFT=(l, y), RIGHT=(size[0] - l, y), TOP=(x, l), BOTTOM=(x, size[1] - l))[side]
            h = w / 2 + 1e-4
            cut.append(dict(LEFT=box(-1, y - h, l, y + h), RIGHT=box(size[0] - l, y - h, size[0] + 1, y + h),
                            TOP=box(x - h, -1, x + h, l), BOTTOM=box(x - h, size[1] - l, x + h, size[1] + 1))[side])
        i = first(q, "Impedance")
        r = [number(i.get(k) or "0", p.names) for k in ("Resistance", "Reactance", "Inductance", "Capacitance")] if i is not None else [50, 0, 0, 0]
        if r != [50, 0, 0, 0]:
            notes.append("port %d has %s ohm in Sonnet. Results here are always in 50 ohm" % (n, i.get("Resistance")))
        at.append((x, size[1] - y, w))
    if cut:
        copper = copper.difference(unary_union(cut))
        notes.append("the lines from the walls to the reference planes are left out: " + ", ".join("%s %.4g mm" % (s.lower(), l) for s, l in planes.items() if l > 0))

    vias, other = [], 0
    ground = [None, low] if low is None else [low]
    for t in deep(p.geo, "ViaTechLayer"):
        l, shapes = first(t, "ViaLevels"), deep(t, "ViaPolygon")
        if not shapes:
            continue
        ends = {None if l.get(k + "Type") in ("BOTTOM", "GND") else int(l.get(k + "Level") or 0) for k in ("From", "To")} if l is not None else set()
        good = top in ends and any(g in ends for g in ground)
        for v in shapes:
            c = [(x * p.mm, y * p.mm) for x, y in points(v)]
            g = shapely.make_valid(Polygon(c)) if len(c) > 2 else None
            if good and g is not None and g.area > 0:
                vias.append((g.centroid.x, size[1] - g.centroid.y, 2 * math.sqrt(g.area / math.pi)))
                if symmetric and abs(g.centroid.y - size[1] / 2) > 1e-6:
                    vias.append((g.centroid.x, g.centroid.y, vias[-1][2]))
                if g.area < 0.6 * g.minimum_rotated_rectangle.area or max(g.bounds[2] - g.bounds[0], g.bounds[3] - g.bounds[1]) > 2 * vias[-1][2]:
                    warnings.append("The via at %.4g, %.4g mm is long or has an odd shape. The board gets a round one of the same area" % vias[-1][:2])
            else:
                other += 1
    vias = list(dict.fromkeys((round(x, 6), round(y, 6), round(d, 6)) for x, y, d in vias))
    if other:
        warnings.append("%d vias are left out: they do not go from the signal level to its ground" % other)
    if deep(p.geo, "EdgeVia"):
        warnings.append("%d edge vias are left out: the edge that they ground is open on the board" % len(deep(p.geo, "EdgeVia")))
    lost = [c.get("Name") or "?" for c in deep(p.geo, "Component")]
    if lost:
        warnings.append("The components %s are left out: the solvers get a gap there" % ", ".join(lost))
    if deep(p.geo, "BrickPolygon"):
        warnings.append("Dielectric bricks are left out")

    t = max((t for _, _, t in metal[top]), key=lambda t: sum(g.area for g, _, q in metal[top] if q is t))
    m, r = first(t, "PlanarMaterialModel"), first(t, "RoughnessModel")
    cu = (p.value(m.get("Thickness"), "The thickness of the metal") if m is not None and m.get("Thickness") else 0) * p.mm
    if cu <= 0:
        cu = 0.018
        notes.append("the metal has no thickness in Sonnet. The board says 0.018 mm")
    c = next((c for c in children(p.geo, "Conductor") if t.get("MaterialName") in (c.get("Name"), c.get("MacroID"))), None)
    s = (c.get("Conductivity") or "") if c is not None else ""
    if s.upper() == "INF":
        warnings.append("The metal is perfect in Sonnet. The solvers calculate with copper, %.3g S/m" % COPPER)
    elif number(s, p.names) and abs(number(s, p.names) / COPPER - 1) > 0.05:
        warnings.append("%s has %.3g S/m, but the solvers calculate with copper, %.3g S/m" % (t.get("MaterialName"), number(s, p.names), COPPER))
    rough = 0.0
    if r is not None and r.get("RoughnessOn") == "TRUE":
        unit = LENGTH.get((first(p.root, "Units", "Roughness").text or "UM").upper(), 1e-3)
        rough = 1e3 * unit * max(number(r.get(k) or "0", p.names) or 0 for k in ("BottomRoughness", "TopRoughness"))
    lid = covers["TOP"].get("MaterialType") if "TOP" in covers else "PERFECT_CONDUCTOR"
    if lid not in ("PERFECT_CONDUCTOR", "MATERIAL"):
        notes.append("the top is open in Sonnet (%s) and has side walls %g x %g mm. The board is open on all sides" % (lid.lower().replace("_", " "), *size))
    up = shapely.transform(copper, lambda c: c * [1, -1] + [0, size[1]]).buffer(1e-5, join_style=2).buffer(-1e-5, join_style=2)
    kept = [g for g in getattr(up, "geoms", [up]) if g.area > 1e-8]
    return dict(name=Path(path).stem, copper=unary_union(kept), ports=at, vias=vias, parts=[], diel=diel, cu=cu, rough=rough, band=band, size=size,
                box=dict(walls=[0, 0, *size], cover=air) if lid in ("PERFECT_CONDUCTOR", "MATERIAL") and air > 0 else None, notes=notes, warnings=warnings)


def text(m):
    """What was found, for people."""
    o = ["%s: %d pieces of copper, %d ports, %d vias, box %.6g x %.6g mm" % (m["name"], len(getattr(m["copper"], "geoms", [m["copper"]])), len(m["ports"]), len(m["vias"]), *m["size"])
         + (", cover %.6g mm" % m["box"]["cover"] if m["box"] else ", open top"),
         "  board: " + " + ".join("%.6g mm of er %g, tan d %g" % l for l in m["diel"]) + ", copper %.3g um, roughness %.3g um" % (1e3 * m["cu"], m["rough"]),
         "  band: %s" % ("%g to %g GHz" % m["band"] if m["band"] else "none in the project")]
    return "\n".join(o + ["  NOTE: %s" % n for n in m["notes"]] + ["  WARNING: %s." % w for w in m["warnings"]])
