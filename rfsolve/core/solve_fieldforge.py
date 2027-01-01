"""Fieldforge: shielded planar method of moments. The board lies in a metal box: that of circuit.toml with --box, else a
large one with its cover 10 board heights up. A large box resonates at high frequencies, where only a real box makes sense.

Its ports are vertical, at the reference plane, and add a small discontinuity. Two straight lines (L and 2 L) solved
in a box of the same height measure that discontinuity, and it is then taken out of the result.
"""
from pathlib import Path

import numpy as np
from shapely.geometry import box as rect

import design

MOST = 9000                # cells of copper for --quality fine, about 14 GB: 4700 cells had 8800 unknowns and took 3.8 GB, and it grows with the square


def _geometry(copper, ports, bounds, d, vias=()):
    from pyff.model import (BoardGeometry, CopperLayerGeometry, LayerRole, Polygon, PortSpec, Stackup, StackupLayer, Via)
    nm = lambda v: int(round(v * 1e6))
    pt = lambda ring: tuple((nm(x), nm(-y)) for x, y in list(ring.coords)[:-1])
    poly = lambda p: Polygon(pt(p.exterior), tuple(pt(i) for i in p.interiors))
    air = d.box["cover"] if d.box else max(10 * d.h, 5.0)
    cu = lambda n, k: StackupLayer(n, LayerRole.COPPER, 35000, kicad_layer=k)
    layers = [cu("Cover", 3), StackupLayer("air", LayerRole.DIELECTRIC_CORE, nm(air), epsilon_r=1.0, loss_tangent=0.0),
              cu("Lines", 4)]
    layers += [StackupLayer("d%d" % i, LayerRole.DIELECTRIC_CORE, nm(l["t"]), epsilon_r=l["er"], loss_tangent=l["tand"])
               for i, l in enumerate(d.diel)]
    layers.append(cu("Ground", 34))
    b = rect(*bounds)
    side = {(1, 0): "+x", (-1, 0): "-x", (0, 1): "-y", (0, -1): "+y"}
    return BoardGeometry(
        source="rfsolve", stackup=Stackup(tuple(layers)),
        copper=(CopperLayerGeometry("Cover", (poly(b),), "GND"), CopperLayerGeometry("Lines", tuple(map(poly, copper)), "SIG"),
                CopperLayerGeometry("Ground", (poly(b),), "GND")),
        vias=tuple(Via(nm(v["x"]), nm(-v["y"]), nm(v["drill"]), nm(v.get("diameter", 2 * v["drill"])), "Lines", "Ground", "SIG")
                   for v in vias),
        ports=tuple(PortSpec(p["name"], nm(p["x"]), nm(-p["y"]), "Lines", "SIG", direction=side[p["d"]], width_nm=nm(p["w"]),
                             ref_layer="Ground", site_kind="trace_end") for p in ports),
        nets=("SIG",), outline=poly(b))


def _run(g, out, name, freqs, dx, tand, points):
    from pyff.run_request import RunRequest, run
    r = run(RunRequest(backend="mom", nets=("SIG",), f_min_hz=float(freqs[0]), f_max_hz=float(freqs[-1]), name=name,
                       out_dir=Path(out), margin_mm=None, points=points,
                       options={"dx_mm": dx, "loss": "5.8e7:%g" % tand, "grid": len(freqs), "dense_cap": 60000, "force": True}), g)
    return r


def drawn(d, dx, m):
    """Relative error of the area of the narrow lines when they are drawn in whole cells, as Fieldforge does it: a cell is
    copper if its centre is. In the middle of an odd number of cells, a line can only be 1, 3, 5 ... cells wide."""
    import shapely
    wide = d.copper.buffer(-0.6 * design.narrow(d), join_style=2).buffer(0.6 * design.narrow(d), join_style=2)
    x0, y0, x1, y1 = d.bounds
    X, Y = np.meshgrid(np.arange(x0 - m + dx / 2, x1 + m, dx), np.arange(y0 - m + dx / 2, y1 + m, dx))
    error = total = 0.0
    for p in getattr(d.copper.difference(wide), "geoms", [d.copper.difference(wide)]):
        if p.area < 0.02 * d.copper.area:
            continue
        a, b, c, e = p.bounds                                      # one line, with the cells beside it that become copper
        near = (X > a) & (X < c) & (Y > b - dx) & (Y < e + dx) if c - a > e - b else \
            (Y > b) & (Y < e) & (X > a - dx) & (X < c + dx)
        if not near.any():
            continue
        got = np.count_nonzero(shapely.contains_xy(d.copper, X[near], Y[near])) * dx * dx
        seen = rect(X[near].min() - dx / 2, Y[near].min() - dx / 2, X[near].max() + dx / 2, Y[near].max() + dx / 2)
        error, total = error + abs(got - d.copper.intersection(seen).area), total + p.area     # with what joins the line there
    return error / total if total else 0.0


def cells(d, w, across, least=2, most=np.inf):
    """Cells across the port line, so that the narrow lines are at least `across` cells wide and drawn with nearly their width.
    None if every such grid has more than `most` cells of copper."""
    first = max(least, int(np.ceil(w / design.narrow(d) * across - 1e-6)))
    tried = []
    for n in range(first, first + 8):
        dx = w / n
        if d.copper.area / dx ** 2 > most:
            break
        tried.append((drawn(d, dx, dx * np.ceil(max(6 * d.h, 4.0) / dx)), n))
    for limit in (0.005, 0.04):                        # a grid that draws them exactly is worth its extra cells
        for wrong, n in tried:
            if wrong < limit:
                return n, wrong
    if not tried:
        return None
    wrong, n = min(tried)
    return n, wrong


def grid(d, w, quality):
    """(cells across the port line, error in the width of the narrow lines, why it is no finer than `normal` or "")."""
    n, wrong = cells(d, w, {"fast": 1.5, "normal": 2, "fine": 2}[quality])
    if quality != "fine":
        return n, wrong, ""
    finer = cells(d, w, 3, int(np.ceil(1.5 * n)), MOST)        # the search for exact lines often ends at the grid of `normal`
    if finer:
        return *finer, ""
    return n, wrong, "--quality fine has the same mesh as normal here: a finer one needs more than %d cells of copper, too many for the memory" % MOST


def solve(d, freqs, out, quality):
    if d.vias:
        raise SystemExit("vias are not connected to this solver yet")
    w = min(p["w"] for p in d.ports)
    if max(p["w"] for p in d.ports) > 1.02 * w:
        raise SystemExit("skipped: its ports must all have the same width here")
    n, wrong, same = grid(d, w, quality)
    dx = w / n
    tand = max(l["tand"] for l in d.diel)
    x0, y0, x1, y1 = d.bounds
    m = dx * np.ceil(max(6 * d.h, 4.0) / dx)          # whole cells, so that copper edges fall on cell edges
    x1, y1 = x0 + dx * np.ceil((x1 - x0) / dx - 1e-6), y0 + dx * np.ceil((y1 - y0) / dx - 1e-6)
    ports = d.ports
    walls, off = (x0 - m, y0 - m, x1 + m, y1 + m), 0.0
    if d.box:
        whole = lambda v: dx * np.round(v / dx)
        a = d.box["walls"]
        walls = (x0 - whole(x0 - a[0]), y0 - whole(y0 - a[1]), x1 + whole(a[2] - x1), y1 + whole(a[3] - y1))
        off = max(abs(p - q) for p, q in zip(walls, a))
        if design.shorted_port(d, walls, dx):
            raise SystemExit("skipped: on the grid of Fieldforge %s. Use mom25d, or a finer --quality" % design.shorted_port(d, walls, dx))
        m = whole(max(0.5 * (min(a[2] - a[0], a[3] - a[1]) - w), 2 * dx))    # calibrate in a channel of the same width
    r = _run(_geometry(getattr(d.copper, "geoms", [d.copper]), ports, walls, d), out, "board", freqs, dx, tand, 24)
    # the two calibration lines
    L = dx * np.ceil(max(8 * d.h, 5 * w, 8.0) / dx)
    cal = []
    for k in (1, 2):
        line = rect(0, -w / 2, k * L, w / 2)
        pp = [dict(name="P1", x=0.0, y=0.0, d=(1, 0), w=w), dict(name="P2", x=k * L, y=0.0, d=(-1, 0), w=w)]
        cal.append(_run(_geometry([line], pp, (-m, -m - w / 2, k * L + m, m + w / 2), d), out, "line%d" % k, freqs, dx, tand, 12))
    f = np.asarray(r.freq_hz)
    q, resid = calibrate([(np.asarray(c.freq_hz), np.asarray(c.s)) for c in cal], L, d)
    w_ = 2 * np.pi * f
    s = np.asarray(r.s, complex)
    n_, every = len(ports), np.eye(s.shape[1])
    one = np.eye(n_)
    out_s = np.empty((len(f), n_, n_), complex)
    for i in range(len(f)):
        # A board with one port gets a second one from Fieldforge, at the far end. Left open it carries no current: drop its row.
        z = 50 * np.linalg.solve(every - s[i], every + s[i])[:n_, :n_] - 1j * w_[i] * q["L"] * one
        y = 50 * (np.linalg.inv(z) - 1j * w_[i] * q["C"] * one)
        out_s[i] = np.linalg.solve(one + y, one - y)
    info = {"unknowns": r.report.get("n_dofs"), "band_mode": r.report.get("band_mode"), "z0": q["z0"], "eeff": q["e0"],
            "port_nH": q["L"] * 1e9, "port_pF": q["C"] * 1e12, "calibration_rms": resid,
            "solver_warnings": [w for w in r.warnings][:4]}
    info["cells_across_port"] = n
    if same:
        info["solver_warnings"].insert(0, same)
    if wrong > 0.04:
        info["solver_warnings"].insert(0, "the grid draws the narrow lines with %.0f %% error in width" % (100 * wrong))
    if off > 0.02:
        info["solver_warnings"].insert(0, "a wall of the box is moved by %.3f mm to fit the grid" % off)
    if resid > 0.03:
        info["solver_warnings"].insert(0, "the port calibration fits badly (rms %.3f): do not trust the phase" % resid)
    return f, out_s, info


def calibrate(lines, L, d):
    """One port model (series L, shunt C) and one line (Z0, eps_eff with dispersion, loss) for both calibration lines."""
    from scipy.optimize import least_squares
    from design import er_eff_z0, er_mix
    top = max(f[-1] for f, _ in lines)

    def line(q, length, x, w):
        beta = w * np.sqrt(q[3] + q[4] * x ** 2) / 299792458.0
        return (q[5] * np.sqrt(x) + q[6] * x + 1j * beta) * length * 1e-3

    def model(q, length, f):
        x, w = f / top, 2 * np.pi * f
        zs, y = 1j * w * q[0] * 1e-9, 1j * w * q[1] * 1e-12
        g = line(q, length, x, w)
        ch, sh = np.cosh(g), np.sinh(g)
        a, b, c, dd = ch, q[2] * sh, sh / q[2], ch
        a, c = a + b * y, c + dd * y                    # shunt C at the far end, then at the near end
        c, dd = c + a * y, dd + b * y
        b, dd = b + a * zs, dd + c * zs                 # series L outside
        a, b = a + c * zs, b + dd * zs
        den = a + b / 50 + c * 50 + dd
        return (a + b / 50 - c * 50 - dd) / den, 2 / den

    def error(q):
        e = []
        for k, (f, s) in enumerate(lines):
            s11, s21 = model(q, (k + 1) * L, f)
            e += [s11 - s[:, 0, 0], s21 - s[:, 1, 0]]
        e = np.concatenate(e)
        return np.concatenate([e.real, e.imag])

    ee, z0 = er_eff_z0(d.ports[0]["w"], d.h, er_mix(d))
    best = least_squares(error, [0.2, 0.02, z0, ee, 0.0, 0.1, 0.1], x_scale=[0.1, 0.02, 5, 0.1, 0.1, 0.3, 0.3], loss="soft_l1", f_scale=0.02)
    q = best.x
    return dict(L=q[0] * 1e-9, C=q[1] * 1e-12, z0=float(q[2]), e0=float(q[3])), float(np.sqrt(np.mean(error(q) ** 2) * 2))
