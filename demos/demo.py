"""Demos: show what rfsolve does, with the circuits of this repository. Started by the scripts beside it; see README.md there.

    python3 demos/demo.py                  the showcase: all demos one after another, and one page with all pictures
    python3 demos/demo.py solve translate  only these
    python3 demos/demo.py --list           what there is, what each needs, and what is on this computer

Only the standard library, so that any Python 3.9 can start it. Each step is an ordinary command, shown before it runs: copy it and change it.
"""
import argparse
import copy
import html
import os
import re
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = os.name == "nt"
# the solvers of `rfsolve run`: the programs that each needs, by their names in `rfsolve versions`
QUICK = {"mom25d": ("mom25d",), "circuitrf": ("circuitRF",), "hertzon": ("Hertzon",)}                       # under a minute each on the demos
SLOW = {"fieldforge": ("Fieldforge",), "openems": ("openEMS", "RFsim"), "emerge": ("EMerge", "RFsim")}      # minutes
SOLVERS = {**QUICK, **SLOW}
LAYOUTS, DRAWINGS = "kicad,dxf,sonnet,circuitrf,hertzon", "qucs,kicad-sch,ltspice,circuitrf-sch,genesys,netlist"


class Step:
    """One command. args: of rfsolve, with {out}: the folder of the demo, {solvers}: those that are here. look: pictures to show, as patterns in {out}."""

    def __init__(self, say, args, look=(), needs=(), text=None):
        self.say, self.args, self.look, self.needs, self.text = say, args.split(), look, needs, text


class Demo:
    def __init__(self, title, about, seconds, steps, window=False):
        self.title, self.about, self.seconds, self.steps, self.window = title, about, seconds, steps, window


DEMOS = {
    "look": Demo("Look at a layout", "What the solvers will get, and which copper is a line, tee or step that a circuit simulator can calculate.", 5, [
        Step("Ports, board and copper of a filter with a stub. Nothing is solved.", "check circuits/open-stub --out {out}", ("check.png",), ("KiCad",)),
        Step("The standard elements in the copper of a coupled-line filter.", "elements circuits/coupled-line-filter --out {out}", ("*_elements.png",), ("KiCad",))]),
    "translate": Demo("Translate between programs", "Designs into the files of other programs. Each file is read again and compared: no red in the pictures means the same.", 10, [
        Step("Three layouts as Sonnet, circuitRF, Hertzon, DXF and KiCad files.",
             "convert circuits/open-stub circuits/diplexer-kband circuits/shorted-stubs --to %s --allow vias --out {out}/layouts" % LAYOUTS,
             ("layouts/overview.png", "layouts/diplexer*/picture.png"), ("KiCad",)),
        Step("A Qucs-S schematic as KiCad, LTspice, circuitRF and Genesys schematics, and as the neutral netlist.",
             "convert circuits/open-stub/open_stub.sch --to %s --out {out}/schematics" % DRAWINGS.replace("qucs,", ""), ("schematics/*/schematic.png",))]),
    "schematic": Demo("A schematic from a layout", "The layout has only copper. The schematic is made from the lines, tees and gaps in it.", 10, [
        Step("A divider with its resistor, and a coupled-line filter.",
             "convert circuits/wilkinson circuits/coupled-line-filter/coupled_line_filter.kicad_pcb --to qucs,kicad-sch,ltspice --out {out}/whole", ("whole/*/schematic.png",), ("KiCad",)),
        Step("The place where a feed goes into a patch has no circuit model. The rest is drawn, and a red box is the place that you finish.",
             "convert circuits/patch-inset/patch_inset.kicad_pcb --to qucs,kicad-sch,ltspice --allow placeholders --out {out}/to_finish", ("to_finish/*/schematic.png",), ("KiCad",))]),
    "solve": Demo("One layout, several solvers", "An open stub, solved by every quick solver that is here. Believe a result where independent methods agree.", 75, [
        Step("All solvers in one plot, with the circuit model of Qucs-S if that is here.", "run circuits/open-stub --solvers {solvers} --out {out}", ("compare.png",), ("KiCad", "a solver"), "summary.txt")]),
    "planes": Demo("A supply plane", "Two copper planes and their resonances. The formula gives 1.31, 1.96, 2.35 and 2.61 GHz: look for the peaks there.", 70, [
        Step("From 0.1 to 3 GHz.", "run circuits/plane-pair --solvers mom25d --out {out}", ("compare.png",), ("KiCad", "mom25d"), "summary.txt")]),
    "sizes": Demo("Try other sizes", "The length of two stubs is a name in a Qucs-S schematic. Three values, each drawn and solved, with the coarse mesh.", 60, [
        Step("The stubs 8, 8.2 and 8.4 mm long.", "sweep circuits/shorted-stubs --vary Ls=8:8.4:0.2mm --only Ls --quality fast --no-mesh-check --out {out}",
             ("geometry.png", "report_*/*.png"), ("KiCad", "mom25d", "Qucs-RFlayout"))]),
    "tolerances": Demo("What tolerances do", "The dielectric thicker or thinner, the holes wider or narrower: how far do the band edges move? With the coarse mesh.", 60, [
        Step("Five boards.", "study circuits/shorted-stubs --tolerance height=5% --tolerance drill=0.05mm --only height,drill --quality fast --no-mesh-check --out {out}",
             ("geometry.png", "report_*/*.png"), ("KiCad", "mom25d"))]),
    "windows": Demo("The windows", "Translating and tolerances with the mouse. Close a window to go on.", 0, [
        Step("Translate: press \"Try the examples\", then \"Translate\".", "window"),
        Step("Tolerances: press \"Show changes\", then \"Start\".", "study circuits/shorted-stubs --window", needs=("KiCad", "mom25d"))], window=True)}


def command():
    """How to start rfsolve here: this copy with the environment of its solvers, or else an installed one."""
    home = Path(os.environ.get("RFSOLVE_HOME", str(Path.home() / ".local/share/rfsolve")))
    if not WINDOWS and (home / "main/bin/python").exists():
        return [str(ROOT / "rfsolve/rfsolve")]
    found = shutil.which("rfsolve")
    if not found:
        raise SystemExit("rfsolve is not installed yet. Linux: ./rfsolve/install.sh (with the solvers), or ./rfsolve/install.sh --convert. Others: docs/install.md")
    return [found]


def here(start):
    """The names of the programs on this computer."""
    p = subprocess.run([*start, "versions", "--offline"], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=ROOT)
    if p.returncode:
        raise SystemExit("rfsolve does not run: " + (p.stderr or p.stdout).strip()[-400:])
    rows = [re.split(r"\s{2,}", line.strip()) for line in p.stdout.splitlines()[1:] if line.strip()]
    return {r[0] for r in rows if len(r) > 2 and "not installed" not in r}


def ready(names, programs):
    return [n for n in names if set(SOLVERS[n]) <= programs]


def missing(needs, programs, solvers):
    return [n for n in needs if (not solvers if n == "a solver" else n not in programs)]


def seconds(name, solvers):
    """About how long, on the computer where it was measured (2026-12-29, 24 threads)."""
    return DEMOS[name].seconds + (sum({"fieldforge": 100, "openems": 50, "emerge": 840}.get(s, 0) for s in solvers) if name == "solve" else 0)


def run_step(step, start, out, solvers, minutes):
    """(state, seconds, the command as text). What it prints goes to the screen and into a file."""
    args = [a.format(out=out.relative_to(ROOT).as_posix(), solvers=",".join(solvers)) for a in step.args]
    text = "rfsolve " + " ".join('"%s"' % a if re.search(r"[\s*]", a) else a for a in args)
    print("\n  %s\n  $ %s" % (step.say, text), flush=True)
    began = time.monotonic()
    try:
        with open(out / "output.txt", "a", encoding="utf-8") as f:
            f.write("$ %s\n" % text)
            f.flush()
            code = subprocess.run([*start, *args], cwd=ROOT, stdout=f, stderr=subprocess.STDOUT, timeout=60 * minutes if minutes else None).returncode
    except subprocess.TimeoutExpired:
        code = "no end after %g minutes" % minutes
    took = time.monotonic() - began
    print("  %s, %.0f s" % ("done" if code == 0 else "FAILED (%s): see %s" % (code, (out / "output.txt").relative_to(ROOT)), took), flush=True)
    return "done" if code == 0 else "failed", took, text


def page(results, folder, solvers):
    """One page with every command and its pictures. It needs nothing from the network."""
    e = html.escape
    o = ["<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width'><title>rfsolve: demos</title><style>"
         "body{font:16px/1.5 system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#1b1f24;background:#fff}img{max-width:100%;border:1px solid #d0d7de;margin:.5rem 0}"
         "code,pre{background:#f3f4f6;padding:.15rem .35rem;font-size:14px}pre{padding:.7rem;white-space:pre-wrap}.done{color:#1a7f37}.failed{color:#b42318}.skipped{color:#6b7280}"
         "h2{margin-top:2.5rem;border-top:1px solid #d0d7de;padding-top:1rem}</style><h1>rfsolve: demos</h1>",
         "<p>Made on this computer, %s. Solvers used: %s.</p><ul>" % (time.strftime("%Y-%m-%d %H:%M"), e(", ".join(solvers) or "none"))]
    o += ["<li><a href='#%s'>%s</a>: <span class=%s>%s</span></li>" % (n, e(DEMOS[n].title), state, e(state + (": " + why if why else ""))) for n, state, why, _ in results]
    o.append("</ul>")
    for name, state, why, steps in results:
        o.append("<h2 id='%s'>%s</h2><p>%s</p>" % (name, e(DEMOS[name].title), e(DEMOS[name].about)))
        if why:
            o.append("<p class=%s>%s: %s</p>" % (state, state, e(why)))
        for step, st, took, text in steps:
            o.append("<p>%s</p><pre>%s</pre><p class=%s>%s, %.0f s</p>" % (e(step.say), e(text), st, st, took))
            for pattern in step.look:
                for f in sorted((folder / name).glob(pattern)):
                    where = e(f.relative_to(folder).as_posix(), quote=True)
                    o.append("<a href='%s'><img src='%s' alt='%s' loading=lazy></a>" % (where, where, where))
            said = folder / name / step.text if step.text else None
            if said and said.exists():
                o.append("<details><summary>The numbers</summary><pre>%s</pre></details>" % e(said.read_text(encoding="utf-8", errors="replace")))
        if steps:
            o.append("<p><a href='%s/'>All files of this demo</a>, <a href='%s/output.txt'>what the commands said</a></p>" % (name, name))
    file = folder / ("index.html" if len(results) > 1 else results[0][0] + ".html")       # one demo does not replace the page of all
    file.write_text("\n".join(o) + "</html>\n", encoding="utf-8")
    return file


def screen():
    return WINDOWS or sys.platform == "darwin" or bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="demo", description="Show what rfsolve does, with the circuits of this repository.")
    ap.add_argument("demos", nargs="*", metavar="DEMO", help="some of: %s (default: all but windows)" % ", ".join(DEMOS))
    ap.add_argument("--list", action="store_true", help="what there is and what is missing here; runs nothing")
    ap.add_argument("--all-solvers", action="store_true", help="also the slow ones: %s (about 17 minutes more)" % ", ".join(SLOW))
    ap.add_argument("--solvers", help="only these, for example mom25d,openems")
    ap.add_argument("--out", default="demo_results", help="folder in this repository, made new for each demo that runs (default demo_results)")
    ap.add_argument("--no-open", action="store_true", help="do not open the page at the end")
    ap.add_argument("--minutes", type=float, default=30, help="time limit of one command (default 30)")
    a = ap.parse_args(argv)
    names = a.demos or [n for n in DEMOS if not DEMOS[n].window]
    bad = [n for n in names if n not in DEMOS]
    if bad:
        ap.error("no demo %s. There are: %s" % (", ".join(bad), ", ".join(DEMOS)))
    wanted = a.solvers.split(",") if a.solvers else [*SOLVERS] if a.all_solvers else [*QUICK]
    bad = [n for n in wanted if n not in SOLVERS]
    if bad:
        ap.error("no solver %s. There are: %s" % (", ".join(bad), ", ".join(SOLVERS)))
    folder = (ROOT / a.out).resolve()
    if ROOT not in folder.parents or not folder.name.endswith("_results"):
        ap.error("--out must be a folder in this repository whose name ends with _results: Git ignores those")
    start = command()
    programs = here(start)
    solvers, there = ready(wanted, programs), ready(SOLVERS, programs)
    print("Solvers here: %s%s" % (", ".join(there) or "none", "".join("; not here: " + ", ".join(n for n in SOLVERS if n not in there) for _ in [0] if len(there) < len(SOLVERS))))
    if a.list:
        for n in names if a.demos else DEMOS:
            gone = sorted({m for s in DEMOS[n].steps for m in missing(s.needs, programs, solvers)})
            print("%-11s %-28s %-14s %s" % (n, DEMOS[n].title, "about %d s" % seconds(n, solvers) if DEMOS[n].seconds else "", "partly or not possible here, missing: " + ", ".join(gone) if gone else "ready"))
        return 0
    if "solve" in names:
        print("Used in the demo \"solve\": %s%s" % (", ".join(solvers) or "none", "" if a.all_solvers or a.solvers else ". --all-solvers adds the slow ones"))
    whole = sum(seconds(n, solvers) for n in names)
    print("%sResults: %s" % ("About %s on a fast computer. " % ("%d minutes" % round(whole / 60) if whole > 90 else "%d s" % whole) if whole else "", folder.relative_to(ROOT)))
    results = []
    for i, n in enumerate(names, 1):
        d, steps, skipped = DEMOS[n], [], []
        print("\n=== %d/%d %s\n%s" % (i, len(names), d.title, d.about), flush=True)
        if d.window and not screen():
            results.append((n, "skipped", "there is no screen", []))
            print("  skipped: there is no screen")
            continue
        out = folder / n
        if out.is_symlink() or out.exists() and not (out / "output.txt").exists():
            raise SystemExit("%s was not made by a demo, so it is not replaced. Use another --out." % out)
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        (out / "output.txt").touch()
        for step in d.steps:
            gone = missing(step.needs, programs, solvers)
            if gone:
                skipped.append("not here: " + ", ".join(gone))
                print("\n  %s\n  skipped, %s" % (step.say, skipped[-1]))
                continue
            if LAYOUTS in step.args and "Hertzon" not in programs:           # only Hertzon itself can write its files, and it is optional
                step = copy.copy(step)
                step.args = [s.replace(",hertzon", "") if s == LAYOUTS else s for s in step.args]
                skipped.append("without Hertzon files: Hertzon is not here")
                print("\n  " + skipped[-1])
            steps.append((step, *run_step(step, start, out, solvers, 0 if d.window else a.minutes)))
        state = "failed" if any(s[1] == "failed" for s in steps) else "done" if steps else "skipped"
        results.append((n, state, "; ".join(dict.fromkeys(skipped)), steps))
    print()
    for n, state, why, steps in results:
        print("%-11s %-8s %5.0f s  %s" % (n, state, sum(s[2] for s in steps), why))
    file = page(results, folder, solvers)
    print("\nAll pictures on one page: %s" % file)
    if not a.no_open and screen():
        webbrowser.open(file.as_uri())
    return 1 if any(r[1] == "failed" for r in results) else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit("\nStopped.")
