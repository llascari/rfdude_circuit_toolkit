"""What is done in one way on Linux and in another on Windows."""
import contextlib
import os
import shutil
import signal
import subprocess
import sys

WINDOWS = os.name == "nt"


def lock(file):
    """Hold an open file until it is closed. False if another program holds it."""
    try:
        if WINDOWS:
            import msvcrt
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def end(process, now=True):
    """Stop a program and all that it started. It was started with start_new_session=True. now: it cannot refuse; Windows has no other way."""
    if WINDOWS:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
        return
    with contextlib.suppress(ProcessLookupError, PermissionError):                # macOS: not permitted, for a program that has just ended by itself
        os.killpg(process.pid, signal.SIGKILL if now else signal.SIGTERM)


def relative(path, base="."):
    """A path from `base`. On Windows there is none to another drive: then the whole path."""
    try:
        return os.path.relpath(path, base)
    except ValueError:
        return os.path.abspath(path)


def show(file):
    """Open a file as a double click does. False if there is no screen."""
    if WINDOWS:
        os.startfile(file)
        return True
    if sys.platform == "darwin":
        return not subprocess.run(["open", str(file)], capture_output=True).returncode
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")) or not shutil.which("xdg-open"):
        return False
    subprocess.Popen(["xdg-open", str(file)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return True
