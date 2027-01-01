"""Variations of a Hertzon project: every combination of some of its variables, here or on the lab computers.

Works with any .hzn file, drawn by hand or made by `rfsolve to-hertzon`. Hertzon's own command line solves each case.
"""
import csv
import itertools
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np

import limits

CLI = '"$HOME/.local/share/hertzon/.venv/bin/hertzon-cli"'


def values(text):
    """NAME=1,2,3 or NAME=1:2:0.5, with a unit if wanted (NAME=1mm,2mm; NAME=1:2:0.5mm)."""
    name, _, v = text.partition("=")
    if not name or not v:
        raise SystemExit("--vary NAME=VALUES, for example --vary h=0.24,0.254,0.27 or --vary h=0.24:0.27:0.01")
    if v.count(":") != 2:
        return name, [x.strip() for x in v.split(",") if x.strip()]
    a, b, c = v.split(":")
    number = c.rstrip("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")
    unit = c[len(number):]
    a, b, s = float(a), float(b), float(number)
    if s <= 0 or b < a:
        raise SystemExit("--vary %s: START:STOP:STEP needs START below STOP and a positive STEP" % name)
    return name, ["%.9g%s" % (a + i * s, unit) for i in range(int(np.floor((b - a) / s + 1e-9)) + 1)]


def cases(vary):
    names, lists = zip(*(values(v) for v in vary))
    if len(set(names)) < len(names):
        raise SystemExit("--vary names one variable twice")
    return [dict(zip(names, c)) for c in itertools.product(*lists)]


def label(case):
    return "_".join("%s-%s" % (k.strip("$"), v) for k, v in case.items())


def command(case, a, project, out):
    q = lambda s: "'%s'" % str(s).replace("'", "'\\''")
    sets = " ".join("--set " + q("%s=%s" % kv) for kv in case.items())
    return "%s solve %s %s %s%s --cores %d --progress none -o %s" % (
        CLI, project, "--design " + q(a.design) if a.design else "", sets, " --freq " + q(a.freq) if a.freq else "", a.cores, out)


def run(a, headless):
    src = Path(a.project).resolve()
    if src.suffix != ".hzn" or not src.exists():
        raise SystemExit("%s is not a Hertzon project (.hzn)." % src)
    todo = cases(a.vary)
    info = headless("hertzon-cli", "describe", src, *(["--design", a.design] if a.design else []), capture_output=True)
    if info.returncode:
        raise SystemExit("Hertzon: " + (info.stderr.strip().splitlines() or ["cannot read the project"])[-1])
    designs = json.loads(info.stdout)["designs"]
    if len(designs) > 1:
        raise SystemExit("--design NAME: the project has " + ", ".join(d["name"] for d in designs))
    known, ports = [v["name"] for v in designs[0]["variables"]], sum(p["modes"] or 1 for p in designs[0]["ports"])
    for n in todo[0]:
        if n not in known:
            raise SystemExit("The design has no variable %s. It has: %s" % (n, ", ".join(known) or "none"))
    out = Path(a.out).resolve() if a.out else src.with_name(src.stem + "_vary_results")
    out.mkdir(parents=True, exist_ok=True)
    around = Path(tempfile.mkdtemp(prefix="rfsolve-vary-"))
    box = around / "rfsolve-vary"                                    # one fixed name: `fleet` keeps a copy on each computer for each name
    box.mkdir()
    shutil.copy(src, box / "project.hzn")
    print("%d cases of %s, design %s, %s" % (len(todo), src.name, designs[0]["name"], "on the fleet" if a.fleet else "here, one after another"), flush=True)
    # every case works on its own copy: two of them must not share a results folder
    line = lambda c, folder: "mkdir -p %s/w && cp project.hzn %s/w/ && %s && %s version | tail -1 > %s/version.txt && rm -rf %s/w" % (
        folder, folder, command(c, a, folder + "/w/project.hzn", "%s/'%s.s%dp'" % (folder, label(c), ports)), CLI, folder, folder)
    if a.fleet:
        (box / "jobs.txt").write_text("".join(line(c, '"$FLEET_OUT"') + "\n" for c in todo))
        git = lambda *g: subprocess.run(["git", "-c", "user.name=rfsolve", "-c", "user.email=rfsolve@localhost", *g], cwd=box, check=True, capture_output=True)
        git("init", "-q"), git("add", "-A"), git("commit", "-qm", "project")
        subprocess.run([str(Path("~/.local/bin/fleet").expanduser()), "sweep", "vary-%s-%d" % (src.stem[:20], time.time_ns() // 1000), "--needs", "hertzon",
                        "--jobs", "jobs.txt", "--threads", str(a.cores), "--memory", a.memory or "8G", "--minutes", str(a.minutes or 60),
                        *(["--on", a.on] if a.on else []), "--out", str(box / "results")], cwd=box)
    else:
        for i, c in enumerate(todo):
            p = limits.run(["sh", "-c", line(c, "results/%d" % i)], a.memory, a.minutes, cwd=box)
            print("  %s: %s" % (label(c), "ok" if not p.returncode else "FAILED " + (p.stderr.strip().splitlines() or [""])[-1][:200]), flush=True)
    solved = {f.name: f for f in (box / "results").rglob("*.s%dp" % ports)}      # only these count: the folder can hold files of an earlier run, or of somebody else
    for c in todo:
        name = "%s.s%dp" % (label(c), ports)
        if name in solved:
            shutil.copy(solved[name], out / name)
    made = sorted({f.read_text().strip() for f in (box / "results").rglob("version.txt")})
    (out / "versions.txt").write_text("Made with %s\n" % ("; ".join(made) or "an unknown version of Hertzon"))
    if len(made) > 1:
        print("WARNING: the cases were solved with different versions: " + ", ".join(made))
    done = [(c, out / ("%s.s%dp" % (label(c), ports))) for c in todo]
    missing = [label(c) for c, f in done if f.name not in solved]
    done = [(c, f) for c, f in done if f.name in solved]
    if missing:
        print("NOT SOLVED: %s. The logs are in %s" % (", ".join(missing), box / "results"))
        old = [m for m in missing if (out / ("%s.s%dp" % (m, ports))).exists()]
        if old:
            print("NOTE: the file of %s in %s is from an earlier run" % (", ".join(old), out))
    else:
        shutil.rmtree(around)
    if not done:
        raise SystemExit("No case was solved.")
    table(done, out)
    plot(done, "%s, design %s" % (src.stem, designs[0]["name"]), out / "vary.png")
    print("Curves: %s\nTable:  %s" % (out / "vary.png", out / "vary.csv"))
    if missing:
        raise SystemExit("NOT EVERY CASE was solved: %d of %d are missing." % (len(missing), len(todo)))


def table(done, out):
    """Best value and band edges of each path from port 1, one row per case."""
    import skrf
    import report
    rows = []
    for c, f in done:
        n = skrf.Network(str(f))
        g, r = n.f / 1e9, dict(c)
        for p in range(1, n.nports) or [0]:
            y = report.db(n.s[:, p, 0])
            best, at = (y.max(), g[y.argmax()]) if n.nports > 1 else (y.min(), g[y.argmin()])
            r["S%d1 %s dB" % (p + 1, "best" if n.nports > 1 else "lowest")], r["S%d1 at GHz" % (p + 1)] = "%.2f" % best, "%.4g" % at
            if n.nports > 1:
                r["S%d1 -3 dB from best" % (p + 1)], r["S%d1 -20 dB" % (p + 1)] = report.edges(g, y, best - 3), report.edges(g, y, -20)
        rows.append(r)
    with open(out / "vary.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print("  " + ", ".join("%s %s" % kv for kv in r.items()))


def plot(done, title, path):
    """One curve per case. The values have an order, so the colour is one hue from light to dark over the first variable."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap
    import skrf
    import report
    ramp = LinearSegmentedColormap.from_list("blue", ["#86b6ef", "#2a78d6", "#0d366b"])
    first = list(done[0][0])[0]
    order = list(dict.fromkeys(c[first] for c, _ in done))
    nets = [(c, skrf.Network(str(f))) for c, f in done]
    two = nets[0][1].nports > 1
    fig, ax = plt.subplots(1, 2 if two else 1, figsize=(13 if two else 7.5, 4.8), facecolor="#fcfcfb", squeeze=False)
    seen = set()
    for c, n in nets:
        col = ramp(order.index(c[first]) / max(1, len(order) - 1))
        for a, p in zip(ax[0], (1, 0) if two else (0,)):
            a.plot(n.f / 1e9, report.db(n.s[:, p, 0]), color=col, lw=2, label="_" if c[first] in seen else "%s = %s" % (first, c[first]))
        seen.add(c[first])
    for a, name in zip(ax[0], ("|S21|", "|S11|") if two else ("|S11|",)):
        a.set_facecolor("#fcfcfb")
        a.set_title(name, color="#0b0b0b", fontsize=11)
        a.set_xlabel("GHz", color="#52514e")
        a.set_ylabel("dB", color="#52514e")
        a.set_ylim(-60 if name == "|S21|" else -40, 3)
        a.margins(x=0)
        a.grid(color="#e1e0d9", lw=0.8)
        a.tick_params(colors="#52514e")
        a.spines[["top", "right"]].set_visible(False)
        a.spines[["left", "bottom"]].set_color("#898781")
    ax[0][0].legend(frameon=False, fontsize=9, labelcolor="#0b0b0b")
    fig.suptitle(title, x=0.01, ha="left", fontsize=13, color="#0b0b0b")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)
