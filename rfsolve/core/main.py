"""rfsolve: solve a KiCad or Qucs microstrip layout with several electromagnetic solvers and compare them."""
import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

for k in [k for k in ("OMP_NUM_THREADS",) if os.environ.get(k) == ""]:
    del os.environ[k]
HERE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("RFSOLVE_HOME", "~/.local/share/rfsolve")).expanduser()
BOXED = ("mom25d", "fieldforge", "hertzon-fem", "sonnet")          # these can put the board in a closed metal box
SOLVERS = ("openems", "emerge", "mom25d", "fieldforge", "circuitrf", "hertzon", "hertzon-fem", "sonnet")
WITH_PARTS = ("openems", "emerge", "mom25d", "sonnet")             # these take R, L and C
ON_REQUEST = ("hertzon-fem", "sonnet")                   # not part of --solvers all: slow, or with somebody's licence
sys.path[:0] = [str(HERE)]
from formats import gaps  # noqa: E402
from formats.kicad import draw_board, prepared as read, system_python  # noqa: E402
import part_values  # noqa: E402
import system  # noqa: E402


def describe(d):
    import design
    er = design.er_mix(d)
    print("Signal layer %s, ground %s, height %.3f mm, copper %.0f um" % (d.signal, d.ground, d.h, 1000 * d.cu_t))
    for l in d.diel:
        print("  dielectric %.3f mm, eps_r %g, tan d %g" % (l["t"], l["er"], l["tand"]))
    if d.rough:
        print("  foil roughness %g um (only mom25d and hertzon-fem model it)" % d.rough)
    if d.box:
        w = d.box["walls"]
        print("  closed metal box %.2f x %.2f mm, cover %.2f mm above the board" % (w[2] - w[0], w[3] - w[1], d.box["cover"]))
    print("Stackup from: %s" % {"file": "the board (Board Setup > Physical Stackup)",
                                "default": "NOWHERE. The board has no stackup, so these are KiCad-like defaults for FR-4. Set "
                                "it in Board Setup > Physical Stackup."}.get(d.model["stackup_source"], d.model["stackup_source"]))
    for p in d.ports:
        ee, z = design.er_eff_z0(p["w"], d.h, er)
        print("  %s at (%.3f, %.3f) mm, line %.3f mm wide: about %.1f ohm, eps_eff %.2f" % (p["name"], p["x"], -p["y"], p["w"], z, ee))
    print("  %d vias, %d copper areas, %.1f x %.1f mm" % (len(d.vias), len(d.copper.geoms), d.bounds[2] - d.bounds[0], d.bounds[3] - d.bounds[1]))
    for e in part_values.with_files(d.model):
        print("  %s is %s, %.4g to %.4g GHz%s" % (e["ref"], e["file"]["name"], e["file"]["ghz"][0], e["file"]["ghz"][-1], "".join("; " + n.replace("**", "") for n in e["file"]["notes"])))
    for w in d.warnings:
        print("WARNING: " + w)


def band(text, points):
    import numpy as np
    a, _, b = text.partition(":")
    a, b = float(a) * 1e9, float(b) * 1e9
    if not 0 < a < b:
        raise SystemExit("--band START:STOP in GHz, for example --band 0.1:5")
    return np.linspace(a, b, points)


def one(name, board_json, out, freqs, quality, threads=None, own=None):
    """Solve with one solver and write <out>/<name>.sNp and <name>.json. own: the Sonnet project that the board was made from, for Sonnet."""
    import numpy as np
    import skrf
    sys.path.insert(0, str(HOME / "rfsim" / "plugins"))
    from solverenv import split_rings
    import design
    import versions
    d = design.load(board_json, split_rings)
    out = Path(out).resolve()
    work = out / name
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    t = time.time()
    if d.parts and name not in WITH_PARTS:
        raise SystemExit("skipped: the board has R/L/C parts. --no-parts solves the copper alone")
    if name not in ("mom25d", "sonnet") and (by := part_values.with_files(d.model)):
        raise SystemExit("skipped: an S-parameter file stands for %s, and only mom25d and Sonnet take one. A value does for all: --part %s=..." % (", ".join(e["ref"] for e in by), by[0]["ref"]))
    if d.vias and (name == "fieldforge" or name.startswith("hertzon")):
        raise SystemExit("skipped: the board has vias, which are not connected to this solver yet")
    if name in ("fieldforge", "hertzon-fem") and design.shorted_port(d):
        raise SystemExit("skipped: %s. Use mom25d" % design.shorted_port(d))
    if name == "mom25d":
        import solve_mom25d
        s, info = solve_mom25d.solve(d, freqs, work, quality)
        f = freqs
    elif name == "fieldforge":
        import solve_fieldforge
        f, s, info = solve_fieldforge.solve(d, freqs, work, quality)
    elif name == "circuitrf":
        import solve_circuitrf
        f, s, info = solve_circuitrf.solve(d, freqs, work, quality)
    elif name == "sonnet":
        import solve_sonnet
        f, s, info = solve_sonnet.solve(d, freqs, work, quality, own)
    elif name.startswith("hertzon"):
        import solve_hertzon
        f, s, info = solve_hertzon.solve(d, freqs, work, quality, name)
    else:
        import solve_rfsim
        f, s, info = solve_rfsim.solve(d, freqs, work, quality, name, HOME, threads)
    skrf.Network(f=f, s=np.asarray(s), z0=50, f_unit="hz").write_touchstone(name, dir=str(out))
    (out / (name + ".json")).write_text(json.dumps(dict(seconds=round(time.time() - t, 1), memory_gb=used(), host=socket.gethostname(), version=versions.of(name), info=info)))
    print("%s: %.0f s" % (name, time.time() - t), flush=True)


def used():
    """GB of memory that this program or the largest one that it started took at most, or None where that is not known."""
    try:
        import resource
    except ImportError:                                         # Windows
        return None
    return round(max(resource.getrusage(w).ru_maxrss for w in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)) / (2 ** 30 if sys.platform == "darwin" else 2 ** 20), 2)


def need_fleet():
    if not os.access(os.path.expanduser("~/.local/bin/fleet"), os.X_OK):
        raise SystemExit("--fleet needs the command `fleet` in ~/.local/bin, which gives work to other computers: https://github.com/llascari/spare-computer-fleet . Without --fleet it is solved here.")


def fleet(names, out, args, freqs):
    """Each solver on its own computer: a throw-away Git repository with the board and this program, and `fleet sweep`."""
    around = Path(tempfile.mkdtemp(prefix="rfsolve-fleet-"))
    box = around / "rfsolve-fleet"                                    # one fixed name: `fleet` keeps a copy on each computer for each name
    box.mkdir()
    shutil.copytree(HERE, box / "core", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(HERE.parent / "rfsolve", box / "rfsolve")
    (box / "rfsolve").chmod(0o755)                              # an installed package has lost it
    shutil.copy(out / "board.json", box / "board.json")
    (box / "jobs.txt").write_text("".join("./rfsolve one %s board.json \"$FLEET_OUT\" --band %s --points %d --quality %s%s\n" %
                                          (n, args.band, args.points, args.quality, (" --threads %d" % args.threads if args.threads else "") + " --large" * bool(getattr(args, "large", False)) + " --mesh grid" * (getattr(args, "mesh", None) == "grid")) for n in names))
    git = lambda *a: subprocess.run(["git", "-c", "user.name=rfsolve", "-c", "user.email=rfsolve@localhost", *a], cwd=box, check=True,
                                    capture_output=True)
    git("init", "-q"), git("add", "-A"), git("commit", "-qm", "board")
    label = "rfsolve-%s-%d" % (re.sub(r"[^\w.-]", "_", out.name[:20], flags=re.A), time.time_ns() // 1000)    # two runs may start in the same second
    res = box / "results"
    subprocess.run([os.path.expanduser("~/.local/bin/fleet"), "sweep", label, "--needs", "rfsolve", "--jobs", "jobs.txt", "--threads",
                    str(args.threads or (4 if set(names) == {"openems"} else 12)), "--memory", args.memory or ("48G" if {"emerge", "hertzon-fem"} & set(names) else "16G"), "--minutes", str(args.minutes or 120),
                    *(["--on", args.on] if args.on else []), "--out", str(res)], cwd=box)
    for f in res.rglob("*"):
        if f.is_file() and f.stem in (*SOLVERS, "copper") and f.suffix != ".log":
            shutil.copy(f, out / f.name)
    failed = {}
    for j in res.glob("*/result.json"):
        r = json.loads(j.read_text())
        n = r["command"].split()[2]
        if r["status"] != "ok":
            log = (j.parent / "output.log").read_text().strip().splitlines() if (j.parent / "output.log").exists() else []
            print("%s: %s on %s" % (n, r["status"], r["computer"]))         # only here: reports are shared, names of computers are not
            failed[n] = nameless("%s: %s" % (r["status"], log[-1] if log else ""))[:310]
    if failed or not any(res.glob("*/result.json")):
        print("The logs are in %s" % res)
    else:
        shutil.rmtree(around)
    return failed


def nameless(text):
    """A message without home folders: it goes into reports that are shared."""
    return re.sub(r"/(?:home|Users)/[^/\s]+", "~", text)


def compare(d, out, title, base, refs, failed, sch=None, measured=False, how=None, sheets=(), about=None):
    import numpy as np
    import skrf
    import report
    if d.box:
        report.STYLE["mom25d"] = ("mom25d (MoM in the box)", report.STYLE["mom25d"][1])
        report.STYLE["fieldforge"] = ("Fieldforge (MoM in the box)", report.STYLE["fieldforge"][1])
        report.STYLE["hertzon-fem"] = ("Hertzon (adaptive FEM in the box)", report.STYLE["hertzon-fem"][1])
    if measured:
        report.STYLE["reference"] = ("measurement", report.STYLE["reference"][1])
    results = {}
    for n in SOLVERS:
        for f in out.glob(n + ".s*p"):
            nw = skrf.Network(str(f))
            meta = json.loads((out / (n + ".json")).read_text())
            results[n] = dict(f=nw.f, s=nw.s, **meta)
    if not results:
        raise SystemExit("No solver finished: " + "; ".join("%s: %s" % kv for kv in failed.items()))
    for f in refs:
        if str(f).endswith(".csv"):
            results["reference"] = report.read_csv(f, len(d.ports))
            continue
        nw = skrf.Network(str(f))
        nw.renormalize(50)
        results["reference"] = dict(f=nw.f, s=nw.s)
    if sch and sch.exists():
        q = qucs_model(sch, out, len(d.ports))
        if q:
            results["qucs"] = q
    base = base if base in results else report.middle({k: r for k, r in results.items() if k in SOLVERS})
    own = [r for k, r in results.items() if k in SOLVERS]
    lo, hi = min(r["f"][0] for r in own), max(r["f"][-1] for r in own)
    for r in results.values():
        k = (r["f"] >= lo * 0.999) & (r["f"] <= hi * 1.001)
        r["f"], r["s"] = r["f"][k], r["s"][k]
    txt, rows = report.text(results, base, title, d.warnings, failed)
    (out / "summary.txt").write_text(txt)
    (out / "summary.json").write_text(json.dumps(rows, indent=1))
    report.plot(results, base, title, out / "compare.png", d.copper, d.ports)
    print(txt)
    print("Plots: %s" % (out / "compare.png"))
    import run_report
    print("Report: %s" % run_report.write(d, out, (about or {}).get("title") or title, results, base, failed, how or {}, sheets, about))


class Goals(argparse.Action):
    """Several --goal become one text with ; between them, as it stands in sweep.toml and in a window."""
    def __call__(self, parser, a, value, option=None):
        setattr(a, self.dest, "; ".join(filter(None, (getattr(a, self.dest), value))))


def circuit(a):
    """A folder with circuit.toml stands for its board: fill in what the command line leaves open."""
    folder = Path(a.board).resolve()
    if not folder.is_dir():
        return
    if not (folder / "circuit.toml").exists():
        raise SystemExit("%s has no circuit.toml and is no circuitRF cell with one layout. Name the .kicad_pcb, .sch or .clay file instead." % folder)
    import settings_file
    c = settings_file.load(folder / "circuit.toml", "circuit")
    a.board = str(folder / c["board"])
    a.sheets, a.about = sheets(folder, c), c
    if hasattr(a, "band"):
        a.band = a.band or c.get("band")
    if hasattr(a, "reference"):
        a.measured = not a.reference and bool(c.get("measured"))            # so that the plot can say what it is
        a.reference = a.reference or [str(folder / f) for f in [c.get("measured")] if f]
    a.ports = a.ports or c.get("ports")
    a.roughness, a.values = c.get("roughness"), part_values.of_folder(c, folder)
    if "box" in c and not getattr(a, "box", False):
        print("NOTE: this circuit has a metal box. It is left out here; `run`, `to-sonnet` and `to-hertzon` take it along with --box.")
    if getattr(a, "box", False):
        if "box" not in c:
            raise SystemExit("circuit.toml has no [box] with walls and cover.")
        a.metal = c["box"]
        if a.metal.get("reference"):
            a.reference, a.measured = [str(folder / a.metal["reference"])], False


def sheets(folder, c):
    """The schematics to draw in the report: those that circuit.toml names, else the one beside the board."""
    import run_report
    several = lambda v: [v] if isinstance(v, str) else list(v or [])
    named = several(c.get("report_schematic")) or several(c.get("schematic")) or [f for f in several(c.get("truth", {}).get("origin")) if f.endswith(run_report.SHEETS)]
    found = [folder / f for f in named] or [(folder / c["board"]).with_suffix(e) for e in run_report.SHEETS]
    return [f for f in found if f.exists()][:None if named else 1]


def circuit_band(name):
    """(start, stop) in GHz of a circuit of this repository."""
    import settings_file
    return tuple(float(x) for x in settings_file.load(HERE.parents[1] / "circuits" / name / "circuit.toml", "circuit")["band"].split(":"))


def results_folder(src, a):
    if getattr(a, "home", None):                       # of a design that from_other made a board of
        return a.home
    if src.parent.name == src.stem + "_results":       # a board that from_layout drew
        return src.parent
    return src.with_name(src.stem + ("_box_results" if a.box else "_results"))


def cmd_run(a):
    if from_layout(a, "results"):
        a.redraw = False
    circuit(a)
    if a.box and not a.metal:
        raise SystemExit("--box needs a circuit folder whose circuit.toml has a [box].")
    if not a.band:
        raise SystemExit("--band START:STOP in GHz is missing, for example --band 0.1:5")
    src = Path(a.board).resolve()
    if not src.exists():
        raise SystemExit("%s does not exist." % src)
    for f in a.reference or []:
        if not Path(f).exists():
            raise SystemExit("%s does not exist." % f)
    band(a.band, a.points)
    sch, board = src.with_suffix(".sch"), src.with_suffix(".kicad_pcb")
    if a.redraw and not sch.exists():
        raise SystemExit("--redraw makes the board from a Qucs-S schematic, and %s does not exist." % sch.name)
    if a.redraw or not board.exists():
        cmd_from_qucs(argparse.Namespace(schematic=str(sch), out=str(board), force=True))
    elif sch.exists() and sch.stat().st_mtime > board.stat().st_mtime + 60:
        print("NOTE: %s is newer than %s. The solvers use the board; --redraw makes it again from the schematic." % (sch.name, board.name))
    src = board
    out = Path(a.out).resolve() if a.out else results_folder(src, a)
    typed = getattr(a, "part", None) or []
    values = [] if a.no_parts else getattr(a, "values", []) + typed
    if typed and a.no_parts:
        raise SystemExit("--part gives a part a value, and --no-parts leaves all parts out. Only one of them.")
    d = read(src, out, a.ports, a.roughness, a.metal, not a.no_parts, a.close_gaps, values)
    describe(d)
    part_values.covers(d.model, band(a.band, a.points))
    if values:
        print("  other values than drawn: " + ", ".join("%s %s (drawn: %s)" % (e["ref"], part_values.words(e), e["drawn"]) for e in part_values.every(d.model) if "drawn" in e))
    look(d, out, getattr(a, "show", False))
    gaps.stop(d, a.allow_gaps)
    if a.box and a.solvers == "all":
        a.solvers = ",".join(n for n in BOXED if n not in ON_REQUEST)
    if a.box and a.quality == "fast":
        raise SystemExit("--box needs --quality normal or fine: the fast mesh gave wrong bands.")
    if a.box and set(a.solvers.split(",")) - set(BOXED):
        raise SystemExit("--box works with %s only." % ", ".join(BOXED))
    names = [n for n in SOLVERS if n not in ON_REQUEST] if a.solvers == "all" else a.solvers.split(",")
    bad = [n for n in names if n not in SOLVERS]
    if bad:
        raise SystemExit("Unknown solver %s. Known: %s" % (", ".join(bad), ", ".join(SOLVERS)))
    usual = results_folder(src, a)
    if "mom25d" in names and d.model["lumped_elements"] + d.model.get("open_parts", []) and out != usual and not (out / "copper.json").exists():
        for f in [*usual.glob("copper.s*p"), *usual.glob("copper.json")]:            # --out: what was solved into the usual folder serves here too, if it is the same copper
            shutil.copy(f, out / f.name)
    freqs = band(a.band, a.points)
    for f in [out / n for n in ("report.md", "report.pdf", "run.json")]:                # of an earlier run
        f.unlink(missing_ok=True)
    for n in names:                                    # never compare with a file of an earlier run
        for f in [*out.glob(n + ".s*p"), out / (n + ".json")]:
            f.unlink(missing_ok=True)
    print("\nSolving %s GHz with %s%s ..." % (a.band, ", ".join(names), " on the fleet" if a.fleet else " here, one after another"), flush=True)
    own = own_project(a, freqs) if "sonnet" in names else None
    failed = {}
    if a.fleet and set(names) - {"sonnet"}:
        failed = fleet([n for n in names if n != "sonnet"], out, a, freqs)
    here = [n for n in names if not a.fleet or n == "sonnet"]                   # Sonnet stays where its licence is
    if here:
        import limits
        for n in here:
            print("  Log of %s while it runs: %s" % (n, out / "solver.log"), flush=True)
            p = limits.run([sys.executable, str(HERE / "main.py"), "one", n, str(out / "board.json"), str(out), "--band", a.band, "--points",
                            str(a.points), "--quality", a.quality] + (["--threads", str(a.threads)] if a.threads else []) + ["--large"] * bool(getattr(a, "large", False)) + ["--mesh", "grid"] * (getattr(a, "mesh", None) == "grid") + (["--own", str(own)] if own and n == "sonnet" else []), a.memory, a.minutes, a.threads, log=out / "solver.log")
            (out / n).mkdir(exist_ok=True)
            (out / n / "run.txt").write_text(p.stdout + p.stderr)
            print("  " + (p.stdout.strip().splitlines() or [""])[-1] if not p.returncode else "  %s %s" % (n, "skipped" if "skipped: " in p.stderr else "FAILED"), flush=True)
            if p.returncode:
                failed[n] = nameless((p.stderr.strip().splitlines() or ["no message"])[-1])[:400]
    print()
    how = dict(band=a.band, points=a.points, quality=a.quality, known=list(SOLVERS), failed=failed, part=values, no_parts=a.no_parts)
    (out / "run.json").write_text(json.dumps(how, indent=1))                    # for `compare` later
    compare(d, out, "%s, %s GHz" % (src.stem, a.band), a.baseline, a.reference or [], failed, src.with_suffix(".sch"), getattr(a, "measured", False), how, getattr(a, "sheets", None) or sheets(src.parent, {"board": src.name}), getattr(a, "about", None))
    if "mom25d" in names and "mom25d" not in failed:
        import block_sheet
        block_sheet.after_run(d, out, src.stem, getattr(a, "sheet", False))
        if (out / "copper.json").exists():
            print("Try other values of the parts, and see the curves follow: rf-browse %s" % out)
    elif getattr(a, "sheet", False):
        print("NOTE: --sheet needs a result of mom25d. No sheet was made.")
    opened(a, out / "report.pdf", out / "report.md")
    broken = [n for n, why in failed.items() if "skipped: " not in why]           # a solver that cannot take this board is no failure
    if broken:
        raise SystemExit("NOT EVERY SOLVER finished: " + ", ".join(broken))


def own_project(a, freqs):
    """The Sonnet project that was named, if Sonnet can solve it as it is, or None: then it gets the board, as the other solvers."""
    src = getattr(a, "own", None)
    if not src:
        return None
    import native_sonnet
    span = native_sonnet.Native(src).p.band()
    why = ["--" + k.replace("_", "-").replace("values", "part") for k in a.own_not]
    if not span or freqs[0] / 1e9 < span[0] * (1 - 1e-6) or freqs[-1] / 1e9 > span[1] * (1 + 1e-6):
        why.append("the band %g to %g GHz, which is not in its own%s" % (freqs[0] / 1e9, freqs[-1] / 1e9, " of %g to %g GHz" % span if span else ""))
    if why:
        print("  note: Sonnet gets a new project, made from the board, with cells chosen here. Not your project itself, because of " + ", ".join(why), flush=True)
        return None
    print("  note: Sonnet solves a copy of your project, with its own cells%s and box. The other solvers get the board that was made from it" % (" halved" if a.quality == "fine" else ""), flush=True)
    return src


def cmd_compare(a):
    from_layout(a, "results")
    circuit(a)
    src = Path(a.board).resolve()
    out = results_folder(src, a)
    before = json.loads((out / "board.json").read_text()) if (out / "board.json").exists() else {}
    how = json.loads((out / "run.json").read_text()) if (out / "run.json").exists() else {}
    parts = {k: before.get(k, []) for k in ("lumped_elements", "open_parts")} if how.get("part") or getattr(a, "values", None) and not how.get("no_parts") else ()          # as they were solved: a file can be gone or changed since
    compare(read(src, out, a.ports, a.roughness, a.metal, not how.get("no_parts"), before.get("close_gaps", 0.0), parts), out, src.stem, a.baseline, a.reference or [], how.get("failed", {}), src.with_suffix(".sch"),
            getattr(a, "measured", False), how, getattr(a, "sheets", None) or sheets(src.parent, {"board": src.name}), getattr(a, "about", None))


def look(d, out, show=False):
    """The picture of what the solvers will get."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import report
    fig, ax = plt.subplots(figsize=(8, 6), facecolor="#fcfcfb")
    report.draw(ax, d.copper, d.ports, d.vias)
    fig.savefig(out / "check.png", dpi=110)
    plt.close(fig)
    print("Picture of what the solvers will get: %s" % (out / "check.png"), flush=True)
    opened(argparse.Namespace(show=show), out / "check.png")


def opened(a, *files):
    """--show: the first of these that is there, as a double click opens it."""
    import convert
    file = next((f for f in files if f.exists()), None)
    if getattr(a, "show", False) and file:
        convert.show(file)


def new_report(out, before):
    """The files of the report that this command made, for opened. A run that made none shows no older one."""
    import study
    return [h / (h.name + e) for h in study.reports(out)[::-1] if h not in before for e in (".pdf", ".md")]


def with_board(a):
    """A Qucs-S schematic without a board beside it gets one in the results folder."""
    src = Path(a.board).resolve()
    if src.suffix.lower() == ".sch" and src.is_file():
        board = src.with_suffix(".kicad_pcb")
        if not board.exists():
            a.home = Path(a.out).resolve() if a.out else src.with_name(src.stem + ("_study" if getattr(a, "cmd", "") == "study" else "_results"))
            a.home.mkdir(parents=True, exist_ok=True)
            board = a.home / board.name
            cmd_from_qucs(argparse.Namespace(schematic=str(src), out=str(board), force=True))
        a.board = str(board)


def cmd_check(a):
    from_layout(a, "results")
    circuit(a)
    with_board(a)
    src = Path(a.board).resolve()
    out = Path(a.out).resolve() if a.out else results_folder(src, a)
    d = read(src, out, a.ports, a.roughness, a.metal, values=getattr(a, "values", ()))
    describe(d)
    look(d, out, getattr(a, "show", False))


def cmd_from_qucs(a):
    out = Path(a.out or Path(a.schematic).with_suffix(".kicad_pcb")).resolve()
    if out.exists() and not a.force:
        raise SystemExit("%s exists. --force replaces it." % out)
    print(system_python("from_qucs.py", Path(a.schematic).resolve(), out, HOME / "rflayout" / "bin" / "qucsrflayout").strip())


def cmd_from_dxf(a):
    import read_dxf
    out = Path(a.out or Path(a.drawing).with_suffix(".kicad_pcb")).resolve()
    if out.exists() and not a.force:
        raise SystemExit("%s exists. --force replaces it." % out)
    copper, notes = read_dxf.outlines(a.drawing, a.unit, a.layer)
    ports = [read_dxf.port(copper, *map(float, p.split(","))) for p in a.port]
    print("\n".join(notes))
    for i, (x, y, w) in enumerate(ports):
        print("P%d at %.3f,%.3f mm of the drawing, on an edge of %.3f mm" % (i + 1, x, y, w))
    draw_board(copper, ports, read_dxf.vias(a.drawing, a.unit, a.layer), [(a.height, a.er, a.tand)], a.copper, out)


def cmd_from_circuitrf(a):
    import read_clay
    m = read_clay.load(a.layout)
    out = Path(a.out or m["name"] + ".kicad_pcb").resolve()
    if out.exists() and not a.force:
        raise SystemExit("%s exists. --force replaces it." % out)
    out.parent.mkdir(parents=True, exist_ok=True)
    draw_board(m["copper"], m["ports"], m["vias"], m["diel"], m["cu"], out, m["parts"])
    if m["parts"]:
        print("  parts: " + ", ".join("%s %.6g" % p[:2] for p in m["parts"]))
    if m["rough"] and not getattr(a, "solved", False):
        print("NOTE: the roughness of %.4g um is not in the board file. A circuit.toml beside it can hold it: roughness = %.4g" % (m["rough"], m["rough"]))
    for n in m["notes"]:
        print("NOTE: " + n)
    for w in m["warnings"]:
        print("WARNING: " + w)
    return m


def cmd_from_genesys(a):
    import read_genesys
    src = Path(a.workspace).resolve()
    out = None if a.list else Path(a.out).resolve() if a.out else Path.cwd() / (src.stem + "_genesys")
    if out and out.exists() and not a.force:
        raise SystemExit("%s exists. --force writes into it again." % out)
    if a.by_type and out and out.exists() and any(out.iterdir()):
        raise SystemExit("%s is not empty. --by-type needs a new folder." % out)
    try:
        scale = {k.strip(): float(v) for k, v in (s.split("=", 1) for s in a.scale)}
    except ValueError:
        raise SystemExit("--scale needs a name and a number, for example --scale scale_mm=2.54e-5")
    text = read_genesys.extract(src, out, draw_board, a.arrays, scale)
    print(read_genesys.by_type(out, text) if out and a.by_type else text)
    if out:
        print("The results are in %s" % out)
        lost = read_genesys.failures(text)
        if lost:
            raise SystemExit("NOT EVERYTHING was translated:\n" + "\n".join(lost))


def cmd_from_sonnet(a):
    """A folder with the board, its band, box and roughness in circuit.toml, and the results that Sonnet wrote beside the project."""
    import read_sonnet
    src = Path(a.project).resolve()
    if not src.is_file():
        raise SystemExit("%s does not exist." % src)
    m = read_sonnet.load(src)
    print(read_sonnet.text(m))
    if a.list:
        return
    name = re.sub(r"[^\w.-]", "_", src.stem, flags=re.A)
    out = Path(a.out).resolve() if a.out else Path.cwd() / (name + "_sonnet")
    if out.exists() and not a.force:
        raise SystemExit("%s exists. --force writes into it again." % out)
    out.mkdir(parents=True, exist_ok=True)
    draw_board(m["copper"], m["ports"], m["vias"], m["diel"], m["cu"], out / (name + ".kicad_pcb"))
    import settings_file
    toml = ["# Made by rfsolve from-sonnet", *settings_file.head("circuit"), 'title = "%s"' % name, 'board = "%s.kicad_pcb"' % name]
    if m["band"]:
        toml.append('band = "%.9g:%.9g"    # GHz' % m["band"])
    if m["rough"]:
        toml.append("roughness = %g    # um" % m["rough"])
    stored = src.with_suffix(".s%dp" % len(m["ports"]))
    if stored.exists():
        shutil.copy(stored, out / (name + "_sonnet" + stored.suffix))
        toml.append('measured = "%s_sonnet%s"    # the result of Sonnet, no measurement' % (name, stored.suffix))
    if m["box"]:                                           # the same move as in draw_board
        (x0, _, _, y1), e, (w, h) = m["copper"].bounds, max(10 * sum(l[0] for l in m["diel"]), 5), m["size"]
        toml += ["", "[box]", "walls = [%.4f, %.4f, %.4f, %.4f]    # mm on the board" % (e - x0, y1 - h + e, w - x0 + e, y1 + e), "cover = %.6g" % m["box"]["cover"]]
        if stored.exists():
            toml.append('reference = "%s_sonnet%s"' % (name, stored.suffix))
    (out / "circuit.toml").write_text("\n".join(toml) + "\n", encoding="utf-8")
    print("Solve it with: rfsolve run %s%s%s" % (system.relative(out), " --box" if m["box"] else "", "" if m["band"] else " --band START:STOP"))


def cmd_to_sonnet(a):
    import write_sonnet
    from_layout(a)
    circuit(a)
    if a.box and not a.metal:
        raise SystemExit("--box needs a circuit folder whose circuit.toml has a [box].")
    if not a.band:
        raise SystemExit("--band START:STOP in GHz is missing, for example --band 0.1:5")
    f = band(a.band, a.points)
    src = Path(a.board).resolve()
    if not src.exists():
        raise SystemExit("%s does not exist." % src)
    out = Path(a.out).resolve() if a.out else Path.cwd() / (src.stem + ("_box" if a.box else "") + ".sonx")
    if out.exists() and not a.force:
        raise SystemExit("%s exists. --force writes it again." % out)
    with tempfile.TemporaryDirectory(prefix="rfsolve-sonnet-") as t:
        d = read(src, Path(t), a.ports, a.roughness, a.metal, not a.no_parts, values=getattr(a, "values", ()))
    s, i = write_sonnet.text(d, (f[0] / 1e9, f[-1] / 1e9), a.points, a.cells, a.margin, a.air, thick=a.thick, name=out.stem)
    for f in i["files"]:
        if (out.parent / f).exists() and not (out.parent / f).read_text(encoding="utf-8", errors="replace").startswith(write_sonnet.OURS):
            raise SystemExit("%s is there and was not written by rfsolve. It would be replaced: give --out another name" % (out.parent / f))
    out.write_text(s, encoding="utf-8")
    for f, t in i["files"].items():
        (out.parent / f).write_text(t, encoding="utf-8")
        print("%s belongs beside it: a part with its package, or the file of its maker" % f)
    print("%s: box %.6g x %.6g mm, %s %.4g mm above the board, %d x %d cells of %.4g x %.4g mm, %.1f across the narrow lines; copper moved up to %.2g mm to the grid" % (
        out.name, *i["box"], "open top" if i["open"] else "cover", i["cover"], *i["cells"], *i["cell"], i["across"], i["moved"]))
    if i["short"]:
        print("NOTE: no reference plane on the %s side, too close to the wall for Sonnet. Results count from the wall there, up to %.2g mm outside the pad" % (
            " and ".join(k.lower() for k in i["short"]), max(i["short"].values())))
    for w in d.warnings:
        print("WARNING: " + w)


OTHERS = ("dxf", "sonnet", "genesys", "circuitrf-sch", "netlist", "ltspice")          # designs of other programs that become a board before they are solved
DRAWING = ("unit", "height", "er", "tand", "copper", "layer", "port")                   # what a DXF does not say itself


def made_from(src, home, a):
    """The checked translation of `rfsolve convert`, in the results folder: the circuit folder that it made, or the schematic of a design that has no layout. It refuses what would be another circuit."""
    import convert
    from formats import table
    more = [x for k in DRAWING for v in [getattr(a, k, None)] if v for w in (v if isinstance(v, list) else [v]) for x in ["--%s=%s" % (k, w)]]
    for to in ("kicad", "qucs") if "layout" in table.FORMATS[table.kind(src)].gives else ("qucs",):
        out = home / ("board" if to == "kicad" else "schematic")
        p = subprocess.run([sys.executable, str(HERE / "main.py"), "convert", str(src), "--to", to, "--out", str(out), *more], capture_output=True, text=True, encoding="utf-8", env=dict(os.environ, RFSOLVE_NO_UPDATE_CHECK="1", PYTHONUTF8="1"))
        found = [d for f in (out / convert.MEMORY).rglob("record.json") for d in json.loads(f.read_text(encoding="utf-8"))["designs"]]
        if not found:
            raise SystemExit("%s could not be read: %s" % (src.name, ((p.stderr or p.stdout).strip().splitlines() or ["no message"])[-1]))
        good = [d for d in found if d["state"] != "skipped"]
        if good:
            break
    else:
        raise SystemExit("%s: %s" % (src.name, found[0]["text"]))
    wanted = getattr(a, "design", None)
    if wanted or len(good) > 1:
        good = [d for d in good if d["name"] == wanted]
        if not good:
            raise SystemExit("%s holds several designs. Choose one with --design: %s" % (src.name, ", ".join(d["name"] for d in found if d["state"] != "skipped")))
    d = good[0]
    t = d["targets"].get(to)
    if d["state"] == "question":
        raise SystemExit("%s: %s For example: --height 0.508 --er 3.66 --tand 0.0037 --unit mm --port 0,0 --port 20,0" % (src.name, d["text"]))
    if d["state"] == "kept":
        raise SystemExit("%s was changed by hand since it was made from %s. Solve it itself, or move it away to have it made again." % (out / d["folder"] / to, src.name))
    if not t or t["state"] not in convert.MADE:
        raise SystemExit("%s cannot become a board that is the same circuit: %s" % (src.name, t["text"] if t else d["text"]))
    print("%s made from %s, and read again to compare. In %s" % ("Board" if to == "kicad" else "Schematic", src.name, out / d["folder"] / to))
    for m in d["messages"] + t["messages"]:
        print("  %s: %s" % ({convert.EXACT: "same", convert.NOTE: "note"}.get(m["level"], "NOT EXACT"), m["text"]))
    return to, out / d["folder"] / to, next(iter((out / d["folder"] / to).glob("*.sch")), None)


def from_other(a, what):
    """A design of another program named in place of a board: make its board in the results folder. Nothing beside the design is changed."""
    from formats import table
    src = Path(a.board).resolve()
    if not src.is_file() or table.kind(src) not in OTHERS:
        return False
    a.home = Path(a.out).resolve() if getattr(a, "out", None) else src.with_name("%s_%s%s_%s" % (src.stem, src.suffix[1:].lower(), "_box" if a.box else "", what))
    if table.kind(src) == "sonnet" and src.suffix.lower() == ".sonx":       # before the circuit folder that is made of it adds its own settings
        a.own, a.own_not = src, [k for k in ("part", "values", "no_parts", "ports", "roughness", "close_gaps", "metal") if getattr(a, k, None)]
    to, folder, sheet = made_from(src, a.home, a)
    a.board = str(folder)
    if to == "qucs":                                                        # no layout in it: Qucs-RFlayout draws one from the schematic, as for a Qucs-S schematic
        a.board = str(sheet.with_suffix(".kicad_pcb"))
        print("  note: %s holds no layout. It is drawn from the sizes in the schematic" % src.name)
        cmd_from_qucs(argparse.Namespace(schematic=str(sheet), out=a.board, force=True))
    if table.kind(src) == "sonnet" and hasattr(a, "reference") and not a.reference:
        stored = [f for f in src.parent.glob(src.stem + ".s*p") if re.fullmatch(r"\.s\d+p", f.suffix)]
        if len(stored) == 1:
            print("  note: %s, stored beside the project, is in the plot too" % stored[0].name)
            a.reference = [str(stored[0])]
    return True


def from_layout(a, what=None):
    """A circuitRF layout named in place of a board: draw its board in the results folder, new at every run. what: "results" or "study", for a design of another program too."""
    import read_clay
    if what and from_other(a, what):
        return True
    clay = read_clay.find(a.board)
    if clay:
        a.board = str((Path(a.out).resolve() if getattr(a, "cmd", "") == "check" and a.out else Path.cwd() / (clay.stem + "_results")) / (clay.stem + ".kicad_pcb"))
        a.roughness = cmd_from_circuitrf(argparse.Namespace(layout=clay, out=a.board, force=True, solved=True))["rough"]
    return bool(clay)


def own_format(file, a):
    """A Sonnet project, whose copies are changed themselves. Or None. Other layouts that are no board: what to do with them."""
    import native_sonnet
    other = {".gds": "rfsolve/extra/gds_and_dxf.py %s"}
    if file.is_file() and file.suffix.lower() in other:
        raise SystemExit("%s: a study changes a board. Make one first: %s" % (file.name, other[file.suffix.lower()] % file.name))
    if file.is_file() and file.suffix.lower() == ".hzn":
        raise SystemExit("%s: other values for the variables of a Hertzon project are solved by: rfsolve vary %s" % (file.name, file.name))
    if not native_sonnet.is_project(file):
        return None
    if not file.is_file():
        raise SystemExit("%s does not exist." % file)
    if a.solver not in (None, "sonnet") and a.cmd == "study":
        return None                                                         # another solver needs a board: from_other makes it
    if a.solver not in (None, "sonnet"):
        raise SystemExit("%s is solved by Sonnet itself. For %s: rfsolve from-sonnet %s, then the same command on the board that it makes." % (file.name, a.solver, file.name))
    typed = [k for k in ("band", "points", "quality", "box", "fleet", "close_gaps", "ports") if getattr(a, k, None)]
    if typed:
        raise SystemExit("--%s: a Sonnet project has its own band, cells, ports and box, and its owner solves it. Change it in Sonnet, and leave this option out." % typed[0].replace("_", "-"))
    return native_sonnet.Native(file)


def cmd_study(a):
    """What the tolerances of the board maker do to a design."""
    import study
    import versions
    if a.window:
        import study_window
        return study_window.main(a.board, a.settings)
    if not a.board:
        raise SystemExit("Name a circuit folder or a .kicad_pcb, or use --window.")
    given = Path(a.board).resolve()
    native = own_format(given, a)
    if not native:                                                          # a Sonnet project for Sonnet stays one
        from_layout(a, "study")
    file = a.settings or (given / "study.toml" if (given / "study.toml").exists() else None)
    many = lambda t: [x.strip() for x in t.split(",") if x.strip()] if t is not None else None
    try:
        levels = [float(x) for x in many(a.levels)] if a.levels else None
    except ValueError:
        raise SystemExit("--levels: numbers of dB, for example 3,10,20")
    names = {n: "mm" if v[2] else "" for n, v in native.sizes().items() if n not in study.PARAMETERS or study.PARAMETERS[n][3] is None} if native else {}
    study.also(names)
    s = study.settings(file, tolerance=a.tolerance, only=many(a.only), solver=a.solver, quality=a.quality, band=a.band, points=a.points, box=a.box, corners=a.corners,
                       mesh_check=a.mesh_check, levels=levels, paths=many(a.paths), random=a.random, distribution=a.distribution, seed=a.seed, close_gaps=a.close_gaps, allow_gaps=a.allow_gaps)
    if native:
        import native_sonnet
        out = Path(a.out).resolve() if a.out else given.parent / (given.stem + "_study")
        began = study.reports(out)
        native_sonnet.study_of(a, native, s, out, lambda *t: print(*t, flush=True))
        return opened(a, *new_report(out, began))
    if s["solver"] not in SOLVERS:
        raise SystemExit("Unknown solver %s. Known: %s" % (s["solver"], ", ".join(SOLVERS)))
    a.box, a.band = s["box"], s["band"]
    circuit(a)
    if a.box and (not a.metal or s["solver"] not in BOXED):
        raise SystemExit("A study in the box needs a circuit folder whose circuit.toml has a [box], and one of the solvers " + ", ".join(BOXED))
    if not a.band:
        raise SystemExit("--band START:STOP in GHz is missing, for example --band 5:7")
    with_board(a)
    band(a.band, s["points"])
    s["band"] = a.band
    src = Path(a.board).resolve().with_suffix(".kicad_pcb")
    out = Path(a.out).resolve() if a.out else getattr(a, "home", None) or (given if given.is_dir() else given.parent) / (src.stem + "_study")
    began = study.reports(out)
    d = read(src, out, a.ports, a.roughness, a.metal, close=s["close_gaps"], values=getattr(a, "values", ()))
    describe(d)
    study.with_parts(d.model, s)
    gaps.stop(d, s["allow_gaps"] or a.list, ("--close-gaps 0.05 (in study.toml: close_gaps = 0.05)", "--allow-gaps (allow_gaps = true)"))
    study.run(a, s, d, out, src.stem, "Sonnet, by its owner" if s["solver"] == "sonnet" else versions.of(s["solver"]), lambda *t: print(*t, flush=True))
    opened(a, *new_report(out, began))


def cmd_sweep(a):
    """Other values for named sizes of a schematic or a FreeCAD model."""
    import freecad
    import study
    import sweep
    import versions
    if a.window:
        import study_window
        return study_window.main(a.schematic, a.settings, "sweep")
    if not a.schematic:
        raise SystemExit("Name a Qucs-S schematic, a FreeCAD model or a circuit folder, or use --window.")
    given, typed = Path(a.schematic).resolve(), a.band
    a.board = str(given)
    if given.is_dir():
        circuit(a)
    if own_format(given, a) if given.suffix.lower() == ".sonx" else None:
        file = a.settings
        s = sweep.settings(file, vary=a.vary, only=[x.strip() for x in a.only.split(",")] if a.only else None, grid=a.grid, mesh_check=a.mesh_check, paths=[x.strip() for x in a.paths.split(",")] if a.paths else None,
                           levels=[float(x) for x in a.levels.split(",")] if a.levels else None, goal=a.goal)
        out = Path(a.out).resolve() if a.out else given.parent / (given.stem + "_sweep")
        began = study.reports(out)
        sweep.run(a, s, given, out, "Sonnet, by its owner", lambda *t: print(*t, flush=True))
        return opened(a, *new_report(out, began))
    board = Path(a.board)
    sch = given if freecad.is_model(given) else board.with_suffix(".sch")
    if given.is_dir() and not sch.exists() and sch.with_suffix(".FCStd").exists():
        sch = sch.with_suffix(".FCStd")
    file = a.settings or (given / "sweep.toml" if (given / "sweep.toml").exists() else None)
    many = lambda t: [x.strip() for x in t.split(",") if x.strip()] if t is not None else None
    if sweep.is_board(board) and board.exists() and (sweep.is_board(given) or not sch.exists() or not {n.lower() for n in sweep.sizes_of(sch)} & {n.lower() for n, v in sweep.settings(file, vary=a.vary, only=many(a.only), goal=a.goal)["sweep"].items() if v["on"]}):
        sch = board                                                         # only parts get other values: the copper stays as it is, also where somebody changed it after the schematic
    elif given.is_file() and given.suffix != ".sch" and not freecad.is_model(given) or not sch.exists():
        raise SystemExit("A sweep needs a KiCad board with R, L or C, or a Qucs-S schematic (.sch), a FreeCAD model (.FCStd) or a Sonnet project (.sonx) with names. Another program's schematic can be translated first: rfsolve convert %s --to qucs" % given.name)
    if not freecad.is_model(sch) and not sweep.is_board(sch) and not sch.read_bytes().lstrip().startswith(b"<Qucs"):
        raise SystemExit("%s is no Qucs-S schematic." % sch.name)
    try:
        levels = [float(x) for x in many(a.levels)] if a.levels else None
    except ValueError:
        raise SystemExit("--levels: numbers of dB, for example 3,10,20")
    s = sweep.settings(file, vary=a.vary, only=many(a.only), grid=a.grid, solver=a.solver, quality=a.quality, band=typed, points=a.points,
                       mesh_check=a.mesh_check, levels=levels, paths=many(a.paths), goal=a.goal, board=dict(part=a.part, er=a.er, tand=a.tand, height=a.height, copper=a.copper, ports=a.port))
    if s["solver"] not in SOLVERS:
        raise SystemExit("Unknown solver %s. Known: %s" % (s["solver"], ", ".join(SOLVERS)))
    s["band"] = s["band"] or a.band
    if not s["band"]:
        raise SystemExit("--band START:STOP in GHz is missing, for example --band 5:7")
    band(s["band"], s["points"])
    out = Path(a.out).resolve() if a.out else sch.parent / (sch.stem + "_sweep")
    began = study.reports(out)
    base = None
    if sweep.is_board(sch):
        base = read(board, out, a.ports, a.roughness, values=getattr(a, "values", ()))
        describe(base)
        gaps.stop(base, a.list)
    sweep.run(a, s, sch, out, "Sonnet, by its owner" if s["solver"] == "sonnet" else versions.of(s["solver"]), lambda *t: print(*t, flush=True), a.roughness, base)
    opened(a, *new_report(out, began))


def vary_project(a):
    import solve_hertzon
    import vary
    vary.run(a, solve_hertzon.run)


def cmd_to_hertzon(a):
    import design
    import solve_hertzon
    from_layout(a)
    circuit(a)
    if a.box and not a.metal:
        raise SystemExit("--box needs a circuit folder whose circuit.toml has a [box].")
    if not a.band:
        raise SystemExit("--band START:STOP in GHz is missing, for example --band 0.1:5")
    src = Path(a.board).resolve()
    out = Path(a.out or src.with_suffix(".hzn")).resolve()
    if out.exists() and not a.force:
        raise SystemExit("%s exists. --force replaces it, with everything you changed in it." % out)
    with tempfile.TemporaryDirectory() as t:
        d = read(src, Path(t), a.ports, a.roughness, a.metal, not a.no_parts, values=getattr(a, "values", ()))
    if d.parts:
        raise SystemExit("The board has parts (%s). Only copper can go to Hertzon: --no-parts leaves them out." % ", ".join(d.parts))
    describe(d)
    solve_hertzon.project(d, band(a.band, a.points), out, a.quality, src.stem)
    if design.shorted_port(d):
        print("WARNING: %s. The result of Hertzon will be wrong; use mom25d" % design.shorted_port(d))
    print("%s: %s. Open it with: hertzon %s" % (out, "design FEM (3D, adaptive) in the box" if d.box else
                                                "designs MoM (planar, seconds) and FEM (3D, adaptive)", out.name))


def cmd_convert(a):
    import convert
    convert.command(a)


def cmd_window(a):
    import window
    window.main(a.files)


def cmd_formats(a):
    from formats import table
    print(table.text())


def cmd_elements(a):
    import convert
    import elements
    given = convert.answers({k: getattr(a, k) for k in ("unit", "height", "er", "port")}, "rfsolve elements")
    raise SystemExit(1 if elements.run([Path(f) for f in a.files], given, Path(a.out)) else 0)


def cmd_install(a):
    """install.sh of the same version, for what is no Python package."""
    if os.name != "posix" or sys.platform != "linux":
        raise SystemExit("This installs on Linux only. What works on Windows, and how to get each program: https://github.com/llascari/rfdude_circuit_toolkit/blob/main/docs/install.md")
    env = dict(os.environ) if (HERE.parents[1] / ".git").exists() else dict(os.environ, RFSOLVE_COMMAND=shutil.which("rfsolve") or "rfsolve")
    raise SystemExit(subprocess.run(["bash", str(HERE.parent / "install.sh"), *{"solvers": ["--yes"] * a.yes, "kicad": ["--kicad"], "check": ["--check"]}[a.what]], env=env).returncode)


def cmd_new(a):
    import design
    out = Path(a.board).with_suffix(".kicad_pcb").resolve()
    if out.exists():
        raise SystemExit("%s exists already." % out)
    lo, hi = 0.02 * a.height, 20 * a.height           # width for the wanted impedance, by halving
    for _ in range(60):
        w = (lo * hi) ** 0.5
        lo, hi = (w, hi) if design.er_eff_z0(w, a.height, a.er)[1] > a.z0 else (lo, w)
    w = round(w, 3)
    system_python("new_board.py", out, a.er, a.height, a.tand, w, a.length)
    print("%s: a %.1f ohm line, %.3f mm wide and %g mm long. Edit it in KiCad, save, then: rfsolve check %s" %
          (out, design.er_eff_z0(w, a.height, a.er)[1], w, a.length, out.name))


def qucs_model(sch, out, n):
    """S-parameters of the schematic itself (Qucs' circuit models), as one more curve; None if it has no S-parameter simulation."""
    import re
    import numpy as np
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    net, dat = out / "qucs.net", out / "qucs.dat"
    exe = shutil.which("qucs-s") or shutil.which("qucs")
    if not exe or not shutil.which("qucsator_rf"):
        return None
    subprocess.run([exe, "-n", "-i", str(sch), "-o", str(net)], env=env, capture_output=True, cwd=sch.parent, timeout=60)
    if not net.exists():
        return None
    subprocess.run(["qucsator_rf", "-i", str(net), "-o", str(dat)], capture_output=True, cwd=sch.parent, timeout=120)
    if not dat.exists():
        return None
    text = dat.read_text()
    vec = {m[1]: [complex(v.replace("j", "") + "j") if "j" in v else complex(v) for v in (re.sub(r"([+-])j([0-9.eE+-]+)$", r"\1\2j", t) for t in m[2].split())]
           for m in re.finditer(r"<(?:in)?dep (\S+)[^>]*>\s(.*?)</(?:in)?dep>", text, re.S) if re.fullmatch(r"frequency|S\[\d+,\d+\]", m[1])}
    if "frequency" not in vec or "S[%d,%d]" % (n, n) not in vec:
        return None
    s = np.array([[vec["S[%d,%d]" % (i + 1, j + 1)] for j in range(n)] for i in range(n)]).transpose(2, 0, 1)
    import versions
    return dict(f=np.real(vec["frequency"]), s=s, version=versions.of("qucs"))


def main():
    import update
    if sys.argv[1:2] == ["--version"]:                                      # asks Git, so only when it is wanted
        import versions
        return print(versions.ourselves())
    if sys.argv[1:2] == ["do"]:                                             # has its own words; the command that it starts speaks about updates
        import recipes
        return recipes.main(sys.argv[2:])
    a = parser()[0].parse_args()
    if getattr(a, "fleet", False):
        need_fleet()
    try:
        a.f(a)
    finally:
        if a.cmd not in ("update", "one", "window", "browse"):
            update.after_command()


def parser():
    """(the parser of the command line, {command: its own parser}). The forms make their fields from it."""
    ap = argparse.ArgumentParser(prog="rfsolve", description=__doc__)
    ap.set_defaults(roughness=None, metal=None, box=False)
    ap.add_argument("--version", action="store_true", help="the version, with its commit, and stop")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("do", help="the usual jobs by name, which ask for what is missing: rf-solve, rf-translate and so on", add_help=False)
    p = sub.add_parser("run", help="solve a .kicad_pcb, a Qucs .sch, a circuitRF layout or a circuit folder, and compare the solvers")
    p.add_argument("board")
    p.add_argument("--out", help="results folder (default <board>_results)")
    p.add_argument("--fleet", action="store_true", help="each solver on another computer, at the same time")
    p.add_argument("--on", metavar="NAMES", help="with --fleet: these computers instead of all workers, for example lab-d,lab-g")
    p.add_argument("--solvers", default="all", help="all (without %s; sonnet needs your own licence), or some of: " % ", ".join(ON_REQUEST) + ",".join(SOLVERS))
    p.add_argument("--reference", action="append", help="measured or other Touchstone file to compare with")
    p.add_argument("--baseline", help="solver that the others are compared with (default: the one that agrees best with the rest)")
    p.add_argument("--ports", help="references of the port footprints (default P1,P2,...)")
    p.add_argument("--box", action="store_true", help="in the metal box of circuit.toml, with the solvers that can: " + ", ".join(BOXED))
    p.add_argument("--no-parts", action="store_true", help="leave R, L and C out, so that every solver can solve the copper alone")
    p.add_argument("--part", action="append", metavar="NAME=VALUE", help="another value for a part than the board has: C1=4.7pF, L2=8.2nH, R3=50ohm, R3=open, L2=short, or the S-parameter file of its maker, C1=maker_file.s2p (mom25d only). Repeat it. mom25d does not solve the copper again for it")
    p.add_argument("--sheet", action="store_true", help="also schematics for Qucs-S and circuitRF: the solved copper as one block with every part connected to it, and the board with circuit models for its lines. Later runs renew only the copper in them")
    p.add_argument("--close-gaps", type=float, default=0.0, metavar="MM", help="where copper should touch and does not, add copper across gaps up to this, only in the copy that is solved: 0.05")
    p.add_argument("--allow-gaps", action="store_true", help="solve the board as drawn, although a part or port is not connected")
    p.add_argument("--redraw", action="store_true", help="make the board again from the schematic")
    p.add_argument("--threads", type=int, help="threads for one solver (default: openEMS 4; the others on the fleet 12, here all)")
    p.add_argument("--minutes", type=int, help="time limit of one solver (default on the fleet 120, here none)")
    p.add_argument("--memory", help="memory limit of one solver, for example 16G (default on the fleet 16G, 48G with emerge or hertzon-fem; here 80 %% of what is free)")
    p.set_defaults(f=cmd_run)
    o = sub.add_parser("one", help="one solver on a prepared board (used by run)")
    o.add_argument("solver", choices=SOLVERS)
    o.add_argument("board")
    o.add_argument("out")
    o.add_argument("--threads", type=int, help="threads of openEMS, default 4")
    o.add_argument("--large", action="store_true", help="begin also a board that is too large for a quick solve")
    o.add_argument("--mesh", choices=("triangles", "grid"), default="triangles", help="of mom25d")
    o.add_argument("--own", help="the Sonnet project that the board was made from, for Sonnet")
    o.set_defaults(f=lambda a: (a.large and os.environ.update(RFSOLVE_LARGE="1"), a.mesh == "grid" and os.environ.update(RFSOLVE_GRID="1"), one(a.solver, a.board, a.out, band(a.band, a.points), a.quality, a.threads, a.own)))
    for q in (p, o):
        q.add_argument("--band", required=q is o, metavar="START:STOP", help="GHz (a circuit folder has its own)")
        q.add_argument("--points", type=int, default=201)
        q.add_argument("--quality", choices=("fast", "normal", "fine"), default="normal")
    c = sub.add_parser("check", help="show the ports, stackup and copper; solves nothing")
    c.add_argument("board")
    c.add_argument("--ports")
    c.add_argument("--out", help="folder for the picture (default <board>_results)")
    c.set_defaults(f=cmd_check)
    g = sub.add_parser("from-qucs", help="Qucs schematic to a KiCad board with ground, stackup and ports")
    g.add_argument("schematic")
    g.add_argument("--out")
    g.add_argument("--force", action="store_true")
    g.set_defaults(f=cmd_from_qucs)
    x = sub.add_parser("from-dxf", help="closed outlines of a DXF drawing to a KiCad board with ground, stackup and ports")
    x.add_argument("drawing")
    x.add_argument("--port", action="append", required=True, metavar="X,Y", help="near the end of a line, in mm of the drawing; "
                   "repeat it for P2, P3 ...")
    x.add_argument("--er", type=float, required=True)
    x.add_argument("--height", type=float, required=True, help="dielectric, mm")
    x.add_argument("--tand", type=float, required=True)
    x.add_argument("--copper", type=float, default=0.018, help="thickness, mm (default 0.018)")
    x.add_argument("--unit", choices=("mm", "m", "um", "in", "mil"), help="default: what the drawing says")
    x.add_argument("--layer", action="append", help="use only this layer (repeatable; default all)")
    x.add_argument("--out")
    x.add_argument("--force", action="store_true")
    x.set_defaults(f=cmd_from_dxf)
    r = sub.add_parser("from-circuitrf", help="a circuitRF layout to a KiCad board with its ground, stackup, vias and ports")
    r.add_argument("layout", help="the .clay file or its cell folder")
    r.add_argument("--out", help="default <layout>.kicad_pcb in this folder")
    r.add_argument("--force", action="store_true")
    r.set_defaults(f=cmd_from_circuitrf)
    x = sub.add_parser("from-sonnet", help="a Sonnet project (.sonx, version 19.5 or later) to a folder with a KiCad board, its band and its box")
    x.add_argument("project")
    x.add_argument("--list", action="store_true", help="say what is in it, write nothing")
    x.add_argument("--out", help="default <project>_sonnet/ here")
    x.add_argument("--force", action="store_true", help="write into a folder that exists")
    x.set_defaults(f=cmd_from_sonnet)
    x = sub.add_parser("to-sonnet", help="a board, circuit folder or circuitRF layout to a Sonnet project (.sonx, version 19.5 or later)")
    x.add_argument("board")
    x.add_argument("--band", metavar="START:STOP", help="GHz (a circuit folder has its own)")
    x.add_argument("--points", type=int, default=201)
    x.add_argument("--box", action="store_true", help="in the metal box of circuit.toml; without it the walls are far away and the top is open")
    x.add_argument("--cells", type=float, default=8, help="cells across the narrow lines (default 8)")
    x.add_argument("--margin", type=float, help="mm from the copper to the walls, without --box")
    x.add_argument("--air", type=float, help="mm of air above the board, without --box")
    x.add_argument("--thick", action="store_true", help="copper as two sheets with its thickness between them")
    x.add_argument("--ports", help="references of the port footprints (default P1,P2,...)")
    x.add_argument("--no-parts", action="store_true", help="leave R, L and C out")
    x.add_argument("--out", help="default <board>.sonx here")
    x.add_argument("--force", action="store_true", help="write over a file that exists")
    x.set_defaults(f=cmd_to_sonnet)
    y = sub.add_parser("from-genesys", help="a Genesys workspace (.wsg) to a folder: boards, equations, parts and all stored S-parameters")
    y.add_argument("workspace")
    y.add_argument("--list", action="store_true", help="only say what is in it; write nothing")
    y.add_argument("--arrays", action="store_true", help="also every number of the results, as NumPy .npz")
    y.add_argument("--out", help="default <workspace>_genesys in this folder")
    y.add_argument("--by-type", action="store_true", help="a folder for each kind of file (kicad, qucs, circuitrf, touchstone, numpy, text) in place of one for each design")
    y.add_argument("--force", action="store_true")
    y.add_argument("--scale", action="append", default=[], metavar="NAME=NUMBER", help="another value for a constant that the summary names where a unit is in doubt")
    y.set_defaults(f=cmd_from_genesys)
    z = sub.add_parser("to-hertzon", help="a board or circuit folder to a Hertzon project (.hzn), to open in its window or to vary")
    z.add_argument("board")
    z.add_argument("--band", metavar="START:STOP", help="GHz (a circuit folder has its own)")
    z.add_argument("--points", type=int, default=201)
    z.add_argument("--quality", choices=("fast", "normal", "fine"), default="normal")
    z.add_argument("--ports")
    z.add_argument("--box", action="store_true", help="in the metal box of circuit.toml (3D design only)")
    z.add_argument("--no-parts", action="store_true", help="leave R, L and C out")
    z.add_argument("--out")
    z.add_argument("--force", action="store_true")
    z.set_defaults(f=cmd_to_hertzon)
    v = sub.add_parser("vary", help="solve a Hertzon project (.hzn) for several values of its variables")
    v.add_argument("project")
    v.add_argument("--vary", action="append", required=True, metavar="NAME=VALUES", help="1,2,3 or 1:3:0.5; repeat it for every combination")
    v.add_argument("--design", help="needed if the project has more than one")
    v.add_argument("--freq", metavar="START:STOP:COUNT", help="other frequencies than the project's sweep, for example 5GHz:7GHz:201")
    v.add_argument("--fleet", action="store_true", help="on the lab computers")
    v.add_argument("--on", metavar="NAMES", help="with --fleet: these computers")
    v.add_argument("--cores", type=int, default=4, help="for one case (default 4)")
    v.add_argument("--memory", help="limit of one case, for example 8G (default on the fleet 8G, here 80 %% of what is free)")
    v.add_argument("--minutes", type=int, help="time limit of one case (default on the fleet 60, here none)")
    v.add_argument("--out", help="results folder (default <project>_vary_results)")
    v.set_defaults(f=vary_project)
    t = sub.add_parser("sweep", help="other values for named sizes of a Qucs-S schematic, a FreeCAD model or a Sonnet project, or for R, L and C of a board: solve each, and report the results over the value")
    t.add_argument("--window", action="store_true", help="the same in a window")
    t.add_argument("schematic", nargs="?", help="a .sch, .FCStd or .sonx with names, a .kicad_pcb with R, L or C, or a circuit folder with one. A sweep.toml in the folder holds the settings")
    t.add_argument("--settings", metavar="FILE", help="a sweep.toml at another place")
    t.add_argument("--vary", action="append", metavar="NAME=VALUES", help="start:stop:step as W1=0.8:1.2:0.1mm, or a list as W1=0.8,1,1.3mm. R, L and C of the board by their names: C1=3.3,3.9,4.7pF, or files of their makers, C1=a.s2p,b.s2p. Without a unit: as in the schematic, where a length is in m. Repeat it")
    t.add_argument("--goal", metavar="EDGE=GHZ", action=Goals, help="search the value that puts a band edge there: --vary Ls=7:9mm --goal 'S21 -20 dB rising = 4.6 GHz'. Also centre or width. Several sizes, or R, L and C, each with its --vary; several goals with ; between them, or repeat it")
    t.add_argument("--only", metavar="NAMES", help="switch the others off")
    t.add_argument("--grid", action=argparse.BooleanOptionalAction, help="every combination of the values. Usual: one name at a time, the others as in the schematic")
    t.add_argument("--levels", metavar="DB", help="follow the edges this many dB below the best nominal value (default 3,20)")
    t.add_argument("--paths", metavar="NAMES", help="for example S21,S31 (default: all from port 1)")
    t.add_argument("--mesh-check", action=argparse.BooleanOptionalAction, help="also the nominal board with other cells (default: yes, mom25d)")
    t.add_argument("--list", action="store_true", help="draw the boards and what changes; solve nothing")
    t.add_argument("--solver", help="default mom25d. sonnet: one project for each case, to solve with your own licence: --solve, or where Sonnet is")
    t.add_argument("--quality", choices=["fast", "normal", "fine"])
    t.add_argument("--band", metavar="START:STOP", help="GHz (a circuit folder has its own)")
    t.add_argument("--points", type=int)
    t.add_argument("--ports", help=argparse.SUPPRESS)
    t.add_argument("--out", help="default <schematic>_sweep")
    g = t.add_argument_group("for a FreeCAD model that does not hold these itself")
    g.add_argument("--part", metavar="LABEL", help="the label of the copper (default Copper)")
    g.add_argument("--port", metavar="X,Y", action="append", help="mm; repeat it for P2, P3 ... Better: points with the labels P1, P2 in the model, which move with it")
    g.add_argument("--er", type=float)
    g.add_argument("--tand", type=float)
    g.add_argument("--height", type=float, help="dielectric, mm")
    g.add_argument("--copper", type=float, help="thickness, mm, if the copper is flat (default 0.035)")
    t.add_argument("--fleet", action="store_true", help="the cases on the lab computers")
    t.add_argument("--on", metavar="NAMES", help="with --fleet: these computers")
    t.add_argument("--threads", type=int, help="for one case (default on the fleet 4; here openEMS 4, the others all)")
    t.add_argument("--minutes", type=int, help="time limit of one case (default on the fleet 120, here none)")
    t.add_argument("--memory", help="limit of one case, for example 8G (default on the fleet 16G, here 80 %% of what is free)")
    t.set_defaults(f=cmd_sweep)
    t = sub.add_parser("study", help="tolerances of the board: solve the limits of thickness, Dk, etching ..., and report what moves the design")
    t.add_argument("board", nargs="?", help="circuit folder, .kicad_pcb, circuitRF layout, or Sonnet project (.sonx), which stays a Sonnet project. A study.toml in the folder holds the settings")
    t.add_argument("--close-gaps", type=float, metavar="MM", help="add copper across gaps up to this where copper should touch, only in the copies that are solved")
    t.add_argument("--allow-gaps", action=argparse.BooleanOptionalAction, help="solve the board as drawn, although a part or port is not connected")
    t.add_argument("--window", action="store_true", help="the same in a window: tick what varies, see what changes, start and stop")
    t.add_argument("--settings", metavar="FILE", help="a study.toml at another place")
    t.add_argument("--tolerance", action="append", metavar="NAME=LIMIT", help="plus and minus this much: height=0.018mm, height=5%%, er=0.02, etch=0.025mm (width of the lines), tand=0.0005, copper=5um; shift=0.075mm (all holes together), drill=0.05mm (their diameter), C1=5%% or C*=5%% (R, L and C of the board), scatter=0.05mm (each hole on its own, random). Repeat it")
    t.add_argument("--random", type=int, metavar="N", help="also N boards on which everything that varies has a random value (default 0; 10 if scatter is on)")
    t.add_argument("--distribution", choices=["normal", "uniform"], help="of the random values: normal (default, the limits are 3 sigma) or uniform")
    t.add_argument("--seed", type=int, help="another number gives other random boards (default 1)")
    t.add_argument("--only", metavar="NAMES", help="switch the others off: height or height,er")
    t.add_argument("--levels", metavar="DB", help="follow the edges this many dB below the best nominal value (default 3,20)")
    t.add_argument("--paths", metavar="NAMES", help="for example S21,S31 (default: all from port 1)")
    t.add_argument("--corners", action=argparse.BooleanOptionalAction, help="also all limits at the same time, in every combination")
    t.add_argument("--mesh-check", action=argparse.BooleanOptionalAction, help="also the nominal board with other cells, to see which shifts mean nothing (default: yes, mom25d)")
    t.add_argument("--list", action="store_true", help="show the cases and draw what changes; solve nothing")
    t.add_argument("--solver", help="default mom25d. sonnet: write one project for each case, to solve with your own licence: --solve, or where Sonnet is")
    t.add_argument("--quality", choices=("fast", "normal", "fine"))
    t.add_argument("--band", metavar="START:STOP", help="GHz (a circuit folder has its own)")
    t.add_argument("--points", type=int)
    t.add_argument("--box", action=argparse.BooleanOptionalAction, help="in the metal box of circuit.toml")
    t.add_argument("--ports")
    t.add_argument("--out", help="default <board>_study")
    t.add_argument("--fleet", action="store_true", help="the cases on the lab computers")
    t.add_argument("--on", metavar="NAMES", help="with --fleet: these computers")
    t.add_argument("--threads", type=int, help="for one case (default on the fleet 4; here openEMS 4, the others all)")
    t.add_argument("--minutes", type=int, help="time limit of one case (default on the fleet 120, here none)")
    t.add_argument("--memory", help="limit of one case, for example 8G (default on the fleet 16G, here 80 %% of what is free)")
    t.set_defaults(f=cmd_study)
    b = sub.add_parser("browse", help="the cases of a study or sweep, also while it runs: state and solver log, sort and filter, copper and curves, other values for the parts, and go on with one. Or one run of a board with R, L or C")
    b.add_argument("folder", nargs="?", help="a results folder, or a design with its results beside it (default: this folder)")
    b.add_argument("--list", action="store_true", help="only print the table: of the run that is working, or else of the newest report")
    b.add_argument("--report", action="store_true", help="make a report on the cases that are solved so far. Does not disturb a run")
    b.set_defaults(f=lambda a: __import__("browse").command(a))
    n = sub.add_parser("new", help="a starter board to edit in KiCad: 50 ohm line, ports, ground, stackup")
    n.add_argument("board")
    n.add_argument("--er", type=float, default=4.5)
    n.add_argument("--height", type=float, default=1.53, help="dielectric, mm")
    n.add_argument("--tand", type=float, default=0.02)
    n.add_argument("--z0", type=float, default=50.0)
    n.add_argument("--length", type=float, default=30.0, help="mm")
    n.set_defaults(f=cmd_new)
    j = sub.add_parser("script", help="a whole job as a short Python program to learn from and to change: look, solve, translate, tolerances, sizes. Starts nothing")
    j.add_argument("design", help="a board, a circuit folder, or a design of another program")
    j.add_argument("--steps", default="look,solve", help="with commas between: look, solve, compare, translate, tolerances, sizes (default: %(default)s)")
    j.add_argument("--band", help="START:STOP in GHz"), j.add_argument("--solvers", help="for compare: quick, all, or names"), j.add_argument("--to", help="for translate: formats with commas between")
    j.add_argument("--tolerance", action="append", metavar="NAME=LIMIT", help="for tolerances. Repeat it"), j.add_argument("--vary", action="append", metavar="NAME=VALUES", help="for sizes. Repeat it")
    j.add_argument("--unit", help="of a DXF, as the next four"), j.add_argument("--height"), j.add_argument("--er"), j.add_argument("--tand"), j.add_argument("--port", action="append", metavar="X,Y")
    j.add_argument("--out", metavar="FILE", help="the script (default: <design>_job.py beside the design)")
    j.add_argument("--force", action="store_true", help="write over a script that is there")
    j.set_defaults(f=lambda a: __import__("job_script").command(a))
    c2 = sub.add_parser("compare", help="write the comparison again from results that exist")
    c2.add_argument("board")
    c2.add_argument("--reference", action="append")
    c2.add_argument("--baseline")
    c2.add_argument("--box", action="store_true", help="the results of run --box")
    c2.add_argument("--ports")
    c2.set_defaults(f=cmd_compare)
    w = sub.add_parser("versions", help="the version of each program: tested, here and newest; changes nothing")
    w.add_argument("--offline", action="store_true", help="do not ask for the newest versions")
    w.set_defaults(f=lambda a: __import__("versions").run(a))
    w = sub.add_parser("trial", help="solve test circuits with the newest release of each solver, beside the one that is here, and compare")
    w.add_argument("programs", nargs="*", metavar="PROGRAM", help="only these, for example circuitRF mom25d (default all that have something newer)")
    w.add_argument("--look", action="store_true", help="only say what is newer")
    w.add_argument("--take", action="store_true", help="make the newest ones the tested ones: changes rfsolve/install.sh")
    w.add_argument("--again", action="store_true", help="also those that were tried on this computer before")
    w.add_argument("--circuits", metavar="NAMES", help="other circuits, for example open-stub,patch-gerber")
    w.add_argument("--minutes", type=int, default=45, help="time limit of one solution (default 45)")
    w.add_argument("--out", metavar="FOLDER", help="where the report goes")
    w.set_defaults(f=lambda a: __import__("trial").run(a))
    k = sub.add_parser("keep", help="copy finished results to the artifact folder that your computers share")
    k.add_argument("folders", nargs="*", help="circuit or results folders (default: every circuit of this repository)")
    k.add_argument("--circuit", metavar="NAME", help="keep the folders as they are under this name, whatever they are called")
    k.add_argument("--note", help="one line about what is special, for SOURCE.txt")
    k.set_defaults(f=lambda a: __import__("keep").run(a))
    v = sub.add_parser("convert", help="translate layouts into the files of other programs, with a report and pictures")
    v.add_argument("files", nargs="+", metavar="FILE", help="KiCad board or circuit folder, .dxf, .sonx, .clay or its cell folder, .wsg, Qucs-S .sch; a folder full of them; or a job file .toml")
    v.add_argument("--to", metavar="FORMATS", help="layouts: kicad,dxf,sonnet,circuitrf,hertzon,emerge,freecad; schematics: genesys,qucs,circuitrf-sch,kicad-sch,ltspice,netlist")
    v.add_argument("--out", help="folder; each design gets its own inside (default: converted)")
    v.add_argument("--list", action="store_true", help="show what would be done, and write nothing")
    v.add_argument("--save", metavar="JOB.toml", help="also write a job file, so that the next time needs no options")
    v.add_argument("--force", action="store_true", help="write all files again, also those that you changed")
    v.add_argument("--allow", metavar="THINGS", help="vias,parts,mask: leave these out where a format cannot hold them, instead of refusing (mask: a solder mask on the copper). placeholders: a box for each part of a Genesys schematic that is not known. It cannot be simulated. joints: in a schematic from a layout, an edge where several lines end becomes one point. It can be simulated, but is a rough guess. taper-steps=N: a taper that Qucs-S cannot hold becomes N lines (2 to 20, default 3)")
    v.add_argument("--show", action="store_true", help="open the picture at the end")
    v.add_argument("--minutes", type=float, help="time limit for each input (default 5)")
    v.add_argument("--jobs", type=int, help="inputs at the same time (default: up to 4)")
    v.add_argument("--band", metavar="START:STOP", help="GHz, for formats that need one (default: what the file says)")
    x = v.add_argument_group("answers that a DXF cannot give")
    x.add_argument("--er"), x.add_argument("--height", help="dielectric, mm, or with a unit: 10mil"), x.add_argument("--tand")
    x.add_argument("--copper", help="thickness, mm (default 0.018)"), x.add_argument("--unit", choices=("mm", "m", "um", "in", "mil"))
    x.add_argument("--layer", action="append"), x.add_argument("--port", action="append", metavar="X,Y")
    v.set_defaults(f=cmd_convert)
    y = sub.add_parser("window", help="the same as convert, in a window with pictures")
    y.add_argument("files", nargs="*", metavar="FILE", help="design files or folders to begin with, or a job file .toml")
    y.set_defaults(f=cmd_window)
    sub.add_parser("formats", help="what each format can hold").set_defaults(f=cmd_formats)
    m = sub.add_parser("elements", help="which copper of a layout is a line, step, tee and so on that a circuit simulator can calculate, and what is left for a field solver")
    m.add_argument("files", nargs="+", metavar="FILE", help="any layout that `rfsolve formats` can read")
    m.add_argument("--out", default=".", metavar="FOLDER", help="for the pictures (default: here)")
    m.add_argument("--port", action="append", metavar="X,Y", help="for a DXF without ports: a point near the end of a line, mm")
    for k, h in (("unit", "of a DXF"), ("height", "of the dielectric, for example 0.254mm, if the file does not say it"), ("er", "dielectric constant, if the file does not say it")):
        m.add_argument("--" + k, help=h)
    m.set_defaults(f=cmd_elements)
    e = sub.add_parser("examples", help="compare the core examples as other programs saved them with their boards")
    e.add_argument("folder", nargs="?", help="folder with <example>/<file> (default: circuits/<example>/native). With --truth or --solve: the name of one circuit")
    e.add_argument("--make", metavar="FOLDER", help="first let the programs on this computer save the examples there (KiCad, circuitRF, Sonnet's soncmd)")
    e.add_argument("--table", action="store_true", help="write the result into circuits/README.md")
    e.add_argument("--truth", action="store_true", help="instead: is each board in circuits/ the same as its origin file and its schematic? One circuit: name it")
    e.add_argument("--solve", action="store_true", help="the same, and does a solver give the measured, published or calculated values of its circuit.toml?")
    e.add_argument("--fleet", action="store_true", help="with --solve: on the lab computers")
    e.set_defaults(f=lambda a: __import__("examples").run(a))
    i = sub.add_parser("install", help="what is no Python package: the solvers, or the reader of KiCad boards. Linux only")
    i.add_argument("what", nargs="?", default="check", choices=["check", "kicad", "solvers"], help="check (the default) installs nothing and lists what is here")
    i.add_argument("--yes", action="store_true", help="solvers: also update an older circuitRF or Hertzon that is here, without asking")
    i.set_defaults(f=cmd_install)
    u = sub.add_parser("update", help="is there a newer rfsolve, and how to get it; installs nothing")
    u.add_argument("--off", action="store_true", help="no longer look for one by itself once a day")
    u.add_argument("--on", action="store_true", help="look again")
    u.set_defaults(f=lambda a: __import__("update").run(a))
    for n in ("run", "check", "study", "compare"):
        g = sub.choices[n].add_argument_group("for a design of another program, which becomes a board first")
        g.add_argument("--design", metavar="NAME", help="which one, if the file holds several")
        g.add_argument("--height", help="of a DXF: dielectric, mm, or with a unit: 10mil"), g.add_argument("--er", help="of a DXF"), g.add_argument("--tand", help="of a DXF")
        g.add_argument("--copper", help="of a DXF: thickness, mm (default 0.018)"), g.add_argument("--unit", choices=("mm", "m", "um", "in", "mil"), help="of a DXF that does not say it")
        g.add_argument("--layer", action="append", help="of a DXF: use only this layer (repeatable)")
        g.add_argument("--port", action="append", metavar="X,Y", help="of a DXF: a point near the end of a line, mm; repeat it for P2, P3 ...")
    for n in ("run", "check", "study", "sweep"):
        if n in ("study", "sweep"):
            sub.choices[n].add_argument("--browse", action="store_true", help="open the window with all cases, to follow the run and to look at the results")
            sub.choices[n].add_argument("--solve", action="store_true", help="for Sonnet: solve the projects now with the Sonnet of this computer, and your licence. Without it a terminal asks")
            sub.choices[n].add_argument("--so-far", action="store_true", help=argparse.SUPPRESS)
        if n != "check":
            sub.choices[n].add_argument("--large", action="store_true", help="begin also a board that is too large for a quick solve with mom25d: many minutes to hours, and tens of GB")
            sub.choices[n].add_argument("--mesh", choices=("triangles", "grid"), default="triangles", help="of mom25d: triangles that follow the copper, or its rectangular grid, as before version 0.2.0")
        sub.choices[n].add_argument("--show", action="store_true", help="open the picture" if n == "check" else "open the picture of the copper before, and the report at the end" if n == "run" else "open the report at the end")
    return ap, sub.choices


if __name__ == "__main__":
    main()
