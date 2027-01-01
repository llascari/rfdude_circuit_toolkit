"""Everything for a computer without the internet, in one folder: for a USB drive, or for a network that lets nothing through.

    python3 offline.py E:/                       rfsolve with its own Python, for a computer like this one. About 0.1 GB
    python3 offline.py /media/usb --solvers      also the solvers, for Linux on a 64-bit PC. About 1.5 GB
    python3 offline.py . --system windows        for another system than this one: linux, windows or macos

There, without the internet and without administrator rights: `bash install.sh`, or a double click on install.cmd on Windows.

This file needs only Python 3.9 or newer and the internet, so it can be downloaded and used alone. Each program comes from its own authors, in the version that was tested
(rfsolve/install.sh names them), and has a licence of its own: read them before you give the folder to others.
"""
import argparse
import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

REPOSITORY = "https://github.com/llascari/rfdude_circuit_toolkit"
PYTHON, BUILD = "3.13.18", "20261215"                        # https://github.com/astral-sh/python-build-standalone: a Python that runs from any folder
SYSTEMS = {  # name: (the Python, its sha256, what uv calls it, the kinds of wheel that run there)
    "linux": ("x86_64-unknown-linux-gnu", "ff74eb4cbfedf13968cb04545b4626bbcd1c05bf976f7dbaa625cb5143ef44b7", "x86_64-manylinux_2_28", ["manylinux_2_%d_x86_64" % n for n in range(28, 4, -1)] + ["manylinux2014_x86_64", "linux_x86_64"]),
    "windows": ("x86_64-pc-windows-msvc", "8eeb270d51cc9cd544cb6c314719f170b251859b61016ec7915494d016ef5932", "x86_64-pc-windows-msvc", ["win_amd64"]),
    "macos": ("aarch64-apple-darwin", "d48c41b0e03bb060c3a87e18b00e4b1947671fb0286fa6c9066e1637f40c82c8", "aarch64-apple-darwin", ["macosx_%d_0_%s" % (n, k) for n in range(14, 10, -1) for k in ("arm64", "universal2")] + ["macosx_10_%d_universal2" % n for n in range(16, 8, -1)]),
}
NAMES = {"linux": "linux-x86_64", "windows": "windows-x86_64", "macos": "macos-arm64"}

INSTALL_SH = r'''#!/bin/bash
# Install rfsolve from this folder: no internet, no administrator rights. Safe to repeat.   bash install.sh
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
[ "$(uname -s)-$(uname -m)" = "@SYSTEM@" ] || { echo "This package is for @SYSTEM@, and this computer is $(uname -s)-$(uname -m)." >&2; exit 1; }
home="${RFSOLVE_HOME:-$HOME/.local/share/rfsolve}"
if [ "$(cat "$home/python-@PYTHON@/.complete" 2>/dev/null || true)" != yes ]; then
  echo "== Python @PYTHON@, only for rfsolve"
  rm -rf "$home/python-@PYTHON@.new" "$home/python-@PYTHON@"; mkdir -p "$home/python-@PYTHON@.new"
  tar -xzf "$here/files/@ARCHIVE@" -C "$home/python-@PYTHON@.new" --strip-components 1
  echo yes > "$home/python-@PYTHON@.new/.complete"; mv "$home/python-@PYTHON@.new" "$home/python-@PYTHON@"
fi
exec env -u PYTHONPATH -u PYTHONHOME "$home/python-@PYTHON@/bin/python3" -I "$here/install.py"
'''
INSTALL_CMD = r'''@echo off
rem Install rfsolve from this folder: no internet, no administrator rights. Safe to repeat.
setlocal
set "HERE=%~dp0"
if not defined RFSOLVE_HOME set "RFSOLVE_HOME=%USERPROFILE%\.local\share\rfsolve"
set "PY=%RFSOLVE_HOME%\python-@PYTHON@"
if exist "%PY%\complete.txt" goto ready
echo == Python @PYTHON@, only for rfsolve
if exist "%PY%" rmdir /s /q "%PY%"
mkdir "%PY%" || goto failed
"%SystemRoot%\System32\tar.exe" -xzf "%HERE%files\@ARCHIVE@" -C "%PY%" --strip-components 1 || goto failed
echo yes> "%PY%\complete.txt"
:ready
"%PY%\python.exe" -I "%HERE%install.py" || goto failed
if not defined RFSOLVE_NO_PAUSE pause
exit /b 0
:failed
echo It did not work. The lines above say why.
if not defined RFSOLVE_NO_PAUSE pause
exit /b 1
'''
INSTALL_PY = r'''"""Started by install.sh or install.cmd, with the Python of this package."""
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

here, nt = Path(__file__).resolve().parent, os.name == "nt"
home = Path(os.environ.get("RFSOLVE_HOME") or Path.home() / ".local/share/rfsolve")
app, bin_ = home / "app", Path.home() / ".local/bin"
scripts = app / ("Scripts" if nt else "bin")
print("== Is everything here as it was downloaded?", flush=True)
for line in (here / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
    want, name = line.split("  ", 1)
    h = hashlib.sha256()
    try:
        with open(here / name, "rb") as f:
            while part := f.read(1 << 20):
                h.update(part)
    except OSError:
        pass
    if h.hexdigest() != want:
        raise SystemExit("%s is damaged or missing. Copy the folder again." % name)
print("== rfsolve", flush=True)
env = {k: v for k, v in os.environ.items() if not k.startswith(("PIP_", "PYTHON", "VIRTUAL_ENV"))}
subprocess.run([sys.executable, "-m", "venv", "--clear", str(app)], check=True, env=env)
subprocess.run([str(scripts / ("python.exe" if nt else "python")), "-m", "pip", "install", "-q", "--disable-pip-version-check", "--no-index", "--find-links", str(here / "python"), "rfsolve"], check=True, env=env)
bin_.mkdir(parents=True, exist_ok=True)
for f in sorted(scripts.glob("rf*")):
    if not (f.stem == "rfsolve" or f.stem.startswith("rf-")):
        continue
    to = bin_ / f.name
    ours = to.is_symlink() and Path(os.readlink(to)).parent == scripts or nt and to.exists() and str(app).encode() in to.read_bytes()
    if os.path.lexists(to) and not ours:
        print("NOTE: %s is another program and stays. This one is %s" % (to, f))
        continue
    to.unlink(missing_ok=True)
    shutil.copy(f, to) if nt else to.symlink_to(f)
if sys.platform == "linux":
    script = next(app.glob("lib/python*/site-packages/rfsolve/install.sh"))
    run = lambda *w: subprocess.run(["bash", str(script), *w], env=dict(env, RFSOLVE_HOME=str(home), RFSOLVE_MIRROR=str(here), RFSOLVE_PYTHON=sys.executable, RFSOLVE_COMMAND=str(scripts / "rfsolve")), stdin=subprocess.DEVNULL).returncode
    run("--menu")
    if (here / "SOLVERS.txt").exists():
        run()                                                   # says itself what is missing
    else:
        run("--kicad")
    other = sorted(f.name for f in (here / "files").glob("Hertzon-*"))
    if other:
        print("Hertzon is a program of its own, with a window. To install it, unpack files/%s and run its install.sh" % other[0])
print("== Done. " + ("Open a terminal and try: rfsolve formats" if str(bin_) in os.environ.get("PATH", "").split(os.pathsep) else "%s is not in the PATH of this computer yet, so type the whole name: %s" % (bin_, bin_ / "rf-start")))
'''
README = """rfsolve %(version)s for a computer without the internet, %(system)s%(solvers)s

INSTALL   %(how)s
          No administrator rights. Everything goes to .local/share/rfsolve in your home folder, and the commands to .local/bin.
START     rf-start
REMOVE    delete .local/share/rfsolve, and .local/bin/rfsolve and .local/bin/rf-*

It brings its own Python, which no other program sees. %(more)s
Questions: %(repository)s/blob/main/docs/install.md#without-the-internet
"""
WITH = """SOLVERS: mom25d, Fieldforge, EMerge and circuitRF are installed too. Hertzon lies in files/ and is installed by hand.

Not here, because they belong to the system or are built on it:
  KiCad 10        for KiCad boards. Most solvers need it. https://www.kicad.org/download/
  openEMS         a solver. https://docs.openems.de
  Qucs-RFlayout   a layout from a Qucs-S schematic. It needs Nix
"""


def fetch(url, to, sha=None):
    """A file, unless it is here already. sha: its sha256."""
    good = lambda f: not sha or hashlib.sha256(f.read_bytes()).hexdigest() == sha
    if to.exists() and good(to):
        return to
    print("   " + to.name, flush=True)
    new = to.with_name(to.name + ".new")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "rfsolve-offline"}), timeout=60) as a, open(new, "wb") as b:
        shutil.copyfileobj(a, b)
    if not good(new):
        new.unlink()
        raise SystemExit("%s is not the file that was tested: its checksum is another one." % url)
    os.replace(new, to)
    return to


def python_url(system):
    name = "cpython-%s+%s-%s-install_only_stripped.tar.gz" % (PYTHON, BUILD, SYSTEMS[system][0])
    return name, "https://github.com/astral-sh/python-build-standalone/releases/download/%s/%s" % (BUILD, urllib.parse.quote(name))


def host():
    return {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")


class Tools:
    """uv, which finds the packages for another system than this one, and pip, which fetches them. In a temporary folder; nothing is installed here."""
    def __init__(self, work, files):
        self.work, python = work, sys.executable
        if subprocess.run([python, "-c", "import ensurepip, venv"], capture_output=True).returncode:              # Debian and Ubuntu leave it out
            name, url = python_url(host())
            with tarfile.open(fetch(url, work / name, SYSTEMS[host()][1])) as t:
                t.extractall(work / "own", **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
            python = str(work / "own/python" / ("python.exe" if os.name == "nt" else "bin/python3"))
        subprocess.run([python, "-m", "venv", str(work / "venv")], check=True)
        self.python = str(work / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
        self.pip("install", "-U", "pip", "uv")

    def pip(self, *words):
        if subprocess.run([self.python, "-m", "pip", "-q", "--disable-pip-version-check", *map(str, words)]).returncode:
            raise SystemExit("The packages could not be fetched. The lines above say why. What is here already stays: the same command goes on from there.")

    def packages(self, system, wants, to):
        """The wheels of these packages and of all that they need, for another system."""
        _, _, name, kinds = SYSTEMS[system]
        ask, lock = self.work / "ask.txt", self.work / "lock.txt"
        ask.write_text("\n".join(wants), encoding="utf-8")
        p = subprocess.run([self.python, "-m", "uv", "pip", "compile", "-q", "--no-header", "--no-annotate", "--python-platform", name, "--python-version", PYTHON, "--only-binary", ":all:", "-o", str(lock), str(ask)])
        if p.returncode:
            raise SystemExit("No set of packages fits together for %s." % system)
        pinned = [x for x in lock.read_text(encoding="utf-8").splitlines() if "==" in x]                         # not those that were built here
        lock.write_text("\n".join(pinned), encoding="utf-8")
        self.pip("download", "--no-deps", "--only-binary", ":all:", "--python-version", PYTHON, "--implementation", "cp", *(w for k in kinds for w in ("--platform", k)), "-d", to, "-r", lock)
        return pinned


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("folder", help="where the package goes, for example the USB drive")
    a.add_argument("--solvers", action="store_true", help="also the solvers, for Linux")
    a.add_argument("--system", choices=SYSTEMS, help="of the computer without the internet (default: as this one; with --solvers linux)")
    a.add_argument("--release", metavar="v0.1.0", help="this release of rfsolve (default: the newest; in a copy of the repository: that copy)")
    a.add_argument("--archive", action="store_true", help="also as one file, .tar.gz or .zip")
    a = a.parse_args()
    system = a.system or ("linux" if a.solvers else host())
    if a.solvers and system != "linux":
        raise SystemExit("The solvers are for Linux on a 64-bit PC only. Without --solvers the package is for every system.")
    if not a.system and not a.solvers and platform.machine().lower() not in {"macos": ("arm64",)}.get(system, ("x86_64", "amd64")):
        raise SystemExit("There is no package for a computer like this one (%s). Name the other one: --system" % platform.machine())
    folder = Path(a.folder).expanduser().resolve()
    if not folder.is_dir():
        raise SystemExit("%s is no folder." % folder)
    with tempfile.TemporaryDirectory(prefix="rfsolve-offline-") as t:
        work = Path(t)
        print("== Tools, for this moment only", flush=True)
        tools = Tools(work, None)
        print("== rfsolve", flush=True)
        copy = Path(__file__).resolve().parents[2] if len(Path(__file__).resolve().parents) > 2 else None
        if a.release or not (copy and (copy / "pyproject.toml").exists() and (copy / "rfsolve/core/VERSION").exists()):
            tag = a.release or urllib.request.urlopen(REPOSITORY + "/releases/latest", timeout=60).geturl().rsplit("/", 1)[1]
            if not re.fullmatch(r"v\d+(\.\d+)+", tag):
                raise SystemExit("No release of rfsolve was found. Use --release v0.1.0, or a copy of the repository.")
            source = "%s/archive/refs/tags/%s.zip" % (REPOSITORY, tag)
        else:                                                                                    # a copy: building must not leave anything in the repository
            source = work / "repository"
            shutil.copytree(copy / "rfsolve", source / "rfsolve", ignore=shutil.ignore_patterns("__pycache__", "tests"))
            for f in ("pyproject.toml", "README.md", "LICENSE"):
                shutil.copy(copy / f, source / f)
        tools.pip("wheel", "--no-deps", "-w", work / "built", source)
        wheel = next((work / "built").glob("rfsolve-*.whl"))
        with zipfile.ZipFile(wheel) as z:
            tested = dict(re.findall(r"(?:^|[\s;])([A-Z0-9_]+)=([0-9A-Za-z.]+)", z.read("rfsolve/install.sh").decode()))
        version = wheel.name.split("-")[1]
        name = "rfsolve-%s-offline-%s%s" % (version, NAMES[system], "-with-solvers" if a.solvers else "")
        out = folder / name
        (out / "python").mkdir(parents=True, exist_ok=True), (out / "files").mkdir(exist_ok=True)
        for old in (out / "python").glob("rfsolve-*.whl"):
            old.unlink()
        shutil.copy(wheel, out / "python")
        print("== Python and packages for %s" % system, flush=True)
        archive, url = python_url(system)
        fetch(url, out / "files" / archive, SYSTEMS[system][1])
        pins = tools.packages(system, ["rfsolve @ " + wheel.resolve().as_uri()], out / "python")
        if system == "linux":
            commit = tested["RFSIM_ALL"]
            fetch("https://github.com/NBalciunas/kicad-rfsim/archive/%s.tar.gz" % commit, out / "files" / ("kicad-rfsim-%s.tar.gz" % commit))
        if a.solvers:
            print("== Solvers. This takes a while", flush=True)
            tools.pip("wheel", "--no-deps", "-w", work / "built", "https://github.com/erdarnel/mom25d/archive/%s.zip#subdirectory=Engine" % tested["MOM25D_ALL"], "https://github.com/0xSufi/fieldforge/archive/%s.zip" % tested["FIELDFORGE_ALL"])
            mom, forge = (next((work / "built").glob(n + "-*.whl")) for n in ("mom25d", "fieldforge"))
            shutil.copy(mom, out / "python"), shutil.copy(forge, out / "python")
            pins += tools.packages(system, ["mom25d[fast,odb,dxf] @ " + mom.resolve().as_uri(), "fieldforge @ " + forge.resolve().as_uri(), "matplotlib", "scikit-rf", "gdstk", "gmsh", "h5py"], out / "python")
            pins += tools.packages(system, ["emerge==" + tested["EMERGE"], "h5py"], out / "python")
            crf, hz = tested["CRF"], tested["HERTZON"]
            fetch("https://github.com/potatobeanradio/circuitRF/releases/download/%s/circuitRF-%s-linux-x64.tar.gz" % (crf, crf), out / "files" / ("circuitRF-%s-linux-x64.tar.gz" % crf), tested["CRF_SHA"])
            fetch("https://github.com/c8501024/Hertzon/releases/download/v%s/Hertzon-%s-linux-offline.tar.gz" % (hz, hz), out / "files" / ("Hertzon-%s-linux-offline.tar.gz" % hz))
            (out / "SOLVERS.txt").write_text(WITH, encoding="utf-8", newline="\n")
        fill = lambda text: text.replace("@PYTHON@", PYTHON).replace("@ARCHIVE@", archive).replace("@SYSTEM@", {"linux": "Linux-x86_64", "macos": "Darwin-arm64"}.get(system, ""))
        script = "install.cmd" if system == "windows" else "install.sh"
        (out / script).write_text(fill(INSTALL_CMD if system == "windows" else INSTALL_SH), encoding="utf-8", newline="\r\n" if system == "windows" else "\n")
        (out / "install.py").write_text(INSTALL_PY, encoding="utf-8", newline="\n")
        (out / "README.txt").write_text(README % dict(version=version, system=NAMES[system], solvers=", with solvers" if a.solvers else "", how="double click on install.cmd" if system == "windows" else "bash install.sh", repository=REPOSITORY,
                                                      more="SOLVERS.txt says which solvers are here." if a.solvers else "Solvers are not in this package: rfsolve/extra/offline.py --solvers makes one with them."), encoding="utf-8", newline="\n")
        keep = {x.split("==")[0].lower().replace("-", "_").replace(".", "_") + "-" + x.split("==")[1].split()[0] for x in pins}
        for f in (out / "python").glob("*.whl"):                                                 # of an earlier run with other versions
            if "-".join(f.name.split("-")[:2]).lower().replace(".", "_", f.name.split("-")[0].count(".")) not in keep and f.name.split("-")[0] not in ("rfsolve", "mom25d", "fieldforge"):
                f.unlink()
        files = sorted(f for f in out.rglob("*") if f.is_file() and f.name != "SHA256SUMS" and not f.name.endswith(".new"))
        sums = []
        for f in files:
            h = hashlib.sha256()
            with open(f, "rb") as x:
                for part in iter(lambda: x.read(1 << 20), b""):
                    h.update(part)
            sums.append("%s  %s" % (h.hexdigest(), f.relative_to(out).as_posix()))
        (out / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8", newline="\n")
    print("== %s: %.2f GB. There: %s" % (out, sum(f.stat().st_size for f in files) / 1e9, "a double click on install.cmd" if system == "windows" else "bash install.sh"))
    if a.archive:
        print("== " + shutil.make_archive(str(out), "zip" if system == "windows" else "gztar", folder, name))


if __name__ == "__main__":
    main()
