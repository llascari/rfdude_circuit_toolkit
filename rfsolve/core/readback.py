"""Read a file again that was just written, and compare it with the layout that it came from. Pictures and checks use the file, never the record in memory."""
import math
from dataclasses import dataclass, field

from shapely.affinity import translate

from formats import table
from formats.geometry import edge_distance


@dataclass
class Difference:
    shift: tuple = (0.0, 0.0)            # add it to the file's x, y to get those of the source
    edge: float = 0.0                    # largest distance between the edges, mm
    limit: float = 0.0
    red: object = None                   # copper that only one of the two has
    marks: list = field(default_factory=list)       # [(x, y)] of ports, vias and parts that differ
    wrong: list = field(default_factory=list)       # in words; empty means the same
    same: list = field(default_factory=list)


def read(key, file, layout):
    """The layout that is in the file."""
    module = table.module(key)
    if hasattr(module, "drawn"):
        return module.drawn(file)
    under = layout.top.under
    answers = dict(er=under[0].er, height=layout.height, tand=under[0].tand, copper=layout.top.thickness) if key == "dxf" else {}
    (found, messages), = table.read(file.parent if key == "kicad" else file, answers)        # circuit.toml beside a board has the box and the roughness
    if isinstance(found, str):
        raise SystemExit(str(messages[0]))
    return found


def _near(a, b, limit):
    return math.dist(a, b) <= limit


def compare(a, b, holds, moved=0.0):
    """a: the source; b: from the file, which may count from another corner; holds: what its format can hold; moved: mm that the writer moved copper, as it said."""
    p, q = a.top.copper.bounds, b.top.copper.bounds
    dx, dy = ((p[i] + p[i + 2] - q[i] - q[i + 2]) / 2 for i in (0, 1))
    # round pads of vias are polygons, each program with its own number of corners: 3 um
    limit = 0.0015 + 0.003 * bool(a.vias) + 3 * moved
    copper = translate(b.top.copper, dx, dy)
    d = Difference((dx, dy), edge_distance(a.top.copper, copper), limit)
    d.red = a.top.copper.symmetric_difference(copper).buffer(-limit / 2).buffer(limit / 2)
    if d.edge > limit:
        d.wrong.append("copper: the edges differ by up to %.4g mm" % d.edge)
    d.same.append("copper to %.1f um" % (1000 * d.edge))
    at = lambda o: (o.x + dx, o.y + dy)

    def judge(what, wrong):
        (d.wrong if wrong else d.same).append("%s: %s" % (what, wrong) if wrong else what)

    if "ports" in holds:
        bad = [i for i, (x, y) in enumerate(zip(a.ports, b.ports)) if not _near((x.x, x.y), at(y), limit) or abs(x.w - y.w) > 2 * limit]
        d.marks += [(a.ports[i].x, a.ports[i].y) for i in bad]
        judge("ports", "%d instead of %d" % (len(b.ports), len(a.ports)) if len(a.ports) != len(b.ports) else
              "%s at another place or edge" % ", ".join("P%d" % (i + 1) for i in bad) if bad else "")
    if "vias" in holds and (a.vias or b.vias):
        gone = [v for v in a.vias if not any(_near((v.x, v.y), at(w), limit) and abs(v.drill - w.drill) < 0.002 for w in b.vias)]
        more = [w for w in b.vias if not any(_near((v.x, v.y), at(w), limit) for v in a.vias)]
        d.marks += [(v.x, v.y) for v in gone] + [at(w) for w in more]
        judge("vias", ", ".join(t for t in ("%d missing or changed" % len(gone) if gone else "", "%d too many" % len(more) if more else "") if t)
              or ("%d instead of %d" % (len(b.vias), len(a.vias)) if len(a.vias) != len(b.vias) else ""))
    if "parts" in holds and (a.parts or b.parts):
        have, bad = {x.name: x for x in b.parts}, []
        for x in a.parts:
            y = have.pop(x.name, None)
            if not y or not math.isclose(x.value, y.value, rel_tol=1e-5) or any(not _near(u[:2], (v[0] + dx, v[1] + dy), 0.01 + limit) for u, v in zip(x.pads, y.pads)):
                bad.append(x)
        d.marks += [tuple(sum(u[i] for u in x.pads) / len(x.pads) for i in (0, 1)) for x in bad]
        judge("parts", ", ".join(["%s missing or changed" % x.name for x in bad] + ["%s too many" % n for n in have]))
    if "stackup" in holds:
        flat = lambda l: [v for u in l.top.under for v in (u.t, u.er, u.tand)] + [l.top.thickness]
        x, y = flat(a), flat(b)
        judge("stackup", "" if len(x) == len(y) and all(math.isclose(u, v, rel_tol=1e-4, abs_tol=2e-6) for u, v in zip(x, y)) else
              "%s instead of %s" % (" ".join("%.6g" % v for v in y), " ".join("%.6g" % v for v in x)))
    if "roughness" in holds and (a.top.rough or b.top.rough):
        judge("roughness", "" if math.isclose(a.top.rough or 0, b.top.rough or 0, rel_tol=1e-3) else "%s instead of %s um" % (b.top.rough, a.top.rough))
    if "box" in holds and (a.box or b.box):
        ok = a.box and b.box and math.isclose(a.box.cover, b.box.cover, rel_tol=1e-4) and all(
            abs(u - v - s) <= limit for u, v, s in zip(a.box.walls, b.box.walls, (dx, dy, dx, dy)))
        judge("box", "" if ok else "another one, or missing")
    return d

