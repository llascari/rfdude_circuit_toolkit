"""mom25d: planar method of moments, open (nothing above the board) or in a closed metal box."""
import os

import numpy as np
from shapely import affinity
from shapely.geometry import box
from shapely.ops import unary_union

import design
import part_values


def reach_walls(d):
    """Copper with every port line lengthened to the wall behind it, and for each port the point there and the length."""
    x0, y0, x1, y1 = d.box["walls"]
    if not box(x0, y0, x1, y1).contains(d.copper):
        raise SystemExit("the copper does not fit in the metal box")
    parts, ends = [d.copper], []
    for p in d.ports:
        (dx, dy), w = p["d"], p["w"] / 2
        x, y = (x0 if dx > 0 else x1 if dx < 0 else p["x"]), (y0 if dy > 0 else y1 if dy < 0 else p["y"])
        a, b = (0, w) if dx else (w, 0)
        parts.append(box(min(x, p["x"]) - a, min(y, p["y"]) - b, max(x, p["x"]) + a, max(y, p["y"]) + b))
        ends.append((x, y, abs(x - p["x"]) + abs(y - p["y"])))
    return unary_union(parts).buffer(1e-4, join_style=2).buffer(-1e-4, join_style=2), ends


def room_for_lines(d):
    """Copper without what lies in the way of the port lines of mom25d, which lead 20 to 100 mm away from the board: the ground pads of a connector beside its pin, or a pour behind it,
    shorted the line, and a filter showed -70 dB in its pass band. With a quarter of the board height to both sides. Also the ports where something was cut away."""
    copper, cut = d.copper, []
    for p in d.ports:
        (dx, dy), w, far = p["d"], p["w"] / 2 + d.h / 4, 300.0
        x, y = p["x"] - 0.03 * dx, p["y"] - 0.03 * dy                       # the end of the line itself stays
        a, b = (0, w) if dx else (w, 0)
        way = box(min(x, x - dx * far) - a, min(y, y - dy * far) - b, max(x, x - dx * far) + a, max(y, y - dy * far) + b)
        if copper.intersection(way).area > 1e-3:
            copper, cut = copper.difference(way), cut + [p["name"]]
    return copper, cut


def straight(lay):
    """[(coordinate, outward sign)] of the straight copper edges in x, and in y."""
    from shapely.geometry.polygon import orient
    out, u = ([], []), lay._poly_union()
    for p in map(orient, getattr(u, "geoms", [u])):                         # the copper is at the left of each edge
        for ring in (p.exterior, *p.interiors):
            for (x0, y0), (x1, y1) in zip(ring.coords[:-1], ring.coords[1:]):
                if abs(x1 - x0) < 1e-10 < abs(y1 - y0):
                    out[0].append((x0, 1 if y1 > y0 else -1))
                if abs(y1 - y0) < 1e-10 < abs(x1 - x0):
                    out[1].append((y0, 1 if x1 < x0 else -1))
    return out


def at_ports(lay):
    """The coordinates of the port lines and holes, in the same order for a board and its etched one."""
    x, y = [v for r in lay.rects for v in (r[0], r[2])], [v for r in lay.rects for v in (r[1], r[3])]
    for p in lay.ports:
        (x if p.axis == 0 else y).extend([p.coord(0), p.coord(p.s_gap)])
    return x, y


def moved(lines, edges, ports, new_edges, new_ports, by):
    """The grid lines of the nominal board, moved with its copper by etching. A line whose edges part becomes three, and lines closer than 0.5 um stay one.
    Also the way back: a function from coordinates of the etched board to (those of the nominal one, whether it is between two parted edges)."""
    pairs, have = list(zip(ports, new_ports)), np.array([c for c, _ in new_edges])
    for c, sign in edges:
        for t in (c + sign * by, c):                                        # the end of a port line stays where it is
            k = np.abs(have - t).argmin()
            if abs(have[k] - t) < 2e-8:
                pairs.append((c, float(have[k])))
                break
    groups = []                                                             # [first, last, where they go]: edges as close as that have one line in the nominal board
    for c, t in sorted(pairs):
        if groups and c - groups[-1][0] < 0.5e-6:
            groups[-1][1] = c
            groups[-1][2].add(round(t, 9))
        else:
            groups.append([c, c, {round(t, 9)}])
    x, y, out = [], [], []
    for lo, hi, t in groups:
        x, y, out = x + [lo - 1e-12, hi + 1e-12], y + [min(t), max(t)], out + sorted(t)
    out += [float(np.interp(v, x, y)) for v in lines if not any(lo - 1e-8 < v < hi + 1e-8 for lo, hi, _ in groups)]
    # two lines more where edges part, not one: mom25d cuts its cells into triangles by their number, and one line more would turn those of all cells behind it
    out = sorted(out + [(y[i] + y[i + 1]) / 2 for i in range(0, len(y), 2) if y[i + 1] - y[i] > 1.2e-6])
    parted = [(y[i], y[i + 1]) for i in range(0, len(y), 2) if y[i + 1] - y[i] > 0.5e-6]
    back = lambda v: (np.interp(v, y, x), np.any([(v > lo) & (v < hi) for lo, hi in parted], axis=0) if parted else np.zeros(np.shape(v), bool))
    return [v for i, v in enumerate(out) if not i or v - out[i - 1] > 0.5e-6], back


def etched(d, lay, freqs, quality):
    """The mesh of a board of a study that varies etching: every copper edge is on a grid line, the lines are those of the nominal board, moved with the copper, and a cell stays copper.
    Else the grid moves the edges by more than etching does, and a line or a cell more or less looks like an effect (docs/solver-notes.md)."""
    import copy
    import study
    was, _, _, cells = layout(study.prepared({k: v for k, v in copy.deepcopy(d.model).items() if k != "etch"}), freqs, quality)
    first = was.mesh(**dict(cells, snap=0.5e-6))
    a, b, p, q = straight(was), straight(lay), at_ports(was), at_ports(lay)
    follow = d.model.get("etch") and all(a + b)                             # a board of curves only has no edges to follow
    back_x = back_y = lambda v: (v, np.zeros(np.shape(v), bool))
    if follow:
        (x, back_x), (y, back_y) = (moved(g, a[i], p[i], b[i], q[i], d.model["etch"] / 2000) for i, g in enumerate((first.xg, first.yg)))
        for i in range(max(len(x), len(y))):                                # rectangles without area: grid lines
            u, v = x[min(i, len(x) - 1)], y[min(i, len(y) - 1)]
            lay.add_rect(u, v, u, v)
    real, tiny = lay.contains, 5e-9

    def copper(u, v, layer=None):
        """Is the middle of a cell copper? As in the nominal board, but between two parted edges as it is. At a corner cut at 45 degrees it lies exactly on the edge: then every other cell,
        because rounding would decide it anew for each etch value."""
        (u0, new_u), (v0, new_v) = back_x(u), back_y(v)
        near = sum(was.contains(u0 + i * tiny, v0 + j * tiny, layer).astype(int) for i in (-1, 1) for j in (-1, 1))
        other = (np.searchsorted(first.xg, u0) + np.searchsorted(first.yg, v0)) % 2 == 0
        return np.where(new_u | new_v, real(u, v, layer), (near == 4) | (near > 0) & other)
    lay.contains = copper
    try:
        mesh = lay.mesh(max_cell=1.0, edge_cell=None, snap=0.6e-6) if follow else lay.mesh(**dict(cells, snap=0.5e-6))
    finally:
        del lay.contains
    mesh.cells = dict(first.cells)                                          # the calibration of the ports asks for them
    return mesh


def on_grid(d):
    """Is the copper cut on mom25d's rectangular grid, and not into triangles? The grid draws slanted and round copper as a staircase. Only on request, --mesh grid."""
    like = d.model.get("mesh_of") or {}
    return bool(os.environ.get("RFSOLVE_GRID") or like.get("grid") or like.get("etching"))


def followed(d, lay, cells, freqs, quality):
    """(mesh, word for it) of a case of a study whose copper moves: the triangles of the nominal board, moved with the copper, because new ones change S as much as a small step does.
    Where the copper has become too different it gets its own, and the report names the case."""
    import copy
    import follow
    import study
    nominal = dict(copy.deepcopy({k: v for k, v in d.model.items() if k not in ("etch", "added")}), **copy.deepcopy(d.model["mesh_of"]["nominal"]))
    was, _, _, same = layout(study.prepared(nominal), freqs, quality)
    mesh = follow.moved(triangles(was, same), was, lay)
    if isinstance(mesh, str):
        print("NOTE: this case has its own triangles, and not those of the nominal board moved with the copper: %s" % mesh, flush=True)
        return triangles(lay, cells), "its own triangles"
    return mesh, "triangles"


def triangles(lay, cells):
    """mom25d's triangle mesh. Its finer model of a hole left a triangle without area where a hole was nearly as wide as its track, and the solver then stopped with
    "matrix is singular": such a hole gets the plain model (1 to 8 % off in its inductance, says mom25d, instead of 1 %)."""
    while True:
        mesh = lay.mesh(**cells)
        side = np.linalg.norm(mesh.verts - np.roll(mesh.verts, 1, axis=1), axis=2).max(1)
        bad = mesh.verts[2 * mesh.area < 1e-5 * side ** 2].mean(1)
        if not len(bad):
            return mesh
        near = [v for v in lay.vias if v.wall and np.hypot(*(bad - v.xy).T).min() < 1.5 * v.drill]
        if not near:
            raise SystemExit("mom25d made a triangle without area at x = %.3f, y = %.3f mm. --mesh grid solves the board on its rectangular grid" % tuple(bad[0] * 1e3))
        for v in near:
            v.wall = False


def reach(lay, bounds):
    """mom25d takes grid lines only from copper edges along x and y, and its grid ends at the last one: a stub with a round end was cut off, all of it, without a word.
    Where the copper goes further, a rectangle without area gives the grid its limit."""
    x, y = ([c for c, _ in e] for e in straight(lay))
    x, y = x + [r[i] for r in lay.rects for i in (0, 2)], y + [r[i] for r in lay.rects for i in (1, 3)]
    for u, v, far in (bounds[0], bounds[1], min), (bounds[2], bounds[3], max):
        u0, v0 = far(x), far(y)
        u, v = (t if abs(t - t0) > 2e-6 and far(t, t0) == t else t0 for t, t0 in ((u, u0), (v, v0)))
        if (u, v) != (u0, v0):
            lay.add_rect(u, v, u, v)


FINE_HOLES = 50                    # up to so many, the copper round each hole is resolved: 60 to 140 unknowns more for each


def layout(d, freqs, quality):
    """The board as mom25d wants it: layout, stackup, the way from each port to its wall, and the sizes of the cells."""
    from mom25d import Layout, mm
    from mom25d import Dielectric, Stackup
    layers = [Dielectric(l["t"] * mm, l["er"], l["tand"]) for l in reversed(d.diel)]
    if d.box:
        layers.append(Dielectric(d.box["cover"] * mm, 1.0, 0.0))
    stack = Stackup(layers, {"top": len(d.diel)}, top="pec" if d.box else "air", sigma=5.8e7, t=d.cu_t * mm,
                    roughness=d.rough * 1e-6 if d.rough else None)
    lay = Layout()
    copper, to_wall = d.copper, []
    if d.box:                                          # its ports sit on the walls: lengthen the port lines up to them
        lay.add_box(*(v * mm for v in d.box["walls"]))
        copper, to_wall = reach_walls(d)
    else:
        copper, cut = room_for_lines(d)
        if cut:
            print("NOTE: mom25d puts a long line behind each port. The copper in its way was left out, at %s: ground pads of a connector, or a pour." % ", ".join(cut))
    if (d.model.get("mesh_of") or {}).get("etching"):  # a corner left over in a straight edge gets a grid line at one etch value and none at the next
        copper = copper.simplify(1e-4)
    for p in getattr(copper, "geoms", [copper]):
        lay.add_polygon(affinity.scale(p, mm, mm, origin=(0, 0)))
    like = d.model.get("mesh_of") or {}                # a study: cells of the nominal board in all cases
    grid = on_grid(d)
    wmin, high = like.get("w") or min(p["w"] for p in d.ports), like.get("h") or d.h
    lam = 299.792458 / (freqs[-1] / 1e9) / np.sqrt(like.get("er") or max(l["er"] for l in d.diel))
    q = {"fast": 1.6, "normal": 1.0, "fine": 0.6}[quality] * like.get("cells", 1.0)
    usual = min(lam / 20, max(wmin, high))
    cell = q * usual
    # mom25d fits the waves 4 h or 1.5 w away from both ends, and its gap is w from the end. Smaller cells must not shorten this line: the fit goes wrong at long wavelengths
    h = high if abs(d.h / high - 1) < 0.25 else d.h      # a study of the height: the same line, so the same triangles, in all cases
    feed = lambda w: max(8 * h, 4 * w) + 10 * max(usual, cell)
    # and long waves need a longer line: 0.2 of the longest one, but no more than 100 mm, which is enough at 0.1 GHz (docs/solver-notes.md)
    long = min(0.2 * lam * freqs[-1] / max(freqs[0], 1.0), 100.0)
    curve, pad = (design.curve_width(d.copper), design.curve_width(d.copper, 2.5)) if grid else (None, None)      # triangles follow a curve by themselves
    for w, steps in (curve, 3), (pad, 1):              # a curve is a staircase of cells: a line must stay some cells wide, or it falls apart, and coarse steps give a wide round pad another size
        if w:
            cell = min(cell, q * min(w / steps, max(d.h / 2, w / 20)))
    for p, (x, y, _) in zip(d.ports, to_wall):
        lay.add_box_port(p["name"], (x * mm, y * mm), p["w"] * mm)
    for p in d.ports if not d.box else ():
        length = max(10 * h, 4 * p["w"], feed(p["w"]), long)
        s = "+" if -(p["d"][0] + p["d"][1]) > 0 else "-"
        lay.add_port(p["name"], (p["x"] * mm, p["y"] * mm), s + ("x" if p["d"][0] else "y"), p["w"] * mm, length * mm)
    follow = grid and 0 < len(d.vias) <= 20                     # each hole costs three grid lines in x and in y through the whole board
    if grid and len(d.vias) > 20:
        print("NOTE: with %d holes the grid of mom25d does not follow them: each sits in the nearest cell. Do not trust small moves of a hole here." % len(d.vias))
    if grid:
        reach(lay, affinity.scale(copper, mm, mm, origin=(0, 0)).bounds)
    for v in d.vias:
        lay.add_via(v["x"] * mm, v["y"] * mm, drill=v["drill"] * mm, pad=v.get("diameter", 2 * v["drill"]) * mm, wall=not grid and len(d.vias) <= FINE_HOLES)
        for k in (-0.5, 0, 0.5) if follow else ():                       # its current enters whole cells: grid lines at the hole, from rectangles without area. Without them the hole jumps to the next cell
            x, y = (v["x"] + k * v["drill"]) * mm, (v["y"] + k * v["drill"]) * mm
            lay.add_rect(x, y, x, y)
    for e in part_values.every(d.model):               # a port across each part: `solve` adds the parts afterwards
        a, b = e["pads"]                               # along one axis, as the 3D solvers have it, from pad to pad
        k, mid = ("x", "y").index(e["ny"]), [(a[i] + b[i]) / 2 for i in (0, 1)]
        a, b = ([c[i] if i == k else mid[i] for i in (0, 1)] for c in (a, b))
        lay.add_gap_port(e["ref"], [v * mm for v in a], [v * mm for v in b], abs(e["stop"][1 - k] - e["start"][1 - k]) * mm)
    edge = q * min(0.12 * wmin, 0.3 * high)
    if not grid:
        return lay, stack, to_wall, dict(max_cell=cell * mm, edge_cell=edge * mm, kind="tri")
    # left alone, mom25d moves an edge of the copper to a grid line closer than a quarter cell. Here every edge gets its own, if none is within 2 um
    return lay, stack, to_wall, dict(max_cell=cell * mm, edge_cell=edge * mm, snap=2e-6)


LARGE, MOST = 30000, 100000        # unknowns. On 2027-01-01 every circuit here had fewer than 50,000 with triangles, at each quality


def sized(n, cell, grid=False):
    """Says how large the job is before it begins: a large one says nothing for minutes, and takes all memory. Above MOST it is not begun, unless --large asks for it."""
    print("mesh: %s unknowns, cells up to %.3g mm" % (format(n, ","), cell), flush=True)
    if n > MOST and not os.environ.get("RFSOLVE_LARGE"):
        raise SystemExit("too large for a quick solve: %s unknowns; %s is the limit. %s--quality fast needs fewer, and so does a band that starts higher. "
                         "--large solves it all the same: many minutes to hours, and tens of GB" % (format(n, ","), format(MOST, ","),
                            "On the grid, cells of %.3g mm come from the thinnest slanted or curved copper, and go over the whole board; triangles (without --mesh grid) need far fewer. " % cell if grid else ""))
    if n > LARGE:
        print("NOTE: this is a large one. It can take many minutes, and the first frequency comes late", flush=True)


METHOD = 2                         # goes up when our own input for mom25d changes its results: a copper that was kept is solved again. 2: triangles, 2027-01-01


def solve(d, freqs, out, quality):
    """S at the ports of the board. A board with parts is solved as copper with a port across each part, which is kept in the folder above `out`; the parts are added afterwards."""
    parts = part_values.every(d.model)
    if not parts:
        return copper(d, freqs, quality)
    part_values.covers(d.model, freqs)                 # before the long work
    import versions
    folder, key = out and out.parent, part_values.key(d, freqs, quality, versions.of("mom25d"), [METHOD, "grid" if on_grid(d) else "triangles"])
    found = part_values.kept(folder, key) if folder else None
    if found:
        s, info = found
        print("the copper was solved before with the same settings: only the parts are added", flush=True)
    else:
        s, info = copper(d, freqs, quality)
        if folder:
            part_values.keep(folder, key, freqs, s, info, [p["name"] for p in d.ports] + [e["ref"] for e in parts])
    return part_values.join(s, [part_values.reflection(e, freqs) for e in parts]), dict(info, copper_kept=bool(found))


def copper(d, freqs, quality):
    """S in 50 ohm at the ports of the board, and after them at the ports across the parts."""
    from mom25d import Solver
    lay, stack, to_wall, cells = layout(d, freqs, quality)
    grid = on_grid(d)
    like, word = d.model.get("mesh_of") or {}, "grid" if grid else "triangles"
    if like.get("nominal") and not grid:
        mesh, word = followed(d, lay, cells, freqs, quality)
    else:
        mesh = etched(d, lay, freqs, quality) if like.get("etching") else lay.mesh(**cells) if grid else triangles(lay, cells)
    sized(int(mesh.n_basis), cells["max_cell"] * 1e3, grid)
    about = {"mesh": word, "unknowns": int(mesh.n_basis)}
    res = Solver(mesh, stack, verbose=True).sweep(freqs, adaptive=True)          # its lines are the log that somebody can follow
    s50 = np.array(res.renormalize(50))
    if d.box:                                          # back from the walls to the pads
        ee, z0 = design.er_eff_z0(min(p["w"] for p in d.ports), d.h, design.er_mix(d))
        turn = np.exp(2j * np.pi * np.outer(freqs, [t[2] for t in to_wall] + [0.0] * (s50.shape[1] - len(to_wall))) * np.sqrt(ee) / 299.792458e9)
        return s50 * turn[:, :, None] * turn[:, None, :], dict(about, to_wall_mm=[round(t[2], 3) for t in to_wall])
    z = np.real(np.asarray(res.z0_line))
    e = np.real(np.asarray(res.eeff))
    return np.asarray(s50), dict(about, z0=float(z[len(z) // 2].flat[0]), eeff=float(e[len(e) // 2].flat[0]))
