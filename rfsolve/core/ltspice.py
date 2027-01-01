"""LTspice itself, without a window: on Linux with Wine, in a virtual display and a Wine folder of its own, so that nobody's settings change.

The program is looked for where its installer puts it under Wine; the variable LTSPICE names another place. Its own question, whether it may send data about
its use, is answered with no for this folder.
"""
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

try:
    import numpy as np                                                      # only for results
except ImportError:
    np = None

HOME = Path.home()
PLACES = ("ADI/LTspice/LTspice.exe", "LTC/LTspiceXVII/XVIIx64.exe")
SETTINGS = b"[Options]\r\nCaptureAnalytics=false\r\n"
NO_WINDOW = b"nodrv_CreateWindow"                                           # what Wine says when it cannot open a window
LIMIT = 60                                                                  # seconds
ROOM = Path(os.environ.get("XDG_CACHE_HOME", HOME / ".cache")) / "rfsolve" / "ltspice-wine"


def program():
    """Its file, or None if it or what it needs is not here."""
    if not all(map(shutil.which, ("wine", "xvfb-run", "wineboot"))):
        return None
    named = os.environ.get("LTSPICE")
    base = Path(os.environ.get("WINEPREFIX", HOME / ".wine")) / "drive_c" / "Program Files"
    return next((p for p in ([Path(named)] if named else [base / x for x in PLACES]) if p.exists()), None)


def settings():
    """Its answer about usage data. It writes its settings anew at every run; two at a time lose the answer, and it asks again and waits. So they are read-only."""
    for users in (ROOM / "drive_c" / "users").iterdir():
        f = users / "AppData" / "Roaming" / "LTspice.ini"
        if users.name != "Public" and not (f.exists() and f.read_bytes() == SETTINGS):
            f.parent.mkdir(parents=True, exist_ok=True)
            f.unlink(missing_ok=True)
            f.write_bytes(SETTINGS)
            f.chmod(0o444)


def run(folder, *switches, minutes=1):
    """Run it in a folder. False if it is not here; subprocess.TimeoutExpired if it does not end."""
    exe = program()
    if not exe:
        return False
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    env.update(WINEPREFIX=str(ROOM), WINEDEBUG="-all,err+winediag", WINEDLLOVERRIDES="mscoree,mshtml=;winemenubuilder.exe=d")

    def start(*a, t):
        # All runs share one desktop process of Wine. If it belongs to the screen of a run that has just ended, LTspice gets no window, writes nothing and still ends well: then once more
        for wait in (0.5, 2, 0):
            with tempfile.TemporaryFile() as said:
                p = subprocess.Popen(["xvfb-run", "-a", *a], cwd=folder, env=env, stdout=said, stderr=said, start_new_session=True)
                try:
                    p.wait(t)
                except subprocess.TimeoutExpired:
                    os.killpg(p.pid, signal.SIGKILL)                        # with what it started
                    p.wait()
                    raise
                said.seek(0)
                if NO_WINDOW not in said.read():
                    return
            time.sleep(wait)

    import fcntl                                                            # not on Windows, where Wine is not needed
    ROOM.mkdir(parents=True, exist_ok=True)
    with open(ROOM / "rfsolve.lock", "w", encoding="utf-8") as lock:                          # many conversions at once: one of them makes the folder
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not (ROOM / "ready").exists():
            start("wineboot", "-i", t=180)
            settings()
            first = ROOM / "drive_c" / "first" / "first.cir"                # not in ROOM itself: LTspice XVII says that Wine's own folder "no longer exists", and waits behind its window
            first.parent.mkdir(exist_ok=True)
            first.write_text("* first run: LTspice unpacks its library\nR1 a 0 1\nV1 a 0 1\n.op\n.end\n", encoding="utf-8")
            start("wine", str(exe), "-b", "Z:" + str(first).replace("/", "\\"), t=180)
            (ROOM / "ready").touch()
        settings()
    start("wine", str(exe), *switches, t=LIMIT * minutes)
    return True


def text(file):
    """A text of LTspice, in the encoding that it chose."""
    b = Path(file).read_bytes()
    for code in ("utf-16",) if b[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8", "cp1252"):
        try:
            return b.decode(code)
        except UnicodeDecodeError:
            continue
    return b.decode("latin-1")


def results(file):
    """({name in lower case: column}, array of the points) of a .raw file."""
    b = Path(file).read_bytes()
    mark = "Binary:\n".encode("utf-16le")
    i = b.index(mark) + len(mark)
    head = b[:i].decode("utf-16le")
    n, m = (int(re.search(r"No\. %s:\s*(\d+)" % k, head)[1]) for k in ("Variables", "Points"))
    names = [x.split("\t")[2].lower() for x in head.split("Variables:\n")[1].splitlines()[:n]]
    if "complex" in re.search(r"Flags:(.*)", head)[1]:
        d = np.frombuffer(b, complex, n * m, i).reshape(m, n)
    else:                                                                   # the first column is double, the others are float
        d = np.frombuffer(b, np.dtype([("x", "<f8"), ("y", "<f4", (n - 1,))]), m, i)
        d = np.column_stack([d["x"], d["y"]])
    return {k: i for i, k in enumerate(names)}, d


def netlist(sheet):
    """The netlist that LTspice makes of a schematic, or None if LTspice is not here. "" if it could not read it."""
    if not run(sheet.parent, "-netlist", sheet.name):
        return None
    out = sheet.with_suffix(".net")
    return text(out) if out.exists() else ""


def sparameters(sheet):
    """{"f": Hz, "s": array} of a schematic of ours: every port is driven in turn. None if LTspice is not here, or gives no result."""
    net = netlist(sheet)
    if not net:
        return None
    ports = {int(m[1]): (m[2], float(m[3])) for m in re.finditer(r"^Vport(\d+) (\S+) 0 .*Rser=(\S+)", net, re.M)}
    deck = sheet.with_name(sheet.stem + "_all_ports.cir")
    deck.write_text(net.replace(".backanno", ".step param drive 1 %d 1" % len(ports) if len(ports) > 1 else ""), encoding="utf-8")
    run(sheet.parent, "-b", deck.name)
    raw = deck.with_suffix(".raw")
    if not raw.exists() or not raw.stat().st_size:                          # empty: it stopped, the log says why
        return None
    names, d = results(raw)
    d = d.reshape(len(ports), -1, len(names))
    s = np.array([[(d[j][:, names["v(%s)" % ports[i + 1][0].lower()]] - (i == j)) * np.sqrt(ports[j + 1][1] / ports[i + 1][1]) for j in range(len(ports))] for i in range(len(ports))])
    return dict(f=d[0, :, 0].real, s=s.transpose(2, 0, 1))
