"""Helpers for copper, used by several formats. Shapely geometries in mm."""
import math

from shapely import hausdorff_distance, set_precision
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import split, unary_union


def union(geometries):
    """One geometry. Pieces that only touch must become one, although their corners are rounded."""
    g = set_precision(unary_union(geometries), 0)                # a geometry that is still bound to a grid can vanish in so small a step
    return g.buffer(1e-5, join_style="mitre").buffer(-1e-5, join_style="mitre")


def polygons(g):
    if g.is_empty:
        return []
    return [p for p in (g.geoms if hasattr(g, "geoms") else [g]) if isinstance(p, Polygon) and p.area > 1e-6]


def _corners(ring):
    """The points of a ring without those in the middle of a straight edge: programs leave some there, for example where a pad ends."""
    p = list(ring.coords)[:-1]
    bend = lambda a, b, c: abs((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])) > 1e-6 * math.dist(a, b) * math.dist(b, c)
    return [b for a, b, c in zip(p[-1:] + p[:-1], p, p[1:] + p[:1]) if bend(a, b, c)] or p


def port(copper, x, y, reach=0.5):
    """Middle of the edge nearest to (x, y), and its length."""
    rings = [_corners(r) for p in getattr(copper, "geoms", [copper]) for r in (p.exterior, *p.interiors)]
    edges = [LineString(s) for r in rings for s in zip(r, r[1:] + r[:1])]
    e = min(edges, key=lambda s: (s.interpolate(0.5, normalized=True).distance(Point(x, y))))
    m = e.interpolate(0.5, normalized=True)
    if m.distance(Point(x, y)) > max(reach, e.length):
        raise SystemExit("No outline edge near the port at %g,%g mm. The nearest is at %.3f,%.3f." % (x, y, m.x, m.y))
    return m.x, m.y, e.length


def inwards(copper, p):
    """(1, 0), (0, 1), (-1, 0) or (0, -1): the way from a port into its line."""
    step = max(0.02 * p.w, 0.002)
    ways = [(1, 0), (0, 1), (-1, 0), (0, -1)]
    return max(ways, key=lambda d: copper.intersection(LineString([(p.x, p.y), (p.x + d[0] * 2 * p.w, p.y + d[1] * 2 * p.w)])).length
               + (copper.distance(Point(p.x + step * d[0], p.y + step * d[1])) == 0))


def solid(g, grid=None):
    """Pieces without holes, for programs that know none. They touch along a cut through each hole, on the grid if there is one."""
    if not g.interiors:
        return [g]
    c = g.interiors[0].centroid
    x = round(c.x / grid) * grid if grid else c.x
    x0, y0, x1, y1 = g.bounds
    return [q for p in split(g, LineString([(x, y0 - 1), (x, y1 + 1)])).geoms if p.geom_type == "Polygon" for q in solid(p, grid)]


HAIR = 0.001         # mm: half of the widest crack, or of the thinnest splinter, that is not drawn on purpose. The solvers close such gaps too


def edge_distance(a, b):
    """The largest distance between the outlines of two pieces of copper, without cracks and splinters as fine as a hair."""
    whole = lambda g: set_precision(g, 0).buffer(HAIR, join_style="mitre").buffer(-2 * HAIR, join_style="mitre").buffer(HAIR, join_style="mitre")
    # Shapely compares corners only. All corners of a gap across a line lie on the outline of the line without it, so points between the corners count too
    return hausdorff_distance(whole(a).boundary, whole(b).boundary, densify=0.25)


PAD = 0.3            # mm that the pad of a via is wider than its drill, in KiCad and circuitRF


def pads(copper, vias):
    """How far round pads around the vias reach beyond the drawn copper, mm."""
    if not vias:
        return 0.0
    return edge_distance(copper, union([copper, *(Point(v.x, v.y).buffer((v.drill + PAD) / 2) for v in vias)]))


def apart(p, q):
    return math.dist((p.x, p.y), (q.x, q.y))
