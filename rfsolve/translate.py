#!/usr/bin/env python3
"""Translate schematics with nothing but Python 3.11 or newer: no installation, no other packages, no window, no solver.

    python3 translate.py match.rfnet --to qucs,kicad-sch,ltspice --out made

It is for other programs that bring this folder along, and for a computer without `rfsolve`. The files are the same as those of `rfsolve convert`, and are read again and
compared with the source in the same way, but there are no pictures and no layouts. Genesys, in and out, needs the package numpy. More: docs/translate.md
"""
import argparse
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "core"))
from formats import drawings, table  # noqa: E402


def one(sch, key, dest, allow, force):
    """Write one file. Returns (its path, or None if it is not right; what to say)."""
    if dest.exists() and any(dest.iterdir()) and not force:
        return None, ["there are files already in %s. --force writes over them" % dest]
    if key == "genesys" and not numpy():
        return None, ["Genesys needs the Python package numpy, which is not here"]
    with tempfile.TemporaryDirectory(prefix="rfsolve-translate-") as t:            # nothing half finished or wrong is left behind
        files, messages, expect = drawings.write(sch, key, Path(t), allow)
        _, wrong, same, _, unseen = drawings.compare(key, drawings.wanted(sch, key, allow), files[0], expect)
        if wrong:
            return None, ["the written file is not the same: " + "; ".join(wrong)]
        shutil.copytree(t, dest, dirs_exist_ok=True)
        return dest / files[0].relative_to(t), [*map(str, messages), "exact: read again from the file: " + ", ".join(same)] + (["note: " + unseen] if unseen else [])


def numpy():
    try:
        import numpy  # noqa: F401
    except ImportError:
        return False
    return True


def main():
    writes = [k for k, f in table.FORMATS.items() if f.writes and f.takes == "schematic"]
    p = argparse.ArgumentParser(description="Translate schematics between programs, with Python alone.")
    p.add_argument("files", nargs="+", help=".rfnet, .asc (LTspice), .sch (Qucs-S), .csch or a cell folder (circuitRF), .wsg or .wsx (Genesys)")
    p.add_argument("--to", required=True, help="one or more, with commas: " + ", ".join(writes))
    p.add_argument("--out", default="converted", help="folder for the files: OUT/<name>/<format>/ (default: converted)")
    p.add_argument("--allow", default="", help="parts: leave out what cannot be translated; placeholders: draw a box for it")
    p.add_argument("--band", nargs=2, type=float, metavar=("START", "STOP"), help="GHz, in place of the band in the file")
    p.add_argument("--force", action="store_true", help="write over files that are there")
    a = p.parse_args()
    to, allow = (list(dict.fromkeys(t.strip() for t in x.split(",") if t.strip())) for x in (a.to, a.allow))
    if not to or set(to) - set(writes):
        p.error("--to %s: possible are %s" % (a.to, ", ".join(writes)))
    if set(allow) - {"parts", "placeholders"}:
        p.error("--allow takes parts and placeholders")
    if a.band and not 0 <= a.band[0] < a.band[1]:
        p.error("--band needs two frequencies in GHz, the lower one first")
    left, used = 0, set()
    for f in a.files:
        key = table.kind(f)
        try:
            if not Path(f).exists():
                raise SystemExit("it does not exist")
            if key not in ("genesys", *drawings.READS):
                raise SystemExit("it is no schematic that can be read")
            if key == "genesys" and not numpy():
                raise SystemExit("Genesys needs the Python package numpy, which is not here")
            found = drawings.read(key, Path(f))
        except SystemExit as e:
            print("%s: NOT READ: %s" % (f, e))
            left += 1
            continue
        for sch, messages in found:
            if isinstance(sch, str):
                print("%s: %s" % (sch, "; ".join(map(str, messages))))
                left += any(m.level == "refused" for m in messages)
                continue
            if a.band:
                sch.band, messages = tuple(a.band), [m for m in messages if m.code != "no-band"]
            base = name = re.sub(r"[^\w.-]", "_", Path(f).stem if key == "netlist" else sch.name)      # as `rfsolve convert`
            n = 1
            while name.lower() in used:                                     # two inputs of one name
                n += 1
                name = "%s_%d" % (base, n)
            used.add(name.lower())
            print(name)
            for m in messages:
                print("  %s" % m)
            for k in to:
                try:
                    file, say = one(sch, k, Path(a.out) / name / k, allow, a.force)
                except SystemExit as e:
                    file, say = None, [str(e)]
                except Exception as e:                                      # the other files are still made
                    file, say = None, ["error in the program: %s: %s" % (type(e).__name__, e)]
                left += file is None
                print("  -> %-13s %s" % (k, file or "NOT MADE"))
                for t in say:
                    print("       %s" % t)
    if left:
        print("NOT EVERYTHING was translated: %d missing." % left)
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main())
