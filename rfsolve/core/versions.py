"""Which version of each program is here, which one was tested last (the numbers in install.sh), and which one is the newest.

`of` is written into every result by the computer that solved it. `rfsolve versions` shows the table; it changes nothing.
"""
import json
import os
import re
import subprocess
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("RFSOLVE_HOME", "~/.local/share/rfsolve")).expanduser()
HERTZON = Path(os.environ.get("HERTZON_HOME", "~/.local/share/hertzon")).expanduser()
UNKNOWN = "not known"


def said(*args, find=r"\d[\w.+-]*", env=()):
    """The version in what a program prints. No window: circuitRF and Qucs-S have one."""
    clean = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY", "PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV")}
    try:
        p = subprocess.run([str(a) for a in args], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL,
                           env={**clean, "QT_QPA_PLATFORM": "offscreen", **dict(env)})
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(find, p.stdout) if not p.returncode else None
    return m[0] if m else None


def package(environment, name):
    """Version of a Python package in an environment, with its commit if it came from Git. Read from its files."""
    for d in sorted(environment.glob("lib/python3*/site-packages/%s-*.dist-info" % name)):
        v = d.name[len(name) + 1:-len(".dist-info")]
        url = d / "direct_url.json"
        commit = json.loads(url.read_text()).get("vcs_info", {}).get("commit_id") if url.exists() else None
        return "%s (%s)" % (v, commit[:7]) if commit else v
    return None


def rfsim():
    f = HOME / "rfsim" / ".version"
    return f.read_text().strip() if f.exists() else None


def openems():
    return said("~/.local/bin/openems-python".replace("~", str(Path.home())), "-c", "import importlib.metadata as m; print(m.version('openEMS'))")


def sonnet():
    import sonnet_run
    em = sonnet_run.program()
    return said(em, "-version", find=r"\d+\.\d+[\w.]*") if em else None


INSTALLED = {
    "circuitRF": lambda: said(os.environ.get("CIRCUITRF", str(Path.home() / ".local/bin/circuitrf")), "--version"),
    "Hertzon": lambda: package(HERTZON / ".venv", "hertzon"),
    "EMerge": lambda: package(HOME / "emerge", "emerge"),
    "EMerge in Hertzon": lambda: package(HERTZON / ".venv", "emerge"),
    "mom25d": lambda: package(HOME / "main", "mom25d"),
    "Fieldforge": lambda: package(HOME / "main", "fieldforge"),
    "RFsim": rfsim,
    "Qucs-RFlayout": lambda: said(HOME / "rflayout/bin/qucsrflayout", "--version", find=r"\d+\.\d+[\w.]*"),
    "openEMS": openems,
    "Sonnet": sonnet,
    "KiCad": lambda: said("kicad-cli", "version"),
    "Qucs-S": lambda: said("qucs-s", "--version", find=r"\d+\.\d+[\w.]*"),
    "Qucsator": lambda: said("qucsator_rf", "--version", find=r"\d+\.\d+[\w.]*"),
}
# what makes the result of each solver
MADE_BY = {"openems": ("openEMS", "RFsim"), "emerge": ("EMerge", "RFsim"), "mom25d": ("mom25d",), "fieldforge": ("Fieldforge",), "circuitrf": ("circuitRF",),
           "hertzon": ("Hertzon",), "hertzon-fem": ("Hertzon", "EMerge in Hertzon"), "sonnet": ("Sonnet",), "qucs": ("Qucs-S", "Qucsator")}


def of(solver):
    """For example 'openEMS 0.0.36, RFsim 5143601': the programs of this computer that make a result."""
    return ", ".join("%s %s" % (n, INSTALLED[n]() or UNKNOWN) for n in MADE_BY[solver])


def _installed_from(core=HERE):
    """The commit that `uv tool install git+...` or pip took, or "". Read beside the package, because the environment of the solvers may run it."""
    try:
        for f in core.parents[1].glob("rfsolve-*.dist-info/direct_url.json"):
            return json.loads(f.read_text(encoding="utf-8")).get("vcs_info", {}).get("commit_id", "")
    except (ValueError, OSError):
        pass
    return ""


def ourselves():
    """The version of this program, with its commit if it is in its repository or was installed from there, which it is not on a lab computer."""
    from update import NOW
    git = lambda *a: subprocess.run(["git", "-C", str(HERE), *a], capture_output=True, text=True)
    try:
        top = git("rev-parse", "--short", "HEAD").stdout.strip() if (HERE.parents[1] / ".git").exists() else ""
    except OSError:                                                         # no git here
        top = ""
    if not top:
        commit = _installed_from()
        return "rfsolve " + NOW + (" (%s)" % commit[:7] if commit else "")
    return "rfsolve %s (%s)%s" % (NOW, top, " and changes that were not committed" if git("status", "--porcelain", "-uno", "--", str(HERE.parent)).stdout.strip() else "")


# ---- the table

FIXED = {"circuitRF": "CRF", "Hertzon": "HERTZON", "EMerge": "EMERGE", "mom25d": "MOM25D", "Fieldforge": "FIELDFORGE", "RFsim": "RFSIM", "Qucs-RFlayout": "RFLAYOUT"}
RELEASES = {"circuitRF": "potatobeanradio/circuitRF", "Hertzon": "c8501024/Hertzon"}
COMMITS = {"mom25d": "erdarnel/mom25d", "Fieldforge": "0xSufi/fieldforge", "RFsim": "NBalciunas/kicad-rfsim", "Qucs-RFlayout": "thomaslepoix/Qucs-RFlayout"}
TAGGED = ("mom25d",)                                                         # those that mark a release with a tag


def fixed():
    text = (HERE.parent / "install.sh").read_text()
    return {n: m[1] for n, k in FIXED.items() for m in [re.search(r"(?m)(?:^|\s)%s=([\w.]+)" % k, text)] if m}


def whole(name):
    """The whole number of the tested commit."""
    m = re.search(r"(?m)(?:^|\s)%s_ALL=(\w+)" % FIXED[name], (HERE.parent / "install.sh").read_text())
    return m[1] if m else None


def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "version-check"}), timeout=20) as r:
        return json.load(r)


def newest(name, ours):
    """(newest version, its date, what is between ours and that one)."""
    if name in RELEASES:
        r = fetch("https://api.github.com/repos/%s/releases/latest" % RELEASES[name])
        v, day = r["tag_name"].lstrip("v"), r["published_at"][:10]
    elif name == "EMerge":
        r = fetch("https://pypi.org/pypi/emerge/json")
        v, day = r["info"]["version"], r["urls"][0]["upload_time"][:10]
    elif name in COMMITS:                                                   # by date, not by history: authors rewrite it
        commit = lambda which: fetch("https://api.github.com/repos/%s/commits/%s" % (COMMITS[name], which))
        tags = fetch("https://api.github.com/repos/%s/tags" % COMMITS[name]) if name in TAGGED else []
        last, mine = commit(tags[0]["commit"]["sha"] if tags else "HEAD"), commit(whole(name) or ours)
        day = lambda c: c["commit"]["committer"]["date"]
        return last["sha"][:7], day(last)[:10], ("newer: " + tags[0]["name"] if tags else "newer commit") if day(last) > day(mine) and last["sha"] != mine["sha"] else ""
    else:
        return None
    if v == ours:
        return v, day, ""
    a, b = ours.split("."), v.split(".")
    return v, day, "NEW MAIN VERSION" if a[0] != b[0] else "newer version" if [int(x) for x in b if x.isdigit()] > [int(x) for x in a if x.isdigit()] else ""


def same(want, have):
    """Is the tested version, a number or a commit, the one that is here?"""
    return want in (have, have.split(" ")[0]) or "(%s)" % want in have


def run(a):
    want = fixed()

    def row(name):
        have = INSTALLED[name]()
        try:
            new = None if a.offline or name not in want else newest(name, want[name])
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            new = ("no answer", "", "")
        note = [new[2]] if new and new[2] else []
        # Qucs-RFlayout tells a number, not its commit
        if have and name in want and name != "Qucs-RFlayout" and not same(want[name], have):
            note.insert(0, "not the tested version")
        return name, want.get(name, "-"), have or "not installed", " ".join(new[:2]) if new else "-", "; ".join(note)
    with ThreadPoolExecutor(6) as pool:
        rows = list(pool.map(row, INSTALLED))
    print("%-19s%-12s%-34s%-24s%s" % ("", "tested", "here", "newest", ""))
    for r in rows:
        print(("%-19s%-12s%-34s%-24s%s" % r).rstrip())
    print("\nTested: compared last, and what a new installation gets. Another version is no fault: every result names the one that made it. A dash: not looked up, but also in the results.\nTo try the newest: rfsolve trial")
