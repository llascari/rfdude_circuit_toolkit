"""`rf-solve`, `rf-translate` and so on, the same as `rfsolve do solve`: the usual jobs by name. A recipe asks for what is missing, shows the full `rfsolve` command and starts it.

RECIPES is the only list. The commands, the menu of `rfsolve do`, the form of `--window` and the tests all come from it. A recipe solves and translates nothing itself.
"""
import functools
import os
import re
import shlex
import subprocess
import sys
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import part_values
from formats import table
from formats.records import Question

HERE = Path(__file__).resolve().parent
BAND = r"[\d.]+:[\d.]+"
NUMBER = r"[\d.]+"
NAMES = r"[a-z][\w,-]*"
DRAWN = [k for k, f in table.FORMATS.items() if f.writes and f.takes == "schematic"]
WRITTEN = [k for k, f in table.FORMATS.items() if f.writes]
OTHERS = ("dxf", "sonnet", "genesys", "circuitrf-sch", "netlist", "ltspice")           # as in main.py: these become a board before they are solved
QUICK = {"mom25d": "mom25d", "circuitrf": "circuitRF", "hertzon": "Hertzon"}           # under a minute each on the demos; their names in versions.py
SOLVERS = {                                                                             # the boxes to tick: (row, name, what it is)
    "mom25d": ("Planar", "mom25d", "The quick solver of this project. Seconds to minutes. Takes vias, R, L and C"),
    "circuitrf": ("Planar", "circuitRF", "Seconds to minutes. No R, L or C"),
    "hertzon": ("Planar", "Hertzon", "Seconds to minutes. No vias, no R, L or C"),
    "fieldforge": ("Planar", "Fieldforge", "Minutes. No vias, no R, L or C"),
    "sonnet": ("Planar", "Sonnet", "With your own licence. A Sonnet project is solved with its own cells and box, in a copy"),
    "openems": ("3D, slower", "openEMS", "Minutes to hours. Takes vias, R, L and C"),
    "emerge": ("3D, slower", "EMerge", "Minutes to hours. Takes vias, R, L and C"),
    "hertzon-fem": ("3D, slower", "Hertzon, 3D", "Minutes to over an hour. No vias, no R, L or C"),
}
LIMITS = "height=5% er=0.05 etch=0.025mm"                                               # as the window for tolerances begins


@dataclass(frozen=True)
class Ask:
    """One thing that a recipe needs. pattern: how a typed word is recognised. usual: taken without a question where nobody can answer. example: only shown, never taken by itself."""
    key: str
    text: str
    pattern: str = ".+"
    usual: str = ""
    example: str = ""
    option: str = ""                                            # the option of rfsolve that gives the same
    many: bool = False                                          # several words
    join: str = " "                                             # what stands between them
    word: bool = True                                           # may stand on the command line as a bare word; else only as its option
    needed: Callable = lambda g: True                           # with what is known so far
    choices: tuple = ()                                         # formats, solvers, steps: the form has a box to tick for each, and not a field for words


@dataclass(frozen=True)
class Recipe:
    about: str
    asks: tuple
    steps: Callable                                             # what is known -> the rfsolve commands, as lists of words
    window: str = "form"                                        # or the window that rfsolve has for it: convert, study, sweep
    takes: tuple = ()                                           # endings of files; a folder is always possible. None named: the command itself says what it cannot read
    note: str = ""


def settings(file, *names):
    """What the settings files of a circuit folder say, or {}. The command itself checks them."""
    out, folder = {}, Path(file)
    for n in names:
        try:
            out[n] = tomllib.loads((folder / n).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            out[n] = {}
    return out


def own_band(file):
    """The band that a circuit folder states, as START:STOP, or ""."""
    return str(settings(file, "circuit.toml")["circuit.toml"].get("band", ""))


@functools.lru_cache(maxsize=32)
def _read(file, changed, unit):
    try:
        found = table.read(file, {"unit": unit} if unit else {})
        if all(isinstance(l, str) for l, _ in found):                        # it has schematics only
            found = table.read(file, {}, ("schematic",))
        bands = {l.band for l, _ in found if not isinstance(l, str)}
        return bool(bands) and None not in bands, ()
    except Question as q:
        return False, tuple(q.needs)
    except (SystemExit, Exception):                                          # the command itself says it better
        return False, ()


def says(g):
    """(does the file of another program state its band, what it does not say and a person must)."""
    f = Path(g.get("file", ""))
    if not f.is_file() or table.kind(f) not in OTHERS:
        return False, ()
    return _read(str(f), f.stat().st_mtime_ns, g.get("unit"))


def no_band(g):
    """Does somebody have to type the band? A circuit folder and most projects have one."""
    f = Path(g.get("file", ""))
    return f.suffix.lower() != ".sonx" and not says(g)[0] and not (f.is_dir() and (own_band(f) or any(s.get("study", {}).get("band") for s in settings(f, "study.toml", "sweep.toml").values())))


def quick():
    """The quick solvers that are on this computer."""
    import versions
    return [k for k, n in QUICK.items() if versions.INSTALLED[n]()]


def lacking(solver):
    """Why a solver cannot run on this computer, or ""."""
    import versions
    if solver == "sonnet":
        import sonnet_run
        return "" if sonnet_run.program() else "No Sonnet here. Its command em must be in the PATH, or SONNET_DIR must name its folder"
    return "" if all(versions.INSTALLED[n]() for n in versions.MADE_BY[solver]) else "Not on this computer: rfsolve install"


def solvers(g):
    if g["solvers"] != "quick":
        return g["solvers"]
    here = quick()
    if not here:
        raise SystemExit("None of the quick solvers (%s) is on this computer: rfsolve install" % ", ".join(QUICK))
    return ",".join(here)


def band(g):
    return ["--band", g["band"]] if g.get("band") else []


def look(g):
    f = Path(g["file"])
    flat = [x for k in ("unit", "height", "er", "port") for x in split(k, "--" + k)(g)]
    return [["check", g["file"], *drawing(g)], ["elements", g["file"], *flat]]


def split(key, option):
    """An option for each word of an answer. One that begins with a minus is tied to it, or it would look like an option itself."""
    return lambda g: [x for v in g.get(key, "").replace(" mm", "mm").replace(" mil", "mil").split() for x in ([option + "=" + v] if v.startswith("-") else [option, v])]


def drawing(g):
    """What was answered for a DXF."""
    return [x for a in FLAT for x in split(a.key, a.option)(g)]


def unsaid(key):
    return lambda g: key in says(g)[1]


DESIGN = Ask("file", "Design: a file or a circuit folder")
THE_BAND = Ask("band", "Band in GHz, START:STOP", BAND, example="0.5:6", option="--band", needed=no_band)
FLAT = (Ask("unit", "The drawing does not say its unit: mm, mil, in, um or m", "mm|mil|in|um|m", example="mm", option="--unit", word=False, needed=unsaid("unit")),
        Ask("height", "The drawing has no stackup. Dielectric height, mm, or with a unit", r"[\d.]+ ?[a-zµ]*", example="0.508 or 20mil", option="--height", word=False, needed=unsaid("height")),
        Ask("er", "Dielectric constant", NUMBER, example="3.66", option="--er", word=False, needed=unsaid("er")), Ask("tand", "Loss tangent", NUMBER, example="0.0037", option="--tand", word=False, needed=unsaid("tand")),
        Ask("port", "The drawing has no ports. A point near the end of each line, X,Y in mm, with a space between", r"-?[\d.]+,-?[\d.]+", example="0,1.5 20,1.5", option="--port", many=True, word=False, needed=unsaid("port")))
STEPS = {"look": "ports, stackup and a picture", "solve": "with the quick solver", "compare": "with several solvers", "translate": "into files of other programs", "tolerances": "and the estimated yield", "sizes": "other sizes, or values of parts"}        # of a script


def step(*names):
    """Does the script have one of these steps?"""
    return lambda g: bool(set(names) & set(g.get("steps", "").split(",")))


RECIPES = {
    "look": Recipe("What is on this layout: ports, stackup, and which copper is a standard element. Solves nothing", (DESIGN, *FLAT), look),
    "solve": Recipe("Solve it, with the quick solver mom25d or with those that you choose", (DESIGN, THE_BAND, Ask("solvers", "Solvers", NAMES, usual="mom25d", option="--solvers", word=False, needed=lambda g: False, choices=tuple(SOLVERS)), *FLAT),
                    lambda g: [["run", g["file"], "--solvers", g.get("solvers") or "mom25d", *band(g), *drawing(g)]]),
    "compare": Recipe("Solve it with several solvers and see how far they are apart", (DESIGN, THE_BAND, Ask("solvers", "Solvers: quick (minutes), all (can take hours), or names as mom25d,sonnet", NAMES, usual="quick", option="--solvers", choices=tuple(SOLVERS)), *FLAT),
                      lambda g: [["run", g["file"], *(["--solvers", solvers(g)] if g.get("solvers") else []), *band(g), *drawing(g)]]),
    "translate": Recipe("Into the files of other programs", (DESIGN, Ask("to", "Translate to, with commas between: " + ", ".join(WRITTEN), "(%s)(,(%s))*" % (("|".join(WRITTEN),) * 2), example="kicad,sonnet", option="--to", choices=tuple(WRITTEN)), *FLAT),
                        lambda g: [["convert", g["file"], *(["--to", g["to"]] if g.get("to") else []), *drawing(g)]], "convert"),
    "schematic": Recipe("A schematic from a layout, for a circuit simulator", (DESIGN, Ask("to", "Schematic for: " + ", ".join(DRAWN), "(%s)(,(%s))*" % (("|".join(DRAWN),) * 2), usual="qucs", option="--to", choices=tuple(DRAWN)), *FLAT),
                        lambda g: [["convert", g["file"], *(["--to", g["to"]] if g.get("to") else []), *drawing(g)]]),
    "tolerances": Recipe("What the limits of the board maker do to the design, with an estimated yield",
                         (DESIGN, THE_BAND, Ask("tolerance", "Limits, plus and minus (ask the board maker)", r"[^\W\d][\w*?]*=\S+", example=LIMITS, option="--tolerance", many=True, needed=lambda g: not (Path(g.get("file", "")) / "study.toml").exists()), *FLAT),
                         lambda g: [["study", g["file"], *band(g), *split("tolerance", "--tolerance")(g), *drawing(g)]], "study"),
    "sizes": Recipe("Try other values for named sizes of a schematic, a FreeCAD model or a Sonnet project, or for R, L and C of a board",
                    (DESIGN, THE_BAND, Ask("vary", "Sizes or parts to try, NAME=START:STOP:STEP or NAME=A,B,C with a unit", r"[^\W\d]\w*=\S+", example="W1=0.8:1.2:0.1mm", option="--vary", many=True, needed=lambda g: not (Path(g.get("file", "")) / "sweep.toml").exists())),
                    lambda g: [["sweep", g["file"], *band(g), *split("vary", "--vary")(g)]], "sweep", (".sch", ".FCStd", ".sonx", ".kicad_pcb")),
    "target": Recipe("Search the size, or the value of an R, L or C, that puts a band edge where you want it",
                     (DESIGN, THE_BAND, Ask("vary", "Sizes or parts and the range that each may have, NAME=FROM:TO with a unit", r"[^\W\d]\w*=[-+\d.eE]+[a-zA-Zµ]*:[-+\d.eE]+[a-zA-Zµ]*", example="L1=7:9mm", option="--vary", many=True),
                      Ask("goal", "The edge and its frequency in GHz: dB below the best value, then rising, falling, centre or width. Several with ; between them", r"\s*[sS]\d\d[^;=]*=[^;=]*\d[^;=]*", example="S21 -3 dB falling = 5.6", option="--goal", many=True, join="; ")),
                     lambda g: [["sweep", g["file"], *band(g), *split("vary", "--vary")(g), *(["--goal", g["goal"]] if g.get("goal") else [])]], "form", (".sch", ".FCStd", ".sonx", ".kicad_pcb")),
    "script": Recipe("The whole job as a Python script, to learn from and to change. It is only written, not started",
                     (DESIGN, Ask("steps", "Steps: " + ", ".join(STEPS), "(%s)(,(%s))*" % (("|".join(STEPS),) * 2), usual="look,solve", option="--steps", choices=tuple(STEPS)),
                      Ask("band", THE_BAND.text, BAND, example=THE_BAND.example, option="--band", needed=lambda g: step("solve", "compare", "tolerances", "sizes")(g) and no_band(g)),
                      Ask("solvers", "Solvers to compare: quick, all, or names as mom25d,sonnet", NAMES, usual="quick", option="--solvers", word=False, needed=step("compare"), choices=tuple(SOLVERS)),
                      Ask("to", "Translate to, with commas between: " + ", ".join(WRITTEN), "(%s)(,(%s))*" % (("|".join(WRITTEN),) * 2), example="kicad,sonnet", option="--to", choices=tuple(WRITTEN), needed=step("translate")),
                      Ask("tolerance", "Limits, plus and minus (ask the board maker)", r"[^\W\d][\w*?]*=\S+", example=LIMITS, option="--tolerance", many=True, word=False, needed=lambda g: step("tolerances")(g) and not (Path(g.get("file", "")) / "study.toml").exists()),
                      Ask("vary", "Sizes or parts to try, NAME=START:STOP:STEP or NAME=A,B,C with a unit", r"[^\W\d]\w*=\S+", example="C1=3.3,3.9,4.7pF", option="--vary", many=True, word=False, needed=lambda g: step("sizes")(g) and not (Path(g.get("file", "")) / "sweep.toml").exists()), *FLAT),
                     lambda g: [["script", g["file"], "--steps", g.get("steps") or "look,solve", *(x for k, s in (("solvers", "compare"), ("to", "translate")) if g.get(k) and step(s)(g) for x in ("--" + k, g[k])), *band(g),
                                 *(split("tolerance", "--tolerance")(g) if step("tolerances")(g) else []), *(split("vary", "--vary")(g) if step("sizes")(g) else []), *drawing(g)]]),
    "browse": Recipe("Follow a tolerance run or sweep, look through its cases and go on with one, or type other values for the parts of a board", (Ask("file", "Results folder, or the design beside it", needed=lambda g: False),), lambda g: [["browse", *([g["file"]] if g.get("file") else [])]], "browse"),
    "new": Recipe("A starter board for KiCad: a 50 ohm line with two ports, ground and stackup",
                  (Ask("name", "Name of the new board"), Ask("er", "Dielectric constant", NUMBER, usual="4.5", option="--er"), Ask("height", "Dielectric height in mm", NUMBER, usual="1.53", option="--height"),
                   Ask("tand", "Loss tangent", NUMBER, usual="0.02", option="--tand")),
                  lambda g: [["new", g["name"], *(x for k in ("er", "height", "tand") if g.get(k) for x in ("--" + k, g[k]))]]),
    "window": Recipe("Translate with the mouse", (Ask("file", "Design", needed=lambda g: False),), lambda g: [["window", *([g["file"]] if g.get("file") else [])]], "convert"),
    "start": Recipe("One window for all of these: choose a design, see it, and click the job", (Ask("file", "Design", needed=lambda g: False),), lambda g: [["do", "start", *([g["file"]] if g.get("file") else [])]], "start"),
}
OPENS = ("window", "start", "browse")                                     # these are windows themselves and take only a design


def usage(name):
    r = RECIPES[name]
    words = " ".join(("[%s]" if a.usual or a.key == "band" or name in OPENS else "%s") % a.key.upper() + " ..." * a.many for a in r.asks if a.word)
    lines = ["usage: rf-%s %s%s" % (name, words, "" if name in OPENS else " [--window] [options of rfsolve %s]" % r.steps({a.key: "x" for a in r.asks})[0][0]), "", r.about + ".", ""]
    lines += ["  %-10s %s%s" % (a.key.upper(), a.text, " (usual: %s)" % a.usual if a.usual else ", for example " + a.example if a.example else "") for a in r.asks if a.word]
    lines += ["", "A DXF does not say its stackup, and often no ports: --height --er --tand --port X,Y --unit. It asks for them too."] if set(FLAT) <= set(r.asks) else []
    return "\n".join(lines + ["", "It asks for what is missing, shows the full rfsolve command, and starts it. The same: rfsolve do %s" % name] + ([] if name in OPENS else ["--window: fill it in and start it in a window. --form: the same, always with a field for every option."] + ["Other solvers: --solvers mom25d,sonnet. Known: %s" % ", ".join(SOLVERS)] * (name in ("solve", "compare"))))


def wrong(r, a, value, g):
    """What is wrong with an answer, or ""."""
    if a.key == "file":
        f = Path(value)
        if not f.exists():
            return "%s does not exist." % value
        if r.window == "browse":
            return ""
        if r.takes and not f.is_dir() and f.suffix.lower() not in [t.lower() for t in r.takes]:
            return "%s: this takes %s or a circuit folder. Another program's schematic first: rf-translate %s qucs" % (f.name, ", ".join(r.takes), value)
        if r.takes and f.suffix.lower() == ".kicad_pcb" and f.is_file() and not part_values.on_board(f):
            return "%s: a board without R, L or C has nothing with a name that could get other values. Sizes need a schematic or a FreeCAD model" % f.name
        if not r.takes and not table.kind(f):
            return "%s is no design that can be read. Known files: rfsolve formats. Gerber, GDSII, STEP, SVG and PDF need one step before: docs/other-formats.md" % f.name
    elif not all(re.fullmatch(a.pattern, v) for v in (value.split(a.join.strip() or None) if a.many else [value])):
        return "%s does not fit here. %s%s" % (value, a.text, ", for example " + (a.example or a.usual) if a.example or a.usual else "")
    elif a.key == "band" and not 0 < (ends := [float(x) if x.count(".") < 2 and x != "." else 0 for x in value.split(":")])[0] < ends[1]:
        return "%s: the band goes from a lower to a higher frequency in GHz, for example %s" % (value, a.example)
    return ""


def typed(name, words):
    """(what is known, options for rfsolve). Our words come first, in any order that their form makes clear; from the first option on all goes to rfsolve as it is."""
    r, cut = RECIPES[name], next((i for i, w in enumerate(words) if w.startswith("-")), len(words))
    g, mine, extra = {}, words[:cut], words[cut:]
    if extra and not mine and r.asks[0].key in ("file", "name") and name not in OPENS:
        raise SystemExit("rf-%s: the %s comes first, options of rfsolve after it. Help: rf-%s --help" % (name, "design" if r.asks[0].key == "file" else "name", name))
    for w in mine:
        a = next((a for a in r.asks if a.word and (a.key not in g or a.many) and re.fullmatch(a.pattern, w) and not (a.key == "file" and re.fullmatch(BAND, w) and not Path(w).exists())), None)
        if not a:
            raise SystemExit("rf-%s: what is %s? Help: rf-%s --help" % (name, w, name))
        g[a.key] = g[a.key] + a.join + w if a.key in g else w
    return g, extra


def given_as_option(a, extra):
    return bool(a.option) and any(x == a.option or x.startswith(a.option + "=") for x in extra)


def missing(r, g, extra):
    return [a for a in r.asks if not g.get(a.key) and not given_as_option(a, extra) and a.needed(g)]


def proposed(a, g):
    """What Enter takes: the usual answer, or for a board the band of the circuit folder that it is in."""
    return a.usual or (own_band(Path(g["file"]).parent) if a.key == "band" and g.get("file") else "")


def check(r, g):
    for a in r.asks:
        if g.get(a.key) and (why := wrong(r, a, g[a.key], g)):
            raise SystemExit(why)


def complete(name, g, extra, person):
    """Ask for the rest, or say in one line what is missing where nobody can answer."""
    r = RECIPES[name]
    check(r, g)
    for a in r.asks:
        if a not in missing(r, g, extra):
            continue
        if not person:
            if not a.usual:
                raise SystemExit("rf-%s: missing: %s%s. Help: rf-%s --help" % (name, a.text, ", for example " + a.example if a.example else "", name))
            g[a.key] = a.usual
            continue
        own = proposed(a, g)
        while True:
            value = input("%s%s: " % (a.text, " [%s]" % own if own else ", for example " + a.example if a.example else "")).strip().strip("'\"") or own
            value = os.path.expanduser(value) if a.key == "file" else value
            why = wrong(r, a, value, g) if value else "An answer is needed. Ctrl+C stops."
            if not why:
                break
            print("  " + why)
        g[a.key] = value
    return g


def commands(name, g, extra):
    """The rfsolve commands, each as a list of words. Options go to the first one."""
    steps = RECIPES[name].steps(g)
    if "--solvers" in steps[0] and any(x == "--solvers" or x.startswith("--solvers=") for x in extra):       # typed as an option: that one counts
        i = steps[0].index("--solvers")
        steps[0] = steps[0][:i] + steps[0][i + 2:]
    return [steps[0] + list(extra), *steps[1:]]


def shown(command):
    return subprocess.list2cmdline(["rfsolve", *command]) if os.name == "nt" else shlex.join(["rfsolve", *command])


def menu():
    return "\n".join("  %d  rf-%-11s %s" % (i, n, r.about) for i, (n, r) in enumerate(RECIPES.items(), 1))


def windowed(name, g, extra, form=False):
    """The window that rfsolve has for this job, or the form, which has a field for every option."""
    r = RECIPES[name]
    check(r, g)
    if form and name not in OPENS or r.window == "form" or r.window in ("study", "sweep") and g.get("file") and not Path(g["file"]).is_dir() and Path(g["file"]).suffix.lower() not in (".kicad_pcb", ".sch", ".fcstd"):      # that window opens no others
        import form_window
        return form_window.main(name, g, extra)
    more = [v for k, v in g.items() if k != "file"] + extra
    if more:
        raise SystemExit("rf-%s --window takes only the design. Type %s in the window, or use --form." % (name, " ".join(more)))
    if r.window == "browse":
        import browse_window
        return browse_window.main(g.get("file"))
    if r.window == "start":
        import start_window
        return start_window.main(g.get("file"))
    if r.window == "convert":
        import window
        return window.main([g["file"]] if g.get("file") else [])
    import study_window
    return study_window.main(g.get("file"), None, r.window)


def main(words):
    person = sys.stdin is not None and sys.stdin.isatty() and sys.stdout.isatty()
    try:
        if not words or words[0] in ("-h", "--help"):
            print("The usual jobs by name. Each one asks for what is missing; rf-solve --help and so on say more.\n\n%s\n" % menu())
            if words or not person:
                return
            names = list(RECIPES)
            x = input("Number or name, Enter to leave: ").strip().removeprefix("rf-")
            if not x:
                return
            words = [names[int(x) - 1] if x.isdecimal() and 0 < int(x) <= len(names) else x]
        name, words = words[0].removeprefix("rf-"), words[1:]
        if name not in RECIPES:
            raise SystemExit("There is no rf-%s. There are: %s" % (name, ", ".join("rf-" + n for n in RECIPES)))
        if {"-h", "--help"} & set(words):
            return print(usage(name))
        in_window = {"--window", "--form"} & set(words) or name in OPENS
        g, extra = typed(name, [w for w in words if w not in ("--window", "--form")])
        if g.get("file"):
            g["file"] = os.path.expanduser(g["file"])
        if in_window:
            return windowed(name, g, extra, "--form" in words)
        todo = commands(name, complete(name, g, extra, person), extra)
    except (EOFError, KeyboardInterrupt):
        raise SystemExit("\nStopped. Nothing was started.")
    worst = 0
    for c in todo:
        print("\n$ %s\n" % shown(c), flush=True)
        try:
            worst = subprocess.run([sys.executable, str(HERE / "main.py"), *c]).returncode or worst
        except KeyboardInterrupt:
            raise SystemExit(130)
    raise SystemExit(worst)
