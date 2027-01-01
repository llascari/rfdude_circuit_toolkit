"""Finished results to the shared artifact folder: <store>/<repository>/results/<date>/<circuit>/<results folder>/.

Results are not in Git and the solvers work in local folders. This copies what is worth keeping, once, when a run is done. A kept
folder is never changed: the same results are skipped, other results of the same day get the ending -2, -3, ...
"""
import filecmp
import os
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SUFFIX = (".png", ".md", ".pdf", ".txt", ".json", ".csv", ".hzn", ".kicad_pcb", ".toml", ".net")    # and Touchstone; no logs, no working folders


def store():
    p = os.environ.get("RFSOLVE_ARTIFACTS")
    p = Path(p).expanduser() if p else Path("~/Dropbox/Git_artifacts_storage").expanduser()
    if not p.is_dir():
        raise SystemExit("There is no folder %s. Set RFSOLVE_ARTIFACTS to a folder that all your computers share." % p)
    return p / ROOT.name


def wanted(folder):
    return [f for f in sorted(folder.iterdir()) if f.is_file() and not f.is_symlink() and
            (f.suffix in SUFFIX or f.suffix[:2] == ".s" and f.suffix[-1] == "p" and f.suffix[2:-1].isdigit())]


def same(files, folder):
    old = sorted(f.name for f in folder.iterdir() if f.name != "SOURCE.txt")
    return old == sorted(f.name for f in files) and all(filecmp.cmp(f, folder / f.name, shallow=False) for f in files)


def keep(folder, circuit, base, source):
    """Copy one results folder; returns its place and whether it is new."""
    files = wanted(folder)
    if not files:
        return None, False
    n = 1
    while True:
        to = base / circuit / (folder.name + ("-%d" % n if n > 1 else ""))
        if not to.exists():
            break
        if same(files, to):
            return to, False
        n += 1
    to.mkdir(parents=True)
    for f in files:
        shutil.copy2(f, to / f.name)
    (to / "SOURCE.txt").write_text(source)
    return to, True


def run(a):
    base = store() / "results" / time.strftime("%Y-%m-%d")
    git = lambda *g: subprocess.run(["git", "-C", str(ROOT), *g], capture_output=True, text=True).stdout.strip()
    source = "Commit %s%s\n%s" % (git("rev-parse", "--short", "HEAD") or "unknown", " and changes that were not committed" if git("status", "--porcelain", "-uno") else "",
                                  a.note + "\n" if a.note else "")
    folders = []
    for p in [Path(x).resolve() for x in a.folders] or [ROOT / "circuits"]:
        if not p.is_dir():
            raise SystemExit("%s is not a folder." % p)
        folders += [p] if p.name.endswith("_results") or a.circuit else sorted(q for q in p.rglob("*_results") if q.is_dir())
    if not folders:
        raise SystemExit("No results folder (*_results) found.")
    new = 0
    for f in folders:
        to, added = keep(f, a.circuit or f.parent.name, base, source)
        new += added
        print("  %s %s" % ("kept   " if added else "same   " if to else "empty  ", to.relative_to(base) if to else f))
    print("%d of %d results folders are new in %s" % (new, len(folders), base))
