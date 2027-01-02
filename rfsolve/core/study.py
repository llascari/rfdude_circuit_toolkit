"""A study: one board, solved at the nominal values and at the limits of its tolerances. What moves the filter, and by how much?

`rfsolve study` and its window use this. Everything that varies is a change of the prepared board (board.json), so it works for every layout and every solver.
Which parameters are on, what to look at and the limits of the design come from study.toml or the command line. Cases that are solved stay: only new ones are solved.
"""
import copy
import csv
import fnmatch
import hashlib
import itertools
import json
import math
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import limits
from live import Run
from formulas import scale
import part_values
import settings_file

HERE = Path(__file__).resolve().parent
# name: (what people call it, unit, smallest value, what the change is)
PARAMETERS = {
    "height": ("board thickness", "mm", 0.0, "dielectric from the ground to the lines"),
    "er": ("dielectric constant", "", 1.0, "Dk, εr"),
    "etch": ("line width (etching)", "mm", None, "every line this much wider or narrower, every gap the opposite"),
    "tand": ("loss tangent", "", 0.0, "Df, tan δ"),
    "copper": ("copper thickness", "mm", 0.0, "only the loss changes in most planar solvers"),
    "shift": ("hole registration", "mm", None, "all holes together against the copper, in x and in y"),
    "drill": ("hole diameter", "mm", 0.0, "all holes larger or smaller"),
    "scatter": ("each hole on its own", "mm", None, "random: every hole somewhere else, in x and in y. Needs random boards"),
}
HOLES = ("shift", "drill", "scatter")
# what a case changes: a registration is two shifts
VARY = {**{n: v for n, v in PARAMETERS.items() if n not in ("shift", "scatter")}, "shift_x": ("holes in x", *PARAMETERS["shift"][1:]), "shift_y": ("holes in y", *PARAMETERS["shift"][1:])}
FROM_DRAWN = ("etch", "shift_x", "shift_y")                                  # these are 0 in the nominal board
TRIALS = 10                                                                  # random boards, if only a scatter asks for them
UNITS = {"": 1.0, "mm": 1.0, "um": 1e-3, "µm": 1e-3, "mil": 0.0254, "in": 25.4}
PART = {}                                                                    # R, L and C of the board that is studied: {name: (kind, factor of its unit)}. `with_parts` fills it, and adds them to PARAMETERS and VARY
COLOURS = {"height": "#2a78d6", "er": "#eda100", "etch": "#1baf7a", "tand": "#e34948", "copper": "#4a3aa7"}
KEYS = {"solver": "mom25d", "quality": "normal", "band": None, "points": 201, "box": False, "corners": False, "mesh_check": True, "levels": [3.0, 20.0], "paths": [], "random": 0,
        "distribution": "normal", "seed": 1, "close_gaps": 0.0, "allow_gaps": False}


# ---- what is asked for

def amount(text, nominal, name):
    """0.018, "0.018 mm", "1 mil" or "5%" as a number in the unit of the parameter."""
    if name in PART and "%" not in str(text):
        kind, factor = PART[name]
        got, v = part_values.value(re.sub(r"^\s*(±|\+-|\+/-)", "", str(text)), kind)
        if got != kind:
            raise SystemExit("%s: %s is no tolerance of a value in %s. Examples: 5%%, 0.2%s" % (name, text, PARAMETERS[name][1], PARAMETERS[name][1].replace(" ", "")))
        return v / factor
    m = re.fullmatch(r"\s*(?:±|\+-|\+/-)?\s*(\d+\.?\d*(?:e-?\d+)?|\.\d+)\s*(%|mm|um|µm|mil|in|)\s*", str(text), re.I)
    if not m or m[2] and m[2] != "%" and PARAMETERS[name][1] != "mm":
        raise SystemExit("%s: %s is no tolerance. Examples: 0.02, 5%%%s" % (name, text, ", 0.018mm, 1mil" if PARAMETERS[name][1] else ""))
    if m[2] == "%":
        if not nominal:
            raise SystemExit("%s: its nominal value is 0, so %% makes no sense. Give it in mm." % name)
        return float(m[1]) / 100 * nominal
    return float(m[1]) * UNITS[m[2].lower()]


def settings(file=None, **typed):
    """All settings: the usual ones, then those of a study.toml, then what was typed (None: not typed). Names of a project: first `also`."""
    s = dict(copy.deepcopy(KEYS), tolerance={}, limits=[])
    if file:
        t = settings_file.load(file, "study")
        s.update(t.get("study", {}), limits=t.get("limits", []))
        for n, v in t.get("tolerance", {}).items():
            v = v if isinstance(v, dict) else {"plus_minus": v}
            if "plus_minus" not in v:
                raise SystemExit("%s: %s needs plus_minus, and may have on = false" % (file, n))
            s["tolerance"][n] = {"plus_minus": v["plus_minus"], "on": bool(v.get("on", True))}
    only = typed.pop("only", None)
    for t in typed.pop("tolerance", None) or []:
        n, _, v = t.partition("=")
        s["tolerance"][n.strip()] = {"plus_minus": v.strip(), "on": True}
    s.update({k: v for k, v in typed.items() if v is not None})
    bad = set(s["tolerance"]) | set(only or [])
    bad = sorted(n for n in bad - set(PARAMETERS) if not maybe_part(n))
    if bad:
        raise SystemExit("Unknown parameter %s. Known: %s, and R, L and C of the board by their names, as C1" % (", ".join(bad), ", ".join(PARAMETERS)))
    if only is not None:
        if set(only) - set(s["tolerance"]):
            raise SystemExit("--only %s: it has no tolerance yet. Add --tolerance %s=..." % ((sorted(set(only) - set(s["tolerance"]))[0],) * 2))
        for n, v in s["tolerance"].items():
            v["on"] = n in only
    if not s["levels"] or any(not isinstance(v, (int, float)) or v <= 0 for v in s["levels"]):
        raise SystemExit("levels: numbers of dB above 0, for example 3,10,20")
    if s["distribution"] not in ("normal", "uniform"):
        raise SystemExit("distribution: normal (the limit is 3 sigma, and nothing lies outside) or uniform")
    if not isinstance(s["random"], int) or s["random"] < 0:
        raise SystemExit("random: how many boards, 0 for none")
    s["paths"] = [p.upper() for p in s["paths"]]
    if any(not re.fullmatch(r"S[1-9][1-9]", p) for p in s["paths"] + [str(x.get("path", "")).upper() for x in s["limits"]]):
        raise SystemExit("A path is written S21 or S31.")
    checked_limits(s["limits"])
    return s


def checked_limits(limits):
    for x in limits:
        x["path"] = str(x.get("path", "")).upper()
        if set(x) - {"path", "from", "to", "above", "below"} or not {"from", "to"} <= set(x) or ("above" in x) == ("below" in x):
            raise SystemExit("A limit needs path, from, to (GHz), and one of above or below (dB).")
    return limits


def as_toml(s):
    v = lambda x: json.dumps(x, ensure_ascii=False)
    o = ["# rfsolve study", *settings_file.head("study"), "", "[study]"] + ["%s = %s" % (k, v(s[k])) for k in KEYS if s[k] is not None]
    for n, t in s["tolerance"].items():
        o += ["", "[tolerance.%s]" % (n if re.fullmatch(r"[\w-]+", n, re.A) else v(n)), "plus_minus = %s" % v(t["plus_minus"]), "on = %s" % v(t["on"])]
    for x in s["limits"]:
        o += ["", "[[limits]]"] + ["%s = %s" % (k, v(y)) for k, y in x.items()]
    return "\n".join(o) + "\n"


# ---- the cases

def also(names):
    """Names of a project as parameters of this study, beside the usual ones: {name: unit}. Those of the study before go."""
    for n in [n for n, v in PARAMETERS.items() if v[3] is None]:
        del PARAMETERS[n], VARY[n]
    for n, unit in names.items():
        PARAMETERS[n] = VARY[n] = (n, unit, None, None)


def maybe_part(name):
    """Can it be a part of a board that is not read yet? C1, or C* for all whose names begin with C. So a slip as `heigth` is still found at once."""
    return bool(re.search(r"[\d*?]", name))


def known(parts):
    """These parts as parameters, {name: (R, L or C, factor of its unit, unit)}, as parts.json of a study has them. Those before go."""
    also({})
    PART.clear()
    for n, (kind, factor, unit) in parts.items():
        PART[n] = kind, factor
        PARAMETERS[n] = VARY[n] = n, unit, 0.0, None


def with_parts(model, s=None):
    """R, L and C of this board as parameters, those of the board before go. s: settings, whose names are checked now; C* becomes all parts whose names fit."""
    known({e["ref"]: (e["type"], scale(e["value"])[1], scale(e["value"])[0] + part_values.NAMES[e["type"]]) for e in part_values.every(model)
           if e.get("type") and e.get("value") and not e.get("open") and not e.get("file")})
    if s is None:
        return
    told = {}
    for n, t in s["tolerance"].items():
        fits = [n] if n in PARAMETERS else [k for k in PART if re.search(r"[*?]", n) and fnmatch.fnmatchcase(k, n)]
        if not fits:
            e = next((e for e in part_values.every(model) if e["ref"] == n), None)
            raise SystemExit("%s: the board has no such part with a value. It has: %s" % (n, ", ".join(PART) or "none") if not e else
                             "%s: it has %s, so there is nothing to vary" % (n, "the file " + e["file"]["name"] if e.get("file") and not e.get("open") else "no value above 0"))
        for k in fits:
            if k == n or k not in s["tolerance"]:                           # C1=2% counts more than C*=5%
                told[k] = dict(t)
    s["tolerance"] = told


def nominal(d):
    import design
    if hasattr(d, "nominal"):                                               # a project in its own format
        return d.nominal
    return {"height": d.h, "er": design.er_mix(d), "etch": 0.0, "tand": max(l["tand"] for l in d.diel), "copper": d.cu_t, "shift_x": 0.0, "shift_y": 0.0,
            "drill": min((v["drill"] for v in d.vias), default=0.0), **{e["ref"]: e["value"] / PART[e["ref"]][1] for e in part_values.every(d.model) if e["ref"] in PART}}


def axes(s):
    """What goes to its limits, and how many random boards there are."""
    on = [n for n, t in s["tolerance"].items() if t["on"]]
    ends = [k for n in on for k in (("shift_x", "shift_y") if n == "shift" else () if n == "scatter" else (n,))]
    return ends, s["random"] or (TRIALS if "scatter" in on else 0)


def how_many(s):
    ends, random = axes(s)
    return 1 + 2 * len(ends) + bool(s["mesh_check"] and s["solver"] == "mom25d") + (2 ** len(ends) if s["corners"] and len(ends) > 1 else 0) + random


def single(todo):
    """The cases with one parameter at a limit: [(case, parameter, change)]."""
    return [(n, *next(iter(v.items()))) for n, v in todo if len(v) == 1 and not n.startswith("random-")]


def amounts(s, d):
    """{what goes to its limits: how far}, and how far each hole goes on its own."""
    base, on, scatter = nominal(d), {}, 0.0
    for n, t in s["tolerance"].items():
        if t["on"] and n in HOLES and not d.vias:
            raise SystemExit("%s: this board has no holes from its lines to the ground. Switch it off." % n)
        if t["on"] and n in ("shift", "scatter"):
            v = amount(t["plus_minus"], 0, n)
            if v <= 0:
                raise SystemExit("%s: a tolerance must be above 0. Switch it off instead." % n)
            if n == "shift":
                on.update(shift_x=v, shift_y=v)
            else:
                scatter = v
        elif t["on"]:
            on[n] = amount(t["plus_minus"], base[n], n)
            low = PARAMETERS[n][2]
            if on[n] <= 0:
                raise SystemExit("%s: a tolerance must be above 0. Switch it off instead." % n)
            if n in PART and on[n] >= base[n]:
                raise SystemExit("%s: %g %s minus %g leaves no part." % (n, base[n], PARAMETERS[n][1], on[n]))
            if low is not None and base[n] - on[n] < low - 1e-12:
                raise SystemExit("%s: %g minus %g is below %g." % (n, base[n], on[n], low))
    if not on and not scatter:
        raise SystemExit("Nothing varies. Example: --tolerance height=0.018mm --tolerance er=0.02 --tolerance etch=0.025mm")
    return on, scatter


def random_boards(s, on, scatter, holes, many):
    """[{parameter: change}]. The same boards each time, so that solved ones are found again; more of them begin with the same ones."""
    rng = random.Random(s["seed"])

    def value(most):
        while True:
            v = rng.uniform(-most, most) if s["distribution"] == "uniform" else rng.gauss(0, most / 3)
            if abs(v) <= most:
                return v
    out = []
    for _ in range(many):
        out.append({n: value(a) for n, a in on.items()})
        if scatter:
            out[-1]["scatter"] = [[value(scatter), value(scatter)] for _ in range(holes)]
    return out


def cases(s, d):
    """[(name, {parameter: change})]: nominal, each parameter that is on at both limits, the nominal case with other cells, with corners every combination of limits, and random boards."""
    on, scatter = amounts(s, d)
    out = [("nominal", {})] + [("%s-%s" % (n, w), {n: f * a}) for n, a in on.items() for w, f in (("low", -1), ("high", 1))]
    if s["mesh_check"] and (s["solver"] == "mom25d" or s.get("native")):
        out.append(("mesh", {}))
    if s["corners"] and len(on) > 1:
        out += [("corner_" + "_".join("%s-%s" % (n, "low" if f < 0 else "high") for n, f in zip(on, c)), {n: f * a for (n, a), f in zip(on.items(), c)}) for c in itertools.product((-1, 1), repeat=len(on))]
    out += [("random-%03d" % i, c) for i, c in enumerate(random_boards(s, on, scatter, len(d.model.get("vias", [])), axes(s)[1]), 1)]
    return out


def changed(model, change, d, cells=1.0, etching=False):
    """The prepared board with other values. The solver takes the size of its cells from the nominal board, so that a new mesh does not look like an effect.
    etching: this study has it, so the grid of mom25d has to follow the copper in all cases."""
    import design
    m = copy.deepcopy(model)
    m["mesh_of"] = dict(h=d.h, w=min(p["w"] for p in d.ports), er=max(l["er"] for l in d.diel), cells=cells, **(dict(etching=True) if etching else {}))
    z = {c["name"]: c["z"] for c in m["copper_layers"]}
    top, low = z[d.signal], z[d.ground]
    k, more = 1 + change.get("height", 0) / d.h, change.get("height", 0)
    move = lambda v: v if v <= low else v + more if v >= top - 1e-9 else low + (v - low) * k
    for c in m["copper_layers"]:
        c["z"] = move(c["z"])
        if c["name"] == d.signal and "copper" in change:
            c["thickness"] = c.get("thickness", d.cu_t) + change["copper"]
    er, tand = 1 + change.get("er", 0) / design.er_mix(d), change.get("tand", 0)
    for l in m["dielectric_layers"]:
        if l["z_bottom"] >= low - 1e-6 and l["z_top"] <= top + 1e-6:
            l["epsilon"], l["loss_tangent"] = l["epsilon"] * er, max(0.0, l["loss_tangent"] + tand)
        l["z_top"], l["z_bottom"] = move(l["z_top"]), move(l["z_bottom"])
    if more and (m.get("lumped_elements") or any(k.startswith("z") for v in m.get("vias", []) for k in v)):
        for e in m.get("lumped_elements", []):
            for end in ("start", "stop"):
                e[end][2] = move(e[end][2])
        for v in m.get("vias", []):
            v.update({k: move(v[k]) for k in v if k.startswith("z")})
    for i, v in enumerate(m.get("vias", [])):                               # the hole moves, its pad stays with the copper
        x, y = change["scatter"][i] if "scatter" in change else (0.0, 0.0)
        v["x"], v["y"], v["r"] = v["x"] + x + change.get("shift_x", 0), v["y"] + y + change.get("shift_y", 0), v["r"] + change.get("drill", 0) / 2
        v["pad"] = 2 * v["r"]
    for e in m.get("lumped_elements", []):
        if e["ref"] in PART and e["ref"] in change:
            e["value"] += change[e["ref"]] * PART[e["ref"]][1]
    if change.get("etch"):
        m["etch"] = change["etch"]
    return m


# ---- solving

INPUT = {"mom25d": [3]}                                                     # goes up when our own input for a solver changes its results: cases solved before are solved again. 2: exact copper edges, 2026-12-29. 3: triangles, 2027-01-01
PARTS = ["parts 1"]                                                         # the same, only for mom25d and boards with parts. 1: parts are added after the field solver, 2027-01-01


def moves(s, texts):
    """Does the copper, a hole or a port differ between the cases? Then mom25d gets the nominal board with each one, to move its triangles: new ones for each case look like an effect.
    By what the study lists, not by what is switched on, or else every other case would be solved again."""
    if not texts:
        return any(n in s["tolerance"] for n in ("etch", *HOLES))
    where = lambda m: [m.get("polygons"), [[v.get(k) for k in "xyr"] for v in m.get("vias", [])], m.get("ports"), m.get("etch"),
                       [[e["ref"], e.get("pads"), e["start"][:2], e["stop"][:2]] for e in part_values.every(m)]]
    return len({json.dumps(where(json.loads(t)), sort_keys=True) for t in texts.values()}) > 1


def nominal_of(text):
    """What the solver needs of the nominal board to make its mesh again: no values of parts, which would hide that two cases have the same copper."""
    m = json.loads(text)
    o = {k: m[k] for k in ("polygons", "added", "vias", "ports", "port_names", "copper_layers", "dielectric_layers", "edge") if k in m}
    return dict(o, lumped_elements=[{k: e[k] for k in ("ref", "ny", "pads", "start", "stop") if k in e} for e in part_values.every(m)], open_parts=[])


def own_mesh(files, solver):
    """A warning that names the cases whose copper the nominal mesh could not follow, or nothing."""
    names = []
    for n, f in files.items():
        said = f.with_name(solver + ".json")
        if said.exists() and (json.loads(said.read_text(encoding="utf-8")).get("info") or {}).get("mesh") == "its own triangles":
            names.append(n)
    return ["The triangles of the nominal board could not follow the copper of %s: these cases have their own. Against the nominal case, a shift that is not clearly larger than that of the mesh check is no result." % ", ".join(names)] if names else []


def broken_out(boards):
    """{case: the largest part of a hole that lies beside the copper}. A hole that misses it altogether is another circuit."""
    from shapely.geometry import Point
    out = {}
    for n, b in boards.items():
        if len(b.vias) != len(boards["nominal"].vias):
            raise SystemExit("%s: a hole misses its copper. That is another circuit." % n)
        holes = [Point(v["x"], v["y"]).buffer(v["drill"] / 2) for v in b.vias]
        most = max([h.difference(b.copper).area / h.area for h in holes], default=0)
        if most > 0.01:
            out[n] = most
    return out


def solve(s, todo, model, d, out, version, a, tell=print, texts=None):
    """Solve what is not there yet. Returns {case: its Touchstone file}, {case: why not}. texts: {case: its prepared board}, if they are not changes of one model."""
    import main
    band, folder = s["band"], out / "cases"
    folder.mkdir(parents=True, exist_ok=True)
    files, failed, new, keys, so_far = {}, {}, [], {}, getattr(a, "so_far", False)
    grid = s["solver"] == "mom25d" and getattr(a, "mesh", None) == "grid"
    etching = grid and "etch" in s["tolerance"]                             # also when it is switched off: else every other case would be solved again
    like = nominal_of(texts["nominal"] if texts else json.dumps(changed(model, {}, d))) if s["solver"] == "mom25d" and not grid and moves(s, texts) else None
    for name, change in todo:
        text = texts[name] if texts else json.dumps(changed(model, change, d, 0.93 if name == "mesh" else 1.0, etching), sort_keys=True)
        if grid or like:
            text = json.loads(text)
            text = json.dumps(dict(text, mesh_of=dict(text.get("mesh_of") or {}, **(dict(grid=True) if grid else dict(nominal=like)))), sort_keys=True)
        key = hashlib.sha256(json.dumps([text, s["solver"], s["quality"], band, s["points"], version, *INPUT.get(s["solver"], ()), *PARTS * (s["solver"] == "mom25d" and bool(json.loads(text).get("lumped_elements")))]).encode()).hexdigest()
        here, keys[name] = folder / name, key
        done = next(here.glob(s["solver"] + ".s*p"), None) if (here / "key").exists() and (here / "key").read_text() == key else None
        if done:
            files[name] = done
            continue
        if so_far:
            failed[name] = "not solved yet"
            continue
        new.append((name, key, text))
    if so_far:
        if "nominal" not in files:
            raise SystemExit("The nominal case is not solved yet, and every result is compared with it.")
        return files, failed
    live = Run(out, s, todo, keys, files, bool(a.fleet))                    # from here on nobody else works in this folder
    try:
        if getattr(a, "browse", False):
            import browse
            browse.beside(out)
        files, failed = _solve(s, new, files, failed, folder, a, tell, band, live)
    except BaseException as e:
        live.end("stopped" if live.wanted() or isinstance(e, KeyboardInterrupt) else "failed")
        raise
    live.end("solved")
    return files, failed


def _solve(s, new, files, failed, folder, a, tell, band, live):
    import main
    copper = {n: folder / n for n in files}                                 # where a case can have the copper of others
    texts, new, later = {n: t for n, _, t in new}, *_shared(s, new, copper)
    for name, _, text in new + later:
        here = folder / name
        shutil.rmtree(here, ignore_errors=True)
        here.mkdir()
        (here / "board.json").write_text(text)
    new, later = [n[:2] for n in new], [(n[0], n[1]) for n in later]
    if files:
        tell("%d of %d cases are there already" % (len(files), len(files) + len(new) + len(later)))
    call = lambda board, to: ["one", s["solver"], str(board), str(to), "--band", band, "--points", str(s["points"]), "--quality", s["quality"], *(["--threads", str(a.threads)] if getattr(a, "threads", None) else []), *["--large"] * bool(getattr(a, "large", False))]
    if a.fleet and new:
        failed.update(_fleet(s, new, folder, call, a, tell))
    for i, (name, key) in enumerate(new, 1):
        here, t = folder / name, time.time()
        if live.wanted() and not a.fleet:
            raise SystemExit(stopped(len(files), len(files) + len(new) + len(later) - i + 1 + len(failed)))
        if not a.fleet:
            live.write(now=name, since=t, failed=failed)
            p = limits.run([sys.executable, str(HERE / "main.py"), *call(here / "board.json", here)], *(getattr(a, k, None) for k in ("memory", "minutes", "threads")), log=here / "run.txt", stop=lambda: live.wanted() == "now")
            if p.returncode == limits.STOPPED:
                raise SystemExit(stopped(len(files), len(files) + len(new) + len(later) - i + 1 + len(failed)))
            if p.returncode:
                failed[name] = (p.stderr.strip().splitlines() or ["no message"])[-1][:300]
        file = next(here.glob(s["solver"] + ".s*p"), None)
        if file and name not in failed:
            (here / "key").write_text(key)
            files[name] = file
        elif name not in failed:
            failed[name] = "no result"
        tell("  %d/%d  %-24s %s" % (i, len(new) + len(later), name, "FAILED: " + failed[name] if name in failed else "on the lab computers" if a.fleet else "%.0f s" % (time.time() - t)))
        if name == "nominal" and name in failed:
            raise SystemExit("The nominal case failed, so the others were not solved: %s" % failed[name])
    for i, (name, key) in enumerate(later, len(new) + 1):
        why = _only_parts(s, json.loads(texts[name]), folder, folder / name)
        if why:
            failed[name] = why
        else:
            (folder / name / "key").write_text(key)
            files[name] = next((folder / name).glob(s["solver"] + ".s*p"))
        tell("  %d/%d  %-24s %s" % (i, len(new) + len(later), name, "FAILED: " + why if why else "0 s, the copper is solved already"))
    return files, failed


def _shared(s, new, there):
    """(the cases to solve, those that only need other parts on copper that another case has). Only mom25d adds the parts after the copper."""
    if s["solver"] != "mom25d":
        return new, []
    seen, first, later = set(), [], []
    for n, folder in there.items():
        if (folder / "copper.json").exists():
            seen.add(part_values.copper_of(json.loads((folder / "board.json").read_text())))
    for x in new:
        model = json.loads(x[2])
        text = part_values.copper_of(model) if part_values.every(model) else None
        (later if text in seen else first).append(x)
        seen |= {text} if text else set()
    return first, later


def _only_parts(s, model, folder, here):
    """One case from the copper of another one. Returns why not, or None."""
    import main
    import skrf
    sys.path.insert(0, str(main.HOME / "rfsim" / "plugins"))
    for other in part_values.with_copper(model, sorted(f.parent for f in folder.glob("*/copper.json"))):
        if (other / "key").exists():
            try:
                got = part_values.again(model, other)
            except SystemExit as e:
                return str(e)
            if got:
                said = json.loads((other / (s["solver"] + ".json")).read_text(encoding="utf-8"))
                skrf.Network(f=got[0], s=got[1], z0=50, f_unit="hz").write_touchstone(s["solver"], dir=str(here))
                (here / (s["solver"] + ".json")).write_text(json.dumps(dict(said, seconds=0.0, info=dict(said.get("info") or {}, copper_kept=True, copper_of=other.name))))
                return None
    return "the case with its copper was not solved"


def made_by(files, solver, otherwise):
    """The version that made the results, as the computer that solved each one wrote it down: lab computers can have another one than this computer."""
    said = [f.with_name(solver + ".json") for f in files.values()]
    found = list(dict.fromkeys(json.loads(f.read_text(encoding="utf-8")).get("version") or otherwise for f in said if f.exists()))
    if len(found) > 1:
        return " and ".join(found) + " (**DIFFERENT VERSIONS**: a small difference between cases can come from that)"
    return found[0] if found else otherwise


def for_sonnet(s, todo, boards, d, out, tell, like=None):
    """One Sonnet project for each case, all with the same cells and walls. What Sonnet saved beside a project (<case>.sNp) is read.
    like: the cases that set the cells and walls, if not all: those that a search begins with, so that one more changes nothing in the others."""
    import write_sonnet
    folder, files, open_ = out / "sonnet", {}, []
    folder.mkdir(parents=True, exist_ok=True)
    every, cells = [boards["nominal"], *(boards[n] for n in like or boards)], {"fast": 10, "normal": 20, "fine": 40}[s["quality"]]
    a, b = (float(x) for x in s["band"].split(":"))
    mark = lambda t: hashlib.sha256(re.sub("<Date>.*?</Date>", "", t).encode()).hexdigest()       # what is solved, whatever wrote it
    for name, _ in todo:
        text, i = write_sonnet.text(boards[name], (a, b), s["points"], cells, like=every, name=name)
        file, same = folder / (name + ".sonx"), folder / (name + ".key")
        key = mark(text + "".join(i["files"][f] for f in sorted(i["files"])))
        was = None if not file.exists() else same.read_text() if same.exists() else mark(file.read_text(encoding="utf-8", errors="replace"))      # projects copied without their .key
        if was != key:
            for f, t in i["files"].items():
                (folder / f).write_text(t, encoding="utf-8")
            file.write_text(text, encoding="utf-8")
        same.write_text(key)
        got = [f for f in folder.glob(name + ".s*p") if f.stat().st_mtime >= file.stat().st_mtime]
        if got:
            files[name] = got[0]
        else:
            open_.append(name)
        if name == "nominal":
            tell("All projects: %d x %d cells of %.5g x %.5g mm. The straight edges of all cases are within %.2g um of a cell%s" % (
                *i["cells"], *i["cell"], 1000 * i["off"], "" if i["off"] <= 0.0011 else ". WARNING: that is much for a small change of the etching" + (". Try --quality fine" if s["quality"] != "fine" else "")))
    return files, open_, folder, i["cell"]


def stopped(n, of):
    return "Stopped by you. %d of %d cases are solved and stay. The same command goes on from here. A report on what is there: rf-browse, Report now" % (n, of)


def _fleet(s, new, folder, call, a, tell):
    """All new cases as one job list for the lab computers, from a throw-away Git repository."""
    around = Path(tempfile.mkdtemp(prefix="rfsolve-study-"))
    box = around / "rfsolve-study"                                    # one fixed name: `fleet` keeps a copy on each computer for each name
    box.mkdir()
    shutil.copytree(HERE, box / "core", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(HERE.parent / "rfsolve", box / "rfsolve")
    (box / "rfsolve").chmod(0o755)
    for name, _ in new:
        shutil.copy(folder / name / "board.json", box / (name + ".json"))
    (box / "jobs.txt").write_text("".join("./rfsolve %s\n" % " ".join(call(name + ".json", '"$FLEET_OUT"')) for name, _ in new))
    git = lambda *g: subprocess.run(["git", "-c", "user.name=rfsolve", "-c", "user.email=rfsolve@localhost", *g], cwd=box, check=True, capture_output=True)
    git("init", "-q"), git("add", "-A"), git("commit", "-qm", "study")
    subprocess.run([str(Path("~/.local/bin/fleet").expanduser()), "sweep", "study-%d" % (time.time_ns() // 1000), "--needs", "rfsolve", "--jobs", "jobs.txt", "--threads", str(a.threads or 4),
                    "--memory", a.memory or "16G", "--minutes", str(a.minutes or 120), *(["--on", a.on] if a.on else []), "--out", str(box / "results")], cwd=box)
    failed = {}
    for j in (box / "results").glob("*/result.json"):
        r = json.loads(j.read_text())
        name = Path(r["command"].split()[3]).stem
        if r["status"] != "ok":
            failed[name] = r["status"]
        for f in [*j.parent.rglob(s["solver"] + ".*"), *j.parent.rglob("copper.*")]:
            if f.is_file() and f.suffix != ".log":
                shutil.copy(f, folder / name / f.name)
    if failed or not any((box / "results").glob("*/result.json")):
        tell("The logs are in %s" % (box / "results"))
    else:
        shutil.rmtree(around)
    return failed


# ---- what a result says

def curve(net, path):
    """(GHz, dB) of one path, finely interpolated."""
    import numpy as np
    from scipy.interpolate import PchipInterpolator
    import report
    f, g = net.f / 1e9, np.linspace(net.f[0] / 1e9, net.f[-1] / 1e9, 20001)
    return g, PchipInterpolator(f, report.db(net.s[:, int(path[1]) - 1, int(path[2]) - 1]))(g)


def crossings(g, y, level):
    """[(GHz, rising?)] where the curve passes a level."""
    import numpy as np
    k = np.where((y[:-1] >= level) != (y[1:] >= level))[0]
    return [(float(g[i] + (level - y[i]) * (g[i + 1] - g[i]) / (y[i + 1] - y[i])), bool(y[i + 1] > y[i])) for i in k]


def paths_of(net, s):
    n = net.nports
    out = s["paths"] or (["S%d1" % p for p in range(2, n + 1)] or ["S11"])
    if any(max(int(p[1]), int(p[2])) > n for p in out + [x["path"] for x in s["limits"]]):
        raise SystemExit("The board has %d ports: %s is not possible." % (n, ", ".join(out)))
    return out


def looked_for(net, s):
    """What to follow in all cases, found in the nominal one: {name: (path, kind, level, which)}. Levels count down from the best nominal loss, those of S11 from 0 dB."""
    out = {}
    for p in paths_of(net, s):
        g, y = curve(net, p)
        match = p[1] == p[2]
        best = 0.0 if match else float(y.max())
        out[p + (" lowest" if match else " best")] = (p, "lowest" if match else "best", None, None, "dB")
        for l in s["levels"]:
            found, peak = crossings(g, y, best - l), float(g[y.argmin() if match else y.argmax()])
            if len(found) > 4:                                              # ripple or far spurs: only the skirts on both sides of the best point
                found = sorted([c for c in found if c[0] < peak][-1:] + [c for c in found if c[0] > peak][:1])
            tag = "%s −%g dB" % (p, l)
            for i, (f, up) in enumerate(found):
                name = "%s, %s edge" % (tag, "rising" if up else "falling")
                name += " at %.4g" % f if sum(c[1] == up for c in found) > 1 else ""
                out[name] = (p, "edge", best - l, (f, up), "GHz")
            if len(found) == 2:
                out[tag + ", centre"], out[tag + ", width"] = (p, "centre", best - l, found, "GHz"), (p, "width", best - l, found, "GHz")
    return out


def follow(g, y, level, edge, near):
    """The same edge in another case: the nearest one in the same direction, if it did not run away."""
    c = [f for f, up in crossings(g, y, level) if up == edge[1]]
    f = min(c, key=lambda v: abs(v - near), default=None)
    return f if f is not None and abs(f - near) < 0.2 * (g[-1] - g[0]) else None


def measure(net, what):
    """{name: number or None} for one case."""
    out, seen = {}, {}
    for name, (p, kind, level, which, _) in what.items():
        g, y = seen.setdefault(p, None) or curve(net, p)
        seen[p] = (g, y)
        if kind in ("best", "lowest"):
            out[name] = float(y.max() if kind == "best" else y.min())
        elif kind == "edge":
            out[name] = follow(g, y, level, which, which[0])
        else:
            a, b = (follow(g, y, level, e, e[0]) for e in which)
            out[name] = None if a is None or b is None else (a + b) / 2 if kind == "centre" else b - a
    return out


def track(net, what):
    """(results, what to look for next): each edge is looked for again near where it is now."""
    got, now = measure(net, what), {}
    for name, (p, kind, level, which, unit) in what.items():
        if kind in ("edge", "centre", "width"):
            g, y = curve(net, p)
            move = lambda e: (follow(g, y, level, e, e[0]) or e[0], e[1])
            which = move(which) if kind == "edge" else [move(e) for e in which]
        now[name] = (p, kind, level, which, unit)
    return got, now


def margins(net, limits):
    """How far each limit is met, dB; below 0: not met."""
    out = []
    for x in limits:
        g, y = curve(net, x["path"])
        k = (g >= x["from"]) & (g <= x["to"])
        if not k.any():
            raise SystemExit("The limit of %s from %g to %g GHz is outside the solved band." % (x["path"], x["from"], x["to"]))
        out.append(float(y[k].min() - x["above"] if "above" in x else x["below"] - y[k].max()))
    return out


def sensitivities(got, todo, what):
    """[{result, unit, nominal, mesh, sum, rss, parameters: {name: {low, high, slope, bent}}}]. low and high: the shift at the limits."""
    on, out = {}, []
    for name, n, v in single(todo):
        on.setdefault(n, {})["low" if v < 0 else "high"] = (name, v)
    for w, (_, _, _, _, unit) in what.items():
        base = got["nominal"][w]
        row = dict(result=w, unit=unit, nominal=base, mesh=None, parameters={})
        if got.get("mesh") and got["mesh"][w] is not None:
            row["mesh"] = abs(got["mesh"][w] - base)
        for n, ends in on.items():
            v = {e: got[c][w] - base if c in got and got[c][w] is not None else None for e, (c, _) in ends.items()}
            if None not in v.values():
                span = ends["high"][1] - ends["low"][1]
                v["slope"] = (v["high"] - v["low"]) / span
                v["bent"] = abs(v["high"] + v["low"]) > 0.4 * abs(v["high"] - v["low"])
            row["parameters"][n] = v
        full = [v for v in row["parameters"].values() if v.get("slope") is not None]
        if on and len(full) == len(on):
            row["sum"] = [sum(min(v["low"], v["high"], 0) for v in full), sum(max(v["low"], v["high"], 0) for v in full)]
            row["rss"] = math.sqrt(sum(max(abs(v["low"]), abs(v["high"])) ** 2 for v in full))
        out.append(row)
    return out


# ---- the command

def run(a, s, d, out, title, version, tell=print):
    """Solve and report. Returns the folder's report."""
    import skrf
    import study_report
    import study_yield
    model = d.model
    todo = cases(s, d)
    out.mkdir(parents=True, exist_ok=True)
    (out / "study.toml").write_text(as_toml(s), encoding="utf-8")
    boards = {}
    for name, change in todo:                                               # a gap that closes is found before anything is solved
        try:
            boards[name] = d.case(change) if s.get("native") else prepared(changed(model, change, d))
        except SystemExit as e:
            raise SystemExit("%s: %s" % (name, e))
    beside = broken_out(boards)
    if beside:
        w = max(beside, key=beside.get)
        d.warnings.append("A hole breaks out of its copper in %d of %d cases, by up to %.0f %% of its area (%s). The solver sees its wall there, but nothing of what the board maker says to it." % (
            len(beside), len(boards), 100 * beside[w], w))
        tell("NOTE: " + d.warnings[-1])
    texts = {n: d.texts(n, c) for n, c in todo} if s.get("native") else None
    if s["solver"] == "sonnet" and set(HOLES) & {n for n, t in s["tolerance"].items() if t["on"]}:
        tell("NOTE: Sonnet draws a hole with whole cells. A shift smaller than a cell can be lost or look too large.")
    (out / "nominal.json").write_text(json.dumps(nominal(d)), encoding="utf-8")
    (out / "parts.json").write_text(json.dumps({n: (*PART[n], PARAMETERS[n][1]) for n in PART}), encoding="utf-8")
    (study_report.own_geometry if s.get("native") else study_report.geometry)(d, todo, boards, title, out / "geometry.png")
    tell("%d cases with %s, %s GHz: %s" % (len(todo), s["solver"], s["band"], ", ".join(n for n, _ in todo)))
    if a.list:
        tell("Nothing was solved. What changes: %s" % (out / "geometry.png"))
        return None
    if s.get("native"):
        got = d.solved(texts, todo)
        if got is None:
            return None
        files, failed = got
    elif s["solver"] == "sonnet":
        import sonnet_run
        files, open_, folder, _ = for_sonnet(s, todo, boards, d, out, tell)
        failed = {n: "not solved yet" for n in open_}
        if open_ and not getattr(a, "so_far", False) and sonnet_run.wanted(a, len(open_)):
            new, failed = sonnet_run.solve({n: folder / (n + ".sonx") for n in open_}, False, out, s, todo, files, a, tell)
            files.update(new)
        elif open_ and not getattr(a, "so_far", False):
            sonnet_run.by_hand(a, out, s, todo)
            tell("Run these in Sonnet, with your own licence: %s\nin %s. Each needs its Touchstone file beside it, for example nominal.s%dp. Then the same command again makes the report." % (
                ", ".join(n + ".sonx" for n in open_), folder, len(d.ports)))
            return None
    else:
        files, failed = solve(s, todo, model, d, out, version, a, tell)
        version = made_by(files, s["solver"], version)
        d.warnings += own_mesh(files, s["solver"])
    nets = {n: skrf.Network(str(f)) for n, f in files.items()}
    if "nominal" not in nets:
        raise SystemExit("There is no nominal result.")
    what = looked_for(nets["nominal"], s)
    got = {n: measure(x, what) for n, x in nets.items()}
    rows = sensitivities(got, todo, what)
    met = {n: margins(x, s["limits"]) for n, x in nets.items()}
    here = report_folder(out)
    for f in ("study.toml", "geometry.png"):
        shutil.copy(out / f, here / f)
    with open(here / "results.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["case", *("%s (%s)" % (k, VARY[k][1]) if k in PART else k for k in VARY), *("%s (%s)" % (k, v[4]) for k, v in what.items()), *("margin %s, dB" % study_report.limit(x) for x in s["limits"])])
        for n, change in todo:
            if n in got:
                w.writerow([n, *("%.6g" % (nominal(d)[k] + change.get(k, 0)) for k in VARY), *("" if v is None else "%.6g" % v for v in got[n].values()), *("%.3f" % v for v in met[n])])
    guess = study_yield.estimate(s, d, todo, nets, got, what, met)
    report = study_report.write(s, d, todo, nets, what, got, rows, met, failed, title, version, here, guess)
    tell("Report: %s" % report)
    if failed and not getattr(a, "so_far", False):
        raise SystemExit("NOT EVERY CASE was solved: %d of %d are missing." % (len(failed), len(todo)))
    return report


def report_folder(out):
    """A new folder report_yyyymmddhhmmss: a report never replaces an older one."""
    while True:
        here = out / time.strftime("report_%Y%m%d%H%M%S")
        try:
            here.mkdir()
            return here
        except FileExistsError:                                             # two in one second
            time.sleep(0.2)


def reports(out):
    """The folders of the reports, the newest last."""
    return sorted(f for f in out.glob("report_*") if re.fullmatch(r"report_\d{14}", f.name) and f.is_dir())


def prepared(model):
    import sys
    import design
    import main
    sys.path.insert(0, str(main.HOME / "rfsim" / "plugins"))
    from solverenv import split_rings
    return design.prepare(model, {k: [design._polygon(p, split_rings) for p in v] for k, v in model["polygons"].items()})
