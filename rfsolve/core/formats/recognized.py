"""A schematic from a layout. A layout does not say which lines and tees were meant, so the result is a proposal.

Copper that is all standard elements (elements.py) gives one without another program (synthesis.py). Only with other shapes, such as a line that ends at a port at 45 degrees, circuitRF is asked
(`circuitrf recognize`), and this file decides whether its answer may be used. circuitRF tells most of what it could not do, but not all in one way, and it takes
wide pieces of copper for pads without a size. The test that finds this is simple: the parts together must have the area of the copper.
"""
import json
import math
import re
import tempfile
from collections import Counter
from pathlib import Path

from shapely.geometry import box

import circuitrf_drawing
import elements
import synthesis
from formats import circuitrf
from formats.geometry import PAD, polygons
from formats.records import LOST, APPROXIMATED, NOTE, Element, Message, Refused
from write_circuitrf import _circuitrf

AREA = 0.03                 # of the copper may be missing in the parts, or be too much. Right examples: up to 0.01, wrong ones: 0.11 and more
NEAR = 3                    # board heights: pieces of copper closer than this couple. circuitRF uses the same limit beside a line
ROOM = 3                    # circuitRF draws a line a third as long as the symbols of the other programs, which would lie on their own wires
BAND = (0.1, 10.0)          # GHz, when nobody says one
NAMES = {"MLI": "line", "MTE": "tee", "MCR": "cross", "MBN": "bend", "MST": "step", "MVH": "via", "MTAPER": "taper"}
# what circuitRF says about a circuit that is another one than the layout
WRONG = ((r"runs? close and parallel", "it has lines that couple, and they would come out without their coupling"),
         (r"does not join what the copper joins", "a part of the copper that joins two places was not recognized"),
         (r"joins? (?:was|were) made across copper", "a part of the copper was not recognized and would be a short"),
         (r"and (?:were|was) left out", "some of its lines were recognized, but are joined to nothing"))


def area(parts):
    """mm2 of copper that the parts of a schematic stand for."""
    mm = lambda p, k: p.sizes[k][3] or 0.0
    of = {"MLI": lambda p: mm(p, "W") * mm(p, "L"), "MTAPER": lambda p: (mm(p, "W1") + mm(p, "W2")) / 2 * mm(p, "LEN"), "MBN": lambda p: mm(p, "W") ** 2 * (1 if p.square else 0.5),
          "MTE": lambda p: max(mm(p, "W1"), mm(p, "W2")) * mm(p, "WS"), "MCR": lambda p: mm(p, "W1") * mm(p, "W2")}
    return sum(of[p.kind](p) for p in parts if p.kind in of)


def corners(file, copper, parts):
    """circuitRF finds the bends, but calls every one square. The copper at its place tells: all of the square there, or half of it."""
    at = {c["InstanceName"]: [v / circuitrf.UM for v in c["ArtworkAnchor"][0]] for c in json.loads(file.read_text(encoding="utf-8-sig"))["Components"]
          if c["Symbol"] == "MBend" and c.get("ArtworkAnchor")}
    for p in parts:
        if p.kind == "MBN":
            w = p.sizes["W"][3] / 2
            x, y = at.get(p.name, (0, 0))
            full = copper.intersection(box(x - w, y - w, x + w, y + w)).area / (4 * w * w) if p.name in at else 0
            if min(abs(full - 1), abs(full - 0.5)) > 0.05:
                raise Refused("no schematic from this layout: the bend %s is neither square nor cut in half, or its lines have two widths" % p.name)
            p.square = full > 0.75


def steps(file, parts):
    """Where two lines of different widths meet out of line. circuitRF makes each of them longer by half of the way sideways; the copper ends at the step, so that is
    taken off again. Marks the steps with a common edge. Returns notes about the others that are not centred."""
    at = {c["InstanceName"]: [[v / circuitrf.UM for v in q] for q in c["ArtworkAnchor"]] for c in json.loads(file.read_text(encoding="utf-8-sig"))["Components"]
          if c["Symbol"] == "Mlin" and len(c.get("ArtworkAnchor") or ()) == 2}
    drawn, notes = {p.nets[1]: p for p in parts if p.kind == "MST"}, []
    same = {n: p.nets[0] for n, p in drawn.items()}
    ends = {}
    for p in parts:
        if p.kind != "MST":
            for n in p.nets:
                ends.setdefault(same.get(n, n), []).append(p)
    for n, two in ends.items():
        if len(two) != 2 or two[0] is two[1] or any(p.kind != "MLI" or p.name not in at for p in two):
            continue
        (a, a1), (b, b1) = min((((a, a1), (b, b1)) for a, a1 in (at[two[0].name], at[two[0].name][::-1]) for b, b1 in (at[two[1].name], at[two[1].name][::-1])),
                               key=lambda q: math.dist(q[0][0], q[1][0]))
        way = [(a[i] - a1[i]) / math.dist(a, a1) for i in (0, 1)]
        side = abs((b[0] - a[0]) * way[1] - (b[1] - a[1]) * way[0])
        if side < 0.002 or abs(way[0] * (b1[1] - b[1]) - way[1] * (b1[0] - b[0])) > 0.01 * math.dist(b, b1):      # centred, or a bend
            continue
        for p in two:
            name, par, _, mm = p.sizes["L"]
            p.sizes["L"] = (name, par, "%.9g" % ((mm - side / 2) / 1000), mm - side / 2)
        step = next((p for m, p in drawn.items() if same[m] == n), None)
        edge = abs(side - abs(two[0].sizes["W"][3] - two[1].sizes["W"][3]) / 2) < 0.002
        if step and edge:
            step.common_edge = True
        else:
            notes.append("%s: the lines meet %.3g mm out of line, but the circuit model of the step takes them as centred. It has too little inductance" % (
                step.name if step else "%s to %s" % (two[0].name, two[1].name), side))
    return notes


def straight(sch):
    """Wires between two pins that face each other and are joined by name only: circuitRF leaves some out, and the record knows names on wires, not on pins."""
    spot = lambda q: (round(q[0], 3), round(q[1], 3))
    pins = [(spot(q), n) for p in sch.parts if isinstance(p, Element) for q, n in zip(p.pins, p.nets)]
    lines = [(spot(a), spot(b)) for points, _ in sch.wires for a, b in zip(points, points[1:])]
    span = lambda a, b: box(min(a[0], b[0]) - 1, min(a[1], b[1]) - 1, max(a[0], b[0]) + 1, max(a[1], b[1]) + 1)
    for n in dict.fromkeys(n for _, n in pins):
        bare = [q for q, m in pins if m == n and not any(q in w for w in lines)]
        if len(bare) == 2 == sch.count[n] and (bare[0][0] == bare[1][0]) != (bare[0][1] == bare[1][1]):
            way = span(*bare)
            if not any(way.intersects(span(*w)) for w in lines) and not any(way.intersects(span(q, q)) for q, m in pins if m != n):
                sch.wires.append((bare, n))


def recognize(layout, joints=False):
    """(Schematic, [Message]). Refused, with the reason, if the parts are not the copper."""
    pieces = elements.find(layout.top.copper, [(p.x, p.y) for p in layout.ports], [(v.x, v.y, v.drill) for v in layout.vias], layout.height)
    odd = [p for p in pieces if p.kind == "other"]
    known = not circuitrf.missing(True)
    if odd and known and not layout.parts:
        try:
            return by_circuitrf(layout)
        except Refused:
            pass
    place = lambda p: "(%.3f, %.3f) mm" % p.shape.centroid.coords[0]
    band = layout.band or BAND
    sch = synthesis.schematic(layout, pieces, band, joints)
    if not any(isinstance(p, Element) and p.kind not in ("PORT", "GND") for p in sch.parts):        # a box alone helps nobody
        raise Refused("no schematic from this layout: %s%s. `rfsolve elements` shows all such places" % (
            sch.unknown[0][1].split(": left out")[0] if sch.unknown else "it has no line", "" if known or not odd else ". circuitRF, which is not here, may know it"))
    if odd and not known:
        sch.notes.append("circuitRF, which is not here, may know the shape at %s" % place(odd[0]))
    sch.notes += ["%s at %s: they couple, and the circuit does not have that" % (p.text, place(p)) for p in pieces if p.kind == "near" and not synthesis.bridged(layout, p)]
    slant = [p for p in pieces if p.kind == "slant"]
    if slant:
        sch.notes.append("%d slanted line%s, the first at %s: drawn along x or y, as long as the middle of the copper. The small effect of the corners is left out" % (len(slant), "s" * (len(slant) > 1), place(slant[0])))
    sch.notes += ["the slanted line at %s (%s): what couples there is not in the circuit" % (place(p), p.text) for p in slant if "other copper" in p.text]
    n = Counter(p.kind for p in sch.parts if isinstance(p, Element))
    kinds = ", ".join("%d %s" % (n[k], w if n[k] == 1 else elements.plural(w)) for k, w in {**NAMES, "MCP": "pair of coupled lines"}.items() if n[k])
    rough = [n for n in sch.notes if "as if the edge were one point" in n]
    said = [Message("joints", APPROXIMATED, "%d edges where several lines end are plain joints. On six stubs of this kind notches came out 7 to 35 %% too low (docs/solver-notes.md): solve the layout too" % len(rough))] if rough else []
    return sch, _said(layout, kinds, sch) + said


def _said(layout, kinds, sch):
    out = [Message("recognized", APPROXIMATED, "a proposal: the copper was taken as %s. A layout does not say what was meant. Compare it with a field solver before you use it" % kinds)] + [
        Message("schematic", NOTE, n) for n in sch.notes]
    if layout.mask:
        out.append(Message("no-mask", LOST, "the solder mask is left out, because no circuit model has one. With it the circuit is lower in frequency"))
    return out + ([] if layout.band else [Message("no-band", NOTE, "the layout does not say its band. The schematic has %g to %g GHz; --band changes it" % BAND)])


def by_circuitrf(layout):
    s, limit = layout.top, NEAR * layout.height
    pieces = polygons(s.copper)
    near = min((a.distance(b) for i, a in enumerate(pieces) for b in pieces[:i]), default=limit)
    if near < limit:
        raise Refused("no schematic from this layout: it has pieces of copper only %.3g mm apart. Such a gap or coupled lines would come out as no connection at all" % near)
    low, high = layout.band or BAND
    with tempfile.TemporaryDirectory() as t:
        (file,), _ = circuitrf.write(layout, Path(t))
        p = _circuitrf("recognize", file, "--into", "new:recognized", "--coplanar", "microstrip",         # the ground is below: copper beside a line is another line
                       "--start", "%.9gGHz" % low, "--stop", "%.9gGHz" % high)
        said = p.stdout + p.stderr
        found = list(Path(t).glob("recognized/schematic/*.csch"))
        if p.returncode or not found:
            raise Refused("no schematic from this layout: circuitRF says: %s" % (said.strip().splitlines() or ["nothing"])[-1][:200])
        sch = circuitrf_drawing.read(found[0])
        parts = [p for p in sch.parts if isinstance(p, Element)]
        corners(found[0], s.copper, parts)
        sch.notes += steps(found[0], parts)
    for pattern, why in WRONG:
        line = next((l for l in said.splitlines() if re.search(pattern, l)), None)
        if line:
            raise Refused("no schematic from this layout: %s. circuitRF: %s" % (why, line.strip()[:300]))
    lost = [n for n in sch.notes if "not complete without it" in n]
    if lost:
        raise Refused("no schematic from this layout: circuitRF recognized a part that rfsolve does not know. %s" % lost[0])
    ports = sorted(p.num for p in parts if p.kind == "PORT")
    if ports != list(range(1, len(layout.ports) + 1)):
        raise Refused("no schematic from this layout: it has %d ports, and circuitRF found %s" % (len(layout.ports), ", ".join(map(str, ports)) or "none"))
    drill = {round(v.drill, 4) for v in layout.vias}
    for v in (p for p in parts if p.kind == "MVH"):                           # circuitRF ends a line at the pad that our layout has around the via, not in its middle
        for p in (p for p in parts if p.kind == "MLI" and v.nets[0] in p.nets and sch.count[v.nets[0]] == 2 and len(drill) == 1):
            name, par, _, mm = p.sizes["L"]
            mm += (layout.vias[0].drill + PAD) / 2
            p.sizes["L"] = (name, par, "%.9g" % (mm / 1000), mm)
    share = area(parts) / s.copper.area
    if abs(share - 1) > AREA:
        raise Refused("no schematic from this layout: the parts that circuitRF recognized have %.0f %% of the copper. The rest has shapes that are no line, tee, cross or bend" % (100 * share))
    if len(layout.vias) != sum(p.kind == "MVH" for p in parts):
        raise Refused("no schematic from this layout: it has %d vias, and circuitRF recognized %d" % (len(layout.vias), sum(p.kind == "MVH" for p in parts)))
    sch.name, sch.source, sch.band = layout.name, "circuitRF, recognized in a layout", (low, high)
    sch.notes = [n for n in sch.notes if "its arms are longer" not in n]      # they end at the edges of the junction, as in the other programs
    straight(sch)
    bigger = lambda q: (ROOM * q[0], ROOM * q[1])
    for p in sch.parts:
        p.at, p.pins = bigger(p.at), [bigger(q) for q in p.pins]
    sch.wires = [([bigger(q) for q in points], label) for points, label in sch.wires]
    kinds = Counter(p.kind for p in parts)
    return sch, _said(layout, "%s by circuitRF" % ", ".join("%d %s" % (n, NAMES[k] if n == 1 else elements.plural(NAMES[k])) for k, n in kinds.items() if k in NAMES), sch)
