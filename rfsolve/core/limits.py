"""Run one solver on this computer with a limit of memory and of time. A solver that takes all memory brings the whole desktop down: Linux then stops any program that it likes.

On Linux with systemd the solver and all that it starts get a group of their own (systemd-run --scope), and only that group is stopped. Elsewhere there is no limit of memory.
"""
import functools
import os
import re
import shutil
import subprocess
import sys
import time

SHARE = 0.8             # of the memory that is free now
STOPPED = 130            # the code of a run that somebody stopped
UNITS = {"M": 1 << 20, "G": 1 << 30}


def size(text):
    """Bytes of "16G" or "500M"."""
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([MG])B?", str(text).strip(), re.I)
    if not m:
        raise SystemExit("--memory %s: write for example 16G or 500M" % text)
    return int(float(m[1]) * UNITS[m[2].upper()])


def free():
    """Bytes that programs can still take, or None where that is not known."""
    try:
        with open("/proc/meminfo") as f:
            return int(re.search(r"MemAvailable:\s*(\d+)", f.read())[1]) * 1024
    except (OSError, TypeError):
        return None


@functools.cache
def groups():
    """Can a group with a limit be made here?"""
    if not sys.platform.startswith("linux") or not shutil.which("systemd-run"):
        return False
    try:
        return subprocess.run(["systemd-run", "--user", "--scope", "-q", "--collect", "-p", "MemoryMax=1G", "true"], capture_output=True, stdin=subprocess.DEVNULL, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def job(groups_of_this=None):
    """The unit of `fleet` that this runs in, or None. A group of its own is not in that unit, and went on for hours after the job was stopped."""
    try:
        with open(groups_of_this or "/proc/self/cgroup") as f:
            m = re.search(r"/(fleet-[^/\s]+\.service)", f.read())
        return m and m[1]
    except OSError:
        return None


def _followed(whole, env, cwd, seconds, log, stop, kill):
    """subprocess.run, with all output in the file `log` as it comes. stop: asked again and again; true ends it."""
    import threading
    until = time.monotonic() + seconds if seconds else None
    with open(log, "w", encoding="utf-8") as f:
        p = subprocess.Popen(whole, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", env=dict(env, PYTHONUNBUFFERED="1"), cwd=cwd)
        said = {"stdout": [], "stderr": []}

        def read(name):
            for line in getattr(p, name):
                said[name].append(line)
                f.write(line)
                f.flush()
        readers = [threading.Thread(target=read, args=(n,), daemon=True) for n in said]
        for t in readers:
            t.start()
        why = None
        try:
            while p.poll() is None:
                why = "stop" if stop and stop() else "time" if until and time.monotonic() > until else None
                if why:
                    break
                try:
                    p.wait(0.3)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            if p.poll() is None:
                kill()
                p.kill()
        p.wait()
        for t in readers:
            t.join(10)
        for n, t in zip(said, readers):
            if not t.is_alive():
                getattr(p, n).close()
    if why == "time":
        raise subprocess.TimeoutExpired(whole, seconds)
    return subprocess.CompletedProcess(whole, STOPPED if why else p.returncode, "".join(said["stdout"]), "stopped by you" if why else "".join(said["stderr"]))


def run(cmd, memory=None, minutes=None, threads=None, cwd=None, log=None, stop=None):
    """Like subprocess.run with the output as text. At a limit the last line of stderr says which one. log: a file that gets the output while it runs. stop: a question; true stops the solver, and the code is STOPPED."""
    room = size(memory) if memory else int(SHARE * (free() or 0))
    env = dict(os.environ, **({"OMP_NUM_THREADS": str(threads)} if threads else {}))
    unit = "rfsolve-%d-%d.scope" % (os.getpid(), time.time_ns() // 1000) if room and groups() else None
    if memory and not unit:
        print("NOTE: --memory has no effect here: it needs Linux with systemd", flush=True)
    whole = ["systemd-run", "--user", "--scope", "-q", "--collect", "--unit", unit, "-p", "MemoryMax=%d" % room, "-p", "MemorySwapMax=0", *(["-p", "BindsTo=" + job(), "-p", "After=" + job()] if job() else []), *cmd] if unit else list(cmd)

    def kill():                                                                 # the solver may have started other programs
        if unit:
            subprocess.run(["systemctl", "--user", "kill", "--signal=KILL", unit], capture_output=True)
    try:
        if log:
            p = _followed(whole, env, cwd, minutes * 60 if minutes else None, log, stop, kill)
            if p.returncode == STOPPED:
                return p
        else:
            p = subprocess.run(whole, capture_output=True, text=True, env=env, cwd=cwd, timeout=minutes * 60 if minutes else None)
    except subprocess.TimeoutExpired:
        kill()
        return subprocess.CompletedProcess(cmd, 124, "", "stopped after %g minutes, the limit that --minutes set. There is no result" % minutes)
    # -15: Linux stopped a program that the solver had started, and systemd then ended the rest of the group
    killed = p.returncode in (-9, -15, 137, 143) or p.returncode and re.search(r"code -9|exit(?:ed)? 137|\bKilled\b|out of memory|MemoryError|bad_alloc", p.stderr)
    if killed and unit:
        p.stderr = p.stderr.rstrip() + "\nprobably out of memory: it may take %.3g GB here%s. --memory changes that; a narrower band, --quality fast or another solver need less" % (room / 2 ** 30, "" if memory else ", 80 % of what was free")
    return p
