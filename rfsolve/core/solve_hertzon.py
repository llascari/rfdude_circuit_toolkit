"""Hertzon, headless: its planar method of moments (hertzon-mom) or its 3D finite elements with an adaptive mesh (EMerge).

Both solve the project that `rfsolve to-hertzon` writes, so its window shows exactly what was solved.
"""
import json
import os
from pathlib import Path

from formats.hertzon import BIN, project, run  # noqa: F401  used by those who import this module

DESIGN = {"hertzon": "MoM", "hertzon-fem": "FEM"}


def solve(d, freqs, out, quality, name):
    import skrf
    hzn, target = Path(out) / "board.hzn", Path(out) / ("raw.s%dp" % len(d.ports))
    if d.box and name == "hertzon":
        raise SystemExit("skipped: Hertzon's planar solver has no metal box; use hertzon-fem")
    project(d, freqs, hzn, quality)
    p = run("hertzon-cli", "solve", hzn, "--design", DESIGN[name], "--cores", os.environ.get("OMP_NUM_THREADS") or os.cpu_count(), "-o", target,
            "--json", "--progress", "text", capture_output=True)
    (Path(out) / "log.txt").write_text(p.stderr + p.stdout)
    if name == "hertzon" and "code -9" in p.stderr:
        raise SystemExit("Hertzon ran out of memory: its planar solver keeps up to 11 full matrices. Use mom25d for this circuit, or a narrower band")
    if p.returncode or not target.exists():
        raise SystemExit("Hertzon: " + "; ".join([l for l in p.stderr.splitlines() if "rror" in l][-2:] or p.stderr.splitlines()[-2:]))
    r = json.loads(p.stdout[p.stdout.index("{"):])
    warn = [l.strip() for l in p.stderr.splitlines() if "arning" in l]
    if name == "hertzon" and quality == "fine":
        warn.insert(0, "--quality fine has the same mesh as normal here: this solver has no finer one")
    if name == "hertzon-fem" and not r.get("converged"):
        warn.insert(0, "the adaptive mesh did not converge in %s passes" % r.get("passes"))
    nw = skrf.Network(str(target))
    return nw.f, nw.s, {"unknowns": r.get("tetrahedra"), "passes": r.get("passes"), "converged": r.get("converged"), "solver_warnings": warn[:4]}
