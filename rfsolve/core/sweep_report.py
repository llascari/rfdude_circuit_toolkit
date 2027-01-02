"""Report of a parameter sweep: the copper at both ends of each sweep, the curves, and every result over the value."""
from report import private
from study_report import GRID, HIGH, INK, LOW, PAPER, SOFT, _figure, _outline, _plain, finish, mark_parts, per, shift  # noqa: F401

SHADES = ["#b7d3f6", "#86b6ef", "#5598e7", "#2a78d6", "#1c5cab", "#104281", "#0d366b"]     # small to large


def shown(v, s=None, name=None):
    """A value as it was typed: in the unit of its sweep, else in mm for what must be a length."""
    from sweep import LENGTH, values
    if hasattr(v, "label"):
        return v.label
    unit = values(s["sweep"][name]["values"])[1] if s and name in s["sweep"] else "mm"
    return "%.5g %s" % (v / LENGTH[unit], unit) if unit else "%.5g" % v


def swept(todo, names, s):
    """{name: [(value, case)]} of the names that change alone, the nominal value in its place."""
    out = {}
    for case, c in todo:
        if len(c) == 1:
            (n, v), = c.items()
            out.setdefault(n, [(names[n][1], "nominal")]).append((v, case))
    return {n: sorted(v) for n, v in out.items()}


def _colour(i, n):
    return SHADES[round(i * (len(SHADES) - 1) / max(1, n - 1))]


def geometry(todo, drawn, names, title, path, s):
    """The nominal copper with the smallest and the largest value of each name on top."""
    from picture import patch
    from shapely.affinity import translate
    first = lambda d: next(p for p in d.ports if p["name"] == drawn["nominal"].ports[0]["name"])
    p1 = first(drawn["nominal"])
    # Qucs-RFlayout puts each board at its own place: lay port 1 on port 1
    laid = {c: translate(b.copper, p1["x"] - first(b)["x"], p1["y"] - first(b)["y"]) for c, b in drawn.items()}
    groups = swept(todo, names, s)
    there = [n for n in dict.fromkeys(k for _, c in todo for k in c) if len(names[n]) > 3]         # R, L and C: the copper stays, so all of them are in one picture
    groups = {n: v for n, v in groups.items() if n not in there}
    if there and not any(set(c) - set(there) for _, c in todo):
        groups["The copper stays. The parts that change"] = [(0, "nominal"), (1, "nominal")]
    groups = groups or {"every combination": [(0, todo[0][0]), (1, todo[-1][0])]}
    plt, fig, ax = _figure(1, len(groups), figsize=(max(7, 6.5 * len(groups)), 4.8), squeeze=False)
    for a, (n, line) in zip(ax[0], groups.items()):
        for p in drawn["nominal"].copper.geoms:
            a.add_patch(patch(p, fc="#c98500", ec="none", alpha=0.45))
        _outline(a, drawn["nominal"].copper, color=INK, lw=1, label="nominal")
        for (v, case), col in ((line[0], LOW), (line[-1], HIGH)):
            if case != "nominal":
                _outline(a, laid[case], color=col, lw=1.4, label="%s = %s" % (n, shown(v, s, n)) if n in names else case)
        mark_parts(a, drawn["nominal"], there)
        b = [laid[c].bounds for _, c in line] + [drawn["nominal"].copper.bounds]
        m = 0.05 * max(max(x[2] for x in b) - min(x[0] for x in b), max(x[3] for x in b) - min(x[1] for x in b))
        high = max(x[3] for x in b)
        a.set(xlim=(min(x[0] for x in b) - m, max(x[2] for x in b) + m), ylim=(min(x[1] for x in b) - m, high + m + 0.25 * (high - min(x[1] for x in b))), aspect="equal")
        _plain(a, n, "mm", "mm")
        a.legend(frameon=False, fontsize=8, loc="upper center", ncol=3)
    fig.suptitle(title + ": what changes", x=0.01, ha="left", fontsize=12, color=INK)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def curves(todo, nets, what, names, s, path):
    from study import curve
    paths = list(dict.fromkeys(v[0] for v in what.values()))
    groups = swept(todo, names, s) if not s["grid"] else {}
    case = s.get("found", {}).get("case")
    if case and any(len(c) > 1 for _, c in todo):
        groups["the answer"] = [(0, "nominal")] + [(1, case)] * (case != "nominal")
    elif any(len(c) > 1 for _, c in todo) or not groups:
        groups = {"every combination": [(i, c) for i, (c, _) in enumerate(todo)]}
    plt, fig, ax = _figure(len(paths), len(groups), figsize=(max(7, 6 * len(groups)), 4 * len(paths)), squeeze=False, sharey="row", sharex=True)
    for row, p in zip(ax, paths):
        for a, (n, line) in zip(row, groups.items()):
            for i, (v, case) in enumerate(line):
                g, y = curve(nets[case], p)
                if case != "nominal":
                    few = len(line) <= 8 or i in (0, len(line) - 1)
                    a.plot(g, y, color=_colour(i, len(line)), lw=1.4, label=(shown(v, s, n) if n in names else n if n == "the answer" else None) if few else None)
            g, y = curve(nets["nominal"], p)
            a.plot(g, y, color=INK, lw=1.5, ls="--", label="nominal" + (", " + shown(names[n][1], s, n) if n in names else ""))
            a.set(ylim=(max(-60, y.min() - 5), 3), xlim=(g[0], g[-1]))
            _plain(a, "%s: %s" % (p, n), "GHz", "dB" if a is row[0] else "")
            a.legend(frameon=False, fontsize=8, loc="best")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def over(todo, got, what, noise, names, s, out):
    """One picture for each name: every result over its value. Returns the names that have one."""
    from sweep import LENGTH, values
    rows = [r for r in what if got["nominal"][r] is not None]
    groups = swept(todo, names, s) if rows else {}
    for n, line in groups.items():
        unit, wide = values(s["sweep"][n]["values"])[1], 3
        high = -(-len(rows) // wide)
        plt, fig, ax = _figure(high, wide, figsize=(14, 2.7 * high + 0.3), squeeze=False)
        for a in ax.flat[len(rows):]:
            a.set_visible(False)
        for a, r in zip(ax.flat, rows):
            points = [(v / LENGTH[unit], got[c][r]) for v, c in line if got[c][r] is not None]
            a.plot(*zip(*points), color=HIGH, lw=1.6, marker="o", ms=5)
            y0 = got["nominal"][r]
            a.plot(names[n][1] / LENGTH[unit], y0, "o", color=INK, ms=6.5, zorder=3)
            if r in noise:
                a.axhspan(y0 - noise[r], y0 + noise[r], color="#d9d8d2", lw=0, zorder=0)
            _plain(a, r, "%s, %s" % (n, unit) if unit and unit != "file" else n, what[r][4])
            if unit == "file":
                a.set_xlim(-0.5, len(line) - 0.5)
                a.set_xticks([v for v, _ in line], [v.label for v, _ in line], rotation=20, ha="right", fontsize=7)
        fig.tight_layout()
        fig.savefig(out / ("results_%s.png" % n), dpi=110)
        plt.close(fig)
    return list(groups)


def designs(kept, names, s, title, out, source):
    """Where each design is, and how to go on with it."""
    on = list(dict.fromkeys(n for _, c in kept for n in c))
    o = ["## Designs", "", "Each one is saved with this report: the board, `circuit.toml` with the values of its parts, and the result." if source[0] == "board" else
         "Each one is saved with this report: the %s with its values, the KiCad board drawn from it, and the result." % source[0], "",
         "| Design | %s | Folder | %s | Result |" % (" | ".join(on), " | ".join(k[0].upper() + k[1:] for k in dict.fromkeys((source[0], "board")))), "| --- |" + " --- |" * (len(on) + 3 + (source[0] != "board"))]
    for case, c in kept:
        here = out / "designs" / case
        link = lambda f: "[%s](<designs/%s/%s>)" % (f.name, case, f.name) if f else "-"
        o.append("| %s | %s | [designs/%s/](<designs/%s/>) | %s |" % (case, " | ".join(("**%s**" if n in c else "%s") % shown(c.get(n, names[n][1]), s, n) for n in on), case, case, " | ".join(
            link(next(iter(sorted(here.glob(title + e))), None)) for e in (*([] if source[0] == "board" else [".sch" if source[0] == "schematic" else ".FCStd"]), ".kicad_pcb", ".s[0-9]*p"))))
    go = s.get("found", {}).get("case") or kept[-1][0]
    if source[0] == "board":
        return o + ["", "**To go on with one:** solve it with other solvers: `rfsolve run designs/%s` in the folder of this report. To take it over, type the bold values into your schematic or board, or put them under `[parts]` in the `circuit.toml` of your design." % go, ""]
    return o + ["", "**To go on with one:** open its %s in %s, or its board in KiCad, or solve it with other solvers: `rfsolve run designs/%s` in the folder of this report. "
                "To take it over into your own %s, type the bold values there." % (*source, go, source[0]), ""]


def write(s, d, todo, nets, what, got, noise, names, failed, title, version, out, kept=(), source=("schematic", "Qucs-S")):
    from sweep import values
    curves(todo, nets, what, names, s, out / "curves.png")
    plotted = over(todo, got, what, noise, names, s, out)
    o = ["# %s: parameter sweep" % title, "", "Solved with %s: %s. %s GHz. %d cases." % (version, s["native"], s["band"], len(todo)) if s.get("native") else
         "Solved with %s, `%s` mesh, %s GHz, %d points. %d cases." % (version, s["quality"], s["band"], s["points"], len(todo)), "", "**These are calculations with one solver.**" if s.get("native") else
         "%s **These are calculations with one solver.**" % ("The parts of the board get other values. The copper is the same in all cases." if source[0] == "board" else "Each board is drawn from the %s with other numbers." % source[0]), "",
         *private([s["solver"]]), *(["## The answer", "", *["- " + x for x in s["found"]["lines"]], ""] if s.get("found") else []),
         "## What varies", "", "| Name | In the %s | Values |" % source[0], "| --- | --- | --- |"]
    for n, v in s["sweep"].items():
        if v["on"]:
            k = next(x for x in names if x.lower() == n.lower())
            o.append("| %s | %s | %s |" % (k, shown(names[k][1], s, n), ", ".join(x.label for x in values(v["values"], n)[0]) if values(v["values"], n)[1] == "file" else v["values"]))
    o += ["", "![What changes](geometry.png)", "", *(designs(kept, names, s, title, out, source) if kept else []), "## Curves", "", "![Curves](curves.png)", ""]
    if plotted:
        o += ["## Results over the value", "", *[x for n in plotted for x in ("![Results over %s](results_%s.png)" % (n, n), "")], "Black: the nominal value.%s" % (" Grey: what cells %s do to it. A smaller change means nothing." % ("half as large" if s.get("native") else "7 % smaller") if noise else ""), ""]
    for n, line in swept(todo, names, s).items():
        o += ["### %s" % n, "", "| Result | %s | Change around nominal |" % " | ".join(shown(v, s, n) + (" (nominal)" if c == "nominal" else "") for v, c in line), "| --- |" + " --- |" * (len(line) + 1)]
        i = [c for _, c in line].index("nominal")
        a, b = line[max(0, i - 1)], line[min(len(line) - 1, i + 1)]
        step = b[0] - a[0]
        length, is_part = names[n][2], len(names[n]) > 3
        for r in what:
            if got["nominal"][r] is None:
                continue
            u, v = got[a[1]][r], got[b[1]][r]
            slope = "-" if u is None or v is None or not step or hasattr(a[0], "label") else per((v - u) / step * 0.01 * names[n][1], what[r][4]) + " per 1 %" if is_part else per((v - u) / step * (1e-5 if length else 1), what[r][4]) + (" per 0.01 mm" if length else " per 1")
            o.append("| %s, %s | %s | %s |" % (r, what[r][4], " | ".join("-" if got[c][r] is None else "%.4g" % got[c][r] for _, c in line), slope))
        o.append("")
    both = [(c, x) for c, x in todo if len(x) > 1]
    if both:
        o += ["## The steps of the search" if s.get("found") else "## Every combination", "", "| Case | %s |" % " | ".join("%s, %s" % (r, v[4]) for r, v in what.items()), "| --- |" + " --- |" * len(what)]
        o += ["| %s | %s |" % (", ".join("%s = %s" % (n, shown(v, s, n)) for n, v in x.items()) or "nominal", " | ".join("-" if got[c][r] is None else "%.4g" % got[c][r] for r in what)) for c, x in todo]
        o.append("")
    if failed:
        o += ["## Cases without a result", ""] + ["- `%s`: %s" % f for f in failed.items()] + [""]
    if d.warnings:
        o += ["## Warnings about the nominal board", ""] + ["- " + w for w in d.warnings] + [""]
    o += ["## Files", "", "`results.csv`: every case. `sweep.toml`: the settings, to run it again. `designs/<design>/`: [every design](#designs)."]
    return finish(o, out)
