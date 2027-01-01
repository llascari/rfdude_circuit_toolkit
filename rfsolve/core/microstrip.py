"""Formulas for microstrip lines and steps, for estimates. Only `math`, so KiCad's Python can load it too. Sources in full: docs/literature.md."""
import math

C0 = 299792458.0


def er_eff_z0(w, h, er):
    """Static microstrip without thickness: effective permittivity and impedance. E. Hammerstad and O. Jensen, 1980 [HJ80]."""
    u = w / h
    a = 1 + math.log((u ** 4 + (u / 52) ** 2) / (u ** 4 + 0.432)) / 49 + math.log(1 + (u / 18.1) ** 3) / 18.7
    b = 0.564 * ((er - 0.9) / (er + 3)) ** 0.053
    ee = (er + 1) / 2 + (er - 1) / 2 * (1 + 10 / u) ** (-a * b)
    f = 6 + (2 * math.pi - 6) * math.exp(-(30.666 / u) ** 0.7528)
    return ee, 376.73 / (2 * math.pi) * math.log(f / u + math.sqrt(1 + (2 / u) ** 2)) / math.sqrt(ee)


def step_of_guides(w1, w2, l1, l2, z1, f, common_edge):
    """Series inductance in H of a step between two lines given by effective widths w1 > w2 and wavelengths l1, l2 (one unit for all four), z1 in ohm, f in Hz.
    B. C. Wadell, 1991 [Wad91], equations 5.5.13.4 and 5.5.13.6 to 5.5.13.11, after R. K. Hoffmann, 1987 [Hof87].
    CORRECTED here: the exponent of (1 + a) / (1 - a) in B (5.5.13.7) is 2 / a. The book and its errata print a / 2, which fails against mode matching."""
    n = 1 if common_edge else 2                                                 # the book's Delta
    a = w2 / w1
    q, d = (1 + a) / (1 - a), (4 * a / (1 - a * a)) ** 2
    root = lambda w, l: math.sqrt(1 - (2 * w / (n * l)) ** 2)
    ratio = lambda w, l: (1 + root(w, l)) / (1 - root(w, l))
    big_a = q ** (2 * a) * ratio(w1, l1) - (1 + 3 * a * a) / (1 - a * a)
    big_b = q ** (2 / a) * ratio(w2, l2) + (3 + a * a) / (1 - a * a)
    s = math.log((1 - a * a) / (4 * a) * q ** ((a + 1 / a) / 2)) + 2 * (big_a + big_b + 2 * d) / (big_a * big_b - d * d)
    s += (w1 / (2 * n * l1)) ** 2 * q ** (-4 * a) * ((5 * a * a - 1) / (1 - a * a) + 4 * a * a * d / (3 * big_a)) ** 2
    return z1 / (2 * math.pi * f) * 4 * w1 / (n * l1) * s


def step_inductance(w1, w2, h, er, common_edge, f=1e8):
    """Series inductance in H of a microstrip step, sizes in mm. Effective widths: [Wad91], equations 5.5.13.12 to 5.5.13.15."""
    def line(w):
        ee, z = er_eff_z0(w, h, er)
        static = 376.73 * h / er_eff_z0(w, h, 1.0)[1]
        return w + (static - w) / (1 + f * 2 * w * 1e-3 * math.sqrt(er) / C0), C0 / f / math.sqrt(ee) * 1e3, z
    (e1, l1, z1), (e2, l2, _) = line(max(w1, w2)), line(min(w1, w2))
    return step_of_guides(e1, e2, l1, l2, z1, f, common_edge)


def open_end(w, h, er):
    """Capacitance to ground in F of the open end of a line, sizes in mm. M. Kirschning, R. H. Jansen and N. H. L. Koster, 1981 [KJK81], static."""
    u, (e, z) = w / h, er_eff_z0(w, h, er)
    q1 = 0.434907 * (e ** 0.81 + 0.26) / (e ** 0.81 - 0.189) * (u ** 0.8544 + 0.236) / (u ** 0.8544 + 0.87)
    q2 = 1 + u ** 0.371 / (2.358 * er + 1)
    q3 = 1 + 0.5274 / e ** 0.9236 * math.atan(0.084 * u ** (1.9413 / q2))
    q4 = 1 + 0.0377 * (6 - 5 * math.exp(0.036 * (1 - er))) * math.atan(0.067 * u ** 1.456)
    q5 = 1 - 0.218 * math.exp(-7.5 * u)
    return q1 * q3 * q5 / q4 * h / 1e3 * math.sqrt(e) / (C0 * z)


def gap(w1, w2, s, h, er):
    """(between the ends, from the first to ground, from the second to ground) in F of a gap s between the ends of two lines, sizes in mm.
    M. Kirschning, R. H. Jansen and N. H. L. Koster, 1983 [KJK83], as in the technical papers of Qucs, equations 11.193 to 11.200. For widths of 0.1 to 3 board heights, one up to 3 times the other."""
    if w2 < w1:                                                             # the equations want the narrow one first
        c, b, a = gap(w2, w1, s, h, er)
        return c, a, b
    u, r, g = w1 / h, w2 / w1, s / h
    q5 = 1.23 / (1 + 0.12 * (r - 1) ** 0.9)
    q1 = 0.04598 * (0.03 + u ** q5) * (0.272 + 0.07 * er)
    q2 = 0.107 * (u + 9) * g ** 3.23 + 2.09 * g ** 1.05 * (1.5 + 0.3 * u) / (1 + 0.6 * u)
    q3, q4 = (math.exp(-0.5978 * r ** p) - 0.55 for p in (1.35, -1.35))
    between = 500e-12 * h / 1e3 * math.exp(-1.86 * g) * q1 * (1 + 4.19 * (1 - math.exp(-0.785 * math.sqrt(1 / u) * r)))
    return between, open_end(w1, h, er) * (q2 + q3) / (q2 + 1), open_end(w2, h, er) * (q2 + q4) / (q2 + 1)
