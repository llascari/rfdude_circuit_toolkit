"""A FreeCAD model with named sizes as the source of a sweep. FreeCAD itself changes the sizes, without its window: extra/freecad_to_dxf.py runs inside it.

What the model holds: copper with the label Copper; sizes in a VarSet, a spreadsheet or a sketch. Best also points with the labels P1, P2 ... at the ends of the lines, sizes named
er and tand, and a body Substrate (or a size named height). What is missing there comes from the settings, table [board].
"""
import glob
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "extra" / "freecad_to_dxf.py"
KINDS = (".fcstd",)
PLACES = ("/Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd", r"C:\Program Files\FreeCAD*\bin\freecadcmd.exe")


def is_appimage(f):
    """An executable file named FreeCAD..., that is an AppImage or a link to one (as `~/bin/FreeCAD` often is)."""
    if not (f.is_file() and os.access(f, os.X_OK)):
        return False
    return f.name.endswith(".AppImage") or f.resolve().name.endswith(".AppImage")


def appimage():
    """The newest FreeCAD AppImage in a folder of the PATH, ~/bin or ~/Applications, or None."""
    folders = [Path(p) for p in os.environ.get("PATH", "").split(os.pathsep) if p] + [Path.home() / "bin", Path.home() / "Applications"]
    found = [f for d in folders if d.is_dir() for f in d.glob("FreeCAD*") if is_appimage(f)]
    return max(found, key=lambda f: f.stat().st_mtime, default=None)


def config():
    """The file where the answer to the prompt is saved: ~/.config/rfsolve/freecad.txt, or under XDG_CONFIG_HOME."""
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "rfsolve" / "freecad.txt"


def saved():
    """The command that the answer to the prompt saved in the config file, as a list, or None."""
    try:
        line = config().read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return shlex.split(line, posix=os.name != "nt") or None


def runnable(cmd):
    return bool(cmd) and bool(shutil.which(cmd[0]) or os.access(cmd[0], os.X_OK))


def searched():
    """The places that program() looks in, for the message when nothing is found."""
    return ["the variable RFSOLVE_FREECAD", "%s" % config(), "freecadcmd, FreeCADCmd or freecad.cmd on the PATH",
            "the standard macOS and Windows install places", "AppImages named FreeCAD* in the PATH, ~/bin and ~/Applications"]


def missing_text():
    return "FreeCAD is not here (version 1.0 or later). It looked in: %s. Install it, or name its command in RFSOLVE_FREECAD or in %s" % ("; ".join(searched()[1:]), config())


def program(ask=False):
    """The command of FreeCAD without a window, as a list, or None. RFSOLVE_FREECAD names another one, with its options.
    With ask=True and no FreeCAD found, in a terminal, it asks once for the command and saves it in the config file."""
    if os.environ.get("RFSOLVE_FREECAD"):
        return shlex.split(os.environ["RFSOLVE_FREECAD"], posix=os.name != "nt")
    cmd = saved()
    if runnable(cmd):
        return cmd
    found = next((p for p in map(shutil.which, ("freecadcmd", "FreeCADCmd", "freecad.cmd")) if p), None) or next((p for g in PLACES for p in sorted(glob.glob(g), reverse=True)), None)
    if found:
        return [found]
    image = appimage() if sys.platform == "linux" else None
    if image:
        return [str(image), "freecadcmd"]                                   # an AppImage takes the program inside it as its first word
    return ask_once() if ask and sys.stdin.isatty() else None


def ask_once():
    print("FreeCAD was not found. It looked in: %s." % "; ".join(searched()[1:]), file=sys.stderr)
    answer = input("The command of FreeCAD without a window, or the path of its AppImage (empty to skip): ").strip()
    if not answer:
        return None
    cmd = shlex.split(answer, posix=os.name != "nt")
    if cmd and cmd[0].endswith(".AppImage"):
        cmd = [cmd[0], "freecadcmd"]                                         # as program() builds it
    if not runnable(cmd):
        print("Not found or not executable: %s" % cmd[0], file=sys.stderr)
        return None
    config().parent.mkdir(parents=True, exist_ok=True)
    config().write_text(shlex.join(cmd) + "\n", encoding="utf-8")
    print("Saved in %s. Change it there, or set RFSOLVE_FREECAD." % config(), file=sys.stderr)
    return cmd


def is_model(file):
    return Path(file).suffix.lower() in KINDS


class Model:
    word, program = "FreeCAD model", "FreeCAD"

    def __init__(self, file, board=None):
        self.file, self.board, self.seen = Path(file).resolve(), dict(board or {}), None

    def ask(self, cases=None, take=None):
        """Start FreeCAD once. A snap or a Flatpak sees only the home folder and nothing hidden in it, so it works in a folder there that is removed again."""
        tool = program(ask=True)
        if not tool:
            raise SystemExit(missing_text())
        with tempfile.TemporaryDirectory(prefix="rfsolve-freecad-", dir=Path.home()) as t:
            t = Path(t)
            shutil.copy(self.file, t / "model.FCStd")
            shutil.copy(SCRIPT, t / "take.py")
            job = dict(model="model.FCStd", copper=self.board.get("part", "Copper"), **({} if cases is None else {"cases": cases}))
            (t / "job.json").write_text(json.dumps(job), encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if sys.platform != "linux" or k not in ("DISPLAY", "WAYLAND_DISPLAY")}
            try:
                p = subprocess.run([*tool, "take.py", "--pass", "job.json"], cwd=t, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=120 + 10 * len(cases or ()))
            except subprocess.TimeoutExpired:
                raise SystemExit("FreeCAD did not finish with %s." % self.file.name)
            except OSError as e:
                raise SystemExit("FreeCAD cannot be started: %s" % e)
            if not (t / "result.json").exists():
                said = [x.strip() for x in p.stdout.splitlines() if x.strip() and "%)" not in x]
                raise SystemExit("%s: %s" % (self.file.name, said[-1] if said else "FreeCAD gave no result"))
            got = json.loads((t / "result.json").read_text(encoding="utf-8"))
            return take(t, got) if take else got

    def sizes(self):
        """As sweep.sizes: {name: (as text, value in SI, is it a length)} of those that change the board, first those that change the shape of the copper."""
        self.seen = self.seen or self.ask()
        return {n: ("%.10g %s" % (v["value"], v["unit"]), v["value"] / 1e3 if v["unit"] == "mm" else v["value"], v["unit"] == "mm") for n, v in sorted(self.seen["sizes"].items(), key=lambda x: not x[1].get("shape", True)) if v["changes"]}

    def of_board(self, made, key, usual=None):
        v = made.get(key)
        v = self.board.get(key, usual) if v is None else v
        if v is None:
            raise SystemExit("The model does not say %s. Give it a size named %s, or add --%s" % ({"er": "the dielectric constant", "tand": "the loss tangent", "height": "the thickness of the board"}[key], key, key))
        return float(v)

    def draw(self, made, dxf, out):
        """One case as a KiCad board."""
        import contextlib
        import io
        import read_dxf
        from formats.kicad import draw_board
        copper, _ = read_dxf.outlines(dxf, "mm")
        places = [made["ports"][n] for n in sorted(made["ports"], key=lambda n: int(n[1:]))] or [[float(x) for x in p.split(",")] for p in self.board.get("ports", [])]
        if not places:
            raise SystemExit("The model has no ports. Put a point with the label P1 at the end of the line, P2 at the next one, or add --port X,Y")
        diel = [(self.of_board(made, "height"), self.of_board(made, "er"), self.of_board(made, "tand"))]
        thick = made["copper"] if made["copper"] > 1e-3 else float(self.board.get("copper", 0.035))
        with contextlib.redirect_stdout(io.StringIO()):
            draw_board(copper, [read_dxf.port(copper, *p) for p in places], [v for _, v in sorted(made.get("vias", {}).items(), key=lambda v: int(v[0][1:]))], diel, thick, out)

    def boards(self, todo, here):
        """{case: its board file, or why there is none}. The model with the values of the case is beside it."""
        names = self.sizes()

        def take(t, got):
            out = {}
            for i, (case, _) in enumerate(todo):
                made, to = got["cases"][case], here / case
                to.mkdir(parents=True, exist_ok=True)
                try:
                    if "error" in made:
                        raise SystemExit(made["error"])
                    self.draw(made, t / ("%d.dxf" % i), to / (self.file.stem + ".kicad_pcb"))
                    shutil.copy(t / ("%d.FCStd" % i), to / (self.file.stem + ".FCStd"))
                    out[case] = to / (self.file.stem + ".kicad_pcb")
                except (SystemExit, OSError, ValueError) as e:
                    out[case] = e
            return out
        return self.ask({case: {n: "%.10g mm" % (v * 1e3) if names[n][2] else "%.10g" % v for n, v in c.items()} for case, c in todo}, take)
