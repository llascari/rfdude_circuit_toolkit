"""`rfsolve sweep --goal`: the value of one size or part that puts a band edge at a wanted frequency.

The nominal value and both ends of the range are solved first. If the goal lies between two solved values, the next value comes from a smooth monotone curve (PCHIP, scipy) through the
solved ones, read backwards: the value over the frequency. It always lies between the two values around the goal, so the search cannot run away.

Several sizes or goals, `Together`: each size alone is solved at both ends of its range. A model adds up what each one does, and finds the values that meet all goals best, inside the ranges.
What the solver says there, and the model did not, corrects the model: Broyden's method (C. G. Broyden, 1965, "A class of methods for solving nonlinear simultaneous equations").
"""
import math
import re

MOST = 8                                                                    # values after the first three
TOGETHER = 12                                                               # combinations of several sizes
FINER = ("Cells 7 %% smaller move", "`--quality fine`")                     # the mesh check, and how to solve the answer with a finer mesh
SONNET = ("Cells half as large move", "smaller cells in the project")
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


def several(text):
    """"S21 -3 centre = 5; S21 -3 width = 0.4" as a list of goals."""
    return [x.strip() for x in str(text).split(";") if x.strip()] or [""]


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


class Together:
    """What several sizes do to several results. A point is a tuple with a value for each size; `got` has the results there, each a tuple with a frequency or None for each goal."""

    def __init__(self, near, ranges, goals, within, tidy):
        self.near, self.ranges, self.goals, self.within, self.tidy = tuple(near), list(ranges), goals, within, tidy
        self.got, self.tried = {}, []

    def unit(self, x):
        """A point with each range as 0 to 1."""
        return [(v - lo) / (hi - lo) for v, (lo, hi) in zip(x, self.ranges)]

    def off(self, x):
        """How far from the goals, each as a multiple of what is near enough; None if an edge was not found there."""
        y = self.got.get(x)
        return None if y is None or None in y else [(a - g) / w for a, g, w in zip(y, self.goals, self.within)]

    def best(self):
        """A solved point that meets all goals, or else the one with the least sum of squares of `off`: what `following` looks for too."""
        there = [x for x in self.got if self.off(x) is not None]
        return min(there, key=lambda x: (max(map(abs, self.off(x))) > 1, self.squares(x)))

    def squares(self, x):
        return sum(v * v for v in self.off(x))

    def stuck(self):
        """Did the last two combinations bring nothing, less than 2 % of the sum of squares?"""
        there = [x for x in self.tried if self.off(x) is not None]
        before = [x for x in self.got if self.off(x) is not None and x not in there[-2:]]
        return len(there) > 2 and min(map(self.squares, there[-2:])) > 0.98 * min(map(self.squares, before))

    def reached(self):
        return max(map(abs, self.off(self.best()))) <= 1

    def alone(self, i):
        """[(value, results)] where only size i differs from the nominal point, and every edge was found."""
        return sorted((x[i], y) for x, y in self.got.items() if None not in y and all(a == b for k, (a, b) in enumerate(zip(x, self.near)) if k != i))

    def lost(self):
        """A point to solve first, or None: half way to an end where an edge got lost. Once for each side of each size."""
        for i, n in enumerate(self.near):
            there = {x for x, _ in self.alone(i)}
            for end in self.ranges[i]:
                point = lambda v: tuple(v if k == i else a for k, a in enumerate(self.near))
                if point(end) in self.got and end not in there:
                    half = point(self.tidy(i, (n + end) / 2))
                    if half not in self.got:
                        return half
        return None

    def added(self):
        """The model without a correction, a function of a point in units of the ranges: what each size does alone, added up. And the part of each range where that is known."""
        import numpy as np
        from scipy.interpolate import PchipInterpolator
        base, lines, known = np.array(self.got[self.near], float), [], []
        for i, (lo, hi) in enumerate(self.ranges):
            p = self.alone(i)
            u = [(x - lo) / (hi - lo) for x, _ in p]
            lines.append(PchipInterpolator(u, np.array([y for _, y in p], float) - base) if len(p) > 1 else lambda v: 0 * base)
            known.append((max(0.0, u[0]), min(1.0, u[-1])) if len(p) > 1 else (self.unit(self.near)[i],) * 2)
        return lambda u: base + sum(f(v) for f, v in zip(lines, u)), known

    def following(self):
        """The next point to solve, or None: the best one is solved already."""
        import numpy as np
        from scipy.optimize import least_squares
        x = self.lost()
        if x is not None:
            return x
        model, known = self.added()
        last = self.tried[-1] if self.tried else None
        if last and self.off(last) is None:                                 # no such edge, or no such board: half way back to the best one
            x = tuple(self.tidy(i, (a + b) / 2) for i, (a, b) in enumerate(zip(last, self.best())))
            return x if x not in self.got else None
        at, miss, slope = np.array(self.unit(self.near)), np.zeros(len(self.goals)), np.zeros((len(self.goals), len(self.near)))
        seen = []
        for x in self.tried:                                                # Broyden: the slope of what the model missed, from step to step
            if self.off(x) is None:
                continue
            u = np.array(self.unit(x))
            now, step = np.array(self.got[x]) - model(u), u - at
            if step @ step > 1e-12:
                slope += np.outer(now - miss - slope @ step, step) / (step @ step)
            at, miss = u, now
            seen.append((self.squares(x), u, now))
        if seen:
            _, at, miss = min(seen, key=lambda v: v[0])
        lo, hi = (np.array(v) for v in zip(*known))
        free = hi - lo > 1e-9
        if not free.any():
            return None
        start = np.array(self.unit(self.near))

        def full(v):
            """The point, with the sizes that cannot move at their only place."""
            u = lo.copy()
            u[free] = v
            return u
        # the last part: of several ways to meet the goals, the one that changes least
        far = lambda v: np.concatenate([(model(full(v)) + miss + slope @ (full(v) - at) - self.goals) / self.within, 0.02 * (v - start[free])])
        ways = [least_squares(far, np.clip(s[free], lo[free], hi[free]), bounds=(lo[free], hi[free])) for s in (at, start, (lo + hi) / 2, lo, hi)]
        u = full(min(ways, key=lambda w: w.cost).x)
        x = tuple(float(min(max(self.tidy(i, a + v * (b - a)), a), b)) for i, (v, (a, b)) in enumerate(zip(u, self.ranges)))
        return x if x not in self.got else None

    def search(self, solve, tell=lambda *_: None):
        """Ask `solve(point)` for more. It returns the results of all points: an edge that was lost can be found again from a nearer one."""
        for _ in range(TOGETHER):
            if self.reached() or self.stuck():
                break
            x = self.following()
            if x is None:
                break
            if sum(a != b for a, b in zip(x, self.near)) > 1:
                self.tried.append(x)
            self.got.update(solve(x))
            self.got.setdefault(x, (None,) * len(self.goals))               # no such board
            tell(x, self.got[x])

    def alike(self):
        """Do the sizes move the goals in nearly the same way, so that they cannot be met one by one?"""
        import numpy as np
        model, known = self.added()
        at = np.array(self.unit(self.near))
        m = np.array([model(np.where(np.arange(len(at)) == i, hi, at)) - model(np.where(np.arange(len(at)) == i, lo, at)) for i, (lo, hi) in enumerate(known)]).T / np.array(self.within)[:, None]
        m = m / (np.linalg.norm(m, axis=1, keepdims=True) + 1e-30)
        v = np.linalg.svd(m, compute_uv=False)
        return len(v) > 1 and v[-1] < 0.1 * v[0]


def together(t, sizes, edges, shown, noise, finer=FINER, steps=(), cell=None):
    """The answer for several sizes or goals in plain words. sizes, edges: their names in the order of `t`. shown(i, value): a value as people write it. noise: for each goal, or None. steps: of sizes that go by whole cells."""
    x, off = t.best(), t.off(t.best())
    values = ", ".join("%s = %s" % (n, shown(i, v)) for i, (n, v) in enumerate(zip(sizes, x)))
    good = max(map(abs, off)) <= 1
    met = sum(abs(v) <= 1 for v in off)
    o = ["**%s** meets %s." % (values, "the goal" if len(edges) == 1 else "both goals" if len(edges) == 2 else "all %d goals" % len(edges))] if good else [
        "**The goals are not reached together.** Nearest, by the sum of squares of what each goal is off, in units of what is near enough: **%s**. It meets %d of %d." % (values, met, len(edges))]
    for e, g, y, w, v, m in zip(edges, t.goals, t.got[x], t.within, off, noise):
        o.append("“%s” at %.5g GHz. The goal is %.5g GHz: %+.4g MHz off%s." % (e, y, g, 1e3 * (y - g), "" if abs(v) <= 1 else ", **missed** (near enough is %.3g MHz)" % (1e3 * w)) + (
            "" if m is None else (" " + finer[0] + " it by %s in the nominal board%s.") % (("%.3g MHz" % (1e3 * m), ", so do not trust it to more than that") if m > w else ("less than %.3g MHz" % (1e3 * w), ""))))
    if not good:
        stuck = [(i, v) for i, (v, (lo, hi)) in enumerate(zip(x, t.ranges)) if min(v - lo, hi - v) < 1e-3 * (hi - lo)]
        if stuck:
            o.append("%s at the end of its range: a wider one may help, if the board can be made like that." % ", ".join("%s = %s is" % (sizes[i], shown(i, v)) for i, v in stuck))
        for i, (v, (lo, hi), (a, b)) in enumerate(zip(x, t.ranges, t.added()[1])):
            a, b = (lo + u * (hi - lo) for u in (a, b))
            for end, limit, way in ((a, lo, "below"), (b, hi, "above")):
                if abs(v - end) < 1e-3 * (hi - lo) < abs(end - limit):
                    o.append("%s %s %s was not searched: an edge was not found at the end of the range. If it lies outside the solved band, take a wider band." % (sizes[i], way, shown(i, v)))
        if len(sizes) < len(edges):
            o.append("There are fewer sizes than goals. In general each goal needs a size of its own.")
        elif t.alike():
            o.append("These sizes move the goals in nearly the same way, so they cannot set them one by one. Take another size.")
        o += cells(steps, sizes, shown, cell)
    n = sum(None in y for y in t.got.values())
    if n:
        o.append("In %d of the cases an edge was not found, or the board could not be drawn." % n)
    return dict(reached=good, value=x, lines=o + ["Drawn now: %s. Check the answer with %s or another solver before you order boards." % (", ".join("%s = %s" % (k, shown(i, v)) for i, (k, v) in enumerate(zip(sizes, t.near))), finer[1])])


def answer(text, name, what, got, noise, near):
    """What the report says: {"text", "edge", "goal", "value", "got", "within", "reached", "between", "mesh"}."""
    goal = read(text)[3]
    there = {x: f for x, f in got.items() if f is not None}
    best = min(there, key=lambda x: (abs(there[x] - goal), abs(x - near)))
    within = goal * WITHIN[what[name][1]]
    return dict(text=text, edge=name, goal=goal, value=best, got=there[best], within=within, reached=abs(there[best] - goal) <= within, between=min(there.values()) <= goal <= max(there.values()),
                low=min(there.values()), high=max(there.values()), lost=len(got) - len(there), mesh=noise)


def cells(steps, sizes, shown, cell=None):
    """Why a search with whole cells cannot come nearer. steps: for each size, or None. cell: mm, of a project that is made from a drawing."""
    if cell:
        return ["Sonnet fills whole cells, here %.4g x %.4g mm, so the result moves in steps. If the goal lies between two of them, `--quality fine` makes the cells smaller." % tuple(cell)]
    c = ["%s in steps of %s" % (n, shown(i, v)) for i, (n, v) in enumerate(zip(sizes, steps)) if v]
    return ["Sonnet fills whole cells, so the search goes by them: %s. If the goal lies between two steps, make the cells of the project smaller." % ", ".join(c)] if c else []


def sentences(r, n, shown, nominal, finer=FINER, step=None, cell=None):
    """The answer in plain words, for the terminal and the report. step: of a size that goes by whole cells."""
    o = ["**%s = %s** puts “%s” at %.5g GHz. The goal is %.5g GHz: %+.4g MHz off." % (n, shown(r["value"]), r["edge"], r["got"], r["goal"], 1e3 * (r["got"] - r["goal"]))]
    if not r["reached"]:
        o = ["**The goal is not reached.** " + ("It lies between solved values, but no value came within %.3g MHz." % (1e3 * r["within"]) if r["between"] else
             "In this range “%s” goes only from %.5g to %.5g GHz, and the goal is %.5g GHz. Take a wider range, or change another size." % (r["edge"], r["low"], r["high"], r["goal"])),
             "Nearest: " + o[0][:1].lower() + o[0][1:] if not o[0].startswith("**") else "Nearest: " + o[0]]
    if r["lost"]:
        o.append("In %d of the cases this edge was not found." % r["lost"])
    if r["mesh"] is not None:
        o.append((finer[0] + " this edge by %s in the nominal board%s.") % (("%.3g MHz" % (1e3 * r["mesh"]), ", so do not trust the answer to more than that") if r["mesh"] > r["within"] else ("less than %.3g MHz" % (1e3 * r["within"]), "")))
    o += [] if r["reached"] else cells([step], [n], lambda i, v: shown(v), cell)
    return o + ["Drawn now: %s. Check the answer with %s or another solver before you order boards." % (shown(nominal), finer[1])]
