"""Yield without a solver: thousands of random boards from the cases that a study solves anyway.

For each result and parameter a curve goes through the three solved points: lower limit, nominal, upper limit. A board is the nominal one plus the sum of these shifts.
A limit of the design is not fitted as a margin in dB, which is not smooth, but by the band edges at the level of the limit.
"""
import statistics

BOARDS = 10000
ENOUGH = 10                                                                  # solved random boards that can judge the estimate
SHOWN = {"GHz": 0.0005, "dB": 0.005}                                         # a miss that would be shown as 0 is none: a result that does not move has only noise
FIFTH = 0.2                                                                  # the estimate may miss a solved board by this part of their spread


def bends(got, on, name):
    """{parameter: (a, b)}, the shift a*u + b*u² with u = -1 and 1 at the limits. Or a sentence: why not."""
    base, out = got["nominal"][name], {}
    for n in on:
        ends = [got.get("%s-%s" % (n, w), {}).get(name) for w in ("low", "high")]
        if base is None or None in ends:
            return "there is no value at both limits of `%s`" % n
        low, high = (v - base for v in ends)
        out[n] = ((high - low) / 2, (high + low) / 2)
    return out


def at(base, fit, on, change):
    return base + sum(a * u + b * u * u for n, (a, b) in fit.items() for u in (change.get(n, 0) / on[n],))


def edges_of(net, x):
    """The band edges that decide one limit of the design, in the nominal board: [((GHz, rising?), "<=" or ">=", GHz)]. Or a sentence: why not."""
    from study import crossings, curve
    g, y = curve(net, x["path"])
    level = x.get("above", x.get("below"))
    above = "above" in x
    marks = crossings(g, y, level)
    ends = [None, *marks, None]                                              # None: the end of the solved band
    parts = [(a, b) for a, b in zip(ends, ends[1:]) if ((a[1] if a else y[0] >= level) == above)
             and (a is None or a[0] < x["to"]) and (b is None or b[0] > x["from"])]      # where the limit is met, as far as it reaches into its range
    if len(parts) != 1:
        return "the nominal curve is %s at %g dB" % ("nowhere good" if not parts else "good in %d separate parts" % len(parts), level)
    a, b = parts[0]
    out = [(a, "<=", x["from"])] * (a is not None) + [(b, ">=", x["to"])] * (b is not None)
    return out or "the curve does not cross %g dB, so there is no edge to follow" % level


def meets(value, sign, wanted, off=0.0):
    """off: so much GHz to the bad side."""
    return value + off <= wanted if sign == "<=" else value - off >= wanted


def estimate(s, d, todo, nets, got, what, met):
    """All that the report says about it, or None if no parameter has limits."""
    import study
    on, scatter = study.amounts(s, d)
    if not on:
        return None
    todo, solved = dict(todo), [n for n, _ in todo if n.startswith("random-") and n in got]
    drawn = study.random_boards(s, on, scatter, len(d.vias), BOARDS)

    def one(name, unit, values, kind):
        """One result: values is {case: number or None}."""
        fit = bends({n: {name: v} for n, v in values.items()}, on, name)
        r = dict(result=name, unit=unit, kind=kind, nominal=values["nominal"], why=fit if isinstance(fit, str) else None, off=None, spread=None, solved=[values[n] for n in solved if values[n] is not None])
        if r["why"]:
            return r
        pairs = [(values[n], at(r["nominal"], fit, on, todo[n])) for n in solved if values[n] is not None]
        if pairs:
            r["off"], r["spread"] = max(abs(a - b) for a, b in pairs), max(a for a, _ in pairs) - min(a for a, _ in pairs)
        if len(pairs) < len(solved):
            r["why"] = "it was not found on %d of the solved random boards" % (len(solved) - len(pairs))
        elif len(pairs) >= ENOUGH and r["off"] > FIFTH * r["spread"] and r["off"] > SHOWN[unit]:
            r["why"] = "it misses a solved board by %.1f %% of their spread" % (100 * r["off"] / r["spread"])
        r["boards"] = [at(r["nominal"], fit, on, c) for c in drawn]
        return r

    out = dict(on=on, scatter=bool(scatter), checked=len(solved), results=[one(n, v[4], {c: got[c][n] for c in got}, v[1]) for n, v in what.items()], limits=[], share=None)
    good = {k: [True] * BOARDS for k in ("likely", "worst", "best")}
    for i, x in enumerate(s["limits"]):
        found = edges_of(nets["nominal"], x)
        l = dict(limit=x, why=found if isinstance(found, str) else None, edges=[], solved=None)
        out["limits"].append(l)
        if l["why"]:
            continue
        level = x.get("above", x.get("below"))
        follow = {"e%d" % k: (x["path"], "edge", level, e, "GHz") for k, (e, _, _) in enumerate(found)}
        seen = {c: study.measure(nets[c], follow) for c in nets}
        for k, (e, sign, wanted) in enumerate(found):
            r = one("%s at %s dB absolute, %s edge" % (x["path"], ("%g" % level).replace("-", "−"), "rising" if e[1] else "falling"), "GHz", {c: v["e%d" % k] for c, v in seen.items()}, "edge")
            l["edges"].append(dict(r, sign=sign, wanted=wanted))
        l["why"] = next(("%s: %s" % (r["result"], r["why"]) for r in l["edges"] if r["why"]), None)
        # another part of the curve can decide: then the edges and the curve disagree on a board that is solved
        other = [c for c in nets if c != "mesh" and not c.startswith("random-") and not l["why"] and abs(met[c][i]) > 0.05
                 and all(meets(seen[c]["e%d" % k], sign, wanted) for k, (_, sign, wanted) in enumerate(found)) != (met[c][i] > 0) if None not in seen[c].values()]
        if other:
            l["why"] = "in the case `%s` another part of the curve decides" % other[0]
        if l["why"]:
            continue
        for key, f in (("likely", 0), ("worst", 1), ("best", -1)):
            ok = [all(meets(v, r["sign"], r["wanted"], f * (r["off"] or 0)) for v, r in zip(row, l["edges"])) for row in zip(*(r["boards"] for r in l["edges"]))]
            l[key] = sum(ok) / BOARDS
            good[key] = [a and b for a, b in zip(good[key], ok)]
        l["solved"] = sum(met[n][i] >= 0 for n in solved)
    if any(not l["why"] for l in out["limits"]):
        out["share"] = {k: sum(v) / BOARDS for k, v in good.items()}
    return out


# ---- what the report says

def percent(v):
    return "more than 99 %" if v > 0.99 else "less than 1 %" if v < 0.01 else "%.0f %%" % (100 * v)


def share(l, checked):
    """With solved boards to compare: the range that the largest miss allows."""
    a, b = percent(l["worst"]), percent(l["best"])
    likely = percent(l["likely"])
    return ("up to " + b if "less" in a else a + " or more" if "more" in b else "%s to %s" % (a, b)) if checked and a != b else likely if "than" in likely else "about " + likely


def rounded(v, unit, off):
    """No more digits than the check supports: 10 MHz steps if a solved board was missed by 10 MHz or more. Without a check two digits."""
    import math
    v, off, least = (1000 * v, 1000 * off if off else off, 1.0) if unit == "GHz" else (v, off, 0.01)
    size = off if off is not None else abs(v) / 10
    step = max(least, 10.0 ** math.floor(math.log10(size))) if size > 0 else least
    v = round(v / step) * step
    return "%.0f MHz" % v if unit == "GHz" else "%.2f dB" % v


def text(e):
    """The section of the report."""
    from study_report import limit
    from study import VARY
    checked = e["checked"]
    o = ["", "## Yield, estimated without a solver", "", "**An estimate, not a solution:** %d random boards, from a fit to the nominal case and the two limits of each parameter (%s) of this one solver. The shifts are taken to add up." % (
        BOARDS, ", ".join(VARY[n][0] for n in e["on"])), ""]
    if e["scatter"]:
        o += ["**Each hole on its own is left out here:** it has no limits to fit. The solved random boards have it, so the comparison with them contains it.", ""]
    if e["share"]:
        some = [l for l in e["limits"] if l["why"]]
        o += ["**%s of the boards meet %s.**" % (share(e["share"], checked).capitalize(), "all limits of the design" if not some else "the limits that can be estimated, %d of %d" % (len(e["limits"]) - len(some), len(e["limits"]))), ""]
    if e["limits"]:
        o += ["| Limit | Estimated share |%s" % (" Solved random boards |" if checked else ""), "| --- | --- |" + (" --- |" if checked else "")]
        for l in e["limits"]:
            o.append("| %s | %s |%s" % (limit(l["limit"]), "cannot be estimated: " + l["why"] if l["why"] else share(l, checked), (" %s |" % ("-" if l["solved"] is None else "%d of %d" % (l["solved"], checked))) if checked else ""))
        o += ["", "A limit is followed by the band edge at its level, not by its margin in dB. A ripple that appears only on some boards is not seen.%s" % (
            " Two numbers: every edge moved to the bad or the good side by the largest miss below." if checked and e["share"] else ""), ""]
    if not checked:
        o += ["**Not checked here.** `--random 20` solves 20 of these boards and compares.", ""]
    rows = [*e["results"], *(r for l in e["limits"] for r in l["edges"])]
    o += ["![Estimated boards](yield.png)", ""] if any(not r["why"] and r["kind"] == "edge" for r in rows) else []
    o += ["| Result | Nominal | Standard deviation | 95 %% of the boards |%s" % (" Largest miss | Spread of the solved boards |" if checked else ""), "| --- |" + " --- |" * (5 if checked else 3)]
    for r in {r["result"]: r for r in rows}.values():
        cell = ["not estimated: %s" % r["why"], "-"]
        if not r["why"]:
            v = sorted(x - r["nominal"] for x in r["boards"])
            sign = lambda x: ("+" if x >= 0 else "-") + rounded(abs(x), r["unit"], r["off"])
            cell = [rounded(statistics.pstdev(v), r["unit"], r["off"]), "%s to %s" % (sign(v[int(0.025 * len(v))]), sign(v[int(0.975 * len(v)) - 1]))]
        if checked:
            cell += ["-", "-"] if r["off"] is None else [rounded(r["off"], r["unit"], 0), rounded(r["spread"], r["unit"], 0)]
        o.append("| %s | %s | %s |" % (r["result"], "-" if r["nominal"] is None else "%.4g %s" % (r["nominal"], r["unit"]), " | ".join(cell)))
    if checked:
        bad = [r["result"] for r in rows if r["why"]]
        o += ["", "**Check:** exactly the %d solved random boards, estimated. Largest miss: the largest difference between the two. Spread: largest minus smallest solved value. %s" % (
            checked, "With fewer than %d solved boards this says little." % ENOUGH if checked < ENOUGH else "The estimate counts if it misses no board by more than a fifth of the spread. "
            + ("It does for all results." if not bad else "It fails for %d of %d: there only the solved boards count." % (len(bad), len(rows))))]
    return o


def picture(e, path):
    """How the band edges of the estimated boards spread, with the solved ones and the limits of the design."""
    from study_report import HIGH, INK, _figure, _plain
    rows = [r for l in e["limits"] if not l["why"] for r in l["edges"]]
    rows += [r for r in e["results"] if r["kind"] == "edge" and not r["why"]]
    if not rows:
        return False
    wide = min(4, len(rows))
    high = -(-len(rows) // wide)
    plt, fig, ax = _figure(high, wide, figsize=(max(7, 3.6 * wide), 2.7 * high + 0.4), squeeze=False)
    for a in ax.flat[len(rows):]:
        a.set_visible(False)
    for a, r in zip(ax.flat, rows):
        n, _, _ = a.hist(r["boards"], bins=50, color="#86b6ef", label="estimated boards")
        a.axvline(r["nominal"], color=INK, lw=1.2, label="nominal")
        if r["solved"]:
            a.plot(r["solved"], [-0.06 * max(n)] * len(r["solved"]), "|", color=HIGH, ms=9, mew=1.4, label="solved random boards")
        if "wanted" in r:
            a.axvline(r["wanted"], color="#e34948", lw=2, label="limit of the design")
            low, up = a.get_xlim()
            a.axvspan(*((r["wanted"], max(up, r["wanted"])) if r["sign"] == "<=" else (min(low, r["wanted"]), r["wanted"])), color="#e34948", alpha=0.12, lw=0)
            a.set_xlim(low, up)
        _plain(a, r["result"], "GHz")
        a.set_yticks([])
        a.ticklabel_format(axis="x", useOffset=False)
        a.locator_params(axis="x", nbins=5)
    names = {}
    for a in ax.flat[:len(rows)]:
        names.update({t: h for h, t in zip(*a.get_legend_handles_labels())})
    fig.legend(names.values(), names, ncol=len(names), frameon=False, fontsize=9, loc="upper left")
    fig.tight_layout(rect=(0, 0, 1, 1 - 0.32 / fig.get_figheight()))
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return True
