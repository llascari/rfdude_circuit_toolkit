"""Sonnet (em), for whoever has it: the board as a Sonnet project, solved on this computer with the licence of the person who asks for it.

It is asked for by name, --solvers sonnet, and never part of `all`. The project stays beside the result, <results>/sonnet/board.sonx, to open in Sonnet.
"""
import math

import limits
import sonnet_run
import write_sonnet

CELLS = {"fast": 10, "normal": 20, "fine": 40}                              # across the narrow lines, as in studies and sweeps


def solve(d, freqs, work, quality):
    import skrf
    text, i = write_sonnet.text(d, (freqs[0] / 1e9, freqs[-1] / 1e9), len(freqs), CELLS[quality], name="board")
    file = work / "board.sonx"
    for name, t in {file.name: text, **i["files"]}.items():
        (work / name).write_text(t, encoding="utf-8")
    em = sonnet_run.program()
    if not em:
        raise SystemExit("skipped: no Sonnet on this computer. Its command em must be in the PATH, or SONNET_DIR must name its folder. The project is written: sonnet/%s" % file.name)
    p = limits.run([em, "-v", file.name], cwd=work, log=work / "em.txt")
    got = sonnet_run.result(file, False)
    if why := sonnet_run.misread(work / "em.txt"):
        raise SystemExit(why)
    if p.returncode or not got:
        raise SystemExit("Sonnet: " + ((p.stderr.strip() or p.stdout.strip()).splitlines() or ["em ended with status %d and no result" % p.returncode])[-1][:300])
    n = skrf.Network(str(got))
    if len(n.f) != len(freqs) or any(not math.isclose(a, b, rel_tol=1e-6) for a, b in zip(n.f, freqs)):
        n = n.interpolate(skrf.Frequency.from_f(freqs, unit="hz"), coords="polar")
    return freqs, n.s, dict(cells=i["cells"], cell_mm=i["cell"], box_mm=i["box"], cover_mm=i["cover"], open_top=i["open"], moved_mm=i["moved"], part_files=sorted(i["files"]))
