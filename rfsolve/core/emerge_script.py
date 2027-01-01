"""TITLE

The board is drawn, meshed and solved with EMerge (3D finite elements, free: https://github.com/FennisRobert/EMerge).
Nothing else is needed, so change what you like. Made for EMerge 3.1; written by rfsolve.

    pip install emerge              (Python 3.10 to 3.13)
    python THISFILE --show          look at the model in a window, solve nothing
    python THISFILE --mesh          only the mesh, in seconds: how many tetrahedra?
    python THISFILE                 solve; the results are in a folder beside this file

Lengths are in mm, x to the right, y up, z = 0 on the ground plane. Ports are microstrip wave ports: S-parameters hold
at the end of each line, in 50 ohm.

THINGS TO TRY, all in the first section
    another board height or material     LAYERS
    a finer mesh: does the result stay?  MESH = 0.2, then 0.15 (each step takes several times as long and more memory)
    lossless metal                       METAL = "PEC"
    a longer or shorter stub             the corners in COPPER
"""
import argparse
import os
from pathlib import Path

import numpy as np

# ---- 1. The board: everything you may want to change -----------------------------------------------------------------

BAND = (0.5, 6.0)               # GHz
POINTS = 21                     # solved frequencies, evenly spaced. Each one costs the same time
MESH = 0.2                      # largest element, in wavelengths. EMerge's elements are of second order: 0.2 is a normal mesh. Smaller is finer, everywhere
METAL = "COPPER"                # COPPER (5.8e7 S/m, a sheet without thickness) or PEC (no loss)

# The dielectric layers, from the ground up: (thickness, relative permittivity, loss tangent)
LAYERS = [
    (1.6, 4.3, 0.02),
]

COPPER_THICKNESS = 0.035        # mm, only to know it: the copper in this model is a sheet without thickness

# The copper on top: for each piece its outline, then its holes, each a list of corners (x, y)
COPPER = [
    [[(0.0, -1.5), (30.0, -1.5), (30.0, 1.5), (0.0, 1.5)]],
]

# The ports: where a line ends, the direction from there into the line, and the width of the line
PORTS = [
    dict(x=0.0, y=0.0, into=(1, 0), width=3.0),
    dict(x=30.0, y=0.0, into=(-1, 0), width=3.0),
]

# Vias from the top copper to the ground: (x, y, drill). They are solid and without loss
VIAS = [
]

# ---- 2. Sizes that follow from the board -----------------------------------------------------------------------------

LIGHT = 299.792458                                              # mm GHz
HEIGHT = sum(t for t, _, _ in LAYERS)
WAVE = LIGHT / BAND[1] / max(er for _, er, _ in LAYERS) ** 0.5  # shortest wavelength in the board

# Fine elements at the copper edges, where the current is: 0.35 of the thinnest layer, but no wider than a port line.
# With 0.5 a low-pass filter came out 3 to 4 % too high in frequency, with 0.35 or less 2 %. Smaller ones need much more memory
EDGE = max(MESH / 0.2 * min([0.35 * t for t, _, _ in LAYERS] + [p["width"] for p in PORTS]), 0.1)

# The board ends 10 heights (or 5 mm) beyond the copper. The air around it is large enough that the absorbing
# walls do not touch the field near the lines: with 4 mm only, a line without loss seemed to lose 3 % of its power
_x, _y = np.array([c for piece in COPPER for c in piece[0]]).T
RIM = max(10 * HEIGHT, 5.0)
X0, X1, Y0, Y1 = _x.min() - RIM, _x.max() + RIM, _y.min() - RIM, _y.max() + RIM
AIR = max(4.0, 5 * HEIGHT) + 0.8 * WAVE


def port_faces():
    """[(void, face)] for each port.

    A wave port must lie on an outer face of the model, but these lines end inside of it. So a void, 1 mm deep, is cut out
    behind the end of each line. Its front is the port; its other sides are metal, as the walls of a waveguide.
    The front is wide and high enough for the field of the line, and stays below half a wavelength at the highest
    frequency, or the void would carry waves of its own.
    """
    half_wave = 0.5 * LIGHT / (1.1 * BAND[1])
    up = max(min(12 * HEIGHT, half_wave - HEIGHT), HEIGHT)
    sides = []
    for p in PORTS:                                             # the axis across the line, and how far the front goes there
        k, w = (1 if p["into"][0] else 0), p["width"]
        half = w / 2 + max(min(10 * HEIGHT, 0.5 * half_wave - w / 2), HEIGHT)
        at = (p["x"], p["y"])[k]
        sides.append((k, at, at - half, at + half, (p["x"], p["y"])[1 - k]))
    out = []
    for i, (p, (k, at, lo, hi, end)) in enumerate(zip(PORTS, sides)):
        for j, (kk, other, a, b, end2) in enumerate(sides):     # two ports side by side: each front ends before the middle
            if j != i and kk == k and other != at and abs(end - end2) < 1.0 and a < hi and lo < b:
                middle = at + 0.45 * (other - at)
                lo, hi = (max(lo, middle), hi) if other < at else (lo, min(hi, middle))
        back = end - p["into"][1 - k] * 1.0
        x0, x1, y0, y1 = (*sorted((end, back)), lo, hi) if k else (lo, hi, *sorted((end, back)))
        void = (x0, y0, 0.0, x1, y1, HEIGHT + up)
        face = ((end, lo, 0.0), (0, hi - lo, 0)) if k else ((lo, end, 0.0), (hi - lo, 0, 0))
        out.append((void, (*face, (0, 0, HEIGHT + up))))
    return out


def line_index(width):
    """About how much slower than light the wave on a line is (Hammerstad). The search for the mode of a port starts there."""
    er = HEIGHT / sum(t / e for t, e, _ in LAYERS)
    return ((er + 1) / 2 + (er - 1) / 2 / (1 + 12 * HEIGHT / width) ** 0.5) ** 0.5


# ---- 3. Draw it ------------------------------------------------------------------------------------------------------

def mm(*v):
    return tuple(1e-3 * float(x) for x in v)                    # EMerge counts in metres


def block(em, x0, y0, z0, x1, y1, z1, **kw):
    return em.geo.Box(*mm(x1 - x0, y1 - y0, z1 - z0), position=mm(x0, y0, z0), **kw)


def draw(em, sim):
    """The geometry. Returns the air, the copper and the fronts of the ports."""
    ports = port_faces()

    def without_voids(body):
        for void, _ in ports:
            body = em.geo.remove(body, block(em, *void))
        return body

    z = 0.0
    for i, (t, er, tand) in enumerate(LAYERS):
        layer = without_voids(block(em, X0, Y0, z, X1, Y1, z + t, name="layer%d" % (i + 1)))
        layer.set_material(em.Material(er, tand=tand, name="layer%d" % (i + 1)))
        z += t
    air = without_voids(block(em, X0 - AIR, Y0 - AIR, -AIR, X1 + AIR, Y1 + AIR, HEIGHT + AIR, name="air")).background()

    metal = getattr(em.lib, METAL)
    ground = em.geo.XYPlate(*mm(X1 - X0, Y1 - Y0), position=mm(X0, Y0, 0))
    ground.set_material(metal)

    def sheet(corners):
        x, y = np.array(corners, float).T * 1e-3
        return em.geo.XYPolygon(x, y).geo(em.GCS.displace(0, 0, 1e-3 * HEIGHT))

    pieces = []
    for outline, *holes in COPPER:
        piece = sheet(outline)
        for hole in holes:
            piece = em.geo.remove(piece, sheet(hole))
        pieces.append(piece)
    top = em.geo.unite(*pieces) if len(pieces) > 1 else pieces[0]
    top.set_material(metal)

    for x, y, drill in VIAS:
        via = em.geo.Cylinder(*mm(drill / 2, HEIGHT), em.GCS.displace(*mm(x, y, 0)), Nsections=16)
        via.set_material(em.lib.PEC)

    fronts = [em.geo.Plate(*(mm(*v) for v in face)) for _, face in ports]
    sim.commit_geometry()
    return air, [ground, top], fronts


# ---- 4. Mesh, ports and walls ----------------------------------------------------------------------------------------

def prepare(em, sim, air, copper, fronts):
    sim.mw.set_resolution(MESH)
    # Whole Hz, evenly spaced: EMerge 3.1 solves the ports at the mean of all frequencies first, and if one of the list is
    # almost that mean, but for rounding, it loses the wave of the ports from there on
    step = round((BAND[1] - BAND[0]) * 1e9 / max(POINTS - 1, 1))
    sim.mw.set_frequency([float(round(BAND[0] * 1e9) + i * step) for i in range(POINTS)])
    for c in copper:
        sim.mesher.set_boundary_size(c, 1e-3 * EDGE)
    for f in fronts:
        sim.mesher.set_face_size(f, 1e-3 * EDGE)
    sim.generate_mesh()
    print("%d tetrahedra" % sim.mesh.n_tets, flush=True)

    ports = []
    for i, (p, front) in enumerate(zip(PORTS, fronts), 1):
        ports.append(sim.mw.bc.ModalPort(front, i, modetype="TEM", target_neff=line_index(p["width"])))
    # Only the six outer walls absorb. The sides of the voids are walls of the air too, and stay metal
    walls = air.boundary()
    outer = mm(X0 - AIR, Y0 - AIR, -AIR), mm(X1 + AIR, Y1 + AIR, HEIGHT + AIR)
    sim.mw.bc.AbsorbingBoundary(em.FaceSelection([tag for tag, middle in zip(walls.tags, walls.centers)
                                                  if any(abs(middle[k] - side[k]) < 1e-6 for side in outer for k in range(3))]))
    return ports


def count_power():
    """S-parameters of the ports from the power that goes through them, E x H*, instead of EMerge's product E . E*.

    A microstrip has air above and dielectric below, and there E . E* loses count of a few percent. Leave this function out
    and compare. The idea and the measurements behind it: RFsim by Nojus Balciunas, MIT licence, https://github.com/NBalciunas/kicad-rfsim
    """
    from emerge._emerge.mth.integrals import surface_integral
    from emerge._emerge.physics.microwave import sparam

    def through(nodes, triangles, port, mode, k0, field, const, order):
        a, b, c = (nodes[:, triangles[k, 0]] for k in range(3))
        n = np.cross(b - a, c - a)
        n = n / np.linalg.norm(n)

        def flow(x, y, z):
            h = port.port_mode_3d_global(x, y, z, k0, which="H", mode_nr=mode)
            return np.tensordot(n, np.cross(np.asarray(field(x, y, z)), np.conj(h), axis=0), 1)
        return surface_integral(nodes, triangles, flow, const, gq_order=order)

    def of_mode(nodes, triangles, port, mode, k0, const, gq_order=4):
        return through(nodes, triangles, port, mode, k0, lambda x, y, z: port.port_mode_3d_global(x, y, z, k0, which="E", mode_nr=mode), const, gq_order)

    def of_field(nodes, triangles, port, mode, active, k0, total, const, gq_order=4):
        def leaving(x, y, z):                                   # at the port that is driven, without the wave that goes in
            return np.asarray(total(x, y, z)) - active * port.port_mode_3d_global(x, y, z, k0, which="E", mode_nr=mode)
        return through(nodes, triangles, port, mode, k0, leaving, const, gq_order)

    sparam.sparam_mode_power, sparam.sparam_field_power = of_mode, of_field


# ---- 5. Solve and save -----------------------------------------------------------------------------------------------

def touchstone(file, f, s):
    n = s.shape[1]
    with open(file, "w") as out:
        out.write("! EMerge, 50 ohm, at the ends of the lines\n# Hz S RI R 50\n")
        for k, m in zip(f, s):
            m = m.T if n == 2 else m                            # a 2-port file has S21 before S12
            rows = [m.ravel()] if n < 3 else [r[i:i + 4] for r in m for i in range(0, n, 4)]
            for i, r in enumerate(rows):
                out.write(("%.9g " % k if i == 0 else "  ") + " ".join("%.8f %.8f" % (v.real, v.imag) for v in r) + "\n")


def main():
    ask = argparse.ArgumentParser(description="Draw, mesh and solve this board with EMerge.")
    ask.add_argument("--show", action="store_true", help="show the model in a window, solve nothing")
    ask.add_argument("--mesh", action="store_true", help="only make the mesh")
    ask.add_argument("--out", type=Path, default=Path(__file__).with_suffix(""), help="folder of the results")
    a = ask.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("EMERGE_BASE_PATH", str(a.out.resolve()))     # EMerge keeps its own files there
    import emerge as em
    if int(em.__version__.split(".")[0]) < 3:
        raise SystemExit("This script needs EMerge 3 or newer. Here is %s." % em.__version__)

    sim = em.Simulation(Path(__file__).stem)
    sim.settings.qtem_limit = 0.25              # a wave on a microstrip has a little field along the line; EMerge must still take it as TEM
    parts = draw(em, sim)
    if a.show:
        sim.view()
        return
    ports = prepare(em, sim, *parts)
    if a.mesh:
        return
    count_power()
    data = sim.mw.run_sweep(frequency_groups=4)         # the equations of 4 frequencies are in memory at a time; the result does not depend on it
    for p in ports:                             # each port must have its own wave at each frequency (see the remark in `prepare`)
        if any(abs(wave.k0 - k0) > 1e-6 * k0 for k0, waves in p.available_modes.items() for wave in waves):
            raise SystemExit("EMerge lost the wave of port %d. The result would be wrong." % p.port_number)

    grid = data.scalar.grid
    n = len(PORTS)
    f = np.atleast_1d(np.squeeze(grid.freq))
    index = np.real(np.asarray(grid.beta)).reshape(len(f), -1)[:, :n] / (2 * np.pi * f[:, None] / 299792458.0)
    z0 = np.real(np.asarray(grid.Z0)).reshape(len(f), -1)[:, :n]
    for i in range(n):
        print("Port %d: line of %.1f ohm, effective permittivity %.2f" % (i + 1, np.median(z0[:, i]), np.median(index[:, i] ** 2)))
    fifty = grid.renormalize(50)
    s = np.array([[np.atleast_1d(np.squeeze(fifty.S(i + 1, j + 1))) for j in range(n)] for i in range(n)]).transpose(2, 0, 1)
    file = a.out / ("result.s%dp" % n)
    touchstone(file, f, s)

    print("\n   GHz  " + "  ".join("|S%d1| dB" % (i + 1) for i in range(n)) + "   power")
    for k in range(len(f)):
        print("%6.3f  " % (f[k] / 1e9) + "  ".join("%8.2f" % (20 * np.log10(abs(s[k, i, 0]) + 1e-12)) for i in range(n)) + "   %.3f" % sum(abs(s[k, :, 0]) ** 2))
    print("\n" + str(file))


if __name__ == "__main__":
    main()
