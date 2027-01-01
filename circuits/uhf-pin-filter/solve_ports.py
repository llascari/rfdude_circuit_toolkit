"""Solve the copper of the filter once, with a port across the gap of each part, and write it for the bench in circuitRF.

    ~/.local/share/rfsolve/main/bin/python solve_ports.py             # about 3 minutes, 4 processes, 6 GB of memory
    ~/.local/share/rfsolve/main/bin/python solve_ports.py --cell 1.2  # a finer mesh, as a check: about 8 minutes

A part across a gap is the same as the part from that port to ground in a circuit simulator, because a port is defined by its voltage and current only.
So one field solution serves all 65536 settings of the two capacitor banks.
"""
import argparse
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

for v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"):                          # before NumPy is loaded: four processes share the computer
    os.environ.setdefault(v, "3")
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1] / "rfsolve/core"), str(Path("~/.local/share/rfsolve/rfsim/plugins").expanduser())]
BITS = {1: ("C1", "C5", "C6", "C7", "C8", "C9", "C10", "C11"), 2: ("C2", "C12", "C13", "C14", "C15", "C16", "C3", "C4")}     # 30 pF first
# more points below 0.2 GHz, where the filter is narrow
FREQS = np.unique(np.r_[np.linspace(0.1, 1, 28), 0.111, 0.122, 0.144, 0.155, 0.178, 0.189].round(6)) * 1e9


def order():
    """(part, name of the port in the file), as the pins of the bench: resonator 1, then resonator 2."""
    out = []
    for r in (1, 2):
        out += [("P%d" % r, ("in", "out")[r - 1]), (("L1", "L3")[r - 1], ("l_in", "l_out")[r - 1])]
        for i, c in enumerate(BITS[r]):
            out += [("R_D%d" % (8 * r - 7 + i), "d%d_%d" % (r, 7 - i)), (c, "c%d_%d" % (r, 7 - i))]
    return out


def solve(job):
    board, freqs, cell = job
    import design
    import solve_mom25d
    from mom25d import Solver
    from solverenv import split_rings
    mm = 1e-3
    d = design.load(board, split_rings)
    parts, d.model["lumped_elements"] = d.model["lumped_elements"], []
    lay, stack, _, _ = solve_mom25d.layout(d, FREQS, "fast")
    keep = [i for i, r in enumerate(lay.rects) if (r[2] - r[0]) * (r[3] - r[1]) > 0]     # without the grid lines at each via: six times fewer unknowns
    lay.rects[:] = [lay.rects[i] for i in keep]
    names = [p["name"] for p in d.ports]
    for e in parts:
        a, b = e["pads"]
        k, mid = ("x", "y").index(e["ny"]), [(a[i] + b[i]) / 2 for i in (0, 1)]
        a, b = ([(c[i] if i == k else mid[i]) * mm for i in (0, 1)] for c in (a, b))
        lay.add_gap_port(e["ref"], a, b, abs(e["stop"][1 - k] - e["start"][1 - k]) * mm)
        names.append(e["ref"])
    mesh = lay.mesh(max_cell=cell * mm, snap=0.15 * mm)
    s = np.array(Solver(mesh, stack, verbose=False).sweep(freqs, adaptive=False).renormalize(50))
    k = [names.index(n) for n, _ in order()]
    return s[:, k][:, :, k]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cell", type=float, default=2.5, help="largest cell in mm")
    ap.add_argument("--out", type=Path, default=HERE / "source/uhf_pin_filter_cosim/em/board.s36p")
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as t:
        subprocess.run(["rfsolve", "check", str(HERE / "uhf_pin_filter.kicad_pcb"), "--out", t], check=True, stdout=subprocess.DEVNULL)
        board = str(next(Path(t).rglob("board.json")))
        with ProcessPoolExecutor(4) as pool:
            got = list(pool.map(solve, [(board, FREQS[i::4], a.cell) for i in range(4)]))
    s = np.empty((len(FREQS), 36, 36), complex)
    for i in range(4):
        s[i::4] = got[i]
    with open(a.out, "w", encoding="utf-8") as h:
        h.write("! The copper of the filter alone: mom25d, cells up to %g mm. Ports 1 and 19 are RF in and out, each other one is across the gap of a part\n" % a.cell)
        h.writelines("! Port[%d] = %s\n" % (i + 1, n) for i, (_, n) in enumerate(order()))
        h.write("# GHz S RI R 50\n")
        for f, m in zip(FREQS, s):
            for i, row in enumerate(m):
                for j in range(0, 36, 4):
                    h.write(("%.9g " % (f / 1e9) if i + j == 0 else " ") + " ".join("%.7g %.7g" % (z.real, z.imag) for z in row[j:j + 4]) + "\n")
    print("wrote", a.out)


if __name__ == "__main__":
    main()
