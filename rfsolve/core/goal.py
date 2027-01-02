"""`rfsolve sweep --goal`: the value of one size or part that puts a band edge at a wanted frequency.

The nominal value and both ends of the range are solved first. If the goal lies between two solved values, the next value comes from a smooth monotone curve (PCHIP, scipy) through the
solved ones, read backwards: the value over the frequency. It always lies between the two values around the goal, so the search cannot run away.
"""
import math
import re

MOST = 8                                                                    # values after the first three
WITHIN = {"edge": 0.001, "centre": 0.001, "width": 0.01}                    # parts of the goal: near enough
WORDS = {"rising": "rising", "falling": "falling", "centre": "centre", "center": "centre", "width": "width"}
FORM = re.compile(r"\s*(S[1-9][1-9])\s*,?\s*(?:at\s*)?[-−]?\s*([\d.]+)\s*(?:dB)?\s*,?\s*(rising|falling|centre|center|width)?(?:\s+edge)?\s*=\s*([\d.]+)\s*(GHz|MHz)?\s*", re.I)


def read(text):
    """"S21 -20 dB rising = 4.6 GHz" as (path, level below the best, word or "", GHz)."""
    m = FORM.fullmatch(text)
    try:
        level, ghz = float(m[2]), float(m[4]) / (1e3 if (m[5] or "").lower() == "mhz" else 1)
        if level <= 0 or ghz <= 0:
            raise ValueError
    except (TypeError, ValueError):
        raise SystemExit('--goal "%s" is not understood. Examples: "S21 -3 dB falling = 5.6 GHz", "S21 -20 centre = 2.45", "S11 -10 width = 90 MHz". The dB count down from the best value, and from 0 dB for S11' % text)
    return m[1].upper(), level, WORDS.get((m[3] or "").lower(), ""), ghz


def ends(text):
    """A range "7:9mm" as the list "7,9mm", which a sweep understands. Anything else stays."""
    m = re.fullmatch(r"\s*([-+\d.eE]+)\s*[a-zA-Zµ]*\s*:\s*([-+\d.eE]+)\s*([a-zA-Zµ]*)\s*", str(text))
    return "%s,%s%s" % m.groups() if m else text


def edge(text, what, g=None):
    """The name of the result that the goal means. Of several that fit, the one that is nearest to the goal in the nominal board."""
    path, level, word, ghz = read(text)
    fit = {n: v for n, v in what.items() if n.startswith("%s −%g dB" % (path, level)) and v[1] in WITHIN and (not word and v[1] == "edge" or word == v[1] or v[1] == "edge" and "%s edge" % word in n)}
    if not fit:
        there = [n for n in what if n.startswith(path) and what[n][1] in WITHIN]
        raise SystemExit('--goal "%s": the nominal board has no such edge in this band. %s' % (text, "It has: " + "; ".join(there) if there else "Its %s does not pass that level. Take a wider band or another level" % path))
    at = lambda v: v[3][0] if v[1] == "edge" else (v[3][0][0] + v[3][1][0]) / 2 if v[1] == "centre" else v[3][1][0] - v[3][0][0]
    return min(fit, key=lambda n: abs(at(fit[n]) - ghz))


def rounded(x, size, length):
    """A length to 1 µm; a part, or a number without a unit, to four digits."""
    return round(x, 6) if length else float("%.4g" % x) if size else x


def following(got, goal, near, tidy):
    """The next value to solve, or None: the goal is not between two solved values, or no value is left between them. got: {value: frequency or None}; near: the nominal value.

    An edge can get lost when a value is far from the one before. Then the value half way to it comes next, if the edge moves towards the goal on that side."""
    from scipy.interpolate import PchipInterpolator
    p = sorted((x, f) for x, f in got.items() if f is not None)
    around = [i for i in range(len(p) - 1) if (p[i][1] - goal) * (p[i + 1][1] - goal) < 0]
    if not around:
        for side in (p, p[::-1]):                                           # its first point is the outermost one where the edge is known
            out = [x for x, f in got.items() if f is None and (x < side[0][0]) == (side is p)] if len(p) > 1 else []
            if out and (side[0][1] > side[1][1]) == (goal > side[0][1]):
                x = tidy((side[0][0] + (max(out) if side is p else min(out))) / 2)
                return x if not any(math.isclose(x, k, rel_tol=1e-9) for k in got) else None
        return None
    i = min(around, key=lambda i: min(abs(p[i][0] - near), abs(p[i + 1][0] - near)))
    up, a, b = p[i + 1][1] > p[i][1], i, i + 1                              # the stretch around the goal on which the frequency goes one way
    while a and (p[a][1] > p[a - 1][1]) == up and p[a][1] != p[a - 1][1]:
        a -= 1
    while b < len(p) - 1 and (p[b + 1][1] > p[b][1]) == up and p[b + 1][1] != p[b][1]:
        b += 1
    line = sorted((f, x) for x, f in p[a:b + 1])
    x = tidy(float(PchipInterpolator(*zip(*line))(goal)))
    lo, hi = p[i][0], p[i + 1][0]
    if not lo < x < hi:
        x = tidy((lo + hi) / 2)
    return x if lo < x < hi and not any(math.isclose(x, k, rel_tol=1e-9) for k in got) else None


def search(solve, got, goal, within, near, tidy, tell=lambda *_: None):
    """Ask `solve(value)` for more until one is near enough. It returns {value: frequency or None} of all values: an edge that was lost can be found again once there is a value near it."""
    for _ in range(MOST):
        if any(f is not None and abs(f - goal) <= within for f in got.values()):
            break
        x = following(got, goal, near, tidy)
        if x is None:
            break
        got.update(solve(x))
        tell(x, got[x])
    return got


def answer(text, name, what, got, noise, near):
    """What the report says: {"text", "edge", "goal", "value", "got", "within", "reached", "between", "mesh"}."""
    goal = read(text)[3]
    there = {x: f for x, f in got.items() if f is not None}
    best = min(there, key=lambda x: (abs(there[x] - goal), abs(x - near)))
    within = goal * WITHIN[what[name][1]]
    return dict(text=text, edge=name, goal=goal, value=best, got=there[best], within=within, reached=abs(there[best] - goal) <= within, between=min(there.values()) <= goal <= max(there.values()),
                low=min(there.values()), high=max(there.values()), lost=len(got) - len(there), mesh=noise)


def sentences(r, n, shown, nominal):
    """The answer in plain words, for the terminal and the report."""
    o = ["**%s = %s** puts “%s” at %.5g GHz. The goal is %.5g GHz: %+.4g MHz off." % (n, shown(r["value"]), r["edge"], r["got"], r["goal"], 1e3 * (r["got"] - r["goal"]))]
    if not r["reached"]:
        o = ["**The goal is not reached.** " + ("It lies between solved values, but no value came within %.3g MHz." % (1e3 * r["within"]) if r["between"] else
             "In this range “%s” goes only from %.5g to %.5g GHz, and the goal is %.5g GHz. Take a wider range, or change another size." % (r["edge"], r["low"], r["high"], r["goal"])),
             "Nearest: " + o[0][:1].lower() + o[0][1:] if not o[0].startswith("**") else "Nearest: " + o[0]]
    if r["lost"]:
        o.append("In %d of the cases this edge was not found." % r["lost"])
    if r["mesh"] is not None:
        o.append("Cells 7 %% smaller move this edge by %s in the nominal board%s." % (("%.3g MHz" % (1e3 * r["mesh"]), ", so do not trust the answer to more than that") if r["mesh"] > r["within"] else ("less than %.3g MHz" % (1e3 * r["within"]), "")))
    return o + ["Drawn now: %s. Check the answer with `--quality fine` or another solver before you order boards." % shown(nominal)]
