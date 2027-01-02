"""Report of a study: what was changed (with pictures of it), all curves, and what each parameter moves."""
import math
import shutil
import subprocess
import tempfile
from pathlib import Path

from report import private

INK, SOFT, GRID, PAPER = "#0b0b0b", "#52514e", "#e1e0d9", "#fcfcfb"
LOW, HIGH = "#eb6834", "#2a78d6"                                             # the two limits of a parameter


def limit(x):
    return "%s %s %g dB, %g to %g GHz" % (x["path"], "above" if "above" in x else "below", x.get("above", x.get("below")), x["from"], x["to"])


def _plain(a, title="", x="", y=""):
    a.set_facecolor(PAPER)
    a.set_title(title, color=INK, fontsize=10.5, loc="left")
    a.set_xlabel(x, color=SOFT), a.set_ylabel(y, color=SOFT)
    a.tick_params(colors=SOFT)
    a.spines[["top", "right"]].set_visible(False)
    a.spines[["left", "bottom"]].set_color("#898781")
    a.grid(color=GRID, lw=0.8)
    a.set_axisbelow(True)


def _figure(*a, **k):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    return plt, *plt.subplots(*a, facecolor=PAPER, **k)


def _outline(a, copper, **st):
    label = st.pop("label", None)
    for p in getattr(copper, "geoms", [copper]):
        for r in (p.exterior, *p.interiors):
            a.plot(*r.xy, label=label, **st)
            label = None


def closest(copper):
    """The middle of the narrowest gap and its width; without a gap the first corner and None."""
    from shapely.ops import nearest_points
    parts, best = list(getattr(copper, "geoms", [copper])), None
    for i, p in enumerate(parts):
        for q in parts[i + 1:]:
            if best is None or p.distance(q) < best[0]:
                best = (p.distance(q), p, q)
    if not best:
        x, y = parts[0].exterior.coords[0]
        return x, y, None
    p, q = nearest_points(best[1], best[2])
    return (p.x + q.x) / 2, (p.y + q.y) / 2, best[0]


def _holes(b, a, d, boards, holes, scatter, patch):
    """The first hole and its copper, enlarged, with every place where it is put."""
    v0 = d.vias[0]
    circle = lambda n: (lambda v: ([v["x"] + v["drill"] / 2 * math.cos(i * math.pi / 40) for i in range(81)], [v["y"] + v["drill"] / 2 * math.sin(i * math.pi / 40) for i in range(81)]))(boards[n].vias[0])
    for p in getattr(d.copper, "geoms", [d.copper]):
        b.add_patch(patch(p, fc="#c98500", ec="none", alpha=0.45))
    for n in scatter:
        b.plot(*circle(n), color="#898781", lw=0.6, label="random boards" if n == scatter[0] else None)
    names = {"shift_x": "all holes %+.3g mm in x", "shift_y": "all holes %+.3g mm in y", "drill": "diameter %+.3g mm"}
    for n, k, v in holes:
        b.plot(*circle(n), color=LOW if v < 0 else HIGH, lw=1.4, ls={"shift_x": "-", "shift_y": "--", "drill": ":"}[k], label=names[k] % v)
    b.plot(*circle("nominal"), color=INK, lw=1.6, label="nominal")
    far = max([abs(q - v0[k]) + v0["drill"] / 2 for n in [n for n, _, _ in holes] + scatter for k, q in (("x", boards[n].vias[0]["x"]), ("y", boards[n].vias[0]["y"]))] + [v0["drill"]])
    size = 1.6 * far
    b.set(xlim=(v0["x"] - size, v0["x"] + size), ylim=(v0["y"] - size, v0["y"] + 1.9 * size), aspect="equal")      # room for the names above
    _plain(b, "One of %d holes, enlarged" % len(d.vias), "mm")
    b.legend(frameon=True, facecolor=PAPER, edgecolor="none", fontsize=7.5, loc="upper center", ncol=2)
    for v in d.vias:
        a.plot(v["x"], v["y"], "o", color=INK, ms=3.5, mfc="white")


def free_strip(d):
    """The shortest straight strip, along x or y, that touches no port: both its ends can show that etching is the same on all sides. Or None."""
    from shapely.geometry import Point
    long = lambda b: max(b[2] - b[0], b[3] - b[1])
    ok = [g for g in d.copper.geoms if all(g.distance(Point(p["x"], p["y"])) > 1e-3 for p in d.ports)
          and g.area > 0.98 * (g.bounds[2] - g.bounds[0]) * (g.bounds[3] - g.bounds[1]) and long(g.bounds) ** 2 > 3 * g.area]
    return min(ok, key=lambda g: long(g.bounds), default=None)


def _ends(spec, fig, whole, d, etch, boards, strip, move, patch):
    """Both ends of one strip in place of one corner."""
    x0, y0, x1, y1 = strip.bounds
    flat = x1 - x0 > y1 - y0
    size = max(0.7 * min(x1 - x0, y1 - y0), 4 * move)
    ends = ((x0, (y0 + y1) / 2, "left"), (x1, (y0 + y1) / 2, "right")) if flat else (((x0 + x1) / 2, y0, "lower"), ((x0 + x1) / 2, y1, "upper"))
    for cell, (x, y, name) in zip(spec.subgridspec(1, 2, wspace=0.45), ends):
        b = fig.add_subplot(cell)
        for p in d.copper.geoms:
            b.add_patch(patch(p, fc="#c98500", ec="none", alpha=0.45))
        _outline(b, d.copper, color=INK, lw=1, label="nominal")
        for w, col in (("low", LOW), ("high", HIGH)):
            if w in etch:
                _outline(b, boards[etch[w][0]].copper, color=col, lw=1.6, label="lines %+.4g mm" % etch[w][1])
        b.set(xlim=(x - size, x + size), ylim=(y - size, y + 1.9 * size), aspect="equal")
        b.locator_params(nbins=4)
        _plain(b, "Etching: %s end" % name, "mm")
        b.legend(frameon=True, facecolor=PAPER, edgecolor="none", fontsize=7, loc="upper center")
        whole.plot([x - size, x + size, x + size, x - size, x - size], [y - size, y - size, y + size, y + size, y - size], color=INK, lw=1)


def geometry(d, todo, boards, title, path):
    """The nominal copper, the changed copper on top of it (both ends of a strip, or where the gap is narrowest), the moved holes, and the board from the side."""
    from picture import patch
    from study import PART, single
    alone = single(todo)
    varied = [n for n in PART if any(n in c for _, c in todo)]
    holes = [(n, k, v) for n, k, v in alone if k in ("shift_x", "shift_y", "drill")]
    scatter = [n for n, v in todo if "scatter" in v]
    etched = any(k == "etch" for _, k, _ in alone)
    both = bool(holes or scatter) and etched
    plt, fig, ax = _figure(1, 4 if both else 3, figsize=(17 if both else 14, 4.6), width_ratios=(1.5, 1.5, 1.1, 1) if both else (1.5, 1.5, 1) if etched else (1.5, 1.1, 1))
    a, b, c = ax[0], ax[1], ax[-1]
    if holes or scatter:
        _holes(ax[-2], a, d, boards, holes, scatter, patch)
    x, y, gap = closest(d.copper)
    if not gap:                                                             # one piece: a corner far from the ports, whose ends stay
        x, y = max((c for g in d.copper.geoms for c in g.exterior.coords), key=lambda c: min((c[0] - p["x"]) ** 2 + (c[1] - p["y"]) ** 2 for p in d.ports))
    etch = {("low" if v < 0 else "high"): (n, v) for n, k, v in alone if k == "etch"}
    enlarge = etched or not (holes or scatter)
    move = max([abs(v) for _, v in etch.values()] + [0])
    size = max(1.5 * gap if gap else 0, 6 * move) or min(p["w"] for p in d.ports)      # so that half of the change can be seen
    for k in (a, b) if enlarge else (a,):
        for p in getattr(d.copper, "geoms", [d.copper]):
            k.add_patch(patch(p, fc="#c98500", ec="none", alpha=0.45))
        k.set_aspect("equal")
    x0, y0, x1, y1 = d.copper.bounds
    m = 0.06 * max(x1 - x0, y1 - y0)
    a.set(xlim=(x0 - m, x1 + m), ylim=(y0 - m, y1 + m))
    mark_parts(a, d, varied)
    _plain(a, "Nominal copper" + (", and the parts that vary" if varied else ""), "mm", "mm")
    strip = free_strip(d) if etch else None
    if strip is not None:
        spec = b.get_subplotspec()
        b.remove()
        _ends(spec, fig, a, d, etch, boards, strip, move, patch)
    elif enlarge:
        a.plot([x - size, x + size, x + size, x - size, x - size], [y - size, y - size, y + size, y + size, y - size], color=INK, lw=1)
        b.set(xlim=(x - size, x + size), ylim=(y - size, y + size))
        _outline(b, d.copper, color=INK, lw=1, label="nominal")
        for w, col in (("low", LOW), ("high", HIGH)):
            if w in etch:
                _outline(b, boards[etch[w][0]].copper, color=col, lw=1.6, label="lines %+.4g mm" % etch[w][1])
        _plain(b, ("Etching, enlarged. Gap here %.3f mm" % gap if gap else "Etching, enlarged") if etch else "Enlarged. Etching does not vary", "mm")
        b.legend(frameon=True, facecolor=PAPER, edgecolor="none", fontsize=8, loc="upper right")
    side = [("nominal", d)] + [(n, boards[n]) for n, k, _ in alone if k in ("height", "er", "tand", "copper")]
    top = max(s.h for _, s in side)
    for i, (n, s) in enumerate(side):
        import design
        c.add_patch(plt.Rectangle((i - 0.36, 0), 0.72, s.h, fc="#9db99a", ec=INK if i == 0 else "none", lw=1))
        c.add_patch(plt.Rectangle((i - 0.14, s.h), 0.28, s.cu_t, fc="#c98500"))
        say = {"height": "%.4g mm" % s.h, "er": "εr %.4g" % design.er_mix(s), "tand": "tan δ %.3g" % max(l["tand"] for l in s.diel), "copper": "Cu %.3g mm" % s.cu_t}
        c.text(i, s.h / 2, "\n".join(say.values()) if i == 0 else say[n.split("-")[0]], ha="center", va="center", fontsize=7, color=INK, rotation=90 if len(side) > 4 else 0)
    c.plot([-0.5, len(side) - 0.5], [d.h, d.h], color=INK, lw=0.8, ls="--")
    c.set(xlim=(-0.5, len(side) - 0.5), ylim=(0, 1.25 * top), xticks=range(len(side)))
    _plain(c, "The board from the side, height to scale", "", "mm")
    c.set_xticklabels([n.replace("-", "\n") for n, _ in side], fontsize=8)
    fig.suptitle(title + ": what changes", x=0.01, ha="left", fontsize=12, color=INK)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def mark_parts(a, d, names):
    """Where these parts are: a line between the two pads, and the name."""
    import part_values
    for e in part_values.every(d.model):
        if e["ref"] in names:
            x, y = zip(*(p[:2] for p in e["pads"]))
            a.plot(x, y, color=HIGH, lw=3, marker="s", ms=4, zorder=4)
            a.annotate(e["ref"], (sum(x) / 2, sum(y) / 2), xytext=(0, 7), textcoords="offset points", ha="center", fontsize=8, color=INK, zorder=5)


def own_geometry(d, todo, boards, title, path):
    """For a project in its own format: the nominal metal, and for each parameter that moves it the metal at both limits."""
    from picture import patch
    from study import VARY, single
    groups = {}
    for n, k, v in single(todo):
        if not boards[n].copper.equals(d.copper):
            groups.setdefault(k, []).append((n, v))
    plt, fig, ax = _figure(1, max(1, len(groups)), figsize=(max(7, 6 * len(groups)), 4.8), squeeze=False)
    for a, (k, ends) in zip(ax[0], list(groups.items()) or [(None, [])]):
        for p in d.copper.geoms:
            a.add_patch(patch(p, fc="#c98500", ec="none", alpha=0.45))
        _outline(a, d.copper, color=INK, lw=1, label="nominal")
        for n, v in ends:
            _outline(a, boards[n].copper, color=LOW if v < 0 else HIGH, lw=1.3, label="%+.4g %s" % (v, VARY[k][1]))
        b = [boards[n].copper.bounds for n, _ in ends] + [d.copper.bounds]
        x0, y0, x1, y1 = (f(x[i] for x in b) for i, f in enumerate((min, min, max, max)))
        m = 0.06 * max(x1 - x0, y1 - y0)
        a.set(xlim=(x0 - m, x1 + m), ylim=(y0 - m, y1 + m + 0.2 * (y1 - y0)), aspect="equal")
        _plain(a, VARY[k][0] if k else "The metal. Nothing that varies moves it", "mm", "mm")
        a.legend(frameon=False, fontsize=8, loc="upper center", ncol=3)
    fig.suptitle(title + ": what changes", x=0.01, ha="left", fontsize=12, color=INK)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def curves(todo, nets, what, s, base, path):
    """One plot for each parameter and path: the two limits beside the nominal curve; then all corners."""
    import numpy as np
    from study import FROM_DRAWN, VARY, curve, single
    alone = [x for x in single(todo) if x[0] in nets]
    paths = list(dict.fromkeys(v[0] for v in what.values()))
    groups = [(VARY[n][0], [c for c, k, _ in alone if k == n], n) for n in dict.fromkeys(k for _, k, _ in alone)]
    corner, chance = ([c for c, _ in todo if c.startswith(w) and c in nets] for w in ("corner_", "random-"))
    groups += [("all corners", corner, None)] if corner else []
    groups += [("%d random boards" % len(chance), chance, None)] if chance else []
    groups = groups or [("nothing else is solved yet", [], None)]
    plt, fig, ax = _figure(len(paths), len(groups), figsize=(max(7, 4.6 * len(groups)), 3.7 * len(paths)), squeeze=False, sharey="row", sharex=True)
    for row, p in zip(ax, paths):
        g, y0 = curve(nets["nominal"], p)
        levels = sorted({v[2] for v in what.values() if v[0] == p and v[2] is not None})
        for a, (name, group, n) in zip(row, groups):
            for l in levels:
                a.axhline(l, color="#898781", lw=0.8, ls=":")
            for x in s["limits"]:
                if x["path"] == p:
                    a.plot([x["from"], x["to"]], [x.get("above", x.get("below"))] * 2, color="#e34948", lw=2.5, solid_capstyle="butt")
            if n:
                for c, col in zip(group, (LOW, HIGH)):
                    v = dict(todo)[c][n]
                    a.plot(*curve(nets[c], p), color=col if v > 0 else LOW, lw=1.6, label="%+.4g mm" % v if n in FROM_DRAWN else "%.4g %s" % (base[n] + v, VARY[n][1]))
            elif group:
                every = np.stack([curve(nets[c], p)[1] for c in group])
                a.fill_between(g, every.min(axis=0), every.max(axis=0), color="#86b6ef", lw=0, label="between all %d %s" % (len(group), "corners" if group is corner else "boards"))
                for c in chance if group is chance and len(chance) <= 60 else ():
                    a.plot(*curve(nets[c], p), color=HIGH, lw=0.5, alpha=0.5)
            a.plot(g, y0, color=INK, lw=1.3, label="nominal")
            a.set(ylim=(max(-60, y0.min() - 5), 3), xlim=(g[0], g[-1]))
            _plain(a, "%s: %s" % (p, name), "GHz", "dB" if a is row[0] else "")
            a.legend(frameon=False, fontsize=8, loc="lower center")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def bars(rows, path):
    """The shift of each result at the limits of each parameter, the largest first."""
    from study import VARY
    rows = [r for r in rows if any(v.get("slope") is not None for v in r["parameters"].values())]
    if not rows:
        return False
    wide = 3
    high = -(-len(rows) // wide)
    n = len(rows[0]["parameters"])
    plt, fig, ax = _figure(high, wide, figsize=(14, high * (1.0 + 0.42 * n) + 0.4), squeeze=False)
    for a in ax.flat[len(rows):]:
        a.set_visible(False)
    for a, r in zip(ax.flat, rows):
        v = sorted(((k, x) for k, x in r["parameters"].items() if x.get("slope") is not None), key=lambda i: max(abs(i[1]["low"]), abs(i[1]["high"])))
        f, unit = (1000, "MHz") if r["unit"] == "GHz" else (1, "dB")
        if r["mesh"] is not None:
            a.axvspan(-f * r["mesh"], f * r["mesh"], color="#d9d8d2", lw=0, zorder=0)
        for i, (k, x) in enumerate(v):
            for e, col in (("low", LOW), ("high", HIGH)):
                a.barh(i + (0.19 if e == "high" else -0.19), f * x[e], 0.34, color=col, zorder=2)
        far = max([abs(f * x[e]) for _, x in v for e in ("low", "high")] + [1e-6])
        a.set(yticks=range(len(v)), xlim=(-1.12 * far, 1.12 * far))
        _plain(a, "%s: %.4g %s" % (r["result"], r["nominal"], r["unit"]), "shift, " + unit)
        a.set_yticklabels([VARY[k][0] for k, _ in v], fontsize=8.5)
        a.axvline(0, color=INK, lw=0.8)
        a.grid(axis="y", visible=False)
    fig.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=c) for c in (LOW, HIGH, "#d9d8d2")], labels=["parameter at its lower limit", "at its upper limit", "what another mesh does"],
               ncol=3, frameon=False, fontsize=9, loc="upper left")
    fig.tight_layout(rect=(0, 0, 1, 1 - 0.32 / fig.get_figheight()))
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return True


def shift(v, unit):
    return "-" if v is None else "%+.0f MHz" % (1000 * v) if unit == "GHz" else "%+.2f dB" % v


def per(v, unit):
    """Two digits that count, never as 1.8e+02."""
    v, unit = (1000 * v, "MHz") if unit == "GHz" else (v, unit)
    return "%+.*f %s" % (max(0, 1 - int(math.floor(math.log10(abs(v))))) if v else 0, v, unit)


def write(s, d, todo, nets, what, got, rows, met, failed, title, version, out, guess=None):
    import study_yield
    from study import FROM_DRAWN, PARAMETERS, PART, VARY, nominal, single as alone
    base = nominal(d)
    curves(todo, nets, what, s, base, out / "curves.png")
    has_bars = bars(rows, out / "sensitivity.png")
    single = {k: abs(v) for _, k, v in alone(todo)}
    chance = [n for n, _ in todo if n.startswith("random-") and n in got]
    o = ["# %s: tolerance study" % title, "", "Solved with %s: %s. %s GHz. %d of %d cases." % (version, s["native"], s["band"], len(nets), len(todo)) if s.get("native") else
         "Solved with %s, `%s` mesh, %s GHz, %d points%s. %d of %d cases." % (
        version, s["quality"], s["band"], s["points"], ", in the metal box" if d.box else "", len(nets), len(todo)), ""]
    o += [*private([s["solver"]]), "**These are calculations with one solver.** Shifts are more reliable than absolute values, because an error that is the same in all cases drops out.", ""]
    if s["limits"]:
        bad = [n for n in met if min(met[n]) < 0]
        o += ["## Limits of the design", "", "**%s**" % ("All %d cases meet all limits." % len(met) if not bad else "%d of %d cases miss a limit: %s." % (len(bad), len(met), ", ".join(bad))), "",
              "| Limit | Nominal | Worst case | Which |", "| --- | --- | --- | --- |"]
        for i, x in enumerate(s["limits"]):
            w = min(met, key=lambda n: met[n][i])
            o.append("| %s | %+.2f dB | %+.2f dB | %s |" % (limit(x), met["nominal"][i], met[w][i], w))
        o += ["", "Plus: the limit is met, with this much to spare.", ""]
        if guess and guess["share"]:
            o += ["How many boards meet them: [yield, estimated without a solver](#yield-estimated-without-a-solver).", ""]
    o += ["## What varies", "", "| Parameter | Nominal | Limits |", "| --- | --- | --- |"]
    for n, v in single.items():
        u = " " + VARY[n][1] if VARY[n][1] else ""
        o.append("| %s | %s | ±%.4g%s%s |" % (VARY[n][0], "as drawn" if n in FROM_DRAWN else "%.4g%s" % (base[n], u), v, u, "; gaps change the opposite way" if n == "etch" else ""))
    if s["tolerance"].get("scatter", {}).get("on"):
        o.append("| each hole on its own, in x and in y | as drawn | ±%s, only on the random boards |" % str(s["tolerance"]["scatter"]["plus_minus"]).lstrip("±"))
    off = [PARAMETERS[n][0] for n, t in s["tolerance"].items() if not t["on"]]
    o += ["", *(["Switched off: %s." % ", ".join(off), ""] if off else []), "![What changes](geometry.png)", "", ""]
    o += ["## Sensitivity", ""] if single else []
    if has_bars:
        o += ["![Shift of each result at the limits](sensitivity.png)", ""]
    names = list(single)
    if names:
        o += ["Shift from the nominal case at the lower / upper limit of each parameter:", "",
              "| Result | Nominal | %s | Other mesh | All at once, at worst | Likely |" % " | ".join(VARY[n][0] for n in names), "| --- |" + " --- |" * (len(names) + 4)]
        small = bent = False
        for r in rows:
            cell = []
            for n in names:
                v = r["parameters"].get(n, {})
                t = "%s / %s" % (shift(v.get("low"), r["unit"]), shift(v.get("high"), r["unit"]))
                if v.get("slope") is not None and r["mesh"] is not None and max(abs(v["low"]), abs(v["high"])) < 2 * r["mesh"]:
                    t, small = "(%s)" % t, True
                elif v.get("bent"):
                    t, bent = t + " ~", True
                cell.append(t)
            o.append("| %s | %.4g %s | %s | %s | %s | %s |" % (r["result"], r["nominal"], r["unit"], " | ".join(cell), "-" if r["mesh"] is None else shift(r["mesh"], r["unit"]).replace("+", "±"),
                                                           "%s to %s" % tuple(shift(v, r["unit"]) for v in r["sum"]) if "sum" in r else "-", shift(r["rss"], r["unit"]).replace("+", "±") if "rss" in r else "-"))
        o += ["", "- **Levels** count down from the best value of the nominal case (from 0 dB for S11), and stay the same in all cases."]
        o += ["- **Other mesh**: the nominal board once more, with cells %s. " % ("half as large" if s.get("native") else "7 % smaller") + ("Shifts in brackets are less than twice that: too small to rely on." if small else "No shift is less than twice that.")] if any(r["mesh"] is not None for r in rows) else []
        o += ["- **~**: the two limits do not shift by about the same amount to opposite sides, so there is no simple slope."] if bent else []
        o += ["- **At worst**: all shifts added up. **Likely**: the square root of the sum of their squares, for parameters that vary independently.", "", "Per unit:", "",
              "| Result | %s |" % " | ".join("%s, per %s" % (VARY[n][0], {"height": "0.01 mm", "etch": "0.01 mm", "er": "0.01", "tand": "0.001", "copper": "0.01 mm"}.get(n, "1 % of its value" if n in PART else "0.01 mm" if VARY[n][1] else "0.01")) for n in names), "| --- |" + " --- |" * len(names)]
        for r in rows:
            o.append("| %s | %s |" % (r["result"], " | ".join(per(v["slope"] * (0.001 if n == "tand" else 0.01 * (base[n] if n in PART else 1)), r["unit"]) if (v := r["parameters"].get(n, {})).get("slope") is not None else "-" for n in names)))
    if chance:
        import statistics
        o += ["", "## Random boards", "", "%d boards on which everything that varies has a random value, %s. Seed %d." % (
            len(chance), "bell curve with the limits at 3 sigma" if s["distribution"] == "normal" else "every value inside the limits as likely", s["seed"]), ""]
        if s["limits"]:
            good = sum(min(met[n]) >= 0 for n in chance)
            o += ["**%d of %d random boards meet all limits.**" % (good, len(chance)), ""]
        o += ["| Result | Nominal | Mean shift | Standard deviation | Lowest | Highest |", "| --- | --- | --- | --- | --- | --- |"]
        for r in rows:
            v = [got[n][r["result"]] - r["nominal"] for n in chance if got[n][r["result"]] is not None]
            if len(v) > 1:
                o.append("| %s | %.4g %s | %s | %s | %s | %s |" % (r["result"], r["nominal"], r["unit"], shift(statistics.mean(v), r["unit"]), shift(statistics.stdev(v), r["unit"]).replace("+", ""), shift(min(v), r["unit"]), shift(max(v), r["unit"])))
        if len(chance) < 30:
            o += ["", "With %d boards the standard deviation is only known within about %.0f %%." % (len(chance), 100 / math.sqrt(2 * max(1, len(chance) - 1)))]
    if guess:
        study_yield.picture(guess, out / "yield.png")
        o += study_yield.text(guess)
    o += ["", "## Curves", "", "![Curves](curves.png)", ""]
    corner = [n for n, _ in todo if n.startswith("corner_") and n in got]
    if corner:
        o += ["## Corners", "", "All parameters at their limits together, solved. The sum of the single shifts beside it shows whether they simply add up.", "", "| Result | Solved | Sum of single shifts |", "| --- | --- | --- |"]
        for r in rows:
            v = [got[n][r["result"]] - r["nominal"] for n in corner if got[n][r["result"]] is not None]
            if v:
                o.append("| %s | %s to %s%s | %s |" % (r["result"], shift(min(v), r["unit"]), shift(max(v), r["unit"]), " (%d not found)" % (len(corner) - len(v)) if len(v) < len(corner) else "",
                                                   "%s to %s" % tuple(shift(x, r["unit"]) for x in r["sum"]) if "sum" in r else "-"))
        o.append("")
    if failed:
        o += ["## Cases without a result", ""] + ["- `%s`: %s" % f for f in failed.items()] + [""]
    if d.warnings:
        o += ["## Warnings about the board", ""] + ["- " + w for w in d.warnings] + [""]
    o += ["## Files", "", "`results.csv`: every case. `study.toml`: the settings, to run it again. `../cases/<name>/`: board and Touchstone file of each case of the last run."]
    return finish(o, out)


def finish(o, out, name=None):
    """Write the lines as the report of this folder, and its PDF if that can be made here."""
    f = out / ((name or out.name) + ".md")
    f.write_text("\n".join(o) + "\n", encoding="utf-8")
    git = lambda *a: subprocess.run(["git", "-C", str(out), *a], capture_output=True).returncode == 0 if shutil.which("git") else False
    pdf = f.with_suffix(".pdf")
    if shutil.which("report-pdf"):                               # pandoc and a browser: nicer pages. It writes nothing into a Git repository, so that no PDF gets committed
        inside = git("rev-parse", "--git-dir")
        if inside and not git("check-ignore", "-q", str(f)):
            return f
        with tempfile.TemporaryDirectory() as t:                 # a folder that Git ignores is safe: made elsewhere and moved
            first = Path(t) / (f.stem + ".pdf")
            if subprocess.run(["report-pdf", str(f), "-o", str(first)], capture_output=True).returncode == 0:
                shutil.move(first, pdf)
                return pdf
    import simple_pdf
    try:
        simple_pdf.make(f, pdf)
        return pdf
    except Exception as e:                                       # the report itself is there: a page that cannot be drawn must not spoil a run of hours
        pdf.unlink(missing_ok=True)
        print("NOTE: no PDF of the report: %s: %s" % (type(e).__name__, e))
    return f
