"""Solve the cases of a study or sweep with the Sonnet of this computer, by its own command `em` and with the licence of whoever asks for it. Only on request: --solve, a yes at the question, or the button.

One case after the other. The run tells about itself as every other one (live.py), so `rf-browse` follows it and can stop it.
"""
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import limits
from live import Run


def program():
    """The em of Sonnet, or None. Another program can have that short name too: Sonnet's stands beside `sonnet`."""
    for f in (shutil.which("em"), os.path.join(os.environ.get("SONNET_DIR") or "-", "bin", "em" + ".exe" * (os.name == "nt"))):
        if f and os.access(f, os.X_OK) and any((Path(d) / ("sonnet" + e)).exists() for d in (Path(f).parent, Path(f).resolve().parent) for e in ("", ".exe")):
            return f


def wanted(a, n, later=0):
    """Shall Sonnet solve these n cases now? later: a search can need so many more, and does not ask again."""
    if getattr(a, "solve", False):
        if not program():
            raise SystemExit("--solve: no Sonnet on this computer. Its command em must be in the PATH, or SONNET_DIR must name its folder. The projects are written; solve them where Sonnet is.")
        return True
    if getattr(a, "browse", False) or not program() or not (sys.stdin and sys.stdin.isatty() and sys.stdout.isatty()):
        return False
    return input("Solve %d case%s now with the Sonnet of this computer, and your licence?%s [Y/n] " % (n, "s" * (n > 1), " The search can need up to %d more." % later if later else "")).strip().lower() in ("", "y", "yes")


def result(file, alone):
    """What Sonnet saved beside a project, if it is not older than it. alone: the project has a folder of its own."""
    found = [f for f in file.parent.glob(("*" if alone else file.stem) + ".s*p") if re.fullmatch(r"\.s\d+p", f.suffix) and f.stat().st_mtime_ns >= file.stat().st_mtime_ns]
    return found[0] if found else None


def clean(em, file):
    """Sonnet's own command takes away what em saved inside sondata/ for an earlier state of this project. Without it em refuses: "Project must be cleaned". The .sNp beside the project stays."""
    tool = Path(em).with_name("soncmd" + Path(em).suffix)
    if (file.parent / "sondata" / file.stem).exists() and tool.exists():
        subprocess.run([str(tool), "-clean", file.name], cwd=file.parent, stdin=subprocess.DEVNULL, capture_output=True, timeout=120)


def misread(log):
    """Why a result does not count although em ended well, or None: it warns about a component that it did not understand, and solves the board with something else there."""
    said = re.search(r"^\s*Line \d+:.*(?:Component|Width attribute).*", log.read_text(errors="replace"), re.M) if log.exists() else None
    return "Sonnet did not understand a component of the project, and solved something else: " + " ".join(said[0].split())[:200] if said else None


def solve(jobs, alone, out, s, todo, there, a, tell):
    """jobs: {case: project}. Returns ({case: its Touchstone file}, {case: why there is none})."""
    import study
    em, files, failed, took = program(), {}, {}, {}
    run = Run(out, s, todo, {}, there, False)
    try:
        if getattr(a, "browse", False):
            import browse
            browse.beside(out)
        for i, (case, file) in enumerate(jobs.items(), 1):
            t = time.time()
            stop = lambda: SystemExit(study.stopped(len(there) + len(files), len(todo)))
            if run.wanted():
                raise stop()
            run.write(now=case, since=t, failed=failed, took=took)
            clean(em, file)
            p = limits.run([em, "-v", file.name], *(getattr(a, k, None) for k in ("memory", "minutes")), cwd=file.parent, log=file.with_name(file.stem + ".em.txt"), stop=lambda: run.wanted() == "now")
            if p.returncode == limits.STOPPED:
                raise stop()
            got = result(file, alone)
            if p.returncode:
                failed[case] = ((p.stderr.strip() or p.stdout.strip()).splitlines() or ["em ended with status %d" % p.returncode])[-1][:300]
            elif why := misread(file.with_name(file.stem + ".em.txt")):
                failed[case] = why
                got and got.unlink()
            elif not got:
                failed[case] = "em ended well, but saved no Touchstone file beside the project"
            else:
                files[case], took[case] = got, time.time() - t
            run.write(now=None, since=None, failed=failed, took=took)
            tell("  %d/%d  %-24s %s" % (i, len(jobs), case, "FAILED: " + failed[case] if case in failed else "%.0f s" % took[case]))
            if case == "nominal" and case in failed:
                raise SystemExit("The nominal case failed, so the others were not solved: %s" % failed[case])
    except BaseException as e:
        run.end("stopped" if run.wanted() or isinstance(e, KeyboardInterrupt) else "failed")
        raise
    run.end("solved")
    return files, failed


def by_hand(a, out, s, todo):
    """Nobody solves now. The browser shows the cases that wait, with a button for it."""
    from live import waits
    waits(out, s, todo)
    if getattr(a, "browse", False):
        import browse
        browse.beside(out)
