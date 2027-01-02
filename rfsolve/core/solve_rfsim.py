"""openEMS and EMerge, through the runners of RFsim. This part prepares their model and refers the result to the pads."""
import json
import os
import re
import subprocess
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import LineString, box
from shapely.ops import unary_union

import design


def _fractured(p):
    """A polygon with holes as one outline with slits, as KiCad and RFsim write it."""
    ring = [list(c) for c in list(p.exterior.coords)[:-1]]
    for hole in p.interiors:
        h = [list(c) for c in list(hole.coords)[:-1]]
        i, j = min(((i, j) for i in range(len(ring)) for j in range(len(h))),
                   key=lambda ij: (ring[ij[0]][0] - h[ij[1]][0]) ** 2 + (ring[ij[0]][1] - h[ij[1]][1]) ** 2)
        ring = ring[:i + 1] + h[j:] + h[:j + 1] + ring[i:]
    return ring


def _polys(g):
    return [_fractured(p) for p in getattr(g, "geoms", [g]) if p.area > 1e-6]


def snap(g, tol):
    """Coordinates closer than tol become one: steps of some um (a 0.254 mm line that meets a 0.244 mm one) cost
    openEMS a mesh line and a much smaller time step, and change nothing that can be measured."""
    pts = np.array([c for p in getattr(g, "geoms", [g]) for r in (p.exterior, *p.interiors) for c in r.coords])
    maps = []
    for k in (0, 1):
        v = np.unique(pts[:, k])
        grp = np.cumsum(np.r_[0, np.diff(v) > tol])
        maps.append((v, np.array([v[grp == i].mean() for i in range(grp[-1] + 1)])[grp]))
    if any(np.abs(v - new).max() > 2 * tol for v, new in maps):
        return g                                            # a curve with many close points: leave it
    out = shapely.transform(g, lambda c: np.array([new[np.searchsorted(v, c[:, k])] for k, (v, new) in enumerate(maps)]).T)
    return out if out.is_valid else out.buffer(0)


def cell_limit(d, quality):
    """Largest openEMS cell in mm. RFsim takes a part of the wavelength only, and that can be more than a line is wide."""
    longest = max(d.bounds[2] - d.bounds[0], d.bounds[3] - d.bounds[1])
    return max(min(design.narrow(d), 2 * d.h) / {"fast": 1, "normal": 1.5, "fine": 3}[quality], longest / 500)


def gap(d):
    """The narrowest gap between copper edges in mm (at most 4 board heights: a wider one is no gap)."""
    lo, hi = 0.0, 4 * d.h
    for _ in range(12):                                     # closing a gap of g needs a buffer of g / 2 on each side
        mid = 0.5 * (lo + hi)
        closed = d.copper.buffer(mid / 2, join_style=2).buffer(-mid / 2, join_style=2)
        lo, hi = (lo, mid) if closed.area - d.copper.area > 0.02 * mid * d.h else (mid, hi)
    return hi


def thinnest(d):
    """Width in mm of the narrowest line that is at least three times as long as wide, however little copper it is."""
    for w in np.geomspace(0.05, 1, 40) * min(p["w"] for p in d.ports):
        lost = d.copper.difference(d.copper.buffer(-0.501 * w, join_style=2).buffer(0.502 * w, join_style=2))
        if any(g.area > 2.5 * w * w for g in getattr(lost, "geoms", [lost])):
            return w
    return min(p["w"] for p in d.ports)


def edge_cell(d, quality):
    """openEMS cell at the copper edges in mm."""
    k = {"fast": 0.7, "normal": 1.0, "fine": 1.6}[quality]
    return min(thinnest(d) / 4, d.h / 3, gap(d) / 3) / k


def curved(copper, e):
    """The runs of slanted and curved edges of the copper, as lines. An edge along x or y that is not longer than e belongs to the curve around it."""
    runs = []
    for p in design.polygons(copper):
        for r in (p.exterior, *p.interiors):
            c = list(r.coords)
            slant = [min(abs(a[0] - b[0]), abs(a[1] - b[1])) > 1e-6 or max(abs(a[0] - b[0]), abs(a[1] - b[1])) <= e for a, b in zip(c, c[1:])]
            if all(slant):
                runs.append(LineString(c))
                continue
            k = slant.index(False)
            c, run = c[k:-1] + c[:k + 1], []
            for a, b, s in zip(c, c[1:], slant[k:] + slant[:k]):
                if s:
                    run = (run or [a]) + [b]
                elif run:
                    runs, run = runs + [LineString(run)], []
            runs += [LineString(run)] if run else []
    return runs


def model(d, freqs, solver, mesh, solverenv, quality="normal"):
    m = json.loads(json.dumps(d.model))
    er = max(l["er"] for l in d.diel)
    res = solverenv.mesh_res(freqs[-1], er, mesh)
    pml = solverenv.pml_depth(res)
    if solver == "openems":
        res = min(res, cell_limit(d, quality))
    margin = max(4.0, 5 * d.h)
    ext = []
    for i, p in enumerate(d.ports):
        if solver == "emerge":
            ext.append(0.0)
            continue
        # openEMS measures in the middle of its port: lengthen the line so that the middle falls on the pad
        q = d.ports[1 - i] if len(d.ports) == 2 else None
        dist = max(abs(q["x"] - p["x"]), abs(q["y"] - p["y"])) if q else 1e9
        e = 0.0
        for _ in range(30):
            e = 0.5 * min(max(3 * p["w"], 6 * res), 0.8 * (p["run"] + e), 0.3 * (dist + 2 * e))
        ext.append(e)
    add, areas = [], []
    for p, e in zip(d.ports, ext):
        t = e + 0.5 * p["w"] if solver == "openems" else 0.5 * p["w"]
        v, w = p["d"], 0.5 * p["w"]
        xs = sorted((p["x"], p["x"] - v[0] * t)) if v[0] else (p["x"] - w, p["x"] + w)
        ys = sorted((p["y"], p["y"] - v[1] * t)) if v[1] else (p["y"] - w, p["y"] + w)
        add.append(box(xs[0], ys[0], xs[1], ys[1]))
        g = max(5 * d.h, 2 * p["w"])
        areas.append(box(xs[0] - (0 if v[0] > 0 else -0) - g, ys[0] - g, xs[1] + g, ys[1] + g))
    curves = []
    copper = unary_union([d.copper] + add).buffer(1e-4, join_style=2).buffer(-1e-4, join_style=2)
    if solver == "openems":
        # A mesh line on a copper edge makes the copper about a third of a cell larger: draw it that much smaller
        edge = 3 * round(edge_cell(d, quality) / 3, 6)
        # Whole nanometres: the mesh is rounded to 1e-9 mm, and a mesh line that lies 1e-10 mm outside the copper is no
        # copper. The edge of a line then carries no current, and the wave on it is slow (eps_eff 4.1 instead of 2.9).
        copper = shapely.transform(snap(copper, 0.01 * d.h).buffer(-edge / 3, join_style=2), lambda c: np.round(c, 6))
        if design.curve_width(d.copper):
            # No mesh line follows a curve: the lines lie inside and outside of it by chance, so nothing is taken off there
            whole = unary_union([d.copper] + add).buffer(1e-4, join_style=2).buffer(-1e-4, join_style=2).simplify(edge / 20)
            curves = curved(whole, edge)
            near = unary_union([c.buffer(edge / 2, cap_style="flat") for c in curves])
            copper = shapely.transform(unary_union([copper, whole.intersection(near)]).buffer(1e-5, join_style=2).buffer(-1e-5, join_style=2), lambda c: np.round(c, 6))
    else:
        copper = snap(copper, 1e-4).simplify(1e-6)            # the port lines are rounded: steps of 5 nm, which gmsh cannot draw
    x0, y0, x1, y1 = unary_union([d.copper.buffer(5 * d.h)] + areas).bounds
    e = m["edge"]
    if e[2] > e[0]:
        x0, y0, x1, y1 = min(x0, e[0]), min(y0, e[1]), max(x1, e[2]), max(y1, e[3])
    new = box(x0, y0, x1, y1)
    old = box(*e) if e[2] > e[0] else box(0, 0, 0, 0)
    ground = unary_union([d.ground_poly, new.difference(old.buffer(-0.6))]).buffer(1e-4, join_style=2).buffer(-1e-4, join_style=2)
    if d.ground_open < 0.002:
        ground = new                          # a solid plane: no need to mesh its rounded corners
    m["polygons"] = {d.signal: _polys(copper), d.ground: _polys(ground)}
    m["copper_layers"] = [c for c in m["copper_layers"] if c["name"] in (d.signal, d.ground)]
    m["dielectric_layers"] = [l for l in m["dielectric_layers"]
                              if l["z_bottom"] >= m["copper_layers"][-1]["z"] - 1e-6]
    m["board_rect"] = dict(x0=x0, x1=x1, y0=y0, y1=y1)
    k = margin + pml
    m["region"] = dict(x0=x0 - k, x1=x1 + k, y0=y0 - k, y1=y1 + k)
    m["pml_mm"] = pml
    for i, (q, p, e) in enumerate(zip(m["ports"], d.ports, ext)):
        q.update(number=i + 1, x=p["x"] - p["d"][0] * e, y=p["y"] - p["d"][1] * e, direction=list(p["d"]), track_width=p["w"],
                 width=p["w"], length=p["w"], type="msl", copper_run=p["run"] + e, ref_layer=d.ground, ref_layer2=None, coax={},
                 coax_side=None, drill=None)
    # Energy left when openEMS stops. 1e-4 leaves a ripple in everything below -40 dB
    m["settings"] = dict(f_start=float(freqs[0]), f_stop=float(freqs[-1]), z0=50.0, margin_mm=margin, mesh=mesh,
                         n_freq=len(freqs), max_timesteps=600000, end_criteria=1e-4 if quality == "fast" else 1e-6, solver=solver)
    if solver == "openems":
        m["settings"]["edge_mm"], m["settings"]["signal"] = edge, d.signal
        m["settings"]["curves"] = [list(c.bounds) for c in curves]
        for e in m.get("lumped_elements", []):             # the pads became smaller too: a part must reach them
            k = ("x", "y").index(e["ny"])
            for i, s in ((k, -1), (1 - k, 1)):
                lo, hi = sorted((e["start"][i], e["stop"][i]))
                e["start"][i], e["stop"][i] = round(lo + s * edge / 3, 6), round(hi - s * edge / 3, 6)
        for q in m["ports"]:
            q["track_width"] = q["width"] = round(q["width"] - 2 * edge / 3, 6)
        m["settings"]["cell_mm"] = res                     # see openems_planes.py
        for l in m["dielectric_layers"]:
            if l["loss_tangent"]:
                l["debye"] = debye(l["epsilon"], l["loss_tangent"], max(freqs[0], freqs[-1] / 100), freqs[-1])
    if solver == "emerge":
        # It solves few frequencies (about a minute each): 6 for each turn of the phase through the board
        turns = np.hypot(x1 - x0, y1 - y0) * 1e-3 * np.sqrt(0.75 * er) * (freqs[-1] - freqs[0]) / 299792458.0
        m["settings"]["fem_points"] = int(min(len(freqs), np.clip(np.ceil(6 * turns), {"fast": 11}.get(quality, 21), 25)))
    return m, ext


def debye(er, tand, f_lo, f_hi, terms=4):
    """eps_inf, [strengths], [relaxation times] of a material with a constant loss tangent from f_lo to f_hi."""
    from scipy.optimize import nnls
    tau = 1 / (2 * np.pi * np.geomspace(f_lo, 1.5 * f_hi, terms))
    f = np.geomspace(f_lo, f_hi, 100)
    wt = 2 * np.pi * f[:, None] * tau
    d, _ = nnls(wt / (1 + wt ** 2), np.full(len(f), er * tand))
    mid = 2 * np.pi * np.sqrt(f_lo * f_hi) * tau
    e_inf = er - float(np.sum(d / (1 + mid ** 2)))
    eps = e_inf + np.sum(d / (1 + 1j * wt), axis=1)
    t = -eps.imag / eps.real
    if abs(t / tand - 1).max() > 0.15:
        raise ValueError("the loss tangent of the openEMS material is %.4f to %.4f instead of %.4f" % (t.min(), t.max(), tand))
    return e_inf, [float(v) for v in d], [float(v) for v in tau]


def with_threads(m, solver, threads):
    """Give openEMS the thread count of the command line, else 4: more are hardly ever faster, and on some processors much slower (docs/solver-notes.md, "openEMS threads").
    Less if the computer has less, or if OMP_NUM_THREADS says so, as in a job of the fleet."""
    if solver == "openems":
        room = re.match(r"\s*([1-9]\d*)", os.environ.get("OMP_NUM_THREADS", ""))
        m["settings"]["threads"] = int(threads) if threads else min(4, os.cpu_count() or 1, int(room[1]) if room else 4)
    return m


def solve(d, freqs, out, quality, solver, home, threads=None):
    import sys
    sys.path.insert(0, str(home / "rfsim" / "plugins"))
    import solverenv
    mesh = {"openems": {"fast": "coarse", "normal": "coarse", "fine": "medium"},
            # EMerge 3 needs smaller elements at the copper edges than EMerge 2 for the same result: 0.35 board heights, not 0.5 (docs/solver-notes.md, "EMerge 3")
            "emerge": {"fast": "coarse", "normal": "medium", "fine": "fine"}}[solver][quality]
    m, ext = model(d, freqs, solver, mesh, solverenv, quality)
    m = with_threads(m, solver, threads)
    out = Path(out)
    (out / "model.json").write_text(json.dumps(m))
    if solver == "openems":
        py, runner = os.path.expanduser("~/.local/bin/openems-python"), Path(__file__).with_name("openems_planes.py")
    else:
        py, runner = str(home / "emerge" / "bin" / "python"), Path(__file__).with_name("emerge_ports.py")
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY", "PYTHONPATH")}
    env["RFSIM_PLUGINS_DIR"] = str(home / "rfsim" / "plugins")
    with open(out / "log.txt", "w") as log:
        rc = subprocess.run([py, str(runner), str(out / "model.json"), str(out)], env=env, stdout=log, stderr=log, cwd=out).returncode
    n = len(d.ports)
    # RFsim draws a curve with few poles through the frequencies that EMerge solved. On a filter of 11 cm it went through
    # none of the measured curve: |S21| of -20 dB at 1.05 GHz, where the solved points had -0.5 dB. Keep the points.
    f = out / (("solved.s%dp" if solver == "emerge" else "results.s%dp") % n)
    text = (out / "log.txt").read_text()
    if rc or not f.exists():
        raise SystemExit("%s: %s" % (solver, " | ".join(text.strip().splitlines()[-3:])))
    import skrf
    nw = skrf.Network(str(f))
    info = {"cell_mm": round(m["settings"].get("cell_mm", 0), 3), "solver_warnings": [l.split("WARNING:")[1].strip() for l in text.splitlines() if "WARNING:" in l]}
    s = np.load(out / "waves.npz")["s"] if solver == "openems" else nw.s          # see openems_planes.py
    lines = json.loads((out / "lines.json").read_text()) if (out / "lines.json").exists() else None
    if lines and len(lines["ports"]) == n:
        z = np.array([np.interp(nw.f, lines["freq_hz"], lines["ports"][str(i + 1)]["Z0_real"]) for i in range(n)]).T
        ee = np.array([np.interp(nw.f, lines["freq_hz"], lines["ports"][str(i + 1)]["eps_eff"]) for i in range(n)]).T
        info.update(z0=float(np.median(z[:, 0])), eeff=float(np.median(ee[:, 0])))       # not at one frequency: where a standing wave has its null at the probe, a 50 ohm line read 29 ohm
        most = max(l["er"] for l in d.diel)
        if solver == "openems" and not 1 <= np.median(ee) <= 1.05 * most:
            raise SystemExit("%s: the lines at the ports read eps_eff %.3g, but the board has at most %.3g. The result is wrong and was not kept; the mesh is the usual cause" % (solver, np.median(ee), most))
        if solver == "openems":
            planes = json.loads((out / "planes.json").read_text())
            shift = [planes[str(i + 1)] - ext[i] for i in range(n)]      # mm that the plane lies INSIDE the pad
            info["plane_shift_mm"] = [round(v, 3) for v in shift]
            s = shift_planes(nw.f, s, z, ee, shift)
    return nw.f, s, info


def shift_planes(f, s, z_line, eeff, inside_mm):
    """Move each reference plane outwards by inside_mm along its own line (loss-free)."""
    import skrf
    n = s.shape[1]
    a = skrf.Network(f=f, s=s, z0=50, f_unit="hz")
    a.renormalize(z_line)
    beta = 2 * np.pi * f[:, None] * np.sqrt(np.maximum(eeff, 1.0)) / 299792458.0
    ph = np.exp(-1j * beta * np.asarray(inside_mm)[None, :] * 1e-3)
    a.s = a.s * ph[:, :, None] * ph[:, None, :]
    a.renormalize(50)
    return a.s
