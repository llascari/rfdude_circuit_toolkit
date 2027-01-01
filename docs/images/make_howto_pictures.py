"""Make the pictures for docs/howto.md again. No window opens. About one minute.

    ~/.local/share/rfsolve/main/bin/python docs/images/make_howto_pictures.py [freecad] [gds] [board] [compare]
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RFSOLVE = str(ROOT / "rfsolve/rfsolve")
ENV = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")} | {"QT_QPA_PLATFORM": "offscreen"}


def run(*a, cwd=None):
    p = subprocess.run([str(x) for x in a], cwd=cwd, env=ENV, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300)
    if p.returncode:
        raise SystemExit("%s\n%s" % (" ".join(map(str, a)), (p.stdout + p.stderr)[-2000:]))


def freecad(tmp):
    """One model, three lengths of its stub: the copper and S21."""
    import ezdxf
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import skrf
    tool = shutil.which("freecadcmd") or shutil.which("freecad.cmd") or shutil.which("FreeCADCmd")
    if not tool:
        raise SystemExit("FreeCAD is not here")
    for f in ("freecad_example.py", "freecad_to_dxf.py"):
        shutil.copy(ROOT / "rfsolve/extra" / f, tmp)
    run(tool, "freecad_example.py", "--pass", "stub.FCStd", cwd=tmp)
    fig, (a, b) = plt.subplots(1, 2, figsize=(10, 3.9), dpi=100, gridspec_kw=dict(width_ratios=(1.15, 1)))
    for k, (ls, colour) in enumerate(((6, "#1b9e77"), (8, "#2a6fdb"), (10, "#d95f02"))):
        run(tool, "freecad_to_dxf.py", "--pass", "stub.FCStd", "Copper", "stub%d.dxf" % ls, "ls=%d" % ls, cwd=tmp)
        run(RFSOLVE, "from-dxf", "stub%d.dxf" % ls, "--er", 3.66, "--height", 0.508, "--tand", 0.0037, "--port", "0,0", "--port", "20,0", "--out", "s%d.kicad_pcb" % ls, cwd=tmp)
        run(RFSOLVE, "run", "s%d.kicad_pcb" % ls, "--solvers", "mom25d", "--band", "1:6", "--out", "out%d" % ls, cwd=tmp)
        for e in ezdxf.readfile(tmp / ("stub%d.dxf" % ls)).modelspace():
            a.plot([e.dxf.start.x + 23 * k, e.dxf.end.x + 23 * k], [e.dxf.start.y, e.dxf.end.y], color=colour, lw=1.4)
        a.text(10 + 23 * k, -3, "ls=%d" % ls, ha="center", color=colour, family="monospace")
        s = skrf.Network(str(tmp / ("out%d" % ls) / "mom25d.s2p"))
        b.plot(s.f / 1e9, s.s_db[:, 1, 0], color=colour, label="ls = %d mm" % ls)
    a.set_aspect("equal"), a.set_ylim(-5, 14), a.set_title("one FreeCAD model, three sizes", fontsize=10), a.set_xlabel("mm")
    b.set_xlabel("GHz"), b.set_ylabel("|S21|, dB"), b.set_ylim(-40, 1), b.grid(alpha=0.3), b.legend(), b.set_title("solved with mom25d", fontsize=10)
    for x in (a, b):
        x.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(HERE / "howto-freecad.png")


def gds(tmp):
    """The metal of a GDSII file, the ports as its layers 201 and 202 give them, and S21."""
    import ezdxf
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import skrf
    folder = ROOT / "circuits/lowpass-gds"
    run(RFSOLVE, "run", folder, "--solvers", "mom25d", "--out", tmp / "out")
    fig, (a, b) = plt.subplots(1, 2, figsize=(10, 3.4), dpi=100, gridspec_kw=dict(width_ratios=(1.5, 1)))
    for e in ezdxf.readfile(folder / "lowpass_gds.dxf").modelspace().query("LWPOLYLINE"):
        a.fill(*zip(*[(p[0], p[1]) for p in e.get_points()]), color="#d08a4e")
    for n, x, y, side in ((1, 7.5, 19.75, "right"), (2, 57, 19.75, "left")):
        a.plot(x, y, "o", color="#2a6fdb", ms=6)
        a.text(x + (1 if side == "left" else -1), y, "port %d\n%g,%g" % (n, x, y), ha=side, va="center", color="#2a6fdb", fontsize=9)
    a.set_aspect("equal"), a.set_xlim(-2, 67), a.set_title("layer 10/0 of pcb_lowpass.gds", fontsize=10), a.set_xlabel("mm")
    s = skrf.Network(str(tmp / "out/mom25d.s2p"))
    b.plot(s.f / 1e9, s.s_db[:, 1, 0], color="#2a6fdb")
    b.set_xlabel("GHz"), b.set_ylabel("|S21|, dB"), b.set_ylim(-60, 1), b.grid(alpha=0.3), b.set_title("solved with mom25d", fontsize=10)
    for x in (a, b):
        x.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(HERE / "howto-gds.png")


def board(tmp):
    run("kicad-cli", "pcb", "render", ROOT / "circuits/shorted-stubs/shorted_stubs.kicad_pcb", "-o", tmp / "b.png", "--width", 900, "--height", 600, "--rotate", "-35,0,20", "--zoom", 0.9)
    from PIL import Image
    i = Image.open(tmp / "b.png").convert("RGBA")
    white = Image.new("RGBA", i.size, "white")
    white.alpha_composite(i)
    white.convert("RGB").convert("P", palette=1, colors=256).save(HERE / "howto-board.png", optimize=True)


def compare(tmp):
    run(RFSOLVE, "run", ROOT / "circuits/open-stub", "--solvers", "mom25d", "--out", tmp / "out")
    from PIL import Image
    i = Image.open(tmp / "out/compare.png").convert("RGB")
    i.thumbnail((1100, 1100))
    i.convert("P", palette=1, colors=256).save(HERE / "howto-compare.png", optimize=True)


if __name__ == "__main__":
    for name in sys.argv[1:] or ("freecad", "gds", "board", "compare"):
        with tempfile.TemporaryDirectory(prefix="rfsolve-pictures-", dir=Path.home()) as t:      # FreeCAD as a snap sees no other place
            {"freecad": freecad, "gds": gds, "board": board, "compare": compare}[name](Path(t))
        print("howto-%s.png" % name, flush=True)
