"""`rf-script`, and the button "Python script" of the windows: a job as a short Python program, to learn from and to change.

The program calls the same `rfsolve` commands that the windows show, one for each step, and reads the files that they write. It uses nothing of the inside of rfsolve and nothing beside Python itself,
so a newer version does not break it. The commands come from recipes.RECIPES or from a window; here they only get names for what somebody may want to change.
"""
import os
import re
import sys
from pathlib import Path

import part_values
import recipes

STEPS = tuple(recipes.STEPS)
LISTS = {"--tolerance": "TOLERANCES", "--vary": "SIZES"}                                   # options that are repeated, and their name in the script
ONE = {"--band": "BAND", "--to": "FORMATS", "--solvers": "SOLVERS"}
DRAWING = ("--unit", "--height", "--er", "--tand", "--port")                               # what a DXF does not say
ASIDE = ("--browse", "--window", "--show")                                                 # they open something
TOLD = {"BAND": "GHz, start:stop", "FORMATS": "`rfsolve formats` lists them", "SOLVERS": "mom25d is the quick one. Others: openems, emerge, circuitrf, hertzon, and sonnet if you have it ...",
        "TOLERANCES": "plus and minus. Ask the board maker for theirs", "SIZES": "NAME=START:STOP:STEP or NAME=A,B,C with a unit", "DRAWING": "what the drawing does not say itself"}
# command: (name of its folder, heading, what it does, the function that reads its results)
KINDS = {"check": ("look", "Look at the copper", "Ports, stackup and impedances, and a picture of what a solver gets: check.png. Nothing is solved.", ""),
         "elements": ("elements", "Find the standard elements", "Which copper is a line, tee, step and so on, that a circuit simulator can calculate.", ""),
         "run": ("solve", "Solve", "The report is report.pdf. The S-parameters are beside it, a Touchstone file for each solver.", "curves"),
         "convert": ("translated", "Translate", "Files for other programs. A format that cannot hold all of the design refuses it, and says which --allow leaves that out.", "translated"),
         "study": ("tolerances", "Tolerances", "The board is solved at the limits of each value. The report has the curves and the estimated yield.", "cases"),
         "sweep": ("sizes", "Other values", "Each value is solved. The report shows every result over the value.", "cases")}
TRY = (("another band", "BAND", ""), ("another solver beside the first", "SOLVERS", ' = "mom25d,openems"'), ("another program", "FORMATS", ""), ("a tighter board", "TOLERANCES", ', for example "height=2%"'), ("more values", "SIZES", ""))

HEAD = '''"""%(title)s

Written by rfsolve %(version)s. Each step is one `rfsolve` command, the same that you would type in a terminal, and a line that
reads its results. It needs Python and the command `rfsolve`, nothing else. Change what you like.

    python %(file)s            all steps, one after another
    python %(file)s --show     only show the commands

Cases of tolerances and sizes that are solved stay: the next time only new ones are solved.
To look through the results with the mouse: rf-browse %(work)s

THINGS TO TRY, all in the first section
%(things)s"""
import csv
import math
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

# ---- 1. What you may want to change ----------------------------------------------------------------------------------

%(names)s

# ---- 2. Helpers: start a command, read what it wrote ------------------------------------------------------------------

SHOW = "--show" in sys.argv


def rfsolve(*words, go_on=False):
    """One command, as in a terminal in the folder of this script. If it fails, the script ends, or with go_on only says so."""
    words = ["rfsolve", *(str(w.relative_to(HERE)) if isinstance(w, Path) and HERE in w.parents else str(w) for w in words)]
    print("\\n$ " + (subprocess.list2cmdline(words) if os.name == "nt" else shlex.join(words)), flush=True)
    if not SHOW:
        try:
            code = subprocess.run(words, cwd=HERE).returncode
        except FileNotFoundError:
            sys.exit("There is no command rfsolve here. How to install it: https://github.com/llascari/rfdude_circuit_toolkit")
        if code and not go_on:
            sys.exit("This step failed, so the script stops here.")
        if code:
            print("NOT EVERYTHING in this step worked: see above. The script goes on.")
'''
PARTS = {"each": '''

def each(option, values):
    """["a", "b"] as: option a option b"""
    return [word for v in values for word in (option, v)]
''', "curves": '''

def touchstone(file):
    """(frequencies in GHz, S) of a Touchstone file. S[k][1][0] is S21 at frequency k, a complex number without a unit."""
    ports = int(re.search(r"\\.s(\\d+)p$", file.name)[1])
    unit, form, numbers = 1.0, "MA", []
    for line in file.read_text(encoding="utf-8").splitlines():
        line = line.split("!")[0].split()
        if line and line[0] == "#":
            unit, form = {"HZ": 1e-9, "KHZ": 1e-6, "MHZ": 1e-3, "GHZ": 1.0}[line[1].upper()], line[3].upper()
        else:
            numbers += map(float, line)
    f, S, n = [], [], 1 + 2 * ports * ports
    for k in range(0, len(numbers), n):
        row = []
        for a, b in zip(numbers[k + 1:k + n:2], numbers[k + 2:k + n:2]):
            row.append(complex(a, b) if form == "RI" else (10 ** (a / 20) if form == "DB" else a) * complex(math.cos(math.radians(b)), math.sin(math.radians(b))))
        s = [row[i * ports:(i + 1) * ports] for i in range(ports)]
        f.append(numbers[k] * unit)
        S.append([list(x) for x in zip(*s)] if ports == 2 else s)          # a file with two ports has the order S11 S21 S12 S22
    return f, S


def curves(folder):
    """The best |S21| of each solver, and where it is 3 dB below that, on straight lines between the solved points."""
    for file in sorted(folder.glob("*.s*p")):
        if SHOW or not re.search(r"\\.s\\d+p$", file.name) or file.stem == "copper":          # that one is the board without its parts
            continue
        f, S = touchstone(file)
        i, name = (1, "S21") if len(S[0]) > 1 else (0, "S11")
        dB = [20 * math.log10(max(abs(s[i][0]), 1e-9)) for s in S]
        best = max(dB) if i else 0.0
        edges = [f[k] + (f[k + 1] - f[k]) * (best - 3 - dB[k]) / (dB[k + 1] - dB[k]) for k in range(len(f) - 1) if (dB[k] - best + 3) * (dB[k + 1] - best + 3) < 0]
        print("%-12s |%s| %s %.2f dB; %s at: %s GHz" % (file.stem, name, "best" if i else "lowest", best if i else min(dB), "3 dB below the best" if i else "-3 dB", ", ".join("%.4g" % x for x in edges) or "no"))
''', "cases": '''

def cases(folder):
    """The newest table of a tolerance study or sweep: each result of the nominal board, and its lowest and highest value in all cases."""
    if SHOW:
        return
    file = max(folder.glob("report_*/results.csv"), default=None)
    if not file:
        return print("No results yet. Projects for Sonnet are solved by you, or with --solve.")
    with open(file, newline="", encoding="utf-8") as h:
        rows = list(csv.DictReader(h))                              # rows[0] is the nominal board; rows[1]["case"] the name of the next one
    print("%-40s %10s %10s %10s" % ("%d cases" % len(rows), "nominal", "lowest", "highest"))
    for name in rows[0]:
        if re.search(r"\\((dB|GHz)\\)$|, dB$", name):
            v = [float(r[name]) for r in rows if r[name]]
            if v:
                print("%-40s %10s %10.4g %10.4g" % (name, rows[0][name] or "-", min(v), max(v)))
''', "translated": '''

def translated(folder):
    """What became of each format."""
    if SHOW or not (folder / "report.csv").exists():
        return
    with open(folder / "report.csv", newline="", encoding="utf-8") as h:
        for r in csv.DictReader(h):
            print("%-12s %-20s %s" % (r["format"], r["state"], r["file"] or r["text"]))
'''}
OWN = {"run": '''
# For example the same board with other parts, which no window does in one go:
#
# for value in ("3.3pF", "3.9pF", "open"):
#     rfsolve("run", DESIGN, %(band)s"--solvers", "mom25d", "--part", "C1=" + value, "--out", WORK / ("C1-" + value))
#     curves(WORK / ("C1-" + value))
''', "": '''
# Any other command: `rfsolve` alone lists them, `rfsolve run --help` the options of one.
#
# rfsolve("check", DESIGN)
'''}


def folder_of(words):
    return words[words.index("--out") + 1] if "--out" in words else None


def positional(words):
    """How many designs stand behind the command, before its first option."""
    return next((i for i, w in enumerate(words[1:]) if w.startswith("-")), len(words) - 1)


def text(commands, file):
    """The script. commands: words behind `rfsolve`, as the windows show them. file: where it will be; paths are told from there, so that the folder can move."""
    file = Path(file).resolve()
    commands = [[str(w) for w in c if w not in ASIDE] for c in commands]
    commands = [c for i, c in enumerate(commands) if c[0] in KINDS and c not in commands[:i]]
    if not commands:
        raise SystemExit("There is no script for this job.")
    there = lambda p: os.path.relpath(p, file.parent).replace(os.sep, "/") if Path(p).resolve().is_relative_to(file.parent) else None

    def path(p):
        near = there(p)
        return "Path(%s)" % quoted(str(Path(p).resolve())) if near is None else "HERE" if near == "." else "HERE / " + quoted(near)

    def told(w):
        """A word of a command. Names of files hold in the folder of the script too."""
        n, eq, v = w.partition("=")
        if eq and all(part_values.FILE.search(x) for x in v.split(",")):
            return quoted(n + eq + ",".join(there(x) or str(Path(x).resolve()) if Path(x).exists() else x for x in v.split(",")))
        if re.search(r"[./\\]", w) and not w.startswith("-") and not re.fullmatch(r"[\d.:,\s-]+", w) and Path(w).exists():
            return path(w)
        return quoted(w)

    designs = list(dict.fromkeys(tuple(c[1:1 + positional(c)]) for c in commands))
    if len(designs) > 1:
        raise SystemExit("One script is for one design.")
    many, names, used = len(designs[0]) != 1, {}, {}
    names["DESIGNS" if many else "DESIGN"] = "[%s]" % ", ".join(map(path, designs[0])) if many else path(designs[0][0])
    for c in reversed(commands):                                                            # the later step gives the name its value: `compare` names more solvers than `solve`
        for o, n in ONE.items():
            if o in c and n not in used:
                used[n] = c[c.index(o) + 1]
        for o, n in LISTS.items():
            v = repeated(c, o)
            if v and n not in used:
                used[n] = v
        flat = [w for o in DRAWING for x in repeated(c, o) for w in (["%s=%s" % (o, x)] if x.startswith("-") else [o, x])] if c[0] != "new" else []
        if flat and "DRAWING" not in used:
            used["DRAWING"] = flat
    for n in ("BAND", "SOLVERS", "FORMATS", "TOLERANCES", "SIZES", "DRAWING"):
        if n in used:
            names[n] = "[%s]" % ", ".join(told(x) for x in used[n]) if isinstance(used[n], list) else quoted(used[n])
    stem = Path(designs[0][0]).resolve().stem
    work = "%s_job_results" % (stem if not many else file.stem)
    names["WORK"] = "HERE / " + quoted(work)
    notes = dict(TOLD, WORK="all results go here, a folder for each step")
    wide = max(len("%s = %s" % x) for x in names.items() if len(x[1]) < 60)
    lines = ["%-*s  # %s" % (wide, "%s = %s" % (n, v), notes[n]) if n in notes else "%s = %s" % (n, v) for n, v in names.items()]

    steps, needs, taken = [], ["each"] * any(n in used for n in LISTS.values()), set()
    for number, c in enumerate(commands, 1):
        name, title, about, reader = KINDS[c[0]]
        if c[0] == "run" and "," in (c[c.index("--solvers") + 1] if "--solvers" in c else ","):
            name, title = "compare", "Solve with several solvers, and compare"
            about += " summary.txt says how far they are apart."
        while name in taken:
            name += "_2"
        taken.add(name)
        call, rest, out = [quoted(c[0]), "*DESIGNS" if many else "DESIGN"], c[1 + positional(c):], folder_of(c)
        done = set()
        while rest:
            w = rest.pop(0)
            o, eq, v = w.partition("=")
            if o == "--out":
                rest.pop(0) if not eq else None
            elif o in DRAWING and used.get("DRAWING"):
                rest.pop(0) if not eq else None
                call += ["*DRAWING"] if "d" not in done else []
                done.add("d")
            elif o in LISTS and repeated(c, o) == used[LISTS[o]]:
                rest.pop(0) if not eq else None
                call += ["*each(%s, %s)" % (quoted(o), LISTS[o])] if o not in done else []
                done.add(o)
            elif w in ONE and rest and rest[0] == used[ONE[w]]:
                rest.pop(0)
                call += [quoted(w), ONE[w]]
            else:
                call.append(told(w))
        if c[0] == "convert" and designs[0][0].endswith(".toml"):                           # a job file names its own folder
            import convert
            out = out or str(Path(designs[0][0]).resolve().parent / convert.load(designs[0][0]).get("out", "converted"))
            where = path(out)
        else:
            where = "WORK / " + quoted(name) if not out else path(out)
            call += [quoted("--out"), where]
        if c[0] == "convert" or name.startswith("compare"):                                 # one format or solver that cannot do it does not stop the rest
            call.append("go_on=True")
        steps.append("# ---- %d. %s %s\n# %s\n\nrfsolve(%s)\n%s" % (number + 2, title, "-" * max(3, 111 - len(title) - len(str(number + 2))), about, ", ".join(call), "%s(%s)\n" % (reader, where) if reader else ""))
        needs += [reader] if reader else []
    kinds = [c[0] for c in commands]
    own = OWN["run"] % dict(band='"--band", BAND, ' if "BAND" in names else "") if "run" in kinds and not many else OWN[""].replace("DESIGN", "*DESIGNS" if many else "DESIGN")
    things = ["    %-36s %s%s" % (what, n, more) for what, n, more in TRY if n in names]
    head = HEAD % dict(title="%s: %s." % (stem if not many else "%d designs" % len(designs[0]), ", ".join(KINDS[k][1].lower() for k in dict.fromkeys(kinds))), version=Path(__file__).with_name("VERSION").read_text(encoding="utf-8").strip(), file=file.name, work=work,
                       things="".join(x + "\n" for x in things) or "    an option more in a command: `rfsolve run --help` lists them\n", names="\n".join(lines))
    return head + "".join(PARTS[k] for k in dict.fromkeys(needs)) + "\n\n" + "\n".join(steps) + "\n# ---- %d. Your own steps %s\n" % (len(commands) + 3, "-" * 95) + own


def quoted(w):
    """In double quotes, as the rest of the script."""
    return '"%s"' % w.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def repeated(words, option):
    out = []
    for i, w in enumerate(words):
        if w == option and i + 1 < len(words):
            out.append(words[i + 1])
        elif w.startswith(option + "="):
            out.append(w.partition("=")[2])
    return out


def proposed(design):
    """Beside the design, or in its circuit folder."""
    p = Path(design).resolve()
    return (p if p.is_dir() else p.parent) / (re.sub(r"[^\w.-]", "_", p.stem) + "_job.py")


def write(commands, file, force=False):
    file = Path(file).expanduser().resolve()
    if file.exists() and not force:
        raise SystemExit("%s exists, and may hold your changes. --force writes it again; --out FILE gives another name." % file)
    t = text(commands, file)
    file.write_text(t, encoding="utf-8")
    return file


def command(a):
    """`rfsolve script`: the steps by name."""
    steps = [s.strip() for s in a.steps.split(",") if s.strip()]
    if not steps or set(steps) - set(STEPS):
        raise SystemExit("--steps %s: possible are %s" % (a.steps, ", ".join(STEPS)))
    if not Path(a.design).exists():
        raise SystemExit("%s does not exist." % a.design)
    g = dict(file=str(Path(a.design).resolve()), band=a.band, to=a.to, solvers=a.solvers, tolerance=" ".join(a.tolerance or []), vary=" ".join(a.vary or []), unit=a.unit, height=a.height, er=a.er, tand=a.tand, port=" ".join(a.port or []))
    g, commands = {k: v for k, v in g.items() if v}, []
    for s in STEPS:
        if s in steps:
            r = recipes.RECIPES[s]
            mine = {k: v for k, v in g.items() if k in {x.key for x in r.asks} and (s, k) != ("solve", "solvers")}             # --solvers is for the step that compares
            for x in recipes.missing(r, mine, []):
                if not x.usual:
                    raise SystemExit("%s: missing: %s%s (%s)" % (s, x.text, ", for example " + x.example if x.example else "", x.option or "the design"))
                mine[x.key] = x.usual
            recipes.check(r, mine)
            commands += recipes.commands(s, mine, [])
    file = write(commands, a.out or proposed(a.design), a.force)
    print("%s\n\nOnly show its commands: python %s --show\nRun it:                 python %s" % (file, file.name, file.name))


if __name__ == "__main__":
    sys.exit("Use: rfsolve script")
