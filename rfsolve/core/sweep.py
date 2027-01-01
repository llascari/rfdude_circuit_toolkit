"""rfsolve sweep: sizes that have a name in a schematic or a FreeCAD model get other values; each case is drawn and solved, and the report shows every result over the value.

A case is a board that Qucs-RFlayout draws from the schematic with other numbers, or FreeCAD from its model (freecad.py). Solving, keeping solved cases and measuring are those of `study`.
"""
import csv
import itertools
import json
import math
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import formulas
import freecad
import native_sonnet
import settings_file
import study

MOST = 200                                                                  # cases: more are a mistake in the step
LENGTH = {"mm": 1e-3, "um": 1e-6, "µm": 1e-6, "mil": 25.4e-6, "in": 25.4e-3, "m": 1.0, "": 1.0}


def values(text, name="value"):
    """"0.8:1.2:0.1 mm" (start:stop:step) or "0.8, 1, 1.3 mm" as ([numbers in SI], unit)."""
    m = re.fullmatch(r"\s*([-+\d.eE:,\s]+?)\s*(mm|um|µm|mil|in|m|)\s*", str(text))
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
        raise SystemExit("%s: %s is no sweep. Examples: 0.8:1.2:0.1mm (start:stop:step), or 0.8,1,1.3mm" % (name, text))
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


def sizes_of(file, board=None):
    """The same for a file, a schematic or a FreeCAD model."""
    if freecad.is_model(file):
        return freecad.Model(file, board).sizes()
    text = Path(file).read_text(encoding="utf-8", errors="replace")
    return sizes(text) if text.lstrip().startswith("<Qucs") else {}


def usual(value, length):
    """Values to begin with: 10 % less and more. With the nominal one that is the fastest sweep."""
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
    s = study.settings(None, **{**{k: v for k, v in own.items() if k != "grid"}, **{k: v for k, v in typed.items() if v is not None}})
    s.update(limits=study.checked_limits(t.get("limits", [])), sweep=sweep, board={**t.get("board", {}), **{k: v for k, v in (board or {}).items() if v is not None}}, grid=bool(own.get("grid", False) if grid is None else grid))
    for n, v in sweep.items():
        values(v["values"], n)
    return s


def as_toml(s):
    text = study.as_toml(dict(s, tolerance={})).replace("[study]\n", "[study]\ngrid = %s\n" % json.dumps(s["grid"]), 1).replace("# rfsolve study", "# rfsolve sweep").replace(*("\n".join(settings_file.head(k)) for k in ("study", "sweep")))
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
            on[by[n.lower()]] = values(v["values"], n)[0]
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
    tag = lambda c: "_".join("%s-%s" % (n, ("%.6g" % (x * 1e3 if names[n][2] else x)).replace("-", "m")) for n, x in c.items())
    return [("nominal", {})] + [(tag(c), c) for c in sets]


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


def keep(sch, todo, drawn, files, out, here, band, rough=None, model=None):
    """The designs of a report, in its own folder, so that a later sweep does not change them: {case: folder}. Each is a circuit folder: schematic with its values, board, band, and the result."""
    import shutil
    text, kept = None if model else sch.read_text(encoding="utf-8"), {}
    for case, change in todo:
        if case not in drawn:
            continue
        to = here / "designs" / case
        to.mkdir(parents=True)
        if model:
            shutil.copy(out / "boards" / case / (sch.stem + ".FCStd"), to / (sch.stem + ".FCStd"))
        else:
            (to / sch.name).write_text(formulas.with_values(text, change), encoding="utf-8")
        for f in (out / "boards" / case).glob(sch.stem + ".kicad_*"):
            shutil.copy(f, to / f.name)
        (to / "circuit.toml").write_text("%s\ntitle = %s\nboard = %s\nband  = %s\n%s" % ("\n".join(settings_file.head("circuit")), *(json.dumps(x, ensure_ascii=False) for x in ("%s, %s" % (sch.stem, case), sch.stem + ".kicad_pcb", band)),
                                                                                      "roughness = %g\n" % rough if rough else ""), encoding="utf-8")
        if case in files:
            shutil.copy(files[case], to / (sch.stem + Path(files[case]).suffix))
        kept[case] = to
    return kept


def measured(nets, todo, what, names, s):
    """{case: results}. An edge is followed from value to value, outwards from the nominal one, so that it is still found far away."""
    got = {"nominal": study.measure(nets["nominal"], what)}
    if s["grid"]:
        return {n: study.measure(x, what) for n, x in nets.items()}
    for n in dict.fromkeys(k for _, c in todo for k in c):
        line = sorted(((c[n], case) for case, c in todo if list(c) == [n] and case in nets), key=lambda v: v[0])
        for way in ([v for v in line if v[0] > names[n][1]], [v for v in reversed(line) if v[0] < names[n][1]]):
            now = what
            for _, case in way:
                got[case], now = study.track(nets[case], now)
    return got


def run(a, s, sch, out, version, tell=print, rough=None):
    import sweep_report
    native = native_sonnet.Native(sch) if native_sonnet.is_project(sch) else None
    model = native or (freecad.Model(sch, s.get("board")) if freecad.is_model(sch) else None)
    word = model.word if model else "schematic"
    names = model.sizes() if model else sizes(sch.read_text(encoding="utf-8"))
    spelled = {n.lower(): n for n in names}
    s = dict(s, sweep={spelled.get(n.lower(), n): v for n, v in s["sweep"].items()})
    warn = None
    if native:
        native_sonnet.start(native, s, tell)
        warn = native_sonnet.check_sweep(native, s, names)
        if warn:
            tell("WARNING: " + warn)
    todo = cases(s, names, word)
    out.mkdir(parents=True, exist_ok=True)
    (out / "sweep.toml").write_text(as_toml(s), encoding="utf-8")
    (out / "names.json").write_text(json.dumps({n: v[1] for n, v in names.items()}), encoding="utf-8")
    tell("%d cases with %s, %s GHz: %s" % (len(todo), s["solver"], s["band"], ", ".join(n for n, _ in todo)))
    own = {n: {k: ("=", v) for k, v in c.items()} for n, c in todo} if native else {}
    drawn, failed = ({n: native.design(c) for n, c in own.items()}, {}) if native else boards(sch, todo, out, tell, model)
    for d in drawn.values():
        if rough:
            d.model["roughness"] = rough
    todo_ok = [c for c in todo if c[0] in drawn]
    sweep_report.geometry(todo_ok, drawn, names, sch.stem, out / "geometry.png", s)
    if a.list:
        tell("Nothing was solved. What changes: %s" % (out / "geometry.png"))
        return None
    d = drawn["nominal"]
    if native:
        d.warnings += [warn] * bool(warn) + native.notes
        texts = {n: native.text(c) for n, c in own.items()}
        if s["mesh_check"]:
            texts["mesh"] = native.text({}, 2)
            todo_ok.append(("mesh", {}))
        got = native_sonnet.solved(a, native, texts, out, s, todo_ok, tell)
        if got is None:
            return None
        files, failed = got
        return _report(s, sch, todo, todo_ok, d, drawn, names, files, failed, out, version, tell, rough, model, word, getattr(a, "so_far", False))
    texts = {n: json.dumps(study.changed(b.model, {}, d), sort_keys=True) for n, b in drawn.items()}
    if s["mesh_check"] and s["solver"] == "mom25d":
        texts["mesh"] = json.dumps(study.changed(d.model, {}, d, 0.93), sort_keys=True)
        todo_ok.append(("mesh", {}))
    files, not_solved = study.solve(s, todo_ok, d.model, d, out, version, a, tell, texts)
    version = study.made_by(files, s["solver"], version)
    failed.update(not_solved)
    return _report(s, sch, todo, todo_ok, d, drawn, names, files, failed, out, version, tell, rough, model, word, getattr(a, "so_far", False))


def _report(s, sch, todo, todo_ok, d, drawn, names, files, failed, out, version, tell, rough, model, word, so_far=False):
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
    kept = {} if s.get("native") else keep(sch, todo, drawn, files, out, here, s["band"], rough, model)
    report = sweep_report.write(s, d, [c for c in todo if c[0] in got], nets, what, got, noise, names, failed, sch.stem, version, here, [c for c in todo if c[0] in kept], (word, model.program if model else "Qucs-S"))
    tell("Report: %s" % report)
    if failed and not so_far:
        raise SystemExit("NOT EVERY CASE has a result: %d of %d are missing." % (len(failed), len(todo)))
    return report
