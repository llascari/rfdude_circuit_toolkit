"""The report of a run: report.md and its PDF, with the result first, the schematic, the copper that the solvers got, and how each one was solved."""
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np

import report

SHEETS = (".sch", ".csch", ".kicad_sch")
NOISE = "which this technology does not define"      # circuitRF about the technology that we write for it: it then takes our numbers, as it should
MANY = 40                               # parts on a sheet: more cannot be read on one page, so a close-up comes with it


def crossings(f, y, level):
    """Every frequency where y passes level, up or down."""
    k = np.where((y[:-1] > level) != (y[1:] > level))[0]
    return [float(f[i] + (level - y[i]) * (f[i + 1] - f[i]) / (y[i + 1] - y[i])) for i in k]


def edges(r, p):
    """(best or deepest value in dB, {level: where the curve passes it, in GHz}) of S(p+1)1; of S11 for one port."""
    f, k = np.unique(r["f"], return_index=True)
    y = report.db(r["s"][k][:, p, 0])
    if p:
        return float(y.max()), {-3: crossings(f / 1e9, y, y.max() - 3), -20: crossings(f / 1e9, y, y.max() - 20)}
    return float(y.min()), {-10: crossings(f / 1e9, y, -10.0)}


def spread(rows, level):
    """Largest difference in percent of the points at one level, or None if the curves do not pass it equally often."""
    v = [r[1][level] for r in rows]
    if len(v) < 2 or not v[0] or len({len(x) for x in v}) != 1:
        return None
    return max(100 * (max(x) / min(x) - 1) for x in zip(*v))


def _points(v):
    return "-" if not v else ", ".join("%.4g" % x for x in v[:6]) + (" and %d more" % (len(v) - 6) if len(v) > 6 else "")


def result(results, own, name):
    """The lines of the section with the result: what agrees, and a table for each path."""
    o, n = [], next(iter(results.values()))["s"].shape[1]
    sound = [k for k in own if np.sum(np.abs(results[k]["s"]) ** 2, axis=1).max() <= report.PHYSICAL]
    for p in range(1, n) if n > 1 else [0]:
        path, got = "S%d1" % (p + 1), {k: edges(r, p) for k, r in results.items()}
        level = -3 if p else -10
        what = "%s passes %s" % (path, "3 dB below its best value" if p else "-10 dB")
        far = spread([got[k] for k in sound], level)
        if len(sound) > 1:
            o.append("- **%s: %s.**" % (what, "the solvers agree within %.2g %% in frequency" % far if far is not None else "the solvers do not pass it at the same points, look at the curves" if any(got[k][1][level] for k in sound) else "not inside this band"))
        if "reference" in got and sound:
            a, b = got["reference"][1][level], [got[k][1][level] for k in sound]
            if a and all(len(x) == len(a) for x in b):
                d = [100 * (x / y - 1) for v in b for x, y in zip(v, a)]
                o.append("- **Against the %s: %s** in frequency, at these points." % (name("reference"), "%+.1f %%" % d[0] if len(d) == 1 else "%+.1f to %+.1f %%" % (min(d), max(d))))
        o += ["", "| %s | %s |" % (path, " | ".join(["Best, dB", "3 dB below it, GHz", "20 dB below it, GHz"] if p else ["Deepest, dB", "Passes -10 dB, GHz"])), "| --- |" + " --- |" * (3 if p else 2)]
        o += ["| %s | %.2f | %s |" % (name(k), v, " | ".join(_points(x) for x in at.values())) for k, (v, at) in got.items()] + [""]
    if len(own) == 1:
        o.insert(0, "- **Only one solver has a result.** Nothing here confirms it: solve with another method, or compare with a measurement.")
    for k in own:
        if k not in sound:
            o.insert(0, "- **%s is not physical:** more power comes out than goes in. It is left out of the comparison in words." % name(k))
    return o


def distance(results, base, name):
    """The table of |dS|, for solvers that have complex S-parameters."""
    rows = [r for r in report.table(results, base)[0] if r.get("median") is not None and r["name"] != base]
    if not rows:
        return []
    o = ["**How far the curves are from %s: \\|dS\\|, linear, no unit** (not dB)" % name(base), "", "| Solver | Median over the band | Largest | Its frequencies are apart, GHz |", "| --- | --- | --- | --- |"]
    for r in rows:
        f = np.unique(results[r["name"]]["f"]) / 1e9
        o.append("| %s | %.3f | %.3f | %s |" % (name(r["name"]), r["median"], r["worst"], "%.3g" % np.median(np.diff(f)) if len(f) > 1 else "-"))
    return o + [""]


def computed(ds, points, percent, ports):
    """How the numbers of the section with the result were made. Only what this report shows."""
    o = ["## How these numbers are computed", ""]
    if ds:
        o += ["- **\\|dS\\|** = \\|S − S_baseline\\|, from the complex S-parameters, so magnitude and phase both count. Linear, without a unit: 0 is the same, 1 is as large as the whole incident wave. "
              "At each frequency that a solver solved, the S-parameter that differs most is taken; the baseline, %s, is interpolated there. The table gives the median and the largest of these values. "
              "It has no fixed value in dB: 0.25 can be \\|S21\\| of 0.75 instead of 1 (−2.5 dB instead of 0 dB), or the right magnitude with a phase that is 14° off." % ds]
    if percent:
        o += ["- **The solvers agree within … %%**: of the frequencies where the curves pass the level named there: 100 · (highest / lowest − 1). It is a difference in frequency, not in %s." % ("S21" if ports > 1 else "S11")]
    if points:
        o += ["- **Values of others, in %**: 100 · (frequency of the solver / frequency of the others − 1). Plus: the solver is too high in frequency."]
    return o + ["- **Levels** are in dB, 20 · log10 \\|S\\|. Between two solved frequencies a straight line is drawn, so a solver with few frequencies gives a rough value. `summary.txt` uses a smooth curve: where the two differ, the points are too far apart.", ""]


def outside(results, own, points, name):
    """The lines that compare with the values of other people in circuit.toml, [[truth.point]]."""
    from types import SimpleNamespace
    from truth import nearest
    got = {k: [nearest(SimpleNamespace(f=results[k]["f"], s=results[k]["s"]), p) for p in points] for k in results if k != "reference"}
    off = [100 * (x / p["ghz"] - 1) for k in own for x, p in zip(got[k], points) if x]
    kinds = " and ".join(dict.fromkeys({"theory": "calculated", "design": "intended"}.get(p["kind"], p["kind"]) for p in points))
    o = ["- **Against the %s value%s of others: %+.1f to %+.1f %% in frequency.**" % (kinds, "s" if len(points) > 1 else "", min(off), max(off))] if off else []
    o += ["", "| Value of others | GHz | %s |" % " | ".join(name(k) for k in got), "| --- |" + " --- |" * (len(got) + 1)]
    for i, p in enumerate(points):
        what = "%s %s, %s" % (p["path"], "lowest" if p["level"] == "lowest" else "at %g dB" % p["level"], {"theory": "from theory", "design": "what it was designed for"}.get(p["kind"], p["kind"]))
        o.append("| %s | %.4g | %s |" % (what, p["ghz"], " | ".join("never" if v[i] is None else "%.4g (%+.1f %%)" % (v[i], 100 * (v[i] / p["ghz"] - 1)) for v in got.values())))
    return o + [""]


def _draw(sheet, folder):
    """The pages of a schematic as PNG files, drawn by its own program without a window."""
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")} | {"QT_QPA_PLATFORM": "offscreen"}
    call = lambda *c: subprocess.run([str(x) for x in c], env=env, capture_output=True, text=True, timeout=90)
    kind, out = sheet.suffix, folder / "sheet.png"
    need = {".sch": ["qucs-s", "pdftoppm"], ".csch": ["circuitrf"], ".kicad_sch": ["kicad-cli", "pdftoppm"]}[kind]
    missing = [n for n in need if not shutil.which(n)]
    if missing:
        raise RuntimeError("%s is not installed here" % missing[0])
    if kind == ".sch":
        p = call("qucs-s", "-p", "-i", sheet, "-o", folder / "sheet.pdf")            # its PNG has a black ground
    elif kind == ".csch":
        p = call("circuitrf", "render", sheet, "--size", "8000x6000", "-o", out)
    else:
        p = call("kicad-cli", "sch", "export", "pdf", "--exclude-drawing-sheet", sheet, "-o", folder / "sheet.pdf")
    if (folder / "sheet.pdf").exists():
        p = call("pdftoppm", "-r", 400, "-png", folder / "sheet.pdf", folder / "sheet")
    pages = sorted(folder.glob("sheet*.png"))
    if not pages:
        raise RuntimeError("its program wrote no picture: " + ((p.stderr or p.stdout).strip().splitlines() or ["no message"])[-1][:200])
    return pages


def count(sheet):
    """About how many parts are on a sheet."""
    text = sheet.read_text(encoding="utf-8", errors="replace")
    if sheet.suffix == ".sch":
        inside = re.search(r"<Components>(.*?)</Components>", text, re.S)
        return len(re.findall(r"^\s*<", inside[1], re.M)) if inside else 0
    if sheet.suffix == ".kicad_sch":
        return len(re.findall(r"\(symbol\s+\(lib_id", text))
    try:
        c = json.loads(text)
        return max((len(v) for v in c.values() if isinstance(v, list)), default=0)
    except (ValueError, AttributeError):
        return 0


def wires(ink, long=80):
    """The ink that belongs to straight lines of at least that many pixels: wires and symbols, no text."""
    keep = np.zeros(ink.shape, bool)
    for a, k in ((ink, keep), (ink.T, keep.T)):                         # along each column, then along each row
        if len(a) < long:
            continue
        s = np.pad(a.cumsum(0, dtype=np.int32), ((1, 0), (0, 0)))
        first = np.pad(s[long:] - s[:-long] == long, ((long, long - 1), (0, 0))).cumsum(0, dtype=np.int32)      # where such a line begins
        k |= first[long:] > first[:-long]                                  # and the pixels after it
    return keep


def crowded(ink, w, h):
    """Upper left corner of the window of w x h with the most ink. ink: 2D array."""
    s = np.pad(ink.astype(float).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    v = s[h:, w:] - s[:-h, w:] - s[h:, :-w] + s[:-h, :-w]
    y, x = np.unravel_index(v.argmax(), v.shape)
    return int(x), int(y)


def pictures(sheet, out, n):
    """Write schematic-<n>.png, and a close-up of a large sheet. Returns [(file, words)]."""
    from PIL import Image, ImageChops, ImageFilter
    Image.MAX_IMAGE_PIXELS = None
    done, wide = [], 2200
    with tempfile.TemporaryDirectory() as t:
        for i, page in enumerate(_draw(sheet, Path(t))[:4]):
            im = Image.open(page).convert("RGBA")
            im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im).convert("RGB")
            ink = ImageChops.difference(im, Image.new("RGB", im.size, im.getpixel((2, 2)))).convert("L").point(lambda v: 255 * (v > 12))
            if not ink.getbbox():
                continue
            m, (x0, y0, x1, y1) = 30, ink.getbbox()
            place = (max(0, x0 - m), max(0, y0 - m), min(im.width, x1 + m), min(im.height, y1 + m))
            im, ink = im.crop(place), ink.crop(place)

            def save(x, words):
                if x.width > 2.5 * wide:                            # thin lines stay visible when the sheet is made small
                    x = x.filter(ImageFilter.MinFilter(3))
                if x.width > wide:
                    x = x.resize((wide, round(x.height * wide / x.width)), Image.LANCZOS)
                f = out / ("schematic-%d%s.png" % (n + len(done), "-close" if words else ""))
                x.save(f)
                done.append((f, words))
            save(im, "")
            parts = count(sheet)
            if parts > MANY:
                share = max(0.2, min(0.6, (20 / parts) ** 0.5))
                small = np.asarray(Image.fromarray(wires(np.asarray(ink) > 0)).convert("L").resize((max(20, ink.width // 10), max(20, ink.height // 10)), Image.BOX))
                h, w = (max(2, round(share * v)) for v in small.shape)
                x, y = crowded(small, w, h)
                k = im.width / small.shape[1]
                save(im.crop([round(k * v) for v in (x, y, x + w, y + h)]), "The part of the sheet with the most wires, enlarged")
    return done


def copper(d, path):
    """The whole copper, and a close-up of the parts or of the narrowest gap. Returns what the close-up shows, or None."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from matplotlib.patches import Rectangle
    from study_report import closest
    parts = [(e, *(sorted((e["start"][i], e["stop"][i])) for i in (0, 1))) for e in d.model.get("lumped_elements", [])]
    x0, y0, x1, y1 = d.copper.bounds
    size, what = max(x1 - x0, y1 - y0), None
    if parts:
        mid = np.array([[np.mean(x), np.mean(y)] for _, x, y in parts])
        side = 9 * float(np.median([max(x[1] - x[0], y[1] - y[0]) for _, x, y in parts]))
        side = max(side, 0.05 * size)
        near = [int((np.abs(mid - m).max(axis=1) < side / 2).sum()) for m in mid]
        what, (cx, cy) = "parts", mid[int(np.argmax(near))]
    else:
        cx, cy, gap = closest(d.copper)
        if gap:
            what, side = "the narrowest gap, %.3f mm" % gap, min(max(12 * gap, 0.06 * size), 0.4 * size)
    f = Figure((12 if what else 9, 5.6 if what else 4.6), dpi=130, facecolor="white", layout="constrained")
    FigureCanvasAgg(f)
    ax = f.subplots(1, 2 if what else 1, squeeze=False)[0]
    for a in ax:
        report.draw(a, d.copper, d.ports, d.vias)
        for e, x, y in parts:
            a.add_patch(Rectangle((x[0], y[0]), x[1] - x[0], y[1] - y[0], fc="#c0392b", ec="none", zorder=4))
    ax[0].set_title("The whole board (mm)" + (", parts in red" if parts else ""))
    if what:
        a = ax[1]
        for t in list(a.texts):
            t.remove()
        a.set(xlim=(cx - side / 2, cx + side / 2), ylim=(cy - side / 2, cy + side / 2), title="Close-up of " + what)
        for e, x, y in parts:
            if abs(np.mean(x) - cx) < side / 2 and abs(np.mean(y) - cy) < side / 2:
                a.annotate(e["ref"], (np.mean(x), y[1]), ha="center", va="bottom", fontsize=8, zorder=6, clip_on=True)
        ax[0].add_patch(Rectangle((cx - side / 2, cy - side / 2), side, side, fill=False, ec="#2a78d6", lw=1.2, zorder=7))
    f.savefig(path)
    return what


def mesh(info):
    """What a solver says about its mesh."""
    words = [("project", "%s"), ("mesh", "%s"), ("unknowns", "%s unknowns"), ("cells", "%s cells"), ("cell_mm", "cells of %s mm"), ("cells_across_port", "%s cells across the port")]
    return ", ".join(w % info[k] for k, w in words if info.get(k)) or "-"


def parts(model):
    """The values that the solvers got, and where they are not those of the board."""
    import part_values
    every = part_values.every(model)
    if not every:
        return []
    other = any("drawn" in e for e in every)
    o = ["", "## The parts", "", "| Part | Value | Package |" + " On the board |" * other, "| --- | --- | --- |" + " --- |" * other]
    for e in every:
        o.append("| %s | %s | %s |" % (e["ref"], part_values.words(e), "in the file" if e.get("file") and not e.get("open") else e.get("package") or "not known") + " %s |" % e.get("drawn", "the same") * other)
    o += [""] * bool(part_values.with_files(model))
    o += ["- %s: `%s`, %d frequencies from %.4g to %.4g GHz%s. Only mom25d and Sonnet take it." % (e["ref"], e["file"]["name"], len(e["file"]["ghz"]), e["file"]["ghz"][0], e["file"]["ghz"][-1], "".join("; " + n for n in e["file"]["notes"])) for e in part_values.with_files(model)]
    return o + ["", "With a value, R and C have the inductance of the package in series, L and C a loss (0.1 and 0.03 ohm). In mom25d the parts are added to the solved copper with circuit theory; in EMerge and openEMS they are in the field."]


def write(d, out, title, results, base, failed, how, sheets, about=None):
    """Write report.md and its PDF. how: band, points, quality and solvers of the run, empty if they are not known. about: the circuit.toml. Returns the file to read."""
    import design
    import study_report
    name = lambda k: report.STYLE.get(k, (k,))[0]
    cell = lambda t: " ".join(str(t).split()).replace("|", "\\|")
    own = [k for k in results if k not in ("reference", "qucs")]
    for f in out.glob("schematic-*.png"):
        f.unlink()
    lo, hi = min(results[k]["f"][0] for k in own) / 1e9, max(results[k]["f"][-1] for k in own) / 1e9
    o = ["# %s" % title, "", "Solved from %.4g to %.4g GHz%s, 50 ohm, at the pad centres." % (lo, hi, ", in the metal box" if d.box else ""), "", *report.private(results), "## Result", ""]
    truth = (about or {}).get("truth", {})
    points = truth.get("point", []) if bool(truth.get("box")) == bool(d.box) else []        # values for a metal box say nothing about an open board
    o += outside(results, own, points, name) if points else []
    o += result(results, own, name)
    if len(own) > 1:
        o += ["Solvers that agree can still be wrong together: they all get the same board and the same material." + ("" if "reference" in results or points else " Nothing here was compared with a measurement."), ""]
    ds = distance(results, base, name)
    o += ds + ["![Curves, difference from %s, and the copper](compare.png)" % name(base), ""]
    o += computed(name(base) if ds else "", points, len(own) > 1, next(iter(results.values()))["s"].shape[1])
    if sheets:
        o += ["## The schematic", ""]
        n = 1
        for s in sheets:
            try:
                got = pictures(s, out, n)
            except (RuntimeError, OSError, subprocess.TimeoutExpired, ValueError) as e:
                o += ["`%s` could not be drawn: %s." % (s.name, cell(e)[:300]), ""]
                continue
            n += len(got)
            for f, words in got:                                    # the words below: a heading stays with its picture
                o += ["![Schematic](%s)" % f.name, "", words or "`%s`" % s.name, ""]
    copper(d, out / "copper.png")
    er = design.er_mix(d)
    o += ["## The copper that the solvers get", "", "![Copper](copper.png)", "", "| Layer | Thickness, mm | εr | tan δ |", "| --- | --- | --- | --- |"]
    o += ["| dielectric | %.4g | %g | %g |" % (l["t"], l["er"], l["tand"]) for l in d.diel] + ["| copper | %.3g | | |" % d.cu_t, ""]
    if d.model["stackup_source"] == "default":
        o += ["**The board has no stackup.** These are common values for FR-4, not those of your board.", ""]
    o += ["- %s: line %.3f mm wide, about %.1f ohm" % (p["name"], p["w"], design.er_eff_z0(p["w"], d.h, er)[1]) for p in d.ports]
    o += ["- Roughness of the foil: %g um, in mom25d and Hertzon's 3D solver only" % d.rough] if d.rough else []
    o += parts(d.model)
    o += ["", "## How each one was solved", ""]
    if how:
        o += ["`%s` mesh, %s GHz, %s points." % (how["quality"], how["band"], how["points"]), ""]
    o += ["| Solver | Version | Mesh | Time | Memory |", "| --- | --- | --- | --- | --- |"]
    for k in own:
        r = results[k]
        o.append("| %s | %s | %s | %s | %s |" % (name(k), cell(r.get("version") or "not written down"), mesh(r.get("info", {})), "%.0f s" % r["seconds"] if r.get("seconds") is not None else "-",
                                               "%.1f GB" % r["memory_gb"] if r.get("memory_gb") else "-"))
    o += ["", "Memory: of the largest single program of a solver." if any(results[k].get("memory_gb") for k in own) else ""]
    if results.get("mom25d", {}).get("info", {}).get("copper_kept"):
        o += ["", "The copper for mom25d was solved in an earlier run. Only the parts were added now, and the time is for that."]
    bad = [(k, "not suited" if "skipped: " in v else "**failed**", cell(v.split("skipped: ", 1)[-1])) for k, v in failed.items() if k not in own]
    left = [k for k in report.STYLE if k in how.get("known", []) and k not in own and k not in failed]
    if bad or left:
        o += ["", "Without a result:", ""] + ["- %s: %s. %s" % (name(k), s, v) for k, s, v in bad] + (["- Not asked for: %s" % ", ".join(name(k) for k in left)] if left else [])
    notes = ["- " + cell(w) for w in d.warnings] + ["- %s: %s" % (name(k), cell(w)[:300]) for k in own for w in [w for w in results[k].get("info", {}).get("solver_warnings", []) if NOISE not in w][:4]]
    o += ["", "## Warnings", "", *notes] if notes else []
    if (about or {}).get("source"):
        o += ["", "## Where the circuit comes from", "", "- Source: " + cell(about["source"])] + (["- Licence: " + cell(about["licence"])] if about.get("licence") else [])
    o += ["", "## Files", "", "`summary.txt`: more numbers. One Touchstone file for each solver.", "", "Made with %s." % report.made_with(results)]
    return study_report.finish(o, out, "report")
