"""What a study or sweep tells about itself while it solves, for `rf-browse`. Everything is in its output folder:

progress.json   the cases, what each one is, which is solved now, how it ended
running.lock    held as long as it solves. The system lets go of it however the program ends, so "is it running?" never depends on a number of a process
stop            written by somebody who wants it to stop: "after" this case, or "now"
"""
import json
import sys
import time
from pathlib import Path

import system

PROGRESS, LOCK, STOP = "progress.json", "running.lock", "stop"


WAITING = "waiting for Sonnet"


def record(s, todo, keys=None, there=(), fleet=False):
    return dict(kind="sweep" if "sweep" in s else "study", argv=sys.argv[1:], cwd=str(Path.cwd()), solver=s["solver"], band=s["band"], started=time.time(), cases=[list(c) for c in todo], keys=keys or {},
                there=list(there), failed={}, now=None, since=None, fleet=fleet, ended=None, when=None)


def _put(out, data):
    t = Path(out) / (PROGRESS + ".new")
    t.write_text(json.dumps(data, default=float), encoding="utf-8")
    t.replace(Path(out) / PROGRESS)


def waits(out, s, todo):
    """The projects are written, and somebody solves them in Sonnet. Nothing runs here, so there is no lock."""
    _put(out, dict(record(s, todo), ended=WAITING, when=time.time()))


class Run:
    """Held by the program that solves."""
    def __init__(self, out, s, todo, keys, there, fleet):
        self.out = Path(out)
        self.lock = open(self.out / LOCK, "w")
        if not system.lock(self.lock):
            self.lock.close()
            raise SystemExit("Another run is working in %s. Look at it with: rf-browse %s" % (self.out, self.out))
        (self.out / STOP).unlink(missing_ok=True)
        self.data = record(s, todo, keys, there, fleet)
        self.write()

    def write(self, **new):
        self.data.update(new)
        _put(self.out, self.data)

    def wanted(self):
        """"", "after" or "now"."""
        try:
            return (self.out / STOP).read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    def end(self, how):
        if not self.lock.closed:
            self.write(now=None, since=None, ended=how, when=time.time())
            (self.out / STOP).unlink(missing_ok=True)
            self.lock.close()


def read(out):
    try:
        return json.loads((Path(out) / PROGRESS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def running(out):
    f = Path(out) / LOCK
    if not f.exists():
        return False
    try:
        with open(f, "a") as h:
            return not system.lock(h)
    except OSError:
        return True


def was_stopped(out):
    """For a program that was ended from outside and could not say so itself."""
    p = read(out)
    if p and not p["ended"] and not running(out):
        (Path(out) / PROGRESS).write_text(json.dumps(dict(p, now=None, since=None, ended="stopped", when=time.time())), encoding="utf-8")


def stop(out, how):
    (Path(out) / STOP).write_text(how, encoding="utf-8")
