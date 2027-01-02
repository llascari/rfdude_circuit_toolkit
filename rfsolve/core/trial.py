"""`rfsolve trial`: are the newest releases of the solvers as good as the ones that we tested last?

Each new release is installed beside the one that is here, in a home folder of its own where everything else is a link. A few circuits are solved with both, and
compared with each other and with the values of others in circuit.toml. Nothing that is installed changes. Made to run on a lab computer, also every night: a release that was tried already is not solved again.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import versions

ROOT = Path(__file__).resolve().parents[2]
PLACE = Path("~/.local/share/rfsolve-trial").expanduser()
CIRCUITS = ("line-50ohm", "impedance-step", "open-stub", "patch-gerber", "lowpass-sheen", "shorted-stubs", "attenuator-10db")     # the last two have vias, and one of them resistors
SOLVED = {"circuitRF": ("circuitrf",), "Hertzon": ("hertzon",), "EMerge": ("emerge",), "mom25d": ("mom25d",), "Fieldforge": ("fieldforge",), "RFsim": ("openems",)}
OURS = {"circuitRF": ("share/circuitRF", "bin/circuitrf", "bin/circuitRF"), "Hertzon": ("share/hertzon", "bin/hertzon", "bin/hertzon-cli"), "EMerge": ("share/rfsolve/emerge",),
        "mom25d": ("share/rfsolve/main",), "Fieldforge": ("share/rfsolve/main",), "RFsim": ("share/rfsolve/rfsim",)}     # what a new one replaces, below ~/.local
SMALL = 0.005                                                            # |dS| that needs no explanation: docs/updates.md
SAME = 0.05                                                              # % in frequency: errors against the values of others are printed with one digit


def numbers(name, new):
    """The entries of install.sh for a new release: {"CRF": "1.11.10", "CRF_SHA": "..."}."""
    key = versions.FIXED[name]
    if name in versions.RELEASES:
        file = {"circuitRF": "circuitRF-%s-linux-x64.tar.gz", "Hertzon": "Hertzon-%s-linux.tar.gz"}[name] % new
        found = [a.get("digest") or "" for a in versions.fetch("https://api.github.com/repos/%s/releases/latest" % versions.RELEASES[name])["assets"] if a["name"] == file]
        if not found or not re.fullmatch("sha256:[0-9a-f]{64}", found[0]):
            raise RuntimeError("GitHub gives no file %s with a checksum" % file)
        return {key: new, key + "_SHA": found[0][7:]}
    if name in versions.COMMITS:
        return {key: new, key + "_ALL": versions.fetch("https://api.github.com/repos/%s/commits/%s" % (versions.COMMITS[name], new))["sha"]}
    return {key: new}


def changed(text, entries):
    """install.sh with other numbers."""
    for k, v in entries.items():
        text, n = re.subn(r"(?m)(^|\s)%s=[\w.]+" % k, lambda m: "%s%s=%s" % (m[1], k, v), text)
        if n != 1:
            raise RuntimeError("install.sh has %d entries %s" % (n, k))
    return text


def new_home(name, entries, home, real):
    """A home folder where only this program is new. Links to all others, so that it costs little; what gets replaced is no link, so that nothing is written through one."""
    shutil.rmtree(home, ignore_errors=True)
    own = OURS[name]
    for folder in ("bin", "share", "share/rfsolve"):
        (home / ".local" / folder).mkdir(parents=True, exist_ok=True)
        for f in sorted((real / ".local" / folder).glob("*")) if folder != "share" else [real / ".local/share" / n for n in ("circuitRF", "hertzon", "uv")]:
            here = folder + "/" + f.name
            if f.exists() and here not in own and here != "bin/rfsolve":
                (home / ".local" / here).symlink_to(f)
    if name == "Hertzon":                                                # install.sh only renews one that is there
        stub = home / ".local/share/hertzon/.venv/bin/hertzon-cli"
        stub.parent.mkdir(parents=True)
        stub.write_text("#!/bin/sh\necho 0.0.1\n")
        stub.chmod(0o755)
    core = home / "rfsolve"
    core.mkdir()
    for f in (ROOT / "rfsolve").iterdir():
        if f.name != "install.sh":
            (core / f.name).symlink_to(f)
    (core / "install.sh").write_text(changed((ROOT / "rfsolve" / "install.sh").read_text(), entries))
    p = subprocess.run(["bash", str(core / "install.sh"), "--yes"], env=surroundings(home), capture_output=True, text=True, timeout=3600, stdin=subprocess.DEVNULL)
    (home / "install.log").write_text(p.stdout + p.stderr)               # its exit status also counts optional programs that are missing
    return p


def surroundings(home):
    drop = ("DISPLAY", "WAYLAND_DISPLAY", "PYTHONPATH", "VIRTUAL_ENV", "RFSOLVE_HOME", "HERTZON_HOME", "CIRCUITRF", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "RFSOLVE_COMMAND")
    return {**{k: v for k, v in os.environ.items() if k not in drop}, "HOME": str(home), "PATH": "%s/.local/bin:%s" % (home, os.environ["PATH"])}


def solve(home, circuit, solver, to, minutes):
    """(network, version, seconds) or the reason why there is none."""
    import skrf
    shutil.rmtree(to, ignore_errors=True)
    p = subprocess.run([str(home / ".local/share/rfsolve/main/bin/python"), str(ROOT / "rfsolve/core/main.py"), "run", str(ROOT / "circuits" / circuit), "--solvers", solver, "--out", str(to), "--minutes", str(minutes)],
                       env=surroundings(home), capture_output=True, text=True, stdin=subprocess.DEVNULL)
    f, said = next(to.glob(solver + ".s*p"), None), to / (solver + ".json")
    if not f or not said.exists():
        why = json.loads((to / "run.json").read_text())["failed"].get(solver) if (to / "run.json").exists() else None
        return why or (p.stderr.strip().splitlines() or ["no result"])[-1][:200]
    r = json.loads(said.read_text())
    return skrf.Network(str(f)), r["version"], r["seconds"]


def no_further(before, now):
    """Is each value of others met inside its limit, or missed by no more than the version before missed it? before, now: truth.values(); before is None without a result."""
    for i, (_, off, inside) in enumerate(now):
        if inside:
            continue
        if before is None or before[i][2]:                               # the version before was inside, or nobody knows
            return False
        was = before[i][1]
        if was is not None and (off is None or abs(off) > abs(was) + SAME):
            return False
    return True


def verdict(rows):
    """"good", "LOOK" or "BROKEN" from [(circuit, solver, |dS| or None, values of others no further away or None, new one's reason or None, old one worked)]."""
    if any(why and "skipped: " not in why and worked for *_, why, worked in rows) or not any(r[4] is None for r in rows):
        return "BROKEN"
    if any(r[3] is False or (r[2] is not None and r[2] > SMALL) for r in rows) or any(r[4] is None and r[2] is None and r[3] is None for r in rows):
        return "LOOK"
    return "good"


def one(name, new, day, a, real):
    """Try one release. Returns (verdict, lines for people)."""
    import numpy as np
    import truth
    home, every = PLACE / name, truth.circuits()
    try:
        p = new_home(name, numbers(name, new), home, real)
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.TimeoutExpired) as e:
        return "BROKEN", ["not installed: %s" % e]
    rows, o = [], ["| Circuit | Solver | Largest \\|dS\\|, linear, no unit | Time, before and now | Frequency error against values of others, before | now |", "| --- | --- | --- | --- | --- | --- |"]
    made, missed = [set(), set()], []
    for circuit in a.circuits.split(",") if a.circuits else CIRCUITS:
        for solver in SOLVED[name]:
            pair = [solve(h, circuit, solver, home / "results" / ("%s-%s" % (circuit, w)), a.minutes) for w, h in (("before", real), ("now", home))]
            points = every[circuit].get("truth", {}).get("point", []) if circuit in every else []
            fine, text, ds, seen = None, [], None, [None, None]
            for i, r in enumerate(pair):
                if isinstance(r, str):
                    text.append(r.replace("|", "\\|")[:90])
                    continue
                made[i].add(r[1])
                v = truth.values(r[0], points)
                text.append(", ".join("%+.1f %%" % x[1] if x[1] is not None else "none" for x in v) or "-")
                seen[i] = v
                if i and v:
                    fine = no_further(seen[0], v)
                    missed += ["%s, %s: %s" % (circuit, solver, x[0]) for x in v if not x[2]] if fine else []
            if not any(isinstance(r, str) for r in pair):
                was, now = pair[0][0], pair[1][0]
                ds = float(np.abs(was.s - now.s).max()) if was.s.shape == now.s.shape and np.allclose(was.f, now.f) else 9.0
            broken = isinstance(pair[1], str) and "skipped: " not in pair[1] and not isinstance(pair[0], str)
            rows.append((circuit, solver, ds, fine, pair[1] if isinstance(pair[1], str) else None, not isinstance(pair[0], str)))
            o.append("| %s | %s | %s | %s | %s |" % (circuit, solver, "-" if ds is None else "%.4f" % ds, ", ".join("-" if isinstance(r, str) else "%.0f s" % r[2] for r in pair), " | ".join(text)))
            print("  " + o[-1], flush=True)
            if broken:                                                   # that settles it, and the old one may need hours for the rest
                break
        else:
            continue
        o += ["", "The other circuits were not solved."]
        break
    if missed:
        o += ["", "Outside the limits of the values of others, but the version before was no nearer, so this does not count against the new one:", "", *["- " + x for x in missed]]
    found = verdict(rows)
    if made[1] and not any(versions.same(new, v.split(" ", 1)[1].split(", ")[0]) or new in v for v in made[1]):
        found, o = "BROKEN", o + ["", "The new version was not used: %s. The end of the installation: %s" % ("; ".join(made[1]), " / ".join((p.stdout + p.stderr).strip().splitlines()[-3:]))]
    if made[0] == made[1]:
        o += ["", "**This computer had the new version already**, so there is nothing to compare it with; only the values of others count."]
    return found, ["Before: %s. Now: %s." % tuple("; ".join(sorted(m)) or "no result" for m in made), "", *o]


def due(only):
    """([(program, tested version, newest, its date)] for each release that is newer than the tested one, [programs without an answer])."""
    out, silent = [], []
    for name, ours in versions.fixed().items():
        if name not in SOLVED or (only and name not in only):
            continue
        try:
            new, day, what = versions.newest(name, ours)
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            silent.append(name)
            continue
        if what:
            out.append((name, ours, new, day))
    return out, silent


def take(names):
    """Write the newest numbers into install.sh of this copy: they become the tested ones."""
    file = ROOT / "rfsolve" / "install.sh"
    if not (ROOT / ".git").exists():
        raise SystemExit("--take changes rfsolve/install.sh in a copy of the repository. This is an installed package.")
    todo, silent = due(names)
    for name, ours, new, day in todo:
        file.write_text(changed(file.read_text(), numbers(name, new)))
        print("%s: %s is the tested version now, before %s" % (name, new, ours))
    for name in [n for n in names if n not in [t[0] for t in todo]]:
        print("%s: %s" % (name, "no answer about newer versions" if name in silent else "nothing newer"))
    if todo:
        print("Write the result of the trial into docs/updates.md, commit both, and run rfsolve/install.sh --yes on each computer.")


def run(a):
    only = [x.strip() for x in a.programs]
    if set(only) - set(SOLVED):
        raise SystemExit("Unknown program %s. Known: %s" % (", ".join(sorted(set(only) - set(SOLVED))), ", ".join(SOLVED)))
    if a.take:
        if not only:
            raise SystemExit("Name what to take, for example: rfsolve trial circuitRF --take")
        return take(only)
    if not (ROOT / "circuits").is_dir():
        raise SystemExit("A trial needs the test circuits: a copy of the repository, not an installed package.")
    PLACE.mkdir(parents=True, exist_ok=True)
    memory = PLACE / "tried.json"
    tried = json.loads(memory.read_text()) if memory.exists() else {}
    todo, silent = due(only)
    o, bad, good = ["# New releases of the solvers", "", "Tried on %s with %s." % (time.strftime("%Y-%m-%d"), versions.ourselves()), ""], [], 0
    for name, ours, new, day in todo:
        key = "%s %s" % (name, new)
        print("%s: tested %s, newest %s of %s" % (name, ours, new, day), flush=True)
        if a.look:
            continue
        if a.again or key not in tried:
            found, lines = one(name, new, day, a, Path.home())
            tried[key] = dict(verdict=found, lines=lines, day=time.strftime("%Y-%m-%d"), before=ours)
            memory.write_text(json.dumps(tried, indent=1))
        t = tried[key]
        o += ["## %s %s: %s" % (name, new, t["verdict"]), "", "Released on %s, tried on %s. Tested until now: %s." % (day, t["day"], ours), "", *t["lines"], ""]
        good += t["verdict"] == "good"
        bad += [] if t["verdict"] == "good" else ["FAILED trial of %s %s: %s" % (name, new, t["verdict"])]
    if a.look:
        return print("Nothing newer." if not todo else "To try them: rfsolve trial")
    o += ["**good**: every result within |dS| %g of the one before (|dS| = |S_new − S_before|, complex, linear, no unit; the S-parameter and the frequency that differ most), and each value of others within its limit or no further away than before. Take it with `rfsolve trial NAME --take`.".replace("|dS|", "\\|dS\\|") % SMALL,
          "**LOOK**: it works, but gives other numbers. Read its release notes, and see which one is nearer to the values of others.", "**BROKEN**: it does not install, or fails where the one before worked."]
    if silent:
        o += ["", "No answer about: " + ", ".join(silent)]
    import study_report
    out = Path(a.out).resolve() if a.out else PLACE / "report"
    out.mkdir(parents=True, exist_ok=True)
    file = study_report.finish(o, out, "report")
    print("\n" + (out / "report.md").read_text(encoding="utf-8") if todo else "Nothing newer than the tested versions.")
    print("Report: %s" % file)
    for b in bad:                                                        # the words that `fleet nightly` shows in the morning
        print(b)
    print("%d passed" % good)
    if bad:
        sys.exit(1)
