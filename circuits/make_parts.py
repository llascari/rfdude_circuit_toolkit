#!/usr/bin/env python3
"""Draws the boards of the basic circuits with R, L and C, and of some that need shapes which a Qucs-S schematic does not have. Their sizes are formulas here: change one, and run it again.

    ~/.local/share/rfsolve/main/bin/python circuits/make_parts.py FOLDER       # one sub-folder per circuit; without FOLDER here, over the boards that are there
"""
import math
import sys
from pathlib import Path

from shapely.geometry import box
from shapely.ops import unary_union

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rfsolve" / "core"))
from formats import kicad  # noqa: E402
from formats.records import Dielectric, Layout, Part, Port, Signal, Via  # noqa: E402
from make_basic import RO4350B as B  # noqa: E402
from make_basic import C0, line, open_end, quarter, width  # noqa: E402

PAD, APART = 0.5, 0.5           # mm: the pads of an 0402 part are squares, this far apart
DRILL = 0.3


def across(name, value, x, y, up=False):
    """An 0402 part with its middle at x, y, along x or along y."""
    d = (PAD + APART) / 2
    return Part(name, value, "0402", [(x - d * (not up), y - d * up, PAD, PAD), (x + d * (not up), y + d * up, PAD, PAD)])


def grounded(name, value, x, edge):
    """A part from the edge of a line at y = edge up to a pad with a via: (part, copper, via). Its first pad lies on the line."""
    far = edge + APART
    return across(name, value, x, edge + APART / 2, True), box(x - 0.4, far, x + 0.4, far + 1.4), Via(x, far + 0.9, DRILL)


def write(out, folder, title, band, copper, ports, parts=(), vias=()):
    name = folder.replace("-", "_")
    s = Signal(unary_union(copper), B["t"], [Dielectric(B["h"], B["er"], B["tand"])])
    (out / folder).mkdir(parents=True, exist_ok=True)
    kicad.write(Layout(name, [s], ports, list(vias), list(parts), band=band), out / folder)
    (out / folder / "circuit.toml").write_text('title    = "%s"\nboard    = "%s.kicad_pcb"\nband     = "%g:%g"                 # GHz\nsource   = "circuits/make_parts.py"\nlicence  = "GPL-3.0"\n' % (title, name, *band))
    print(out / folder)


def main(out):
    out, f = Path(out), 2.4
    w = width(50, B)

    # Divider: E. J. Wilkinson, 1960 [Wil60]. Two quarter waves of 70.7 ohm, and 100 ohm between the outputs
    v, q = quarter(50 * math.sqrt(2), B, f)
    a, l = 2.0, q - 2.0                                         # mm: the arms are a above and below the middle; the way up counts too
    copper = [box(-8, -w / 2, -v / 2, w / 2), box(-v / 2, -a - v / 2, v / 2, a + v / 2)]
    for s in (-1, 1):
        copper += [box(-v / 2, s * a - v / 2, l + v / 2, s * a + v / 2), box(l + v / 2, s * a - w / 2, l + 9, s * a + w / 2),
                   box(l - v / 2, min(s * APART / 2, s * a), l + v / 2, max(s * APART / 2, s * a))]
    write(out, "wilkinson", "Wilkinson divider at 2.4 GHz with its resistor, RO4350B", (1, 4), copper,
          [Port(-8, 0, w), Port(l + 9, a, w), Port(l + 9, -a, w)], [across("R1", 100.0, l, 0, True)])

    # Attenuator: 10 dB, pi, 50 ohm. Exact: 96.2 and 71.2 ohm; these are values one can buy
    g = 0.5 * APART
    r1, c1, v1 = grounded("R1", 95.3, -1.2, w / 2)
    r3, c3, v3 = grounded("R3", 95.3, 1.2, w / 2)
    write(out, "attenuator-10db", "Attenuator, 10 dB, three resistors, RO4350B", (0.5, 6), [box(-10, -w / 2, -g, w / 2), box(g, -w / 2, 10, w / 2), c1, c3],
          [Port(-10, 0, w), Port(10, 0, w)], [r1, across("R2", 71.5, 0, 0), r3], [v1, v3])

    # Low-pass: Chebyshev, 0.1 dB, three elements 1.0316, 1.1474, 1.0316, corner 1 GHz: 8.2 nH, 3.65 pF, 8.2 nH
    x = 2.0
    c, pad, hole = grounded("C1", 3.6e-12, 0, w / 2)
    write(out, "lc-lowpass", "Low-pass filter at 1 GHz with L, C, L, RO4350B", (0.1, 4), [box(-10, -w / 2, -x - g, w / 2), box(-x + g, -w / 2, x - g, w / 2), box(x + g, -w / 2, 10, w / 2), pad],
          [Port(-10, 0, w), Port(10, 0, w)], [across("L1", 8.2e-9, -x, 0), c, across("L2", 8.2e-9, x, 0)], [hole])

    # Branch-line coupler: quarter waves of 35.4 ohm along, 50 ohm across [Poz, 7.5]
    (u, along), (w2, up) = quarter(50 / math.sqrt(2), B, f), quarter(50, B, f)
    copper = []
    for s in (0, 1):
        copper += [box(-w2 / 2, s * up - u / 2, along + w2 / 2, s * up + u / 2), box(s * along - w2 / 2, 0, s * along + w2 / 2, up),
                   box(-8, s * up - w / 2, -w2 / 2, s * up + w / 2), box(along + w2 / 2, s * up - w / 2, along + 8, s * up + w / 2)]
    write(out, "branch-line", "Branch-line coupler at 2.4 GHz, four ports, RO4350B", (1.4, 3.4), copper,
          [Port(-8, up, w), Port(along + 8, up, w), Port(along + 8, 0, w), Port(-8, 0, w)])

    # Patch with an inset feed: C. A. Balanis, Antenna Theory [Bal]. The deeper the feed, the lower its impedance: cos^2(pi * depth / length)
    f = 5.8
    pw = C0 / 2 / f * math.sqrt(2 / (B["er"] + 1))
    pl = C0 / 2 / f / math.sqrt(line(pw, B)[0]) - 2 * open_end(pw, B)
    depth, slot = 0.33 * pl, w
    write(out, "patch-inset", "Patch antenna at 5.8 GHz with an inset feed, RO4350B", (5, 6.6),
          [box(0, -pw / 2, pl, pw / 2).difference(box(0, -w / 2 - slot, depth, w / 2 + slot)), box(-10, -w / 2, depth, w / 2)], [Port(-10, 0, w)])

    # Two solid planes, as a supply and its ground. Resonances of an open pair of planes: C0 / (2 sqrt(er)) * sqrt((m / a)^2 + (n / b)^2)
    a, b = 60.0, 40.0
    for m, n in ((1, 0), (0, 1), (1, 1), (2, 0)):
        print("  planes, mode %d%d: %.2f GHz" % (m, n, C0 / 2 / math.sqrt(B["er"]) * math.hypot(m / a, n / b)))
    write(out, "plane-pair", "Supply plane over ground, 60 x 40 mm, with two feeds, RO4350B", (0.1, 3), [box(0, 0, a, b), box(-8, 8 - w / 2, 0, 8 + w / 2), box(a, 26 - w / 2, a + 8, 26 + w / 2)],
          [Port(-8, 8, w), Port(a + 8, 26, w)])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent)
