"""Is there a newer rfsolve? Asked at GitHub at most once a day, in the background, and only told: nothing is installed here.

It sends nothing about the user. Off: RFSOLVE_NO_UPDATE_CHECK=1, or `update_check = false` in ~/.config/rfsolve/settings.toml.
Never asked where nobody looks at a terminal or window: in scripts, tests and on the lab computers. The rules: docs/releases.md.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
NOW = (HERE / "VERSION").read_text(encoding="utf-8").strip()
WHERE = "https://api.github.com/repos/llascari/rfdude_circuit_toolkit/releases/latest"
NOTES = "https://github.com/llascari/rfdude_circuit_toolkit/releases"
DAY, PATIENCE = 86400, 2                                                    # seconds
FIRST = "rfsolve asks GitHub once a day if there is a new version. It sends nothing about you or your files. To switch it off: RFSOLVE_NO_UPDATE_CHECK=1, or `rfsolve update --off`."


def _place(variable, usual, name):
    return Path(os.environ.get(variable) or Path.home() / usual) / "rfsolve" / name


def settings():
    return _place("XDG_CONFIG_HOME", ".config", "settings.toml")


def memory():
    return _place("XDG_CACHE_HOME", ".cache", "update.json")


def remembered():
    try:
        d = json.loads(memory().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def remember(**new):
    try:
        f = memory()
        f.parent.mkdir(parents=True, exist_ok=True)
        t = f.with_name("update-%d.new" % os.getpid())
        t.write_text(json.dumps({**remembered(), **new}), encoding="utf-8")
        t.replace(f)
        return True
    except OSError:
        return False


def allowed():
    if os.environ.get("RFSOLVE_NO_UPDATE_CHECK") or os.environ.get("CI"):
        return False
    import tomllib
    try:
        return tomllib.loads(settings().read_text(encoding="utf-8")).get("update_check", True) is not False
    except FileNotFoundError:
        return True
    except (OSError, ValueError):                                           # somebody typed something in there: rather not
        return False


def numbers(v):
    """To compare: 1.4.2 is after 1.4.2.dev0, which is what a copy from Git calls itself between two releases."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(\.dev\d+)?", str(v))
    return (*(int(x) for x in m.groups()[:3]), 0 if m[4] else 1) if m else None


def newer():
    """The newest version as far as it is known, if it is newer than this one."""
    v = remembered().get("newest")
    return v if numbers(v) and numbers(v) > numbers(NOW) else None


def ask():
    """Ask now. The answer is only remembered; no network, no release or an odd answer changes nothing."""
    remember(asked=time.time())
    try:
        with urllib.request.urlopen(urllib.request.Request(WHERE, headers={"User-Agent": "version-check"}), timeout=PATIENCE) as r:
            v = json.loads(r.read(1 << 20))["tag_name"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        if isinstance(e, urllib.error.HTTPError):
            e.close()
        return False
    return bool(numbers(v)) and numbers(v)[3] == 1 and remember(newest=str(v).lstrip("v"))


def look():
    """What to tell the user now, or None. Starts to ask in the background if the last time was more than a day ago."""
    if not allowed():
        return None
    was = remembered()
    if not was.get("told"):                                                 # said first, asked from the next time on
        return FIRST if remember(told=True) else None
    asked = was.get("asked")
    if not isinstance(asked, (int, float)) or not 0 <= time.time() - asked < DAY:
        try:
            subprocess.Popen([sys.executable, str(HERE / "update.py")], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            pass
    v = newer()
    return "rfsolve %s is out, this is %s. What is new and how to get it: rfsolve update" % (v, NOW) if v else None


def after_command():
    """One line after a command, only for somebody at a terminal."""
    try:
        if sys.stdout.isatty() and sys.stderr.isatty() and (text := look()):
            print(text, file=sys.stderr)
    except Exception:                                                       # never in the way of the work itself
        pass


def in_window(w):
    """The same in the status line of a window, unless it says something already."""
    def tell():
        try:
            if not w.process and not w.status.cget("text") and (text := look()):
                w.say(text)
        except Exception:
            pass
    w.root.after(1500, tell)


def run(a):
    if a.off or a.on:
        f = settings()
        old = f.read_text(encoding="utf-8") if f.exists() else ""
        line = "update_check = %s" % ("false" if a.off else "true")
        new, n = re.subn(r"(?m)^\s*update_check\s*=.*$", line, old, count=1)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(new if n else line + "\n" + old, encoding="utf-8")
        print("%s now has: %s" % (f, line))
        return
    from versions import ourselves
    print("This is %s." % ourselves())
    if not ask():
        raise SystemExit("No answer about newer versions: no network, or nothing is published yet. See %s" % NOTES)
    v = newer()
    if not v:
        print("There is no newer one.")
        return
    top = HERE.parents[1]
    print("Newest: %s. What is new: %s/tag/v%s\nTo get it: %s" % (v, NOTES, v, "git -C %s pull, then %s" % (top, HERE.parent / "install.sh") if (top / ".git").exists() else "as you installed it, with uv, pipx or pip: https://github.com/llascari/rfdude_circuit_toolkit/blob/main/docs/install.md"))


if __name__ == "__main__":
    ask()
