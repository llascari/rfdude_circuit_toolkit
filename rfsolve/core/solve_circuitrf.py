"""circuitRF: open planar method of moments, started through its command line."""
import json
import os
import re
import subprocess
from pathlib import Path

import numpy as np

import design
from formats import circuitrf
from solve_rfsim import shift_planes

def solve(d, freqs, out, quality):
    ws = Path(out) / "workspace"
    circuitrf.workspace(ws, "Board", d.copper, [(p["x"], p["y"], p["d"]) for p in d.ports], [(v["x"], v["y"], v["drill"], v.get("diameter", 2 * v["drill"])) for v in d.vias],
                        circuitrf.technology(d.cu_t, [(l["t"], l["er"], l["tand"]) for l in d.diel]))
    n = {"fast": 21, "normal": 41, "fine": 61}[quality]
    cem = {"FormatVersion": 1, "Name": "board", "LayoutRef": "Board/layout/Board.clay", "SignalStackupLayerName": "Top",
           "Frequency": {"StartExpr": "%.9g" % (freqs[0] / 1e9), "StopExpr": "%.9g" % (freqs[-1] / 1e9), "NumPoints": n,
                         "Mode": "PointCount", "Kind": "Linear", "StartUnit": "GHz", "StopUnit": "GHz"},
           "AnalysisKind": "Planar",
           "PlanarMesh": {"Auto": quality == "normal",     # its automatic mesh takes no notice of the numbers that follow
                          "CellsPerWavelength": {"fast": 15, "normal": 20, "fine": 30}[quality], "EdgeMesh": True,
                          "EdgeCells": {"fast": 1, "normal": 2, "fine": 3}[quality], "CurrentModel": "Sheet"}}
    for i in range(len(d.ports)):
        cem["Port%dZ0Real" % (i + 1)] = 50
    (ws / "board.cem").write_text(json.dumps(cem, indent=1))
    target = Path(out) / ("raw.s%dp" % len(d.ports))      # not the name of the final file: the fleet collects by name
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    exe = os.path.expanduser("~/.local/bin/circuitrf")
    with open(Path(out) / "log.txt", "w") as log:
        rc = subprocess.run([os.environ.get("CIRCUITRF", exe), "em", str(ws / "board.cem"), "-o", str(target)], env=env,
                            stdout=log, stderr=log).returncode
    lines = (Path(out) / "log.txt").read_text().splitlines()
    if rc or not target.exists():
        raise SystemExit("circuitRF: " + "; ".join([l for l in lines if "rror" in l][-3:] or lines[-3:]))
    notes = [l for l in lines if l.startswith("warning")]
    import skrf
    nw = skrf.Network(str(target))
    inside = planes(lines, len(d.ports))
    z, ee = np.array([design.er_eff_z0(p["w"], d.h, design.er_mix(d))[::-1] for p in d.ports]).T
    s = shift_planes(nw.f, nw.s, np.tile(z, (len(nw.f), 1)), np.tile(ee, (len(nw.f), 1)), inside)
    return nw.f, s, {"solver_warnings": notes, "plane_shift_mm": inside}


def planes(lines, n):
    """mm from the end of the line to the reference plane of each port. It lies one mesh cell inside, and only the log says so."""
    found = {}
    for t in lines:
        m = re.search(r"Port (\d+) resolved .*reference plane at [xy] = (-?[\d.]+) (\S+), .* metal edge at (-?[\d.]+) (\S+?)\.?$", t)
        if m:
            mm = {"mm": 1.0, "µm": 1e-3, "um": 1e-3}
            found[int(m[1])] = round(abs(float(m[2]) * mm[m[3]] - float(m[4]) * mm[m[5]]), 4)
    if sorted(found) != list(range(1, n + 1)):
        raise SystemExit("circuitRF: its log does not give the reference plane of every port, so the phase would be wrong")
    return [found[i + 1] for i in range(n)]
