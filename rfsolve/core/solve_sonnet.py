"""Sonnet (em), for whoever has it: the board as a Sonnet project, solved on this computer with the licence of the person who asks for it.

It is asked for by name, --solvers sonnet, and never part of `all`. The project stays beside the result, <results>/sonnet/board.sonx, to open in Sonnet.
Where the design is a Sonnet project itself, a copy of that one is solved: its own cells, box and frequencies.
"""
import math
import os
import time
from pathlib import Path

import numpy as np

import limits
import sonnet_run
import write_sonnet

CELLS = {"fast": 10, "normal": 20, "fine": 40}                              # across the narrow lines, as in studies and sweeps


def copy_of(own, work, finer):
    """(the copy of somebody's project, what the report says about it)."""
    import native_sonnet
    native = native_sonnet.Native(Path(own))
    file = work / native.path.name
    for name, content in native_sonnet.beside(native).items():              # older than the project, so that nobody takes one for a result
        (work / name).parent.mkdir(parents=True, exist_ok=True)
        (work / name).write_bytes(content)
        os.utime(work / name, (time.time() - 10,) * 2)
    file.write_bytes(native.text({}, finer))
    return file, dict(project="your own project%s, %d x %d cells of %.4g x %.4g mm" % (" with cells of half the size" if finer > 1 else "", *(n * finer for n in native.cells), *(c / finer for c in native.cell)), notes=native.notes)


def solve(d, freqs, work, quality, own=None):
    import skrf
    if own:
        file, info = copy_of(own, work, 2 if quality == "fine" else 1)
    else:
        text, i = write_sonnet.text(d, (freqs[0] / 1e9, freqs[-1] / 1e9), len(freqs), CELLS[quality], name="board")
        file, info = work / "board.sonx", dict(cells=i["cells"], cell_mm=i["cell"], box_mm=i["box"], cover_mm=i["cover"], open_top=i["open"], moved_mm=i["moved"], part_files=sorted(i["files"]))
        for name, t in {file.name: text, **i["files"]}.items():
            (work / name).write_text(t, encoding="utf-8")
    em = sonnet_run.program()
    if not em:
        raise SystemExit("skipped: no Sonnet on this computer. Its command em must be in the PATH, or SONNET_DIR must name its folder. The project is written: sonnet/%s" % file.name)
    p = limits.run([em, "-v", file.name], cwd=work, log=work / "em.txt")
    got = sonnet_run.result(file, bool(own))
    if why := sonnet_run.misread(work / "em.txt"):
        raise SystemExit(why)
    if p.returncode or not got:
        raise SystemExit("Sonnet: " + ((p.stderr.strip() or p.stdout.strip()).splitlines() or ["em ended with status %d and no result" % p.returncode])[-1][:300])
    n = skrf.Network(str(got))
    if n.nports != len(d.ports):
        raise SystemExit("Sonnet: the project gave %d ports, and the board has %d" % (n.nports, len(d.ports)))
    if own:
        n.renormalize(50)
        solved = sum(freqs[0] * (1 - 1e-6) <= f <= freqs[-1] * (1 + 1e-6) for f in n.f)
        if solved < len(freqs) / 2:
            info["project"] += ", only %d frequencies, drawn smoothly between them" % solved
        if freqs[0] < n.f[0] * (1 - 1e-6) or freqs[-1] > n.f[-1] * (1 + 1e-6):
            raise SystemExit("Sonnet: the project gave %g to %g GHz, and %g to %g GHz were asked for" % (n.f[0] / 1e9, n.f[-1] / 1e9, freqs[0] / 1e9, freqs[-1] / 1e9))
    if len(n.f) != len(freqs) or any(not math.isclose(a, b, rel_tol=1e-6) for a, b in zip(n.f, freqs)):
        n = n.interpolate(skrf.Frequency.from_f(np.clip(freqs, n.f[0], n.f[-1]), unit="hz"), coords="polar")
    return freqs, n.s, info
