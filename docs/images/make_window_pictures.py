"""Make the pictures of the windows for docs/guide.md and docs/howto.md again, after a change of a window.

    ~/.local/share/rfsolve/main/bin/python docs/images/make_window_pictures.py [translate] [study] [parts] [sweep] [freecad] [browse] [start] [form]

The windows open only on a screen that nobody sees (Xvfb), are used through their buttons, and solve small circuits with mom25d. About three minutes for each kind.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CIRCUITS = ROOT / "circuits"
sys.path.insert(0, str(ROOT / "rfsolve/core"))


def screen():
    """A screen of its own, never the one of the person who works here."""
    if not shutil.which("Xvfb"):
        raise SystemExit("Xvfb is not here: these pictures are made only on a screen that nobody sees.")
    os.environ.pop("WAYLAND_DISPLAY", None)
    r, w = os.pipe()
    p = subprocess.Popen(["Xvfb", "-displayfd", str(w), "-screen", "0", "1400x900x24", "-nolisten", "tcp"], pass_fds=(w,), stderr=subprocess.DEVNULL)
    os.close(w)
    with os.fdopen(r) as f:
        os.environ["DISPLAY"] = ":" + f.readline().strip()
    return p


def wait(root, w, limit=1500):
    end = time.time() + limit
    while w.process:
        if time.time() > end:
            raise SystemExit("The window did not finish: %s" % w.status.cget("text"))
        root.update()
        time.sleep(0.01)
    for _ in range(5):
        root.update()
    if str(w.status.cget("foreground")) == "#b3261e":                       # no picture of an error
        raise SystemExit("The window says: %s" % w.status.cget("text"))


def picture(root, name):
    from PIL import ImageGrab
    for _ in range(5):
        root.update()
        time.sleep(0.05)
    x, y, w, h = root.winfo_rootx(), root.winfo_rooty(), root.winfo_width(), root.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + w, y + h), xdisplay=os.environ["DISPLAY"]).convert("P", palette=1, colors=256).save(HERE / ("window-%s.png" % name), optimize=True)
    if (HERE / ("window-%s.png" % name)).stat().st_size < 5000:
        raise SystemExit("window-%s.png is empty." % name)
    print("window-%s.png" % name, flush=True)


def circuit(name):
    """A copy to work on: the window writes its results beside the board."""
    shutil.copytree(CIRCUITS / name, name, ignore=shutil.ignore_patterns("*_results", "*_study", "*_sweep", "native", "source"), dirs_exist_ok=True)
    return Path(name).resolve()


def short(w):
    """The output folder without the temporary place of this run."""
    w.out.set(os.path.relpath(w.out.get()))
    w.root.update()


def translate(root):
    import window
    for e in window.EXAMPLES:                                               # copies: the command in the picture names their folder
        if e.is_dir():
            shutil.copytree(e, Path("circuits") / e.name, ignore=shutil.ignore_patterns("*_results", "*_study", "*_sweep"))
    window.EXAMPLES = [Path("circuits").resolve() / e.relative_to(CIRCUITS) for e in window.EXAMPLES]
    w = window.Window(root)
    w.own_out = True
    w.out.set(str(Path("converted").resolve()))
    for v in w.to.values():
        v.set(False)
    for k in ("kicad", "dxf", "sonnet", "circuitrf", "qucs", "kicad-sch", "ltspice"):
        if str(w.checks[k].cget("state")) != "disabled":
            w.to[k].set(True)
    picture(root, "translate-1-empty")
    w.buttons["examples"].invoke()
    w.go.invoke()
    wait(root, w)
    w.table.selection_set(next(str(p) for p, label in w.rows if label == "diplexer-kband"))
    picture(root, "translate-2-done")
    # a DXF, which does not say what it is made of
    shutil.copy(CIRCUITS / "coupled-line-filter/native/kicad.dxf", "filter.dxf")
    w.names = []
    w.add([str(Path("filter.dxf").resolve())])
    for k, v in w.to.items():
        v.set(k in ("kicad", "sonnet"))
    w.go.invoke()
    wait(root, w)
    w.table.selection_set(str(w.rows[0][0]))
    root.update()
    for key, text in dict(er="3.66", height="0.508 mm", tand="0.0037", copper="35 um", band="5:6.6").items():
        w.fields[key].set(text)
    if not w.picking:
        w.pick.invoke()
    s = w.shown()["scale"]
    (x0, y0, x1, y1), (u0, v0, u1, v1) = s["pixels"], s["mm"]
    x, y = 10.02, -10.5                                                     # the end of one line: the second one is still to be clicked
    w.canvas.event_generate("<Button-1>", x=round(w.corner[0] + w.zoom * (x0 + (x - u0) / (u1 - u0) * (x1 - x0))), y=round(w.corner[1] + w.zoom * (y0 + (y - v0) / (v1 - v0) * (y1 - y0))))
    picture(root, "translate-3-ports")


def study(root):
    import study_window
    w = study_window.Window(root, circuit("shorted-stubs"))
    wait(root, w)
    for n, v in w.on.items():
        v.set(n in ("height", "er", "drill"))
    w.edited()
    short(w)
    w.look.invoke()
    wait(root, w)
    w.shown.set("geometry"), w.draw()
    picture(root, "study-1-changes")
    w.go.invoke()
    wait(root, w)
    for i, page in enumerate(("curves", "sensitivity", "yield"), 2):
        w.shown.set(page), w.draw()
        picture(root, "study-%d-%s" % (i, page))


def parts(root):
    import study_window
    w = study_window.Window(root, circuit("lc-lowpass"))
    wait(root, w)
    for n, v in w.on.items():
        v.set(n in ("height", "C1", "L1"))
    w.edited()
    short(w)
    w.look.invoke()
    wait(root, w)
    w.shown.set("geometry"), w.draw()
    picture(root, "parts")


def sweep(root):
    import study_window
    w = study_window.Window(root, circuit("shorted-stubs"), mode="sweep")
    wait(root, w)
    short(w)
    w.look.invoke()
    wait(root, w)
    w.shown.set("geometry"), w.draw()
    picture(root, "sweep-1-changes")
    w.go.invoke()
    wait(root, w)
    w.shown.set("results"), w.draw()
    picture(root, "sweep-2-results")


def freecad(root):
    import freecad
    import study_window
    if not freecad.program():
        raise SystemExit("FreeCAD is not here.")
    shutil.copy(ROOT / "rfsolve/extra/freecad_example.py", ".")
    env = {k: v for k, v in os.environ.items() if k != "DISPLAY"}
    subprocess.run([*freecad.program(), "freecad_example.py", "--pass", "stub.FCStd"], env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=100)
    w = study_window.Window(root, Path("stub.FCStd").resolve(), mode="sweep")
    root.update()
    w.text["band"].set("1:6"), w.text["quality"].set("fast"), w.option["mesh_check"].set(False)
    for n, v in w.size_on.items():
        v.set(n in ("ls", "pad"))
    w.size_values["ls"].set("6, 7, 9, 10 mm"), w.size_values["pad"].set("3, 5 mm")
    w.edited()
    short(w)
    w.go.invoke()
    wait(root, w)
    w.shown.set("geometry"), w.draw()
    picture(root, "freecad-1-changes")
    w.shown.set("results"), w.draw()
    picture(root, "freecad-2-results")


def browse(root):
    """A sweep that is running, with two of its cases chosen."""
    import browse_window
    import live
    folder = circuit("shorted-stubs")
    out = folder / "shorted_stubs_sweep"
    p = subprocess.Popen([sys.executable, str(ROOT / "rfsolve/core/main.py"), "sweep", str(folder), "--vary", "Ls=7.8:8.6:0.2mm", "--vary", "Ws=0.8,1mm"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    try:
        end = time.time() + 600
        while len(list(out.glob("cases/*/key"))) < 4:
            if p.poll() is not None or time.time() > end:
                raise SystemExit("The sweep did not get far enough for a picture.")
            time.sleep(0.2)
        w = browse_window.Window(root, out)
        w.table.selection_set(w.table.get_children()[1:3])
        w.shown_paths["S11"].set(True)
        end = time.time() + 3
        while time.time() < end:
            root.update()
            time.sleep(0.02)
        picture(root, "browse")
    finally:
        if live.running(out):
            live.stop(out, "now")
        p.wait()


def values(root):
    """One run of a board with R, L and C, with another capacitor typed."""
    import browse_window
    folder = circuit("lc-lowpass")
    subprocess.run([sys.executable, str(ROOT / "rfsolve/core/main.py"), "run", str(folder), "--solvers", "mom25d"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, check=True)
    w = browse_window.Window(root, folder)
    root.update()
    w.panel.fields["C1"].set("4.7pF")
    end = time.time() + 2
    while time.time() < end:
        root.update()
        time.sleep(0.02)
    picture(root, "values")


def drawn(root, w, limit=120):
    """Until the picture of the design is there, and nothing works."""
    end = time.time() + limit
    while w.later or w.drawer or getattr(w, "process", None):
        if time.time() > end:
            raise SystemExit("The window did not finish.")
        root.update()
        time.sleep(0.02)


def start(root):
    import start_window
    start_window.LAST = Path.cwd() / "last-designs.json"                     # not the designs of the person who works here
    circuit("shorted-stubs")
    root.geometry("1240x700+0+0")
    start_window.remember("shorted-stubs")
    w = start_window.Window(root, "shorted-stubs")
    root.update()
    drawn(root, w)
    picture(root, "start")


def form(root):
    """Translating, with a box for each format, comparing, with a box for each solver, and a board that is solved."""
    import form_window
    shutil.copy(CIRCUITS / "coupled-line-filter/native/sonnet.sonx", "filter.sonx")
    circuit("shorted-stubs")
    root.geometry("1240x700+0+0")
    for name, given in (("translate", dict(file="filter.sonx", to="kicad,dxf,qucs")), ("compare", dict(file="filter.sonx", solvers="mom25d,sonnet")), ("solve", dict(file="shorted-stubs"))):
        w = form_window.Window(root, name, given)
        root.update()
        drawn(root, w)
        if name == "solve":
            w.run()
            drawn(root, w, 600)
        picture(root, "form-" + name)
        w.close_preview()
        for x in root.winfo_children():
            x.destroy()


def script(root):
    """The form for a Python script of a whole job."""
    import form_window
    root.geometry("1240x760+0+0")
    board = Path.cwd() / "my_filter.kicad_pcb"
    shutil.copy(ROOT / "circuits/lc-lowpass/lc_lowpass.kicad_pcb", board)
    w = form_window.Window(root, "script", dict(file=board.name, band="0.1:4", steps="look,solve,translate,tolerances", to="qucs,circuitrf-sch", tolerance="C*=5% height=5%"))
    drawn(root, w)
    w.run()
    end = time.time() + 30
    while w.process and time.time() < end:
        root.update()
        time.sleep(0.02)
    picture(root, "script")
    w.close_preview()
    for x in root.winfo_children():
        x.destroy()


def main(names):
    import tkinter as tk
    known = dict(translate=translate, study=study, parts=parts, sweep=sweep, freecad=freecad, browse=browse, values=values, start=start, form=form, script=script)
    if set(names) - set(known):
        raise SystemExit("Known: %s" % ", ".join(known))
    p = screen()
    try:
        for n in names or known:
            t = Path(tempfile.gettempdir()) / ("rfsolve-" + n)              # a plain name: it is in the pictures
            t.mkdir()                                                       # an error if it is there: it may be somebody's
            try:
                os.chdir(t)
                root = tk.Tk()
                root.geometry("1320x900+0+0")
                known[n](root)
                root.destroy()
            finally:
                os.chdir(HERE)
                shutil.rmtree(t)
    finally:
        p.terminate()
        p.wait()


if __name__ == "__main__":
    main(sys.argv[1:])
