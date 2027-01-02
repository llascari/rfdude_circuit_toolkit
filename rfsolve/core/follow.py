"""One triangle mesh of mom25d for all cases of a study: that of the nominal board, moved with the copper.

A new mesh for each case changes S by about as much as a small step of a size does (docs/solver-notes.md). mom25d can move a mesh itself (morph.py), but only where both versions have
the same corners, and no parts. Etching gives a line a small step at its port, so here the corners are matched, and what has no partner is left out: each node on an edge goes to
the same place between two matched corners, and then onto the new edge. Lines behind ports, holes and the bridges of parts move as a whole, and the inside follows the edges near it.
"""
import numpy as np

STRETCH = 1.35              # the longest side of a triangle may grow so much. Up to there a stub of 4 to 13.5 mm, moved from 9 mm, was as close to a fine mesh as a new one; at 1.5 to 1.7 times it was worse


def match(a, b, scale):
    """[(i, j)] of the corners of two closed rings that belong together, both in order. A corner without a partner costs as much as one that moved by `scale`."""
    def turned(a, b):
        """The matches with b begun at each of its corners near a[0]."""
        n, m, best = len(a), len(b), None
        far = np.linalg.norm(b - a[0], axis=1)
        for k in np.argsort(far)[:3]:
            c = np.roll(b, -k, axis=0)
            d = np.linalg.norm(a[:, None] - c[None], axis=2)
            cost = np.zeros((n + 1, m + 1))
            cost[:, 0], cost[0] = np.arange(n + 1) * scale, np.arange(m + 1) * scale
            for i in range(1, n + 1):
                for j in range(1, m + 1):
                    cost[i, j] = min(cost[i - 1, j - 1] + d[i - 1, j - 1], cost[i - 1, j] + scale, cost[i, j - 1] + scale)
            i, j, pairs = n, m, []
            while i and j:
                if cost[i, j] == cost[i - 1, j - 1] + d[i - 1, j - 1]:
                    i, j = i - 1, j - 1
                    pairs.append((i, (j + k) % m))
                elif cost[i, j] == cost[i - 1, j] + scale:
                    i -= 1
                else:
                    j -= 1
            if best is None or cost[n, m] < best[0]:
                best = cost[n, m], pairs[::-1]
        return best
    return turned(a, b)[1]


def rings(copper):
    """[(piece, ring)]: the outlines and openings, each in one direction, without corners on a straight line."""
    from shapely.geometry.polygon import orient
    out = []
    for p in getattr(copper, "geoms", [copper]):
        p = orient(p.simplify(1e-9))
        out.append([np.asarray(r.coords)[:-1, :2] for r in (p.exterior, *p.interiors)])
    return out


def partners(a, b):
    """For each of these shapes the one of b that it became, by place and size, or None if their numbers differ."""
    from scipy.optimize import linear_sum_assignment
    if len(a) != len(b):
        return None
    what = lambda r: np.r_[r.min(0), r.max(0)]
    return linear_sum_assignment([[np.abs(what(x) - what(y)).sum() for y in b] for x in a])[1]


def along(ring, pairs, new, P):
    """Where points on the old ring go: between the same two matched corners, in the same proportion, on the new ring."""
    from shapely.geometry import LinearRing, Point
    old, to = LinearRing(ring), LinearRing(new)
    s0, s1 = (np.r_[0, np.cumsum(np.linalg.norm(np.roll(r, -1, axis=0) - r, axis=1))] for r in (ring, new))
    x, y = np.array([s0[i] for i, _ in pairs]), np.array([s1[j] for _, j in pairs])
    y = np.unwrap(y, period=s1[-1])
    x, y = np.r_[x, x[0] + s0[-1]], np.r_[y, y[0] + s1[-1]]
    if np.any(np.diff(y) <= 0):
        return None
    s = np.array([old.project(Point(p)) for p in P])
    s = np.where(s < x[0] - 1e-9, s + s0[-1], s)
    at = np.interp(s, x, y) % s1[-1]
    return np.array([to.interpolate(v).coords[0] for v in at])


def moved(old, was, now):
    """The mesh `old` of the layout `was`, moved to the layout `now`, or why not, as a text."""
    import shapely
    from scipy.spatial import cKDTree
    from mom25d.mesh import Mesh
    raw = old._raw
    N, T, tol = raw["nodes"], raw["tris"], 2.5 * raw["snap"]
    if len(raw["names"]) != 1 or len(was.ports) != len(now.ports) or len(was.vias) != len(now.vias) or len(was.lumped) != len(now.lumped):
        return "another number of ports, holes or parts"
    to = np.full(N.shape, np.nan)
    for v, w in zip(was.vias, now.vias):
        w.wall = v.wall
    now._touch()
    free = lambda: np.isnan(to[:, 0])
    for p, q in zip(was.ports, now.ports):                                  # the line behind a port, with its end
        if p.direction != q.direction:
            return "another direction at port %s" % p.name
        q.length, q.gap_from_end = p.length, p.gap_from_end                 # both follow the width, which etching changes
        s, t = p.local(N)
        on = free() & (s > -tol) & (s < p.length + tol) & (np.abs(t) < p.width / 2 + tol)
        to[on] = q.point(s[on], t[on] * q.width / p.width)
    for p, q in zip(was.lumped, now.lumped):                                # the bridge of a part: as long as the new gap
        s, t = p.local(N)
        on = free() & (s > -tol) & (s < p.length + tol) & (np.abs(t) < p.width / 2 + tol)
        to[on] = q.point(s[on] * q.length / p.length, t[on] * q.width / p.width)
    for v, w in zip(was.vias, now.vias):                                    # a hole and the copper close round it
        far = np.linalg.norm(N - v.xy, axis=1)
        on = free() & (far < 0.66 * v.drill + tol)
        to[on] = np.asarray(w.xy) + (N[on] - v.xy) * w.drill / v.drill
    a, b = rings(was._poly_union("top")), rings(now._poly_union("top"))
    which = partners([p[0] for p in a], [p[0] for p in b])
    if which is None:
        return "another number of pieces of copper"
    size = np.ptp(N, axis=0).max()
    pieces = [shapely.Polygon(p[0], p[1:]) for p in a]
    for p, k in zip(a, which):
        holes = partners(p[1:], b[k][1:]) if len(p) > 1 or len(b[k]) > 1 else []
        if holes is None:
            return "another number of openings in the copper"
        for r, n in [(p[0], b[k][0]), *((p[1 + i], b[k][1 + j]) for i, j in enumerate(holes))]:
            line = shapely.LinearRing(r)
            on = np.nonzero(free() & (shapely.distance(line, shapely.points(N)) < tol))[0]
            if len(on):
                pairs = match(r, n, max(0.02 * np.ptp(r, axis=0).max(), 3 * np.abs(r.mean(0) - n.mean(0)).max(), 20 * tol))
                got = along(r, pairs, n, N[on]) if len(pairs) > 2 else None
                if got is None:
                    return "corners that cannot be matched"
                to[on] = got
    known, piece = ~free(), np.full(len(N), -1)
    for k, g in enumerate(pieces):
        piece[(piece < 0) & shapely.contains_xy(g.buffer(tol), N[:, 0], N[:, 1])] = k
    for k in np.unique(piece[~known]):
        src, dst = np.nonzero(known & (piece == k))[0], np.nonzero(~known & (piece == k))[0]
        if not len(src):
            return "copper without an edge"
        far, j = cKDTree(N[src]).query(N[dst], k=min(12, len(src)))
        w = 1 / np.maximum(far.reshape(len(dst), -1), 1e-12) ** 2
        to[dst] = N[dst] + ((to - N)[src][j.reshape(len(dst), -1)] * w[..., None]).sum(1) / w.sum(1)[:, None]

    def shape(N):
        """(area with its sign, height by longest side, longest side) of each triangle."""
        v = N[T]
        e, f = v[:, 1] - v[:, 0], v[:, 2] - v[:, 0]
        area = e[:, 0] * f[:, 1] - e[:, 1] * f[:, 0]
        side = np.max([np.linalg.norm(v[:, i] - v[:, i - 1], axis=1) for i in range(3)], axis=0)
        return area, np.abs(area) / side ** 2, side.max()
    (a0, q0, l0), (a1, q1, l1) = shape(N), shape(to)
    if np.any(np.sign(a0) != np.sign(a1)) or np.any(q1 < 0.3 * np.minimum(q0, 0.2)) or l1 > STRETCH * l0:
        return "the change is too large for the triangles"
    m = Mesh(to, T.copy(), now, None, None, raw["tri_layer"], raw["names"], dict(raw["cuts"]), box_snap=2 * raw["snap"], edge_growth=old.edge_growth)
    m._raw, m.cells, m.morphed = dict(raw, nodes=to), old.cells, True
    return m
