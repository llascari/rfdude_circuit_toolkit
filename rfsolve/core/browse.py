"""`rfsolve browse`, `rf-browse`: the cases of a finished study or sweep, one by one, or one run of `rf-solve` to try other values of its parts. It only reads; the one thing that it writes is a copy of a chosen variant, as a new design.

A report folder says what was found (results.csv). The curve and copper of a case stay beside it: a sweep keeps each variant as a design of its own, the cases of a study can be solved again with
other settings. So a curve is shown only if it gives the value that the report has for it. The window is browse_window.py.
"""
import csv
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

import live
import part_values
import study
import sweep
from formats import table

ENDS = ("_study", "_sweep")
RUN = "_results"                                       # the folder of one run
HERE = Path(__file__).resolve().parent
PARTIAL = "so_far.json"                                # in the folder of a report that was made before all was solved
ALONE = ("--solve", "--fleet", "--browse", "--show", "--window", "--list")           # of the command of a run: not for a report on it
SOLVED, WORKS, WAITS, FAILED = "solved", "solving", "waiting", "FAILED"


@dataclass
class Column:
    name: str
    unit: str                                           # "" is linear, without a unit
    given: bool                                         # a value that was chosen, not a result
    path: str = ""                                      # S21, for a result


@dataclass
class Case:
    name: str
    values: dict = field(default_factory=dict)          # {column: number or None}


def folders(place):
    """What belongs to a place, the newest first: report folders, and before them the output folder of a run that is working or has no report yet. The place: a report, a results folder, a folder with some of them, or a design with its results beside it."""
    p = Path(place).resolve()
    ok = lambda f: (f / "results.csv").is_file()
    if p.is_dir() and ok(p):
        return [p]
    if p.is_file():
        near = [d for d in p.parent.iterdir() if d.is_dir() and d.name.startswith(p.stem) and d.name.endswith((*ENDS, RUN))]
    elif p.is_dir():
        near = [p, *(d for d in p.glob("*") if d.is_dir()), *(d for d in p.glob("*/*") if d.is_dir() and d.name.endswith((*ENDS, RUN)))]
    else:
        raise SystemExit("%s does not exist." % place)
    when = lambda r: time.strftime("report_%Y%m%d%H%M%S", time.localtime((r / "run.json").stat().st_mtime)) if is_run(r) else r.name
    done = sorted({r for d in near for r in study.reports(d) if ok(r)} | {d for d in near if is_run(d)}, key=lambda r: (when(r), str(r)), reverse=True)
    return sorted({d for d in near if unfinished(d)}, key=lambda d: live.read(d)["started"], reverse=True) + done


def unfinished(out):
    """Is a run working here, or did it end without its report?"""
    p = live.read(out)
    if not p:
        return False
    return live.running(out) or not any((r / "results.csv").stat().st_mtime >= (p["when"] or p["started"]) for r in study.reports(out) if (r / "results.csv").exists() and not (r / PARTIAL).exists())


def is_run(folder):
    """One run with mom25d of a board with R, L or C: its copper is kept, so that other values can be tried."""
    return (folder / "run.json").is_file() and (folder / "copper.json").is_file() and (folder / "mom25d.json").is_file()


def opened(place):
    """The cases of a folder that `folders` named."""
    if is_run(Path(place)):
        return Single(place)
    return Results(place) if (Path(place) / "results.csv").is_file() else Live(place)


def beside(place):
    """The window as a program of its own, which stays when this one ends."""
    return subprocess.Popen([sys.executable, str(HERE / "main.py"), "browse", str(place)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def partial(out, tell=lambda t: None):
    """A report on the cases that are solved so far. Made from a copy, so that a run that is working is not touched. Returns its folder."""
    out, p = Path(out).resolve(), live.read(out)
    if not p:
        raise SystemExit("%s holds no run that can be reported on." % out)
    with tempfile.TemporaryDirectory(prefix="rfsolve-so-far-") as t:
        copy, n = Path(t) / out.name, 0
        (copy / "cases").mkdir(parents=True)
        if p["solver"] == "sonnet":
            known = {c for c, _ in p["cases"]}                                                  # not the working files of a run that goes on
            shutil.copytree(out / "sonnet", copy / "sonnet", ignore=lambda at, names: [x for x in names if (Path(at) / x).is_dir() and (Path(at) != out / "sonnet" or x not in known) or x.endswith(".em.txt")])      # with its times, which say what belongs together
            n = sum(has(out, p, c) for c, _ in p["cases"])
        for name, key in p["keys"].items():
            here = out / "cases" / name
            if solved(here, key):
                (copy / "cases" / name).mkdir()
                for f in here.iterdir():
                    if f.is_file():
                        shutil.copy2(f, copy / "cases" / name / f.name)
                n += 1
        shutil.copy(out / (p["kind"] + ".toml"), Path(t) / "settings.toml")
        words = [w for w in p["argv"] if w not in ALONE]
        words = [w for i, w in enumerate(words) if w != "--on" and (i == 0 or words[i - 1] != "--on")]
        tell("Making a report on %d of %d cases …" % (n, len(p["cases"])))
        q = subprocess.run([sys.executable, str(HERE / "main.py"), *words, "--settings", str(Path(t) / "settings.toml"), "--out", str(copy), "--so-far"], cwd=p["cwd"], capture_output=True, text=True, encoding="utf-8",
                           env=dict(os.environ, RFSOLVE_NO_UPDATE_CHECK="1", PYTHONUTF8="1"), stdin=subprocess.DEVNULL)
        made = study.reports(copy)
        if q.returncode or not made:
            raise SystemExit("No report: %s" % ((q.stderr or q.stdout).strip().splitlines() or ["no message"])[-1])
        (made[-1] / PARTIAL).write_text(json.dumps(dict(solved=n, of=len(p["cases"]))), encoding="utf-8")
        to = study.report_folder(out)
        shutil.copytree(made[-1], to, dirs_exist_ok=True)
        for f in to.glob(made[-1].name + ".*"):                                              # a report has the name of its folder
            f.rename(to / (to.name + f.suffix))
        return to


def solved(here, key):
    try:
        return (here / "key").read_text() == key
    except OSError:
        return False


def has(out, p, name):
    """Is this case of the run p solved? In Sonnet: is there a result that is not older than its project?"""
    if p["solver"] != "sonnet":
        return solved(out / "cases" / name, p["keys"].get(name))
    own = out / "sonnet" / name
    file = next(own.glob("*.sonx"), None) if own.is_dir() else out / "sonnet" / (name + ".sonx")
    try:
        return any(f.stat().st_mtime_ns >= file.stat().st_mtime_ns for f in file.parent.glob(("*" if own.is_dir() else name) + ".s*p") if re.fullmatch(r"\.s\d+p", f.suffix))
    except (OSError, AttributeError):
        return False


class Results:
    """One report: its columns and cases, and on request the curve and copper of a case."""
    def __init__(self, report):
        self.report, self.out = Path(report), Path(report).parent
        self.kind = "sweep" if (self.report / "sweep.toml").exists() else "study"
        try:
            self.settings = tomllib.loads((self.report / (self.kind + ".toml")).read_text(encoding="utf-8"))
            with open(self.report / "results.csv", newline="", encoding="utf-8") as f:
                head, *rows = list(csv.reader(f))
        except (OSError, ValueError) as e:
            raise SystemExit("%s is no report that can be read: %s" % (self.report, e))
        self.fill(head, rows)
        self._nets = {}
        try:
            self.part = json.loads((self.report / PARTIAL).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.part = None

    def fill(self, head, rows):
        """Columns and cases from a table as in results.csv."""
        self.columns, scale = [], {}
        for h in head[1:]:
            c, scale[h] = self._column(h)
            self.columns.append((h, c))
        self.cases = []
        for r in rows:
            values = {}
            for (h, c), x in zip(self.columns, r[1:]):
                values[c.name] = float("%.9g" % (float(x) * scale[h])) if x else None
            self.cases.append(Case(r[0], values))
        self.columns = [c for _, c in self.columns]
        if not self.cases or self.cases[0].name != "nominal":
            raise SystemExit("%s has no nominal case." % self.report)
        self.nominal = self.cases[0]
        same = lambda c: len({x.values[c.name] for x in self.cases}) == 1
        self.columns = [c for c in self.columns if not (c.given and same(c))]                # what nobody changed

    def _column(self, h):
        m = re.fullmatch(r"(.+) \(SI\)", h)
        if m:                                                                               # in the unit that was typed
            text = str(self.settings.get("sweep", {}).get(m[1], {}).get("values", ""))
            unit = sweep.values(text, m[1])[1] if text else ""
            return Column(m[1], unit, True), 1 / sweep.LENGTH[unit]
        if h in study.VARY:
            return Column(h, study.VARY[h][1], True), 1
        m = re.fullmatch(r"(\S+) \(([GMkmunpf]?(?:ohm|H|F))\)", h)
        if m:                                                                               # R, L or C of the board
            return Column(m[1], m[2], True), 1
        m = re.fullmatch(r"(margin .+), dB", h)
        if m:
            return Column(m[1], "dB", False, (re.search(r"S\d\d", h) or [""])[0]), 1
        m = re.fullmatch(r"(.+) \((dB|GHz)\)", h)
        if m:
            return Column(m[1], m[2], False, m[1][:3]), 1
        return Column(h, "", self.kind == "study", ""), 1                                     # a name of a Sonnet project

    def case(self, name):
        return next((c for c in self.cases if c.name == name), None)

    @property
    def paths(self):
        return list(dict.fromkeys(c.path for c in self.columns if c.path))

    @property
    def curves(self):
        """All S-parameters that the files hold, S11, S21 and so on, or only those of the report if there is no file."""
        try:
            n = min(9, self.net("nominal")[0].nports)
        except SystemExit:
            return self.paths
        return ["S%d%d" % (i, j) for j in range(1, n + 1) for i in range(1, n + 1)]

    def places(self, name):
        """Where the files of a case can be, the safest first."""
        return [p for p in (self.report / "designs" / name, self.out / "cases" / name, self.out / "sonnet" / name, self.out / "sonnet") if p.is_dir()]

    def _touchstone(self, name):
        for p in self.places(name):
            for f in sorted(p.glob(name + ".s*p" if p.name == "sonnet" else "*.s*p")):
                if re.fullmatch(r"\.s\d+p", f.suffix) and f.stem != "copper":           # that is the board without its parts
                    yield f

    def net(self, name):
        """(the S-parameters of a case, where they are). SystemExit says why there are none."""
        if name in self._nets:
            return self._nets[name][:2]
        import skrf
        known, other = self.case(name).values, False
        for f in self._touchstone(name):
            try:
                n = skrf.Network(str(f))
                best = {p + e: (p, k) for p in self.paths for e, k in ((" best", max), (" lowest", min))}
                fits = all(math.isclose(float(k(study.curve(n, p)[1])), known[c], abs_tol=2e-3) for c, (p, k) in best.items() if known.get(c) is not None)
            except Exception:                                                               # half written, or of other ports
                continue
            if fits:
                self._nets[name] = (n, f)
                return n, f
            other = True
        raise SystemExit("%s was solved again with other settings since this report. Its curve is gone; the numbers of the report stay." % name if other else "There is no curve of %s beside this report." % name)

    def curve(self, name, path):
        return study.curve(self.net(name)[0], path)

    def copper(self, name):
        """(copper, ports, vias) as the solver got them, of exactly the case whose curve is shown."""
        import design
        f = self.net(name)[1]
        here = f.parent
        try:
            if here.parent.name == "designs" and not (here / "board.json").exists():         # the same board, prepared, in the folder of the cases, if nobody solved it again
                twin = self.out / "cases" / name
                if any(x.read_bytes() == f.read_bytes() for x in twin.glob("*" + f.suffix)):
                    here = twin
            if (here / "board.json").exists():
                import main
                import sys
                sys.path.insert(0, str(main.HOME / "rfsim" / "plugins"))
                from solverenv import split_rings
                d = design.load(here / "board.json", split_rings)
                return d.copper, d.ports, d.vias
            sonnet = here / (name + ".sonx") if here.name == "sonnet" else next(iter(here.glob("*.sonx")), None)
            file = sonnet or next(iter(here.glob("*.kicad_pcb")))
            l = table.read(here if (here / "circuit.toml").exists() else file)[0][0]
            d = design.of_layout(l)
            return d.copper, d.ports, d.vias
        except (Exception, SystemExit) as e:
            raise SystemExit("The copper of %s cannot be drawn: %s" % (name, e or "its board is not here"))

    def _board(self, name):
        """(the prepared board of a case, a folder that keeps its copper). SystemExit says why there is none."""
        f = self.net(name)[1]
        for here in dict.fromkeys((f.parent, self.out / "cases" / name)):
            try:
                model = json.loads((here / "board.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not part_values.every(model):
                raise SystemExit("This board has no R, L or C.")
            for copper in part_values.with_copper(model, [here, *sorted(x.parent for x in (self.out / "cases").glob("*/copper.json"))]):
                got = part_values.again(model, copper)
                if got and got[1].shape == (n := self.net(name)[0]).s.shape and abs(got[1] - n.s).max() < 1e-4:       # else it was solved again with other settings since
                    return model, copper
        raise SystemExit("Other values can be tried where mom25d solved the board: it keeps the copper without its parts. %s has no such copper." % name)

    def parts(self, name):
        """{part: (its value in this case, R, L, C or "")}."""
        return {e["ref"]: (part_values.words(e), e.get("type") or "") for e in part_values.every(self._board(name)[0])}

    def tried(self, name, typed):
        """The S-parameters of a case with other values for its parts, {"C1": "4.7pF"}. The copper is not solved again."""
        import skrf
        model, copper = self._board(name)
        part_values.put(model, ["%s=%s" % x for x in typed.items()])
        f, s = part_values.again(model, copper)
        return skrf.Network(f=f, s=s, z0=50, f_unit="hz")

    def measured(self, net):
        """{result: number or None} of any curve, the same results as in the table."""
        if not hasattr(self, "_what"):
            self._what = study.looked_for(self.net("nominal")[0], self._settings())
        return study.measure(net, self._what)

    def _settings(self):
        return (sweep if self.kind == "sweep" else study).settings(self.report / (self.kind + ".toml"))

    def design(self, name):
        """The files of a variant that can be used as a design. SystemExit says why not."""
        if self.kind == "study":
            raise SystemExit("A tolerance case is a board as it may come from the maker, not a design to go on with. The design is the nominal one.")
        here = self.report / "designs" / name
        if here.is_dir():
            return sorted(f for f in here.iterdir() if f.is_file())
        project = next(iter((self.out / "sonnet" / name).glob("*.sonx")), None)
        if not project:
            raise SystemExit("There is no design of %s beside this report." % name)
        return [project, self.net(name)[1]]                                                  # says so if it was made again since

    def save(self, name, to):
        """A copy of a variant as a new design in the new folder `to`. Returns the file to open."""
        files, to = self.design(name), Path(to).expanduser().resolve()
        if to.exists() and (not to.is_dir() or any(to.iterdir())):
            raise SystemExit("%s exists. Nothing is written over: choose a new folder." % to)
        to.mkdir(parents=True, exist_ok=True)
        for f in files:
            shutil.copy(f, to / f.name)
        return next(to / f.name for e in (".FCStd", ".sonx", ".sch", ".kicad_pcb") for f in files if f.suffix == e)

    def proposed(self, name):
        """A name for the new folder, beside the results."""
        return self.out.with_name("%s_%s" % (re.sub("(%s)$" % "|".join(ENDS), "", self.out.name), re.sub(r"[^\w.-]", "_", name)))


class Single(Results):
    """One run of `rf-solve`: a table with one case, to try other values of its parts."""
    def __init__(self, folder):
        import skrf
        self.report = self.out = Path(folder)
        self.kind, self.part, self.settings = "run", None, {}
        try:
            self.how = json.loads((self.out / "run.json").read_text(encoding="utf-8"))
            f = next(f for f in sorted(self.out.glob("mom25d.s*p")))
            self._nets = {"nominal": (skrf.Network(str(f)), f)}
        except (OSError, ValueError, StopIteration):
            raise SystemExit("%s is no result of mom25d that can be read." % self.out)
        what = study.looked_for(self._nets["nominal"][0], self._settings())
        got = study.measure(self._nets["nominal"][0], what)
        self.fill(["case", *("%s (%s)" % (k, v[4]) for k, v in what.items())], [["nominal", *("" if got[k] is None else "%.6g" % got[k] for k in what)]])

    def _settings(self):
        return study.settings()

    def design(self, name):
        raise SystemExit("This is one run of the design itself. Other values of its parts: type them at the right.")


class Live(Results):
    """A run that is working, or ended without its report: the same table, with the state of each case. `refresh` looks again."""
    def __init__(self, out):
        self.report = self.out = Path(out)
        self._nets, self._seen, self.states, self.part = {}, None, {}, None
        self.refresh()

    def refresh(self):
        """Look again. True if a case was solved or the run is another one."""
        import skrf
        p = live.read(self.out)
        if not p:
            raise SystemExit("%s holds no run." % self.out)
        new_run = not self._seen or self._seen[0] != p["started"]
        self.progress, self.kind, self.running = p, p["kind"], live.running(self.out)
        if new_run:
            self._nets = {}
        done = []
        for n, _ in p["cases"]:
            f = next((f for f in self._touchstone(n)), None) if has(self.out, p, n) and not (self.running and n == p["now"]) else None      # not while it is being written
            if f and (n not in self._nets or self._nets[n][2] != f.stat().st_mtime_ns):
                try:
                    self._nets[n] = (skrf.Network(str(f)), f, f.stat().st_mtime_ns)
                except Exception:                                                           # it is being written: the next look
                    f = None
            if f:
                done.append(n)
            else:
                self._nets.pop(n, None)
        self.states = {n: (SOLVED, "") if n in done else (FAILED, p["failed"][n]) if n in p["failed"] else (WORKS, "") if self.running and (n == p["now"] or p["fleet"]) else (WAITS, "") for n, _ in p["cases"]}
        seen = (p["started"], tuple(done), tuple(self._nets[n][2] for n in done))
        if seen == self._seen:
            return False
        self._seen = seen
        if new_run:
            file = self.out / (self.kind + ".toml")
            self.__dict__.pop("_what", None)
            self.settings, self.s = tomllib.loads(file.read_text(encoding="utf-8")), (sweep if self.kind == "sweep" else study).settings(file)
        self._measure(p["cases"])
        return True

    def _measure(self, cases):
        nets, what, got = {n: x[0] for n, x in self._nets.items()}, {}, {}
        if "nominal" in nets:
            what = study.looked_for(nets["nominal"], self.s)
        if self.kind == "sweep":
            names = {n: (None, v) for n, v in json.loads((self.out / "names.json").read_text(encoding="utf-8")).items()}
            on = list(dict.fromkeys(k for _, c in cases for k in c))
            given = ["%s (SI)" % n for n in on]
            start = lambda c: ["%.9g" % c.get(k, names[k][1]) for k in on]
            if what:
                got = sweep.measured({n: x for n, x in nets.items() if n != "mesh"}, [c for c in cases if c[0] != "mesh"], what, names, self.s)
        else:
            base = json.loads((self.out / "nominal.json").read_text(encoding="utf-8"))
            try:
                parts = json.loads((self.out / "parts.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):                                                     # a study of an older version
                parts = {}
            given = [n for n in study.VARY if n not in parts] + list(parts)
            start = lambda c: ["%.6g" % (base[k] + c.get(k, 0)) for k in given]
            got = {n: study.measure(x, what) for n, x in nets.items()} if what else {}
        self.fill(["case", *("%s (%s)" % (n, parts[n][2]) if self.kind == "study" and n in parts else n for n in given), *("%s (%s)" % (k, v[4]) for k, v in what.items())], [[n, *start(c), *("" if (v := got.get(n, {}).get(k)) is None else "%.6g" % v for k in what)] for n, c in cases])
        self.odd = [n for n, x in nets.items() if self._power(x) > 1.02]

    @staticmethod
    def _power(net):
        """The largest sum of |S|^2 at one port, linear: above 1 the board would make power."""
        return float((abs(net.s) ** 2).sum(axis=1).max())

    def seconds(self, name):
        if name in self.progress.get("took", {}):
            return self.progress["took"][name]
        try:
            return json.loads((self.out / "cases" / name / (self.progress["solver"] + ".json")).read_text(encoding="utf-8"))["seconds"]
        except (OSError, ValueError, KeyError):
            return None

    def counts(self):
        return [sum(s == k for s, _ in self.states.values()) for k in (SOLVED, FAILED, WAITS)]

    def left(self):
        """Seconds until the end, from the cases that were solved, or None."""
        p = self.progress
        took = [t for n in self.states if self.states[n][0] == SOLVED and n not in p["there"] for t in [self.seconds(n)] if t]
        if not took or not self.running or p["fleet"]:
            return None
        each = sum(took) / len(took)
        return max(0, each - (time.time() - p["since"]) if p["since"] else 0) + each * self.counts()[2]

    def state(self):
        """(running, solved, stopped, failed or report; in words)."""
        p, (n, bad, _) = self.progress, self.counts()
        so = "%d of %d cases solved%s" % (n, len(self.states), ", %d FAILED" % bad if bad else "")
        if self.running:
            if p["fleet"]:
                return "running", so + ". On other computers: results come here when all have ended"
            w = live.Run.wanted(self)
            return "stopping" if w else "running", so + (". Now: %s, for %s" % (p["now"], lasts(time.time() - p["since"])) if p["now"] else "") + (
                ". Stops %s" % ("after this case" if w == "after" else "now") if w else ". About %s left" % lasts(self.left()) if self.left() is not None else "")
        if p["ended"] == "solved":
            return "writing" if time.time() - p["when"] < 120 else "failed", so + (". The report is being written" if time.time() - p["when"] < 120 else ". There is no report. Press Report now")
        if p["ended"] == live.WAITING:
            return "sonnet", so + ". The others wait for Sonnet: results appear here"
        if p["ended"] == "stopped":
            return "stopped", so + ". The same command goes on from here"
        return "failed", so + (". The run ended with an error" if p["ended"] else ". The run ended without a word: closed, or the computer was switched off. The same command goes on from here")

    def solve(self):
        """Start the command of this run again, with Sonnet. Returns the process and the file with what it says. It goes on when the window is closed."""
        p, said = self.progress, self.out / "command.txt"
        with open(said, "w", encoding="utf-8") as f:
            return subprocess.Popen([sys.executable, str(HERE / "main.py"), *(w for w in p["argv"] if w not in ALONE), "--solve"], cwd=p["cwd"], stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT,
                                    env=dict(os.environ, PYTHONUNBUFFERED="1", PYTHONUTF8="1", RFSOLVE_NO_UPDATE_CHECK="1"), start_new_session=True), said

    def _settings(self):
        return self.s

    def design(self, name):
        raise SystemExit("Press Report now first: a report keeps each variant as a design." if self.kind == "sweep" else "A tolerance case is a board as it may come from the maker, not a design to go on with.")


def logs_of(out, name):
    """What the solver of a case said, and its own files, the one that changed last first."""
    own = Path(out) / "sonnet" / name
    flat = Path(out) / "sonnet" / (name + ".em.txt")
    return logs(Path(out) / "cases" / name) + (logs(own) if own.is_dir() else [flat] if flat.exists() else [])


def logs(here):
    found = [f for f in Path(here).rglob("*") if f.is_file() and f.suffix.lower() in (".txt", ".log", ".out", ".err") and f.stat().st_size] if Path(here).is_dir() else []
    return sorted(found, key=lambda f: (f.name != "run.txt", -f.stat().st_mtime))


def tail(file, most=60000):
    """The end of a log."""
    try:
        with open(file, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - most))
            return ("… the last %d kB …\n" % (most // 1000) if size > most else "") + f.read().decode("utf-8", "replace")
    except OSError:
        return ""


def lasts(seconds):
    return "%d s" % seconds if seconds < 90 else "%d min" % round(seconds / 60) if seconds < 5400 else "%.1f h" % (seconds / 3600)


def shown(x):
    return "" if x is None else "%.5g" % x


def title(c, change=False):
    return c.name + (" [%s]" % c.unit if c.unit else "" if c.given else " [linear]") + (", change" if change and not c.given else "")


def keeps(case, filters):
    """filters: [(column, from or None, to or None)]. A case without that result is left out."""
    return all((v := case.values.get(n)) is not None and (a is None or v >= a) and (b is None or v <= b) for n, a, b in filters)


def text(r):
    """The table for a terminal."""
    rows = [["case"] + [title(c) for c in r.columns]] + [[c.name] + [shown(c.values[k.name]) for k in r.columns] for c in r.cases]
    if isinstance(r, Live):
        rows = [x + ["state"] if i == 0 else x + [" ".join(filter(None, r.states[x[0]]))] for i, x in enumerate(rows)]
    wide = [max(len(x[i]) for x in rows) for i in range(len(rows[0]))]
    return "%s\n%s%s\nBand edges and widths in GHz, losses in dB, each for the case itself, not as a change.\n" % (r.report, "%s\n" % r.state()[1] if isinstance(r, Live) else "", "\n".join("  ".join(x.ljust(w) if i == 0 else x.rjust(w) for i, (x, w) in enumerate(zip(row, wide))) for row in rows))


def command(a):
    if a.report:
        found = [f for f in folders(a.folder or ".") if live.read(f)] or [f.parent for f in folders(a.folder or ".") if live.read(f.parent)]
        if not found:
            raise SystemExit("No run at %s that can be reported on." % (a.folder or "this folder"))
        return print("Report: %s" % partial(found[0], print))
    if not a.list:
        import browse_window
        return browse_window.main(a.folder)
    found = folders(a.folder or ".")
    if not found:
        raise SystemExit("No finished study or sweep at %s. rf-tolerances and rf-sizes make them." % (a.folder or "this folder"))
    print(text(opened(found[0])))
    if len(found) > 1:
        print("Older reports: %s" % ", ".join(str(f) for f in found[1:]))
