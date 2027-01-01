#!/usr/bin/env python3
"""Writes the Qucs-S schematics of the basic circuits. Run it again with other numbers for another board or frequency.

    python3 circuits/make_basic.py FOLDER       # one sub-folder per circuit
    rfsolve from-qucs FOLDER/open-stub/open_stub.sch
"""
import math
import sys
from pathlib import Path

FR4 = dict(er=4.4, h=1.6, t=0.035, tand=0.02)
RO4350B = dict(er=3.66, h=0.508, t=0.035, tand=0.0037)
C0 = 299.792458     # mm GHz


def line(w, b):
    """eps_eff and impedance of a microstrip line (E. Hammerstad and O. Jensen, 1980 [HJ80], static). The keys: docs/literature.md."""
    u, er = w / b["h"], b["er"]
    a = 1 + math.log((u ** 4 + (u / 52) ** 2) / (u ** 4 + 0.432)) / 49 + math.log(1 + (u / 18.1) ** 3) / 18.7
    ee = (er + 1) / 2 + (er - 1) / 2 * (1 + 10 / u) ** (-a * 0.564 * ((er - 0.9) / (er + 3)) ** 0.053)
    f = 6 + (2 * math.pi - 6) * math.exp(-(30.666 / u) ** 0.7528)
    return ee, 376.73 / (2 * math.pi) * math.log(f / u + math.sqrt(1 + (2 / u) ** 2)) / math.sqrt(ee)


def width(z, b):
    lo, hi = 0.01 * b["h"], 60 * b["h"]
    for _ in range(80):
        w = math.sqrt(lo * hi)
        lo, hi = (w, hi) if line(w, b)[1] > z else (lo, w)
    return w


def quarter(z, b, f):
    w = width(z, b)
    return w, C0 / f / math.sqrt(line(w, b)[0]) / 4


def open_end(w, b):
    """Extra length of an open end (E. O. Hammerstad, 1975 [Ham75])."""
    ee, u = line(w, b)[0], w / b["h"]
    return 0.412 * b["h"] * (ee + 0.3) / (ee - 0.258) * (u + 0.264) / (u + 0.8)


def coupled(w, s, b):
    """Even and odd impedance of coupled lines, and the mean eps_eff (R. Garg and I. J. Bahl, 1979 [GB79], static)."""
    er, h, u, g = b["er"], b["h"], w / b["h"], s / b["h"]

    def caps(er):
        e0 = 8.854e-15                                            # F/mm
        ee, z = line(w, dict(b, er=er))
        cp = e0 * er * u
        cf = (math.sqrt(ee) / (C0 * 1e9 * z) - cp) / 2
        cf1 = cf / (1 + math.exp(-0.1 * math.exp(2.33 - 2.53 * u)) / g * math.tanh(10 * g)) * math.sqrt(er / ee)
        k = g / (g + 2 * u)
        k1 = math.sqrt(1 - k * k)
        r = math.log(2 * (1 + math.sqrt(k1)) / (1 - math.sqrt(k1))) / math.pi if k * k <= 0.5 else \
            math.pi / math.log(2 * (1 + math.sqrt(k)) / (1 - math.sqrt(k)))
        cga = e0 * r
        cgd = e0 * er / math.pi * math.log(1 / math.tanh(math.pi * g / 4)) + 0.65 * cf * (0.02 / g * math.sqrt(er) + 1 - er ** -2)
        return cp + cf + cf1, cp + cf + cga + cgd
    (e, o), (e1, o1) = caps(er), caps(1.0)
    z = lambda c, c1: 1 / (C0 * 1e9 * math.sqrt(c * c1))
    return z(e, e1), z(o, o1), ((math.sqrt(e / e1) + math.sqrt(o / o1)) / 2) ** 2


def coupled_size(ze, zo, b):
    """Width and gap for the wanted even and odd impedance."""
    w, s = 0.8 * width(50, b), 0.3 * b["h"]
    for _ in range(300):                                          # the width sets the mean, the gap the difference
        e, o, _ = coupled(w, s, b)
        w *= (math.sqrt(e * o) / math.sqrt(ze * zo)) ** 0.5
        s *= ((e - o) / (ze - zo)) ** 0.5
    return w, s


class Sheet:
    """A schematic, drawn from left to right."""

    def __init__(self, title, notes, b, band, ports=2):
        self.parts, self.wires, self.n, self.y, self.ports = [], [], 0, 260, ports
        self.room = 0                                             # more space below the line, for a stub that goes down
        self.title, self.notes, self.b, self.band = title, notes, b, band
        self.names = {}                                           # {name: mm}: sizes that parts use by name
        self.x = 160
        self.pac(1, 100)
        self.wire(100, self.y, 130, self.y)

    def wire(self, *p):
        self.wires.append('  <%d %d %d %d "" 0 0 0 "">' % p)

    def add(self, kind, x, y, where, *val):
        self.n += 1
        self.parts.append('  <%s MS%d 1 %d %d %s "Subst1" 0 %s>' % (kind, self.n, x, y, where, " ".join(val)))

    def pac(self, num, x):
        y = self.y
        self.parts += ['  <Pac P%d 1 %d %d %d -26 0 1 "%d" 1 "50 Ohm" 1 "0 dBm" 0 "1 GHz" 0 "26.85" 0>' % (num, x, y + 70, 18 if num > 1 else -95, num),
                       '  <GND * 1 %d %d 0 0 0 0>' % (x, y + 100)]
        self.wire(x, y, x, y + 40)

    MODEL = '"Hammerstad" 0 "Kirschning" 0'

    def mlin(self, w, l):
        self.add("MLIN", self.x, self.y, "-26 15 0 0", '"%.4g mm" 1' % w, '"%.5g mm" 1' % l, self.MODEL, '"26.85" 0')
        self.next()

    def step(self, w1, w2):
        self.add("MSTEP", self.x, self.y, "-26 -109 1 0", '"%.4g mm" 1' % w1, '"%.4g mm" 1' % w2, self.MODEL)
        self.next()

    def next(self):
        self.wire(self.x + 30, self.y, self.x + 60, self.y)
        self.x += 90

    def stub(self, w, ws, ls):
        x, y = self.x, self.y
        self.add("MTEE", x, y, "-26 75 0 2", *['"%.4g mm" 1' % v for v in (w, w, ws)], self.MODEL, '"26.85" 0 "showNumbers" 0')
        self.wire(x, y - 50, x, y - 30)
        self.add("MLIN", x, y - 80, "15 -26 0 1", '"%.4g mm" 1' % ws, '"%.5g mm" 1' % ls, self.MODEL, '"26.85" 0')
        self.wire(x, y - 130, x, y - 110)
        self.add("MOPEN", x, y - 160, "15 -12 0 1", '"%.4g mm" 1' % ws, self.MODEL, '"Kirschning" 0')
        self.next()

    def shorted(self, w, ws, ls, drill, up=False):
        """A stub that goes down (or up) to a via. Widths and lengths are texts with their unit."""
        x, y = self.x, self.y
        if up:
            self.add("MTEE", x, y, "-26 75 0 2", *['"%s" 1' % v for v in (w, w, ws)], self.MODEL, '"26.85" 0 "showNumbers" 0')
            self.wire(x, y - 50, x, y - 30)
            self.add("MLIN", x, y - 80, "15 -26 0 1", '"%s" 1' % ws, '"%s" 1' % ls, self.MODEL, '"26.85" 0')
            self.wire(x, y - 130, x, y - 110)
            self.add("MVIA", x + 20, y - 130, "20 0 0 0", '"%s" 1' % drill, '"26.85" 0')
            return self.next()
        self.add("MTEE", x, y, "-26 -95 0 0", *['"%s" 1' % v for v in (w, w, ws)], self.MODEL, '"26.85" 0 "showNumbers" 0')
        self.wire(x, y + 30, x, y + 50)
        self.add("MLIN", x, y + 80, "15 -26 0 1", '"%s" 1' % ws, '"%s" 1' % ls, self.MODEL, '"26.85" 0')
        self.wire(x, y + 110, x, y + 130)
        self.add("MVIA", x + 20, y + 130, "20 0 0 0", '"%s" 1' % drill, '"26.85" 0')
        self.room = max(self.room, 160)
        self.next()

    def open(self, w):
        self.wires.pop()
        self.wire(self.x - 60, self.y, self.x - 30, self.y)
        self.add("MOPEN", self.x, self.y, "-26 -84 1 0", '"%.4g mm" 1' % w, self.MODEL, '"Kirschning" 0')

    def pair(self, w, l, s):
        """Coupled lines: in at the top left, out at the bottom right, the other two ends open."""
        self.wire(self.x - 30, self.y, self.x + 50, self.y)       # room for the text
        self.x += 80
        self.y += 30
        x, y = self.x, self.y
        self.add("MCOUPLED", x, y, "-10 37 0 0", '"%.4g mm" 1' % w, '"%.5g mm" 1' % l, '"%.4g mm" 1' % s, '"Kirschning" 0 "Kirschning" 0 "26.85" 0')
        self.add("MOPEN", x + 30, y - 60, "15 -32 0 1", '"%.4g mm" 0' % w, self.MODEL, '"Kirschning" 0')
        self.add("MOPEN", x - 30, y + 60, "-55 -10 0 3", '"%.4g mm" 0' % w, self.MODEL, '"Kirschning" 0')
        self.y += 30
        self.next()

    def write(self, path):
        if self.ports == 2:
            self.pac(2, self.x + 30)
            self.wires.pop()
            self.wire(self.x + 30, self.y, self.x + 30, self.y + 40)
            self.wire(self.x - 30, self.y, self.x + 30, self.y)
            self.wires = [w for w in self.wires if w != '  <%d %d %d %d "" 0 0 0 "">' % (self.x - 60, self.y, self.x - 30, self.y)]
            self.wires = [w for w in self.wires if w != '  <%d %d %d %d "" 0 0 0 "">' % (self.x - 30, self.y, self.x + 30, self.y)]
            self.wire(self.x - 60, self.y, self.x + 30, self.y)
        y = self.y + 190 + self.room
        lo, hi = self.band
        eq = ['"dB_S11=dB(S[1,1])" 1'] + (['"dB_S21=dB(S[2,1])" 1'] if self.ports == 2 else [])
        self.parts += [
            '  <SUBST Subst1 1 130 %d -30 24 0 0 "%g" 1 "%g mm" 1 "%g um" 1 "%g" 1 "1.72e-08" 1 "1.5e-07" 1>' %
            (y + 30, self.b["er"], self.b["h"], 1000 * self.b["t"], self.b["tand"]),
            '  <.SP SP1 1 300 %d 0 61 0 0 "lin" 1 "%g GHz" 1 "%g GHz" 1 "401" 1 "no" 0 "1" 0 "2" 0 "no" 0 "no" 0>' % (y, lo, hi),
            '  <Eqn Eqn1 1 560 %d -31 16 0 0 %s "yes" 0>' % (y + 20, " ".join(eq))]
        if self.names:
            self.parts.append('  <Eqn Sizes 1 820 %d -31 16 0 0 %s "no" 0>' % (y + 20, " ".join('"%s=%.6ge-3" 1' % n for n in self.names.items())))
        curves = ['\t<"dB_S11" #0000ff 2 3 0 0 0>'] + (['\t<"dB_S21" #ff0000 2 3 0 0 0>'] if self.ports == 2 else [])
        text = "\\n".join([self.title, *self.notes])
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join([
            "<Qucs Schematic 0.0.19>", "<Properties>", "  <View=-20,-60,1500,1200,1,0,0>", "  <Grid=10,10,1>",
            "  <DataSet=%s.dat>" % path.stem, "  <DataDisplay=%s.dpl>" % path.stem, "  <OpenDisplay=0>", "  <Script=%s.m>" % path.stem,
            "  <RunScript=0>", "  <showFrame=0>", "</Properties>", "<Symbol>", "</Symbol>", "<Components>", *self.parts, "</Components>",
            "<Wires>", *self.wires, "</Wires>", "<Diagrams>",
            "  <Rect 780 %d 480 300 3 #c0c0c0 1 00 0 %g %g %g 0 -40 10 5 1 -1 1 1 315 0 225 1 0 0 \"Frequency (Hz)\" \"dB\" \"\">" %
            (y + 260, lo * 1e9, (hi - lo) * 1e8, hi * 1e9), *curves, "  </Rect>", "</Diagrams>", "<Paintings>",
            '  <Text 90 -40 12 #000000 0 "%s">' % text, "</Paintings>", ""]))
        print(path)


def main(out):
    out = Path(out)
    w50 = width(50, FR4)

    s = Sheet("50 ohm line, 30 mm, FR-4", ["The first check of any solver: S11 below -25 dB."], FR4, (0.5, 6))
    s.mlin(w50, 30)
    s.write(out / "line-50ohm/line_50ohm.sch")

    f = 2.45
    ws, q = quarter(50, FR4, f)
    s = Sheet("Open stub, a quarter wave at %g GHz, FR-4" % f, ["It shorts the line at %g GHz: a notch in S21." % f], FR4, (0.5, 6))
    s.mlin(w50, 15), s.stub(w50, ws, q - open_end(ws, FR4)), s.mlin(w50, 15)
    s.write(out / "open-stub/open_stub.sch")

    w, q = quarter(25, FR4, f)
    s = Sheet("Quarter wave of 25 ohm between 50 ohm lines, FR-4", [
        "Theory without loss: S11 = -4.4 dB and S21 = -1.9 dB at %g GHz," % f, "and a perfect match at twice that frequency."], FR4, (0.5, 6))
    s.mlin(w50, 15), s.step(w50, w), s.mlin(w, q), s.step(w, w50), s.mlin(w50, 15)
    s.write(out / "impedance-step/impedance_step.sch")

    pw = C0 / 2 / f * math.sqrt(2 / (FR4["er"] + 1))              # C. A. Balanis, Antenna Theory [Bal]: patch width, then length
    pl = C0 / 2 / f / math.sqrt(line(pw, FR4)[0]) - 2 * open_end(pw, FR4)
    r = 200                                                       # ohm at the edge, with the loss of FR-4 (radiation alone: about 490)
    wt, lt = quarter(math.sqrt(50 * r), FR4, f)
    s = Sheet("Patch antenna for %g GHz with a quarter-wave feed, FR-4" % f, [
        "Compare: Qucs treats the patch as a line and does not know that it radiates."], FR4, (2, 3), ports=1)
    s.mlin(w50, 10), s.step(w50, wt), s.mlin(wt, lt), s.step(wt, pw), s.mlin(pw, pl), s.open(pw)
    s.write(out / "patch-antenna/patch_antenna.sch")
    print("  patch %.1f x %.1f mm, edge about %.0f ohm, feed %.2f mm wide" % (pw, pl, r, wt))

    f, bw, b = 5.8, 0.06, RO4350B
    gk = [1, 1.0315, 1.1474, 1.0315, 1]                           # Chebyshev, 0.1 dB, three resonators
    # Inverters, and the impedances from them below: S. B. Cohn, 1958 [Coh58]
    j = [math.sqrt(math.pi * bw / 2 / gk[1])] + [math.pi * bw / 2 / math.sqrt(gk[k] * gk[k + 1]) for k in (1, 2)]
    j.append(j[0])
    w50 = width(50, b)
    s = Sheet("Edge-coupled band-pass filter, %g GHz, RO4350B 0.508 mm" % f, [
        "Three half-wave resonators, 0.1 dB Chebyshev, designed for 6 % bandwidth."], b, (3, 9))
    s.mlin(w50, 5)
    last = w50
    for k in j:
        w, gap = coupled_size(50 * (1 + k + k * k), 50 * (1 - k + k * k), b)
        l = C0 / f / math.sqrt(coupled(w, gap, b)[2]) / 4 - open_end(w, b)
        print("  coupled pair: w %.3f, gap %.3f, length %.3f mm" % (w, gap, l))
        s.step(last, w), s.pair(w, l, gap)
        last = w
    s.step(last, w50), s.mlin(w50, 5)
    s.write(out / "coupled-line-filter/coupled_line_filter.sch")

    # Dimensions, material and expected result: L. Lascari, "Tolerance Analysis for Planar Microwave Circuits", 2013, slides 11, 24, 29
    b = dict(er=2.2, h=0.254, t=0.018, tand=0.0009)
    w50, w, l, end, mid = 0.75, 0.275, 1.85, 0.125, 0.35
    s = Sheet("29 GHz edge-coupled band-pass filter, RT/duroid 5880 0.254 mm", [
        "From the 2013 tolerance talk on rfdude.com. A short narrow line replaces the taper of the original."], b, (22, 36))
    s.mlin(w50, 1.5), s.step(w50, w), s.mlin(w, 0.25)
    for gap in (end, mid, mid, end):
        s.pair(w, l, gap)
    s.mlin(w, 0.25), s.step(w, w50), s.mlin(w50, 1.5)
    s.write(out / "filter-29ghz/filter_29ghz.sch")

    f, b = 10, RO4350B
    w, q = quarter(50, b, f)
    s = Sheet("Two shorted stubs on opposite sides, %g GHz, RO4350B 0.508 mm" % f, [
        "Half a wave long with a via at the end: each shorts the line at about %g GHz." % f,
        "Made to see what the position of the holes does."], b, (7, 13))
    s.names = dict(Ws=float("%.4g" % w), Ls=float("%.4g" % (2 * q - 0.7)), D=0.3)      # the via counts as 0.7 mm of line
    size = ("%.4g mm" % w, "Ws", "Ls", "D")
    s.mlin(w, 8), s.shorted(*size), s.mlin(w, q), s.shorted(*size, up=True), s.mlin(w, 8)
    s.write(out / "shorted-stubs/shorted_stubs.sch")

    # Made to show mistakes of a translation: no two sizes are the same, nothing is symmetrical, mm and mil are mixed
    b, mil = RO4350B, 0.0254
    s = Sheet("Format test, RO4350B 0.508 mm: no circuit of any use", [
        "If a program mirrors it, mixes up mm and mil, exchanges the ports or loses the via, it shows.",
        "The shorted stub is 0.6 mm wide and 4 mm long, the open one 40 mil and 5 mm."], b, (0.5, 12))
    s.mlin(1.1, 8), s.stub(1.1, 40 * mil, 5), s.mlin(1.1, 6), s.shorted("1.1 mm", "0.6 mm", "4 mm", "0.3 mm"), s.mlin(1.1, 3), s.step(1.1, 60 * mil), s.mlin(60 * mil, 9)
    text = "\n".join(s.parts).replace('"1.016 mm"', '"40 mil"').replace('"1.524 mm"', '"60 mil"')
    s.parts = text.split("\n")
    s.write(out / "format-test/format_test.sch")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent)
