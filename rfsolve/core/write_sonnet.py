"""A prepared board -> Sonnet project (.sonx, the XML format since version 19.5). Sonnet itself is not needed.

R, L and C become Sonnet's own components (https://www.sonnetsoftware.com/support/doc_19.54/Topics/Components/Components.htm): em solves the copper with calibrated ports
at the pads, and joins the part by circuit theory. A part that is only an R, L or C is an Ideal Component. One with the inductance and loss of its package, or with the file of a
maker, is a Data File Component: a Touchstone file beside the project, so any model can stand there.
The words in the file were found with em 19.54 on 2027-01-02. It takes an unknown word with a warning, or with none, and solves something else: see `solve_sonnet`.

The schema is public: https://www.sonnetsoftware.com/schema/project/sonnet_project_file-1.0.xsd. The settings are those of a careful user: cells
that follow the copper, edge mesh, ABS frequency sweep, ground and metal lid of real copper and never lossless, results moved to the port pads.
"""
import math
import re
import time
from html import escape

import numpy as np
from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union

import design
from formats.geometry import solid


def grid(values, lo, hi, fixed=None, near=0.002):
    """Cell size between lo and hi that puts all coordinates on the grid, the largest of those within `near`, mm. fixed: a length of whole cells, the box."""
    v = np.asarray(values)
    sizes = [fixed / n for n in range(int(np.ceil(fixed / hi)), int(fixed / lo) + 1)] if fixed else np.linspace(hi, lo, 1500)
    worst = [np.abs(v / c - np.round(v / c)).max() * c for c in sizes]
    return max(c for c, e in zip(sizes, worst) if e < max(near, 1.15 * min(worst)))


IDEAL = {"R": ("RES", "OH", 1), "L": ("IND", "NH", 1e9), "C": ("CAP", "PF", 1e12)}

OURS = "! A part between two ports, for the Sonnet project beside it. Written by rfsolve\n"


def series(e, freqs):
    """A part between two ports of 50 ohm, as Touchstone text. From its reflection at one port, which mom25d uses: every solver gets the same part."""
    import part_values
    g = part_values.reflection(e, freqs)
    a, b = (1 + g) / (3 - g), 2 * (1 - g) / (3 - g)
    return OURS + "# GHz S RI R 50\n" + "".join("%.9g %s\n" % (f / 1e9, " ".join("%.10g %.10g" % (x.real, x.imag) for x in (p, q, q, p))) for f, p, q in zip(freqs, a, b))


def component(e, n, metal, cell, band, at, name):
    """(a part as a component of Sonnet, {file: its text}). metal: the copper on the cells, seen from the corner of the box like the pads of e; at: a point as the file wants it."""
    k = "xy".index(e["ny"])
    a, b = sorted(p[k] for p in e["pads"])
    mid = (e["pads"][0][1 - k] + e["pads"][1][1 - k]) / 2
    point = lambda u: (u, mid) if k == 0 else (mid, u)
    gaps = [g for g in getattr(LineString([point(a), point(b)]).difference(metal), "geoms", [LineString([point(a), point(b)]).difference(metal)]) if g.length > 1e-6]
    if len(gaps) != 1 or min(abs(c[k] - v) for c in gaps[0].coords for v in (a, b)) < 1e-6:
        raise SystemExit("%s: Sonnet needs copper under both pads and one gap between them. Here %s" % (e["ref"], "the pads are joined" if not gaps else "there is none under a pad, or more than one gap"))
    ends = sorted(c[k] for c in gaps[0].coords)
    wide = max(1, round(abs(e["stop"][1 - k] - e["start"][1 - k]) / cell[1 - k])) * cell[1 - k]
    has, files = {}, {}
    if not e.get("file") and not e.get("open"):
        import solverenv                                     # of RFsim, not in the small installation
        has = solverenv.components(e, True)
    if len(has) == 1 and all(has.values()):
        kind, unit, scale = IDEAL[next(iter(has))]
        head, inside = 'Type="%s" Name="%s" Id="%d" Units="%s"' % (kind, escape(e["ref"]), n, unit), "<Value>%.9g</Value>" % (next(iter(has.values())) * scale)
    else:
        file = "%s_%s.s2p" % (name, re.sub(r"[^\w.-]", "_", e["ref"]))
        files[file] = series(e, np.linspace(band[0] * 1e9, band[1] * 1e9, 1001))
        head, inside = 'Type="DATAFILE" Name="%s" Id="%d"' % (escape(e["ref"]), n), "<File>%s</File>" % escape(file)
    # its ground floats: a part in series has none
    corner = [at(*((u, mid + s * wide / 2) if k == 0 else (mid + s * wide / 2, u))) for u, s in zip(ends, (-1, 1))]
    sides = ("LEFT", "RIGHT") if k == 0 else ("BOTTOM", "TOP")
    pins = "".join('<Pin Type="STANDARD" Number="%d" PortNum="%%d" LevelNum="0" Orientation="%s"><TerminalWidth Type="CUST" Width="%.6g"/><Center>%s</Center></Pin>' % (i, side, 1000 * wide, at(*point(u)))
                   for i, (side, u) in enumerate(zip(sides, ends), 1))
    return ('<Component %s>%s<LabelPos>%s</LabelPos><SymbolBox>%s %s</SymbolBox><ShowPhysical On="FALSE"/><GndRef>FLOAT</GndRef>%s</Component>\n' % (head, inside, corner[0], *corner, pins), files)


def text(d, band, points=201, cells=8, margin=None, air=None, smooth=False, thick=False, name="board", like=()):
    """(the project as text, facts about it). d: a design from `design.load`; band: (start, stop) in GHz.
    like: other states of the same board, the nominal one first. All get the same cells and walls, on which the copper of all of them fits as well as it can.
    The facts hold `files`, {name: text}: what belongs beside the project, for the parts of the board. Their names begin with `name`."""
    one = like[0] if like else d
    w = design.narrow(one)
    x0, y0, x1, y1 = one.bounds
    if d.box:
        (wx0, wy0, wx1, wy1), air = d.box["walls"], d.box["cover"]
    else:
        m = margin or max(8 * one.h, 5.0)
        wx0, wy0, wx1, wy1, air = x0 - m, y0 - m, x1 + m, y1 + m, air or 20 * one.h
    shapes = design.polygons(d.copper)
    P = np.array([c for g in shapes for r in [g.exterior, *g.interiors] for c in r.coords])
    # of several states only the straight edges count: x of the upright ones, y of the level ones. A corner of a taper cannot fit in all of them
    every = [np.array([a[k] for o in like for g in design.polygons(o.copper) for r in (g.exterior, *g.interiors) for a, b in zip(r.coords, r.coords[1:]) if abs(a[k] - b[k]) < 1e-6]) for k in (0, 1)] if like else [P[:, 0], P[:, 1]]
    dx, dy = (grid(np.unique(np.round(every[k] - (lo if d.box else p0), 4)), 0.6 * w / cells, w / cells, hi - lo if d.box else None, 0.0002 if like else 0.002)
              for k, (lo, hi, p0) in enumerate(((wx0, wx1, x0), (wy0, wy1, y0))))
    if not d.box:                                                   # whole cells between copper and walls
        up = lambda v, c: c * math.ceil(v / c - 1e-9)
        wx0, wy0 = x0 - up(m, dx), y0 - up(m, dy)
        wx1, wy1 = wx0 + up(x1 + m - wx0, dx), wy0 + up(y1 + m - wy0, dy)
    nx, ny = round((wx1 - wx0) / dx), round((wy1 - wy0) / dy)
    X, Y = nx * dx, ny * dy
    snap = lambda x, y: (round((x - wx0) / dx) * dx, round((y - wy0) / dy) * dy)
    moved = max(math.hypot(snap(x, y)[0] - (x - wx0), snap(x, y)[1] - (y - wy0)) for x, y in P)
    off = max(np.abs((v - w0) / c - np.round((v - w0) / c)).max() * c for v, w0, c in zip(every, (wx0, wy0), (dx, dy)))
    metal = [Polygon([snap(*c) for c in g.exterior.coords], [[snap(*c) for c in r.coords] for r in g.interiors]).buffer(0) for g in shapes]
    ports, feeds, sides = [], [], {}
    for p in d.ports:                                               # lines from the ports to the walls, taken out again by the reference planes
        (ux, uy), h, (qx, qy) = p["d"], p["w"] / 2, snap(p["x"], p["y"])
        side = {(1, 0): "LEFT", (-1, 0): "RIGHT", (0, 1): "BOTTOM", (0, -1): "TOP"}[(ux, uy)]
        if ux:
            wall, lo, hi = 0 if ux > 0 else X, *(round((p["y"] - wy0 + s * h) / dy) * dy for s in (-1, 1))
            feeds.append(box(min(wall, qx), lo, max(wall, qx), hi))
            ports.append(((wall, lo), (wall, hi)))
            length = abs(qx - wall)
        else:
            wall, lo, hi = 0 if uy > 0 else Y, *(round((p["x"] - wx0 + s * h) / dx) * dx for s in (-1, 1))
            feeds.append(box(lo, min(wall, qy), hi, max(wall, qy)))
            ports.append(((lo, wall), (hi, wall)))
            length = abs(qy - wall)
        if abs(sides.get(side, length) - length) > 1e-6:
            raise SystemExit("Two ports on the %s side end at different distances from the wall. Sonnet has one reference plane for each side." % side.lower())
        sides[side] = length
    short = {k: l for k, l in sides.items() if l < d.h / 4}         # em refuses a reference plane close to the wall; results then count from the wall
    line = unary_union(metal)
    for n, f in enumerate(feeds, 1):
        if f.area > 0 and f.intersection(line).area > 0.1 * f.area + 4 * dx * dy:
            raise SystemExit("The line from port %d to the wall of the box would run over other copper. Sonnet needs a port that looks to the outside." % n)
    metal = unary_union(metal + [f for f in feeds if f.area > 0])
    metal = [q for g in getattr(metal, "geoms", [metal]) for q in solid(g, dx)]
    um = lambda v: "%.6g" % round(1000 * v, 3)
    at = lambda x, y: "(%s,%s)" % (um(x), um(Y - y))                 # in the file y points down
    out, placed = [], set()
    for i, g in enumerate(metal, 1):
        c, inside = [(round(x, 6), round(y, 6)) for x, y in g.simplify(1e-6).exterior.coords[:-1]], []
        for n, (a, b) in enumerate(ports, 1):
            for k in range(len(c)):
                if n not in placed and max(min(math.dist(c[k], a) + math.dist(c[(k + 1) % len(c)], b), math.dist(c[k], b) + math.dist(c[(k + 1) % len(c)], a)), 0) < 1e-4:
                    placed.add(n)
                    inside.append('<Port MacroID="port%d" Number="%d" Vertex="%d"><Type Type="BOX"/><Impedance Resistance="50" Reactance="0" Inductance="0" '
                                  'Capacitance="0"/><Center>%s</Center></Port>' % (n, n, k, at((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)))
        out.append('<PlanarPolygon MacroID="polygon%d" Id="%d"><Points>%s</Points>%s</PlanarPolygon>' % (
            i, i, " ".join(at(*q) for q in c), "<Objects>%s</Objects>" % "".join(inside) if inside else ""))
    if d.parts and any("pads" not in e for e in d.model["lumped_elements"]):
        raise SystemExit("The board has parts (%s). In a conversion only copper goes to Sonnet: leave them out, or use `rfsolve to-sonnet` on the KiCad board, which takes them." % ", ".join(d.parts))
    parts, beside = [], {}
    for n, e in enumerate(d.model.get("lumped_elements", []), 1):
        here = dict(e, pads=[(x - wx0, y - wy0) for x, y in e["pads"]])
        one, files = component(here, n, unary_union(metal), (dx, dy), band, at, name)
        parts.append(one % (len(ports) + 2 * n - 1, len(ports) + 2 * n))
        beside.update(files)
    if len(placed) != len(ports):
        raise SystemExit("Port %s found no edge of its own width at the wall." % ", ".join(str(n) for n in range(1, len(ports) + 1) if n not in placed))
    r8 = math.sqrt(math.pi / (8 * math.sin(math.pi / 4))) # corner of an octagon with the area of the round hole, for a drill of 2
    via = lambda v, i: '<ViaPolygon MacroID="via%d" Id="%d"><Points>%s</Points></ViaPolygon>' % (i, len(out) + i, " ".join(
        at(v["x"] - wx0 + v["drill"] * r8 / math.sqrt(2) * math.cos(a), v["y"] - wy0 + v["drill"] * r8 / math.sqrt(2) * math.sin(a)) for a in np.arange(8) * math.pi / 4 + math.pi / 8))
    vias = "" if not d.vias else ('<ViaTechLayer MacroID="vias" Name="Via" MaterialName="Copper"><ColorPattern Color="#808080" Pattern="ltgrey"/>'
                                  '<ViaMaterialModel ModelType="VOLUME" Solid="FALSE" Thickness="%s"/><ViaMeshing AutoHeight="FALSE" EnableMesh="TRUE" FillType="RING" HasPads="FALSE"/>'
                                  '<GLGMeshing GLG="FALSE"/><ViaLevels FromLevel="0" FromType="LEVEL" ToType="BOTTOM"/><Objects>%s</Objects></ViaTechLayer>\n'
                                  % (um(0.025), "".join(via(v, i) for i, v in enumerate(d.vias, 1))))
    mat = lambda i, name, er, t: ('<Dielectric MacroID="%s" Name="%s" LossType="CONDUCTIVITY" Anisotropic="FALSE"><FrequencyModel ModelType="None" RefFreq="0.0" ValidRef="FALSE"/>'
                                  '<Conductivity Value="0.0"/><Eps Value="%g"/><Tan Value="%g"/><MuRel Value="1.0"/><MagLossTan Value="0.0"/></Dielectric>\n' % (i, name, er, t))
    rough = d.rough if d.rough and not smooth else 0
    foil = 'MaterialName="Copper" MaterialType="MATERIAL" Roughness="%g" Thickness="%s"'
    lid = foil % (0, um(d.cu_t)) if d.box else 'MaterialType="FREE_SPACE" Roughness="0.0" Thickness="0.0"'
    model = ('<PlanarMaterialModel ModelType="THICK_METAL" NumSheets="2" SheetsMode="AUTO_PLACEMENT" ThickDirection="UP" Thickness="%s"/>' if thick else
             '<PlanarMaterialModel CurrentRatio="0.5" ModelType="THIN_METAL" Thickness="%s"/>') % um(d.cu_t)
    s = "".join([
        '<?xml version="1.0" encoding="UTF-8"?>\n<SonnetProject Version="21" Type="GEO" xmlns="https://www.sonnetsoftware.com/schema/project">\n<GlobalTemperature Tnom="25"/>\n',
        '<Header><Created Program="rfsolve" Version="1"><Date>%s</Date></Created></Header>\n' % time.strftime("%m/%d/%Y %H:%M:%S"),
        '<Units><Angle>DEG</Angle><Capacitance>PF</Capacitance><Conductance>/OH</Conductance><Conductivity>SM</Conductivity><Frequency>GHZ</Frequency><Inductance>NH</Inductance>'
        '<Length>UM</Length><Roughness>UM</Roughness><Resistance>OH</Resistance><Resistivity>OHCM</Resistivity><SheetRes>OHSQ</SheetRes></Units>\n',
        '<Control><SweepType>VARSWP</SweepType><DeEmbed On="TRUE"/><Precision>DOUBLE</Precision><SpeedControl>MAX_ACCURACY</SpeedControl>'
        '<ABSCacheLevel>STOP_RESTART</ABSCacheLevel><QAccuracy On="TRUE"/></Control>\n<Geometry YDirection="Negative">\n',
        mat("Air", "Air", 1, 0), *[mat("diel%d" % i, "Board%d" % i, l["er"], l["tand"]) for i, l in enumerate(d.diel)],
        '<Conductor MacroID="PerfectConductor" Name="Perfect Conductor" Conductivity="INF" LossType="CONDUCTIVITY"/>\n'
        '<Conductor MacroID="copper" Name="Copper" Conductivity="5.8e7" LossType="CONDUCTIVITY"/>\n<Box>',
        '<BoxCover MacroID="top_cover" Type="TOP" %s/><BoxCover MacroID="bot_cover" Type="BOTTOM" %s/>' % (lid, foil % (rough, um(d.cu_t))),
        '<Size X="%s" Y="%s" Z="%s"/><NumCells X="%d" Y="%d"/><LocalOrigin X="0" Y="%s"/><Symmetry On="FALSE"/>' % (um(X), um(Y), um(air + d.h), nx, ny, um(Y)),
        *['<RefPlane Type="FIXED" Side="%s" RefLength="%s"/>' % (k, um(l)) for k, l in sides.items() if k not in short], '</Box>\n',
        '<Level MacroID="lev0" MaterialName="Air" Number="0"><DielectricMaterialModel Thickness="%s"/><Objects><PlanarTechLayer MacroID="tl" Name="Copper" MaterialName="Copper"><ColorPattern Color="#c07030" Pattern="ltgrey"/>' % um(air),
        model, '<RoughnessModel BottomRoughness="%g" RoughnessOn="TRUE" TopRoughness="0"/>' % rough if rough else '<RoughnessModel RoughnessOn="FALSE"/>',
        '<PlanarMeshing EnableMesh="TRUE" FillType="RECTANGULAR"/><SubsectionMeshing XMin="1" XMax="100" YMin="1" YMax="100" EdgeMeshed="TRUE" DiagonalEdges="FALSE" '
        'AnisotropicType="X_AND_Y"/><GLGMeshing GLG="FALSE"/><Objects>\n', "\n".join(out), '</Objects></PlanarTechLayer>', *parts, '</Objects></Level>\n',
        *['<Level MacroID="lev%d" MaterialName="Board%d" Number="%d"><DielectricMaterialModel Thickness="%s"/></Level>\n' % (i + 1, i, i + 1, um(l["t"])) for i, l in enumerate(d.diel)],
        vias, '</Geometry>\n<Sweeps SweepVariables="FALSE"><Set MacroID="s" On="TRUE"><Frequencies><Sweep MacroID="fs" Type="SWEEP" On="TRUE" Adaptive="TRUE" '
        'Start="%.9g" Stop="%.9g" Step="%.9g"/></Frequencies></Set></Sweeps>\n' % (*band, (band[1] - band[0]) / (points - 1)),
        '<OutputFiles Folder="."><Files><File MacroID="o" Type="TOUCH" Name="$BASENAME.s%dp" UseInterpolatedData="TRUE" IncludeComments="FALSE" Precision="15" '
        'Parameter="S" Format="RI"><Terminations Type="STD" Single="TRUE"><Port Rp="50" Xp="0" Lp="0" Cp="0"/></Terminations></File></Files></OutputFiles>\n'
        '</SonnetProject>\n' % len(d.ports)])
    return s, dict(cell=(dx, dy), cells=(nx, ny), moved=moved, off=off, box=(X, Y), cover=air, open=not d.box, planes=sides, short={k: l for k, l in short.items() if l > 1e-6}, across=w / max(dx, dy), files=beside)
