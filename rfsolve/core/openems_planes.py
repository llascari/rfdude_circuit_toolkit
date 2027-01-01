"""Start RFsim's openEMS runner with ten corrections, and write what it leaves out (waves.npz, planes.json).

1. Loss tangent. RFsim turns it into a conductivity that is right at the middle of the sweep only: below that the
   board is far too lossy. A low-pass filter on FR-4 lost 1.2 dB at 100 MHz in a 0.1 to 5 GHz sweep. Here a Debye
   material keeps the loss tangent constant over the band.
2. Waves. RFsim takes S = (wave out of port j) / (wave into port k), which is right when nothing comes back into
   port j. Its line ends in an absorber, a match for the line and not for 50 ohm. With the waves of all runs,
   S = B inv(A) is right for every line impedance. (In practice the two differ by about 0.01.)
3. Mesh. The step follows from the wavelength only: 1.7 mm for a sweep to 4 GHz on FR-4, on lines of 1 mm. The model
   gives a smaller step (cell_mm) for the copper edges, and the cells grow from there to that of the wavelength.
4. Edges. A mesh line on a copper edge makes the copper about a third of a cell larger. RFsim corrects this for large
   copper only: a 50 ohm line read 47 ohm, and a filter came out 6 % low. Here the model draws all copper that much
   smaller, and every edge gets a cell of edge_mm on both sides.
5. Growing cells. SmoothMeshLines grades only what is wider than the largest cell that it may make. On a thin board up to 3.4 GHz that is 4.6 mm, and the
   4 mm beside the copper stayed one cell next to cells of 0.3 mm: a 50 ohm line read 21 ohm and eps_eff 14. Here more lines go where a cell is over twice
   as wide as its neighbour (cells.py).
6. A line on every edge. RFsim makes one line of several that are close, for example of a port and of the copper under it, 3 nm apart. Then the copper edge had none:
   eps_eff 3.24 instead of 2.9, and a band-pass filter 25 % too wide.
7. Inductors. openEMS integrates twice for a series part without a capacitor, and rounding leaves a voltage that never dies away: more power out than in. Its parallel part
   integrates once, but needs a capacitance: 5 fF beside each inductor. That is 36 GHz with 4 nH and 16 GHz with 20 nH; 20 fF put 20 nH wrong by 4 dB at 5 GHz.
8. Curves. RFsim made a line of every short piece of a curve that happens to lie along x or y, some 8 um apart, and none elsewhere. Now lines at even distances cross each curve.
9. The time step with inductors. RFsim shortens it to 0.5 / sqrt(L in nH) for the series part. The parallel part was stable at the full step from 0.05 to 20 nH, on boards
   0.508 and 1.6 mm thick. A margin of 1.5 on the step leaves the full one down to 0.11 nH.
10. Height. Every board got four equal cells in its height, 0.39 mm on 1.55 mm of FR-4: a line of 0.345 mm had 6 % too little inductance. Now a line lies close above and below the copper.
"""
import json
import os
import re
import sys

import numpy as np

sys.path.insert(0, os.environ["RFSIM_PLUGINS_DIR"])
import CSXCAD  # noqa: E402
from cells import across, beside, graded, on_edges, straight  # noqa: E402
import openEMS.ports  # noqa: E402
import openems_runner as r  # noqa: E402

planes, waves = {}, {}
line_data, calc_port = r._line_data, openEMS.ports.Port.CalcPort


def _line_data(port, sim_path, freq):
    if hasattr(port, "measplane_shift"):
        planes[str(port.number)] = float(abs(port.measplane_shift))
    return line_data(port, sim_path, freq)


def _calc_port(self, sim_path, freq, *a, **k):
    out = calc_port(self, sim_path, freq, *a, **k)
    if np.size(freq) > 1:
        run = os.path.basename(os.path.normpath(sim_path))
        waves[(run, int(self.number))] = (np.array(freq, float), np.array(self.uf_inc), np.array(self.uf_ref))
    return out


layers = {"diel%d" % i: l for i, l in enumerate(json.load(open(sys.argv[1]))["dielectric_layers"])}


BESIDE = 5e-15          # F
inductors = {"le_" + e["ref"] for e in json.load(open(sys.argv[1])).get("lumped_elements", []) if e["type"] == "L"}


class Structure(CSXCAD.ContinuousStructure):
    def AddMaterial(self, name, **kw):
        if not layers.get(name, {}).get("debye"):
            return super().AddMaterial(name, **kw)
        from CSXCAD.CSProperties import CSPropDebyeMaterial
        e_inf, strength, tau = layers[name]["debye"]          # from solve_rfsim.debye
        m = CSPropDebyeMaterial(self.GetParameterSet(), order=len(tau), epsilon=e_inf)
        m.SetName(name)
        for k in range(len(tau)):
            m.SetDispersiveMaterialProperty(k, eps_delta=strength[k], eps_relax=tau[k])
        self.AddProperty(m)
        return m

    def AddLumpedElement(self, name, **kw):
        if name in inductors:
            r = kw.pop("R", None)
            if r:
                print("[rfsolve] WARNING: %s: openEMS solves this inductor without its loss of %.3g ohm" % (name[3:], r), flush=True)
            kw.update(LEtype=0, C=BESIDE)
        return super().AddLumpedElement(name, **kw)


cell, wave_step, smooth = json.load(open(sys.argv[1]))["settings"]["cell_mm"], {}, r._smooth


def _mesh_res(*a, f=r.solverenv.mesh_res):
    wave_step["mm"] = f(*a)
    return min(cell, wave_step["mm"])


settings = json.load(open(sys.argv[1]))["settings"]


def _mesh(model, *a, f=r._mesh, **k):
    """RFsim's lines, one exactly on every copper edge, and one more at edge_mm on both sides of it. Across a curve: lines at most edge_mm apart."""
    e, curves, name = settings["edge_mm"], settings.get("curves", []), settings["signal"]
    edges = straight(model["polygons"][name], e)
    if curves:                                                  # RFsim makes a line of every short piece of a curve along x or y: it gets only the long edges, each as a point
        x0, y0 = min(edges[0]), min(edges[1])
        model = dict(model, polygons=dict(model["polygons"], **{name: [[[x, y0]] * 2 for x in edges[0]] + [[[x0, y]] * 2 for y in edges[1]]}))
    out = [list(v) for v in f(model, *a, **k)]
    for axis, at in enumerate(edges):
        out[axis] = on_edges(out[axis], at, e)
        for v in sorted(at):
            for new in (v - e, v + e):
                if min(abs(new - x) for x in out[axis]) > 0.6 * e:
                    out[axis].append(new)
        out[axis] = across(sorted(out[axis]), [(c[axis], c[axis + 2]) for c in curves], e)
    out[2] = beside(out[2], max(c["z"] for c in model["copper_layers"]), e)
    return tuple(out)


STABLE = 0.05e-9 * 1.5 ** 2       # H


def _time_step_rule(model, f=r._time_step_rule):
    """RFsim's rule for all parts but the inductors, and our own for those."""
    parts = model.get("lumped_elements", [])
    factor, why = f(dict(model, lumped_elements=[e for e in parts if e["type"] != "L"]))
    small = min((e["value"] for e in parts if e["type"] == "L"), default=STABLE)
    own = (small / STABLE) ** 0.5
    return (own, "set by an inductor of %.3g nH" % (small * 1e9)) if own < min(1.0, factor or 1.0) else (factor, why)


r._time_step_rule = _time_step_rule
r._mesh = _mesh
r._edge_thirds = lambda *a: ([], [])                          # the same correction, for large copper only
r.solverenv.mesh_res = _mesh_res
r._smooth = lambda lines, res: graded(smooth(lines, wave_step["mm"]))      # small cells at the copper edges, large ones elsewhere
CSXCAD.ContinuousStructure = Structure                         # the runner imports it when it builds the model
r._line_data = _line_data
openEMS.ports.Port.CalcPort = _calc_port
os.makedirs(sys.argv[2], exist_ok=True)
r.main(sys.argv[1], sys.argv[2])
runs = sorted({run for run, _ in waves}, key=lambda t: [int(x) for x in re.findall(r"\d+", t)])
n = len(runs)
print("waves of runs %s, ports %s" % (runs, sorted({p for _, p in waves})))
f = waves[(runs[0], 1)][0]
A = np.array([[waves[(run, p + 1)][1] for run in runs] for p in range(n)]).transpose(2, 0, 1)
B = np.array([[waves[(run, p + 1)][2] for run in runs] for p in range(n)]).transpose(2, 0, 1)
np.savez(os.path.join(sys.argv[2], "waves.npz"), f=f, s=B @ np.linalg.inv(A), back=np.abs(A[:, 1, 0] / A[:, 0, 0]) if n > 1 else 0 * f)
with open(os.path.join(sys.argv[2], "planes.json"), "w") as fh:
    json.dump(planes, fh)
