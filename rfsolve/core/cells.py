"""Mesh lines whose cells grow slowly. Only numpy, so that it runs in the Python of openEMS and in the tests."""
import numpy as np

STEP = 2.0                  # a cell may be this many times as wide as the one beside it
GROW = 1.5                  # a new cell is this many times as wide as the one that it grows from
PML = 8                     # cells of the absorber at both ends. They stay equal


def jump(lines):
    """The largest ratio of two cells side by side, without the absorbers."""
    d = np.diff(lines)[PML - 1:len(lines) - PML]
    return float(np.maximum(d[1:] / d[:-1], d[:-1] / d[1:]).max()) if len(d) > 1 else 1.0


def on_edges(lines, edges, e):
    """The lines with one exactly on every copper edge, and none of the others closer to it than e/2. An edge without a line of its own carries no current: the copper then acts
    narrower, or wider up to the next line, and the wave on it is slow."""
    edges = sorted(edges)
    return sorted([v for v in lines if all(abs(v - w) >= e / 2 for w in edges)] + edges)


def straight(polygons, e):
    """The places (x, y) of the copper edges along y and along x that are longer than e. A slit to a hole is no edge: it goes there and back."""
    at = (set(), set())
    for poly in polygons:
        edges = {(tuple(p), tuple(q)) for p, q in zip(poly, poly[1:] + poly[:1])}
        for p, q in edges:
            for k in (0, 1):
                if abs(p[k] - q[k]) < 1e-6 and abs(p[1 - k] - q[1 - k]) > e and (q, p) not in edges:
                    at[k].add(round(p[k], 6))
    return at


def across(lines, spans, e):
    """The lines, and so many more inside the spans (from, to) of the curves that no cell there is wider than e. No line moves."""
    out = [lines[0]]
    for a, b in zip(lines, lines[1:]):
        n = int(np.ceil((b - a) / e - 1e-6)) if any(a < hi and b > lo for lo, hi in spans) else 1
        out += [a + (b - a) * i / n for i in range(1, n)] + [b]
    return out


def graded(lines):
    """The lines, and more of them where a wide cell lies beside a narrow one. No line moves, and no new cell is narrower than its narrow neighbour, so the time step stays."""
    out = [float(v) for v in lines]
    while True:
        d = np.diff(out)
        inside = range(PML, len(d) - PML)
        wide = [(d[i] / min(d[i - 1], d[i + 1]), i) for i in inside if d[i] > 1.0001 * STEP * min(d[i - 1], d[i + 1])]
        if not wide:
            return np.round(out, 9)
        _, i = max(wide)
        left, right = d[i - 1], d[i + 1]
        cell = min(GROW * min(left, right), d[i] / 2)                       # never leaves a rest narrower than itself
        out.insert(i + 1, out[i] + cell if left <= right else out[i + 1] - cell)


def beside(lines, top, e):
    """The lines in height, with one at e above and below the copper where a cell is much higher than that. RFsim gives every board four equal cells: 0.39 mm on 1.55 mm of FR-4, and
    a line of 0.345 mm on it had 6 % too little inductance."""
    new = [top + s * e for s in (-1, 1) if min((s * (v - top) for v in lines if s * (v - top) > 1e-6), default=0) > 1.5 * e]
    return graded(sorted([*lines, *new])) if new else lines
