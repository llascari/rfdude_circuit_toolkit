"""rfsolve sweep: sizes that have a name in a schematic or a FreeCAD model get other values; each case is drawn and solved, and the report shows every result over the value.

A case is a board that Qucs-RFlayout draws from the schematic with other numbers, or FreeCAD from its model (freecad.py). Solving, keeping solved cases and measuring are those of `study`.
"""
import copy
import csv
import itertools
import json
import math
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import block_sheet
import formulas
import freecad
import goal
import native_sonnet
import part_values
import settings_file
import study

MOST = 200                                                                  # cases: more are a mistake in the step
LENGTH = {"mm": 1e-3, "um": 1e-6, "µm": 1e-6, "mil": 25.4e-6, "in": 25.4e-3, "m": 1.0, "": 1.0}
LENGTH.update({p + u: f for u in ("H", "F", "ohm") for p, f in part_values.PREFIX.items()}, file=1.0)          # and those of parts


class Choice(float):
    """An S-parameter file among the values of a part: its number in the list, so that it has a place on an axis. 0 is the part as the board has it."""
    def __new__(cls, number, label="", path=None):
        x = float.__new__(cls, number)
        x.label, x.path = label, path
        return x


def values(text, name="value"):
    """"0.8:1.2:0.1 mm" (start:stop:step) or "0.8, 1, 1.3 mm" as ([numbers in SI], unit)."""
    text = str(text)
    files = [x.strip() for x in text.split(",")]
    if all(part_values.FILE.search(x) for x in files):
        if len({Path(x).stem for x in files}) < len(files):
            raise SystemExit("%s: two of the files have the same name, and the cases are named after them" % name)
        return [Choice(i, Path(x).name, x) for i, x in enumerate(files, 1)], "file"
    unit = re.search(r"(mm|um|µm|mil|in|[fpnumkMG]?(?:ohm|H|F))\s*$", text)
    text = re.sub(r"(?<=[\d.\s])%s(?=\s*[,:])" % unit[1], "", text) if unit else text                # 3.3pF,3.9pF as well as 3.3,3.9pF
    m = re.fullmatch(r"\s*([-+\d.eE:,\s]+?)\s*(mm|um|µm|mil|in|m|[fpnumkMG]?(?:ohm|H|F)|)\s*", text)
    try:
        if ":" in m[1]:
            a, b, step = (float(x) for x in m[1].split(":"))
            if step <= 0 or b <= a:
                raise ValueError
            n = int(math.floor((b - a) / step + 1e-6))
            v = [a + i * step for i in range(min(n, MOST) + 1)]
        else:
            v = sorted({float(x) for x in m[1].split(",")})
    except (TypeError, ValueError):
        raise SystemExit("%s: %s is no sweep. Examples: 0.8:1.2:0.1mm (start:stop:step), or 0.8,1,1.3mm; for a part 3.3,3.9,4.7pF or a.s2p,b.s2p" % (name, text))
    return [float("%.10g" % (x * LENGTH[m[2]])) for x in v], m[2]


def sizes(text):
    """{name: (formula, value, is it a length)} of the names that change the board. Others, such as a frequency, are left out."""
    def drawn(given):
        lines = [m for m in formulas.COMPONENT.finditer(formulas.with_numbers(text, given)) if m[1] != "Eqn"]
        return [(m[1] != "SUBST" or i not in (0, 3, 4), p) for m in lines for i, p in enumerate(re.findall(formulas.PROPERTY, m[0]))]
    was, out = drawn({}), {}
    for n, (f, v) in formulas.qucs_names(text).items():
        moved = [a[0] for a, b in zip(was, drawn({n: v * 1.01 + 1e-5})) if a != b]
        if moved:
            out[n] = (f, v, any(moved))
    return out


def is_board(file):
    return Path(file).suffix.lower() == ".kicad_pcb"


def parts(model):
    """{name: (text, value in SI, False: no length, R, L or C)}: the parts of a prepared board that a sweep can change."""
    return {e["ref"]: (part_values.words(e), e.get("value") or 0.0, False, e.get("type") or "") for e in part_values.every(model)}


def part(names, n):
    return len(names[n]) > 3


def sizes_of(file, board=None):
    """The same for a file, a schematic or a FreeCAD model."""
    if freecad.is_model(file):
        return freecad.Model(file, board).sizes()
    text = Path(file).read_text(encoding="utf-8", errors="replace")
    return sizes(text) if text.lstrip().startswith("<Qucs") else {}


def parts_of(board, c):
    """Those of a KiCad board. c: its circuit.toml."""
    import main
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        d = main.read(board, Path(t), c.get("ports"), values=part_values.of_folder(c, board.parent))
    return {n: v for n, v in parts(d.model).items() if v[1]}


def usual(value, length, kind=None):
    """Values to begin with: 10 % less and more. With the nominal one that is the fastest sweep."""
    if kind:
        p, factor = formulas.scale(value)
        return "%s %s%s" % (", ".join("%.4g" % (value * k / factor) for k in (0.9, 1.1)), p, part_values.NAMES[kind])
    low, high = (float("%.4g" % (value * k * (1e3 if length else 1))) for k in (0.9, 1.1))
    return "%g, %g%s" % (min(low, high), max(low, high), " mm" if length else "")


def how_many(s, names):
    return len(cases(s, names)) + bool(s["mesh_check"] and s["solver"] == "mom25d")


def settings(file=None, vary=None, only=None, grid=None, board=None, **typed):
    """The settings of a study without tolerances, and `sweep`: {name: {"values": text, "on": bool}}."""
    t, sweep = {}, {}
    if file:
        t = settings_file.load(file, "sweep")
        for n, v in t.get("sweep", {}).items():
            v = v if isinstance(v, dict) else {"values": v}
            if "values" not in v:
                raise SystemExit("%s: %s needs values, and may have on = false" % (file, n))
            sweep[n] = {"values": v["values"], "on": bool(v.get("on", True))}
    for x in vary or []:
        n, _, v = x.partition("=")
        sweep[n.strip()] = {"values": v.strip(), "on": True}
    if only:
        if set(only) - set(sweep):
            raise SystemExit("--only %s: it has no values yet. Add --vary %s=..." % ((sorted(set(only) - set(sweep))[0],) * 2))
        for n, v in sweep.items():
            v["on"] = n in only
    own = dict(t.get("study", {}))
    wanted = typed.get("goal") or own.get("goal")
    if wanted:
        own["goal"] = wanted = wanted if isinstance(wanted, str) else "; ".join(wanted)
        goals = [goal.read(x) for x in goal.several(wanted)]
        for v in sweep.values():
            v["values"] = goal.ends(v["values"])
        own["levels"] = sorted({*(typed.pop("levels", None) or own.get("levels") or study.KEYS["levels"]), *(g[1] for g in goals)})
        own["paths"] = list(dict.fromkeys([*(typed.pop("paths", None) or own.get("paths") or []), *(g[0] for g in goals)]))
    s = study.settings(None, **{**{k: v for k, v in own.items() if k != "grid"}, **{k: v for k, v in typed.items() if v is not None}})
    s.update(limits=study.checked_limits(t.get("limits", [])), sweep=sweep, board={**t.get("board", {}), **{k: v for k, v in (board or {}).items() if v is not None}}, grid=bool(own.get("grid", False) if grid is None else grid))
    for n, v in sweep.items():
        if values(v["values"], n)[1] == "file":                            # a file is beside the settings, or where the command was typed
            here = Path(file).resolve().parent if file and not any(x.partition("=")[0].strip() == n for x in vary or []) else Path.cwd()
            v["values"] = ",".join(str(here / x.path) for x in values(v["values"], n)[0])
    return s


def as_toml(s):
    text = study.as_toml(dict(s, tolerance={})).replace("[study]\n", "[study]\ngrid = %s\n" % json.dumps(s["grid"]) + ("goal = %s\n" % json.dumps(s["goal"], ensure_ascii=False) if s.get("goal") else ""), 1).replace("# rfsolve study", "# rfsolve sweep").replace(*("\n".join(settings_file.head(k)) for k in ("study", "sweep")))
    if s.get("board"):
        text += "\n[board]\n" + "".join("%s = %s\n" % (k, json.dumps(v, ensure_ascii=False)) for k, v in s["board"].items())
    return text + "".join("\n[sweep.%s]\nvalues = %s\non = %s\n" % (n, json.dumps(v["values"], ensure_ascii=False), json.dumps(v["on"])) for n, v in s["sweep"].items())


def cases(s, names, word="schematic"):
    """[(case, {name: value in SI})]: nominal, then each name alone, or with grid every combination. names: those of `sizes`."""
    by = {n.lower(): n for n in names}
    on = {}
    for n, v in s["sweep"].items():
        if v["on"]:
            if n.lower() not in by:
                raise SystemExit("The %s has no %s that changes the board. %s" % (word, n, "It has: " + ", ".join(names) if names else "It has no names at all: " + (
                    "put them into an equation, for example W1=1.1 mm, and use W1 as the width of a line." if word == "schematic" else "define them in Sonnet as variables or dimension parameters." if word == "project" else "put them into a VarSet, and use them in the formulas of the bodies.")))
            n = by[n.lower()]
            on[n], unit = values(v["values"], n)
            kind = part_values.UNITS.get(re.sub(r"^[fpnumkMG](?=.)", "", unit).lower()) if unit != "file" else None
            if part(names, n):
                if unit != "file" and (kind or "R") != (names[n][3] or kind) or unit != "file" and not kind and names[n][3] != "R":
                    raise SystemExit("%s is a part (%s). Its values need its unit: --vary %s=%s" % (n, names[n][0], n, {"L": "6.8,8.2,10nH", "C": "3.3,3.9,4.7pF"}.get(names[n][3], "47,50,56ohm")))
                if unit != "file" and min(on[n]) <= 0:
                    raise SystemExit("%s: the value of a part must be above 0. For one that is not there: rfsolve run ... --part %s=open" % (n, n))
            elif kind or unit == "file":
                raise SystemExit("%s is a size of the %s and no part: %s does not fit" % (n, word, v["values"]))
    if not on:
        raise SystemExit("Nothing varies. Example: --vary %s=0.8:1.2:0.1mm. The %s has: %s" % (next(iter(names), "W1"), word, ", ".join(names) or "no names"))
    same = lambda n, x: math.isclose(x, names[n][1], rel_tol=1e-6)
    if s["grid"] and len(on) > 1:
        sets = [{n: x for n, x in zip(on, c) if not same(n, x)} for c in itertools.product(*on.values())]
    else:
        sets = [{n: x} for n, v in on.items() for x in v if not same(n, x)]
    sets = [c for c in sets if c]
    if len(sets) > MOST:
        raise SystemExit("%d cases are too many (at most %d). Take a larger step." % (len(sets), MOST))
    return [("nominal", {})] + [(tag(c, names), c) for c in sets]


def tag(c, names):
    """The name of a case."""
    def one(n, x):
        return Path(x.label).stem if isinstance(x, Choice) else formulas.scaled(x, part_values.NAMES[names[n][3] or "R"], 6).replace(" ", "")
    return "_".join("%s-%s" % (n, re.sub(r"[^\w.+-]", "_", one(n, x)) if part(names, n) else ("%.6g" % (x * 1e3 if names[n][2] else x)).replace("-", "m")) for n, x in c.items())


def boards(sch, todo, out, tell=print, model=None):
    """{case: its design}. A size that cannot be drawn is told with its case."""
    import main
    here = out / "boards"
    here.mkdir(parents=True, exist_ok=True)
    made = model.boards(todo, here) if model else {}

    def one(case):
        name, change = case
        file = here / name / (sch.stem + ".kicad_pcb")
        file.parent.mkdir(exist_ok=True)
        try:
            if not model:
                main.system_python("from_qucs.py", sch, file, main.HOME / "rflayout" / "bin" / "qucsrflayout", json.dumps(change))
            elif made[name] != file:
                raise made[name]
            return name, main.read(file, here / name, None)
        except (SystemExit, OSError, ValueError) as e:
            return name, e
    with ThreadPoolExecutor(4) as pool:
        got = dict(pool.map(one, todo))
    bad = {n: str(d) for n, d in got.items() if isinstance(d, Exception) or isinstance(d, SystemExit)}
    if "nominal" in bad:
        raise SystemExit("The board of the %s itself cannot be drawn: %s" % (model.word if model else "schematic", bad["nominal"]))
    for n, why in bad.items():
        tell("  %s cannot be drawn: %s" % (n, why.splitlines()[-1] if why else "no reason given"))
    return {n: d for n, d in got.items() if n not in bad}, bad


def with_parts(d, change):
    """The same design with other values for its parts."""
    d = copy.copy(d)
    d.model = copy.deepcopy(d.model)
    part_values.put(d.model, as_typed(d.model, change))
    return d


def as_typed(model, change):
    """As `--part` has them, with every digit."""
    kinds = {e["ref"]: e.get("type") for e in part_values.every(model)}
    return ["%s=%s" % (n, x.path if isinstance(x, Choice) else part_values.as_typed(x, kinds[n])) for n, x in change.items()]


def drawn_with_parts(source, todo, names, out, tell, model, base):
    """{case: its design}, {case: why not}. Each size is drawn once, and the parts get their values on it."""
    size = lambda c: {n: x for n, x in c.items() if not part(names, n)}
    need, which = [("nominal", {})], {}
    for case, c in todo:
        which[case] = next((n for n, x in need if x == size(c)), None)
        if which[case] is None:
            need.append((case, size(c)))
            which[case] = case
    made, bad = ({"nominal": base}, {}) if is_board(source) else boards(source, need, out, tell, model)
    drawn, failed = {}, {}
    for case, c in todo:
        if which[case] in bad:
            failed[case] = bad[which[case]]
            continue
        try:
            own = {n: x for n, x in c.items() if part(names, n)}
            drawn[case] = with_parts(made[which[case]], own) if own else made[which[case]]
        except SystemExit as e:
            failed[case] = str(e)
    return drawn, failed, which


def keep(sch, todo, drawn, files, out, here, band, rough=None, model=None, names=None, which=None):
    """The designs of a report, in its own folder, so that a later sweep does not change them: {case: folder}. Each is a circuit folder: schematic with its values, board, band, and the result."""
    import shutil
    size = lambda c: {n: x for n, x in c.items() if not part(names, n)}
    text, kept = None if model or is_board(sch) else sch.read_text(encoding="utf-8"), {}
    for case, change in todo:
        if case not in drawn:
            continue
        to = here / "designs" / case
        to.mkdir(parents=True)
        board = sch.parent if is_board(sch) else out / "boards" / which[case]
        if model:
            shutil.copy(board / (sch.stem + ".FCStd"), to / (sch.stem + ".FCStd"))
        elif text:
            (to / sch.name).write_text(formulas.with_values(text, size(change)), encoding="utf-8")
        for f in [board / (sch.stem + e) for e in (".kicad_pcb", ".kicad_pro")]:
            if f.exists():
                shutil.copy(f, to / f.name)
        d, own = drawn[case], {n: x for n, x in change.items() if part(names, n)}
        for e in part_values.with_files(d.model):                           # one that stays the same goes along as the load of one port
            if e["ref"] not in own:
                block_sheet.part_file(e, to / (re.sub(r"\W", "_", e["ref"]) + ".s1p"))
        own = {**{e["ref"]: re.sub(r"\W", "_", e["ref"]) + ".s1p" if e.get("file") and not e.get("open") else part_values.exact(e) for e in part_values.every(d.model) if "drawn" in e or e.get("file")}, **dict(t.split("=", 1) for t in as_typed(d.model, own))}
        for n, v in own.items():
            if n in change and part_values.FILE.search(v):                  # the file of its maker goes along
                shutil.copy(v, to / Path(v).name)
                own[n] = Path(v).name
        (to / "circuit.toml").write_text("%s\ntitle = %s\nboard = %s\nband  = %s\n%s" % ("\n".join(settings_file.head("circuit")), *(json.dumps(x, ensure_ascii=False) for x in ("%s, %s" % (sch.stem, case), sch.stem + ".kicad_pcb", band)),
                                                                                      "roughness = %g\n" % rough if rough else "") + ("\n[parts]\n" + "".join("%s = %s\n" % (n if re.fullmatch(r"[\w-]+", n, re.A) else json.dumps(n), json.dumps(v, ensure_ascii=False)) for n, v in own.items()) if own else ""), encoding="utf-8")
        if case in files:
            shutil.copy(files[case], to / (sch.stem + Path(files[case]).suffix))
        kept[case] = to
    return kept


def measured(nets, todo, what, names, s):
    """{case: results}. An edge is followed from value to value, outwards from the nominal one, so that it is still found far away."""
    got = {"nominal": study.measure(nets["nominal"], what)}
    if s["grid"]:
        return {n: study.measure(x, what) for n, x in nets.items()}
    seen = [({}, what)]
    for n in dict.fromkeys(k for _, c in todo for k in c):
        line = sorted(((c[n], case) for case, c in todo if list(c) == [n] and case in nets), key=lambda v: v[0])
        for way in ([v for v in line if v[0] > names[n][1]], [v for v in reversed(line) if v[0] < names[n][1]]):
            now = what
            for _, case in way:
                got[case], now = study.track(nets[case], now)
                seen.append((dict(todo)[case], now))
    for case, c in todo:                                                    # combinations of a search: from the nearest case before it
        if len(c) > 1 and case in nets:
            wide = lambda n: max(abs(x[n] - names[n][1]) for _, x in todo if n in x)
            far = lambda o: sum(((c.get(n, names[n][1]) - o.get(n, names[n][1])) / wide(n)) ** 2 for n in {*c, *o})
            got[case], now = study.track(nets[case], min(seen, key=lambda v: far(v[0]))[1])
            seen.append((c, now))
    return got


def sought(s, names):
    """Can a goal be searched with these settings? Returns the names of the sizes."""
    on = [next(k for k in names if k.lower() == n.lower()) for n, v in s["sweep"].items() if v["on"]]
    if s["grid"]:
        raise SystemExit("--goal searches by itself, without --grid")
    for n, text in zip(on, (v["values"] for v in s["sweep"].values() if v["on"])):
        v, unit = values(text, n)
        if unit == "file":
            raise SystemExit("--goal needs a range of numbers for %s, for example %s=3.3:4.7pF, and no files" % (n, n))
        if max(v) <= min(v):
            raise SystemExit("--goal needs a range for %s, for example --vary %s=7:9mm" % (n, n))
        if (len(on) > 1 or len(goal.several(s["goal"])) > 1) and not min(v) <= names[n][1] <= max(v):
            import sweep_report
            raise SystemExit("--goal with several sizes or goals begins at the design as it is, and %s = %s is outside its range. Take a range with it inside" % (n, sweep_report.shown(names[n][1], s, n)))
    return on


def whole(native, n, near, usual):
    """How a search rounds a value: to whole cells of a Sonnet project from the value as drawn, or as usual. And the step, or None."""
    step = native.step(n) if native else None
    return (lambda x: round(near + round((x - near) / step) * step, 9), step) if step else (usual, None)


def seek_together(s, names, todo, files, more, tell, native=None):
    """Solve combinations of several sizes until all goals are met. Returns the settings with the answer in s["found"]."""
    import skrf
    import sweep_report
    on = sought(s, names)
    nets = lambda: {c: skrf.Network(str(f)) for c, f in files.items()}
    now, near = nets(), tuple(names[n][1] for n in on)
    what = study.looked_for(now["nominal"], s)
    texts = goal.several(s["goal"])
    edges, goals = [goal.edge(x, what) for x in texts], [goal.read(x)[3] for x in texts]
    if len(set(edges)) < len(edges):
        raise SystemExit("--goal: two goals mean the same result, “%s”. Add rising, falling, centre or width" % next(e for e in edges if edges.count(e) > 1))
    ranges = [(min(v), max(v)) for v in (values(next(v["values"] for k, v in s["sweep"].items() if k.lower() == n.lower()), n)[0] for n in on)]
    tidy = [whole(native, n, x, lambda v, n=n: goal.rounded(v, True, names[n][2] and not part(names, n))) for n, x in zip(on, near)]
    t = goal.Together(near, ranges, goals, [g * goal.WITHIN[what[e][1]] for g, e in zip(goals, edges)], lambda i, x: tidy[i][0](x))
    shown = lambda i, x: sweep_report.shown(x, s, on[i])
    said = lambda x, y: tell("  %s: %s" % (", ".join("%s = %s" % (n, shown(i, v)) for i, (n, v) in enumerate(zip(on, x))), ", ".join("%.5g GHz" % v if v is not None else "no such edge" for v in y)))
    tell("Goals: %s. Searched: %s" % (", ".join("%s at %.5g GHz" % v for v in zip(edges, goals)), ", ".join(on)))
    point = lambda c: tuple(c.get(n, x) for n, x in zip(on, near))

    def at():
        x = nets()
        res = measured({c: v for c, v in x.items() if c != "mesh"}, [c for c in todo if c[0] in x], what, names, s)
        return {point(c): tuple(res[case][e] if case in res else None for e in edges) for case, c in todo}

    def one(x):
        c = {n: v for n, v, o in zip(on, x, near) if v != o}
        more((tag(c, names), c))
        return at()
    t.got = at()
    for x in t.got:
        said(x, t.got[x])
    t.search(one, said)
    m = study.measure(nets()["mesh"], what) if "mesh" in files else {}
    r = goal.together(t, on, edges, shown, [None if m.get(e) is None else abs(m[e] - y) for e, y in zip(edges, t.got[near])], *([native.words, [v for _, v in tidy], native.coarse] if native else []))
    s = dict(s, found=dict(r, case=next(case for case, c in todo if point(c) == r["value"])))
    for x in r["lines"]:
        tell(x.replace("**", ""))
    return s


def seek(s, names, todo, files, out, more, tell, native=None):
    """Solve more values of the one size until the edge is where --goal wants it. Returns the settings with all values that were tried, and the answer in s["found"]."""
    import skrf
    import sweep_report
    n, = sought(s, names)
    key = next(k for k, v in s["sweep"].items() if v["on"])
    unit, near = values(s["sweep"][key]["values"], n)[1], names[n][1]
    nets = lambda: {c: skrf.Network(str(f)) for c, f in files.items()}
    now = nets()
    what = study.looked_for(now["nominal"], s)
    name = goal.edge(s["goal"], what)
    want = goal.read(s["goal"])[3]
    tell("Goal: %s at %.5g GHz. Searched: %s" % (name, want, n))

    def at():
        x = nets()
        res = measured({c: v for c, v in x.items() if c != "mesh"}, [c for c in todo if c[0] in x], what, names, s)
        return {v.get(n, near): res[c][name] if c in res else None for c, v in todo}

    def listed(xs):
        return dict(s, sweep={**s["sweep"], key: dict(s["sweep"][key], values=", ".join("%.10g" % (x / LENGTH[unit]) for x in sorted(xs)) + " " + unit)})
    got = at()
    for x in sorted(got):
        tell("  %s = %s: %s" % (n, sweep_report.shown(x, s, n), "%.5g GHz" % got[x] if got[x] is not None else "no such edge"))
    tried = set(values(s["sweep"][key]["values"], n)[0])

    def one(x):
        tried.add(x)
        (out / "sweep.toml").write_text(as_toml(listed(tried)), encoding="utf-8")       # for the browser, and to go on after a stop
        more(cases(listed([x]), names)[-1])
        return at()
    tidy, step = whole(native, n, near, lambda x: goal.rounded(x, True, names[n][2] and not part(names, n)))
    goal.search(one, got, want, want * goal.WITHIN[what[name][1]], near, tidy,
                lambda x, f: tell("  %s = %s: %s" % (n, sweep_report.shown(x, s, n), "%.5g GHz" % f if f is not None else "no such edge")))
    noise = None
    if "mesh" in files:
        m = study.measure(nets()["mesh"], what)[name]
        noise = None if m is None or got[near] is None else abs(m - got[near])
    r = goal.answer(s["goal"], name, what, got, noise, near)
    r["case"] = next(c for c, v in todo if v.get(n, near) == r["value"])
    s = dict(listed(tried), found=dict(r, lines=goal.sentences(r, n, lambda x: sweep_report.shown(x, s, n), near, *([native.words, step, native.coarse] if native else []))))
    for x in s["found"]["lines"]:
        tell(x.replace("**", ""))
    return s


class Waits(Exception):
    """Somebody has to solve a case by hand before the search can go on."""


def together(s, names):
    """Several sizes, or several goals?"""
    return len(sought(s, names)) > 1 or len(goal.several(s["goal"])) > 1


def search(s, names, todo, files, out, more, tell, native=None):
    return seek_together(s, names, todo, files, more, tell, native) if together(s, names) else seek(s, names, todo, files, out, more, tell, native)


def with_sonnet(a, s, names, todo, todo_ok, drawn, d, out, tell, draw):
    """The cases of a drawing, and its search, as Sonnet projects. Returns (files, {case: why not}, settings), or None: somebody has to solve them in Sonnet first."""
    import sonnet_run
    first, files, failed = [n for n, _ in todo_ok], {}, {}
    so_far = getattr(a, "so_far", False)
    boards, grain = {}, SimpleNamespace(step=lambda n: None, words=goal.FINER)      # no size says how many cells it moves an edge

    def solved(later=0):
        boards.update({n: study.prepared(study.changed(drawn[n].model, {}, d)) for n, _ in todo_ok if n not in boards})
        there, open_, folder, grain.coarse = study.for_sonnet(s, todo_ok, boards, d, out, tell if first[-1] == todo_ok[-1][0] else lambda *_: None, first)
        files.update(there)
        open_ = [n for n in open_ if n not in failed]
        if so_far:
            failed.update({n: "not solved yet" for n in open_})
        elif open_ and sonnet_run.wanted(a, len(open_), later):
            a.solve = True                                                  # a search asks once
            new, lost = sonnet_run.solve({n: folder / (n + ".sonx") for n in open_}, False, out, s, todo_ok, files, a, tell)
            files.update(new)
            failed.update(lost)
        elif open_:
            sonnet_run.by_hand(a, out, s, todo_ok)
            tell("Run these in Sonnet, with your own licence: %s\nin %s. Each needs its Touchstone file beside it, for example nominal.s%dp. Then the same command again goes on." % (
                ", ".join(n + ".sonx" for n in open_), folder, len(d.ports)))
            raise Waits
    searching = s.get("goal") and not so_far
    try:
        solved(0 if not searching else goal.TOGETHER if together(s, names) else goal.MOST)
        if searching and "nominal" in files:
            s = search(s, names, todo, files, out, lambda case: draw(case) and solved(), tell, grain)
    except Waits:
        return None
    return files, failed, s


def run(a, s, sch, out, version, tell=print, rough=None, base=None):
    """sch: what is changed, a schematic, a model, or a KiCad board, whose design is then `base`."""
    import sweep_report
    native = native_sonnet.Native(sch) if native_sonnet.is_project(sch) else None
    model = native or (freecad.Model(sch, s.get("board")) if freecad.is_model(sch) else None)
    word = model.word if model else "board" if base else "schematic"
    names = model.sizes() if model else {} if base else sizes(sch.read_text(encoding="utf-8"))
    if base or not native and {n.lower() for n, v in s["sweep"].items() if v["on"]} - {n.lower() for n in names}:       # a name that is no size can be a part
        import main
        near = base or boards(sch, [("nominal", {})], out, tell, model)[0]["nominal"]
        names.update({n: v for n, v in parts(near.model).items() if n.lower() not in {k.lower() for k in names}})
        for n, v in s["sweep"].items():
            k = next((k for k in names if k.lower() == n.lower()), None)
            if k and part(names, k) and v["on"] and values(v["values"], n)[1] == "file":
                names[k] = (names[k][0], Choice(0, names[k][0]), *names[k][2:])
                for x in values(v["values"], n)[0]:                         # before the long work: can it be read, and does it have the whole band?
                    part_values.covers(with_parts(near, {k: x}).model, main.band(s["band"], s["points"]))
    spelled = {n.lower(): n for n in names}
    s = dict(s, sweep={spelled.get(n.lower(), n): v for n, v in s["sweep"].items()})
    warn = None
    if native:
        native_sonnet.start(native, s, tell)
        warn = native_sonnet.check_sweep(native, s, names)
        if warn:
            tell("WARNING: " + warn)
    todo = cases(s, names, word)
    if s.get("goal"):
        sought(s, names)
    out.mkdir(parents=True, exist_ok=True)
    (out / "sweep.toml").write_text(as_toml(s), encoding="utf-8")
    (out / "names.json").write_text(json.dumps({n: v[1] for n, v in names.items()}), encoding="utf-8")
    tell("%d cases with %s, %s GHz: %s" % (len(todo), s["solver"], s["band"], ", ".join(n for n, _ in todo)))
    own = {n: {k: ("=", v) for k, v in c.items()} for n, c in todo} if native else {}
    drawn, failed, which = ({n: native.design(c) for n, c in own.items()}, {}, {}) if native else drawn_with_parts(sch, todo, names, out, tell, model, base)
    for d in drawn.values():
        if rough:
            d.model["roughness"] = rough
    todo_ok = [c for c in todo if c[0] in drawn]
    sweep_report.geometry(todo_ok, drawn, names, sch.stem, out / "geometry.png", s)
    if a.list:
        tell("Nothing was solved. What changes: %s" % (out / "geometry.png"))
        return None
    d = drawn["nominal"]

    def draw(case):
        """Draw one more case of a search. Was it possible?"""
        new, bad, whose = drawn_with_parts(sch, [case], names, out, tell, model, base)
        failed.update(bad)
        todo.append(case)
        which.update({case[0]: whose.get(case[0], case[0])} if whose else {})
        if case[0] in new:
            if rough:
                new[case[0]].model["roughness"] = rough
            drawn[case[0]] = new[case[0]]
            todo_ok.append(case)
        return case[0] in new
    if native:
        d.warnings += [warn] * bool(warn) + native.notes
        texts = {n: native.text(c) for n, c in own.items()}
        if s["mesh_check"]:
            texts["mesh"] = native.text({}, 2)
            todo_ok.append(("mesh", {}))
        searching = s.get("goal") and not getattr(a, "so_far", False)
        later = 0 if not searching else goal.TOGETHER if together(s, names) else goal.MOST
        got = native_sonnet.solved(a, native, texts, out, s, todo_ok, tell, later)
        if got is None:
            return None
        files, failed = got
        if searching and "nominal" in files:
            def more(case):
                """Write one more copy, and solve it."""
                n, c = case[0], {k: ("=", v) for k, v in case[1].items()}
                drawn[n], texts[n] = native.design(c), native.text(c)
                todo.append(case)
                todo_ok.append(case)
                got = native_sonnet.solved(a, native, texts, out, s, todo_ok, tell)
                if got is None:
                    raise Waits
                files.update(got[0])
                failed.update(got[1])
            try:
                s = search(s, names, todo, files, out, more, tell, native)
            except Waits:
                tell("The search goes on with the same command, when Sonnet has solved this one.")
                return None
            s["found"]["lines"].append("The project with these values: `sonnet/%s/%s`" % (s["found"]["case"], native.path.name))
            tell("The project with these values: %s" % (out / "sonnet" / s["found"]["case"] / native.path.name))
            sweep_report.geometry(todo, drawn, names, sch.stem, out / "geometry.png", s)
        return _report(s, sch, todo, todo_ok, d, drawn, names, files, failed, out, version, tell, rough, model, word, getattr(a, "so_far", False), which)
    if s["solver"] == "sonnet":
        got = with_sonnet(a, s, names, todo, todo_ok, drawn, d, out, tell, draw)
        if got is None:
            return None
        files, not_solved, s = got
        sweep_report.geometry([c for c in todo if c[0] in drawn], drawn, names, sch.stem, out / "geometry.png", s)
        failed.update(not_solved)
        return _report(s, sch, todo, todo_ok, d, drawn, names, files, failed, out, version, tell, rough, model, word, getattr(a, "so_far", False), which)
    texts = {n: json.dumps(study.changed(b.model, {}, d), sort_keys=True) for n, b in drawn.items()}
    if s["mesh_check"] and s["solver"] == "mom25d":
        texts["mesh"] = json.dumps(study.changed(d.model, {}, d, 0.93), sort_keys=True)
        todo_ok.append(("mesh", {}))
    files, not_solved = study.solve(s, todo_ok, d.model, d, out, version, a, tell, texts)
    if s.get("goal") and "nominal" in files and not getattr(a, "so_far", False):
        def more(case):
            """Draw and solve one more case. Returns its name."""
            if draw(case):
                texts[case[0]] = json.dumps(study.changed(drawn[case[0]].model, {}, d), sort_keys=True)
                found, lost = study.solve(s, todo_ok, d.model, d, out, version, a, tell, texts)
                files.update(found)
                not_solved.update(lost)
            return case[0]
        s = search(s, names, todo, files, out, more, tell)
        sweep_report.geometry([c for c in todo if c[0] in drawn], drawn, names, sch.stem, out / "geometry.png", s)
    version = study.made_by(files, s["solver"], version)
    d.warnings += study.own_mesh(files, s["solver"])
    failed.update(not_solved)
    return _report(s, sch, todo, todo_ok, d, drawn, names, files, failed, out, version, tell, rough, model, word, getattr(a, "so_far", False), which)


def _report(s, sch, todo, todo_ok, d, drawn, names, files, failed, out, version, tell, rough, model, word, so_far=False, which=None):
    import skrf
    import sweep_report
    nets = {n: skrf.Network(str(f)) for n, f in files.items()}
    if "nominal" not in nets:
        raise SystemExit("There is no nominal result yet, and every result is compared with it.")
    what = study.looked_for(nets["nominal"], s)
    got = measured({n: x for n, x in nets.items() if n != "mesh"}, [c for c in todo_ok if c[0] != "mesh"], what, names, s)
    noise = {k: abs(v - got["nominal"][k]) for k, v in study.measure(nets["mesh"], what).items() if v is not None} if "mesh" in nets else {}
    here = study.report_folder(out)
    for f in ("sweep.toml", "geometry.png"):
        (here / f).write_bytes((out / f).read_bytes())
    on = list(dict.fromkeys(k for _, c in todo for k in c))
    with open(here / "results.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["case", *("%s (SI)" % n for n in on), *("%s (%s)" % (k, v[4]) for k, v in what.items())])
        for n, c in todo:
            if n in got:
                w.writerow([n, *("%.9g" % c.get(k, names[k][1]) for k in on), *("" if v is None else "%.6g" % v for v in got[n].values())])
    kept = {} if s.get("native") else keep(sch, todo, drawn, files, out, here, s["band"], rough, model, names, which)
    report = sweep_report.write(s, d, [c for c in todo if c[0] in got], nets, what, got, noise, names, failed, sch.stem, version, here, [c for c in todo if c[0] in kept], (word, model.program if model else "KiCad" if is_board(sch) else "Qucs-S"))
    tell("Report: %s" % report)
    if failed and not so_far:
        raise SystemExit("NOT EVERY CASE has a result: %d of %d are missing." % (len(failed), len(todo)))
    if s.get("found") and not s["found"]["reached"]:
        raise SystemExit("THE GOAL IS NOT REACHED." if len(goal.several(s["goal"])) == 1 else "NOT ALL GOALS ARE REACHED.")
    return report
