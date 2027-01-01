"""Draws a schematic closer together, as a person would: shorter wires, no needless jogs, the same connections.

Two moves, each only if afterwards nothing touches or covers anything new:
1. A wire that alone joins two halves of the drawing gets shorter, and all behind it comes along. A jog (a wire between two that go across it) may vanish.
2. Everything to the right of a column, or below a row, moves up to it, if only wires that go across are cut.
Places are whole steps of the grid. Parts are never turned, and their order along a wire stays.
"""
from collections import defaultdict

import numpy as np

NEAR = 4            # steps of the grid between two pins on one straight wire. Reading a circuitRF file needs as many to draw a step there


class Part:
    """`pins`, `body` (x0, y0, x1, y1) and `text` (the same) from its place `at`."""

    def __init__(self, at, pins, body, text):
        self.at, self.pins, self.body, self.text = tuple(at), pins, body, text


def tidy(parts, wires):
    """parts: [Part], moved in place. wires: {(a, b): label}, each across or down and cut where others end. Returns the new wires."""
    n = len(parts)
    pos = np.array([p.at for p in parts], float).reshape(-1, 2)
    points, ids = [], {}

    def node(p):
        if p not in ids:
            ids[p] = len(points)
            points.append(p)
        return ids[p]
    lines = [[node(a), node(b), t] for (a, b), t in wires.items()]
    pinned = defaultdict(set)                                               # node: the parts with a pin there
    for i, p in enumerate(parts):
        for q in p.pins:
            at = (p.at[0] + q[0], p.at[1] + q[1])
            if at in ids:
                pinned[ids[at]].add(i)
    xy = np.array(points, float).reshape(-1, 2)
    body, text = (np.array([getattr(p, k) for p in parts], float).reshape(-1, 4) for k in ("body", "text"))

    def merge():
        """Two wires that go straight on at a place without a pin or another wire are one."""
        again = True
        while again:
            again = False
            at = defaultdict(list)
            for w in lines:
                for v in w[:2]:
                    at[v].append(w)
            for v, ws in at.items():
                if len(ws) != 2 or pinned[v] or ws[0] is ws[1]:
                    continue
                u, w = ws
                a, b = (next(x for x in q[:2] if x != v) for q in ws)
                if a != b and any(xy[a][k] == xy[v][k] == xy[b][k] for k in (0, 1)):
                    lines[:] = [q for q in lines if q is not u and q is not w] + [[a, b, u[2] or w[2]]]
                    again = True
                    break

    def clashes(pos, xy, lines):
        """What touches or covers what: a matrix over bodies, texts and wires."""
        m = len(lines)
        a, b = (xy[[w[k] for w in lines]].reshape(-1, 2) for k in (0, 1))
        r = np.vstack([body + np.hstack([pos, pos]), text + np.hstack([pos, pos]), np.hstack([np.minimum(a, b), np.maximum(a, b)])])
        kind = np.repeat([0, 1, 2], [n, n, m])
        wide = np.minimum(r[:, None, 2:], r[None, :, 2:]) - np.maximum(r[:, None, :2], r[None, :, :2])
        least = wide.min(axis=2)
        some = kind[:, None] == 1
        out = np.where(some | some.T, least > 0, least >= 0)                # a text may be touched, but not covered
        flat = (kind[:, None] == 1) & (kind[None, :] == 2)
        across = (wide > -1e-9).all(axis=2) & (r[:, None, 0] < r[None, :, 2]) & (r[None, :, 0] < r[:, None, 2]) & (r[:, None, 1] < r[None, :, 3]) & (r[None, :, 1] < r[:, None, 3])
        out = np.where(flat | flat.T, across, out)
        for i, (p, q, _) in enumerate(lines):
            for v in (p, q):
                for k in pinned[v]:                                         # a wire touches the part that it ends on
                    out[2 * n + i, k] = out[k, 2 * n + i] = False
            for j in range(i):
                if {p, q} & set(lines[j][:2]):                              # wires that meet: only one on top of the other is wrong
                    out[2 * n + i, 2 * n + j] = out[2 * n + j, 2 * n + i] = wide[2 * n + i, 2 * n + j].max() > 0
        out[np.arange(n), n + np.arange(n)] = out[n + np.arange(n), np.arange(n)] = False
        np.fill_diagonal(out, False)
        return out

    def behind(w):
        """Nodes on the far side of a wire, or None if there is another way around."""
        at = defaultdict(list)
        for q in lines:
            if q is not w:
                at[q[0]].append(q[1])
                at[q[1]].append(q[0])
        of = defaultdict(list)
        for v, ps in pinned.items():
            for p in ps:
                of[p].append(v)
        seen, todo = {w[1]}, [w[1]]
        while todo:
            v = todo.pop()
            for u in at[v] + [u for p in pinned[v] for u in of[p]]:
                if u == w[0]:
                    return None
                if u not in seen:
                    seen.add(u)
                    todo.append(u)
        return seen

    def attempt(nodes, moved, by, gone=None):
        """Move these if nothing new clashes. gone: a wire that becomes a point."""
        nonlocal pos, xy, now
        new_pos, new_xy = pos.copy(), xy.copy()
        new_pos[moved] += by
        new_xy[nodes] += by
        after = clashes(new_pos, new_xy, lines)
        fresh = after & ~now
        if gone is not None:
            i = 2 * n + next(k for k, w in enumerate(lines) if w is gone)
            fresh[i, :] = fresh[:, i] = False
            u, v = gone[:2]                                                 # what meets there now was joined before too
            for j, p in enumerate(lines):
                if p is gone:
                    continue
                for k in pinned[v if u in p[:2] else u] if {u, v} & set(p[:2]) else ():
                    fresh[2 * n + j, k] = fresh[k, 2 * n + j] = False
                for k, q in enumerate(lines[:j]):
                    if q is not gone and (u in p[:2] and v in q[:2] or v in p[:2] and u in q[:2]):
                        a, b = (sorted(map(tuple, new_xy[w[:2]])) for w in (p, q))
                        over = [min(a[1][i], b[1][i]) - max(a[0][i], b[0][i]) for i in (0, 1)]
                        fresh[2 * n + j, 2 * n + k] = fresh[2 * n + k, 2 * n + j] = max(over) > 0
        if fresh.any():
            return False
        pos, xy = new_pos, new_xy
        if gone is not None:
            u, v = gone[:2]
            lines[:] = [[u if x == v else x for x in w[:2]] + [w[2]] for w in lines if w is not gone]
            pinned[u] |= pinned.pop(v, set())
            merge()
        now = clashes(pos, xy, lines)
        return True

    def shorten(w):
        side = behind(w)
        d = xy[w[1]] - xy[w[0]]
        k = 0 if d[0] else 1
        long, way = abs(d[k]), np.sign(d)
        if side is None or not long:
            return False
        nodes = sorted(side)
        moved = sorted({p for v in side for p in pinned[v]})
        ends = [bool(pinned[v]) for v in w[:2]]
        others = [[q for q in lines if q is not w and v in q[:2]] for v in w[:2]]
        jog = not all(ends) and all(e or o for e, o in zip(ends, others)) and not w[2]
        for new in ([0] if jog else []) + list(range(NEAR if all(ends) else 1, int(long))):
            if attempt(nodes, moved, way * (new - long), w if new == 0 else None):
                return True
        return False

    def squeeze(k):
        """Close up along one axis. True if anything moved."""
        spots = sorted({float(v) for v in xy[:, k]} | {float(v) for v in pos[:, k]})
        for a, b in zip(spots, spots[1:]):
            nodes, moved = np.nonzero(xy[:, k] >= b)[0], np.nonzero(pos[:, k] >= b)[0]
            far = set(moved)
            if any((v in set(nodes)) != (p in far) for v, ps in pinned.items() for p in ps):
                continue                                                    # a part lies across
            least = NEAR if any(pinned[w[0]] and pinned[w[1]] and xy[w[0]][k] != xy[w[1]][k] and (xy[w[0]][k] >= b) != (xy[w[1]][k] >= b) for w in lines) else 1
            by = np.zeros(2)
            for new in range(least, int(b - a)):
                by[k] = new - (b - a)
                if attempt(nodes, moved, by):
                    return True
        return False

    merge()
    now = clashes(pos, xy, lines)
    for _ in range(200):
        order = sorted(lines, key=lambda w: -abs(xy[w[1]] - xy[w[0]]).sum())
        if not (any(shorten(w) for w in order) or squeeze(0) or squeeze(1)):
            break
    for p, q in zip(parts, pos):
        p.at = tuple(int(v) for v in q)
    whole = lambda v: tuple(int(x) for x in xy[v])
    return {(whole(a), whole(b)): t for a, b, t in lines if whole(a) != whole(b)}
