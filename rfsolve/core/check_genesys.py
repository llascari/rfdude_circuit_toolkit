"""Calculate the schematics of a Genesys design in Qucs-S and circuitRF, and compare them with the linear result that Genesys stored for it.

Only linear results: they come from circuit models too. A Momentum result also has the coupling between parts and the box, so it cannot tell a wrong conversion.
"""
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

import read_genesys as g
import report

# Limits for the median |dS|, the largest |dS| and the difference of the best S21 in dB. Set on six designs, and on five mistakes made on purpose in one of
# them. The median alone does not see a wrong capacitor in a narrow filter. Never zero: the programs have other models of tees and crosses, and ideal parts.
SAME, NEAR = (0.1, 0.6, 1.0), (0.25, 1.0, 2.0)


def stored(root, name):
    """(name of the result, network, is it out of date) of the newest linear result of a design, or None."""
    data, out = {d.get("XName"): d for d in g.items(root, "DataSet")}, []
    for a in root.iter("Item"):
        if a.get("Type") != "Linear Analysis":
            continue
        par = {p.get("XName"): g.field(p, "DataEntry") or g.field(p, "Data") for p in a.findall("Item")}
        if par.get("DesignName") != name:
            continue
        plain = "%s_%s_Data" % (a.get("XName"), name)
        for n, d in data.items():
            if n == par.get("DataName") or re.fullmatch(re.escape(plain) + r"\d*", n):
                try:
                    c = g.cases(d)
                except ValueError:
                    continue
                if len(c) == 1 and len(c[0][1]) > 10:
                    out.append((float(g.field(d, "TimeStamp") or 0), n, c[0][1], str(g.field(a, "NeedRun")) == "1"))
    return max(out, key=lambda x: x[0])[1:] if out else None


def qucs(sch, n):
    import skrf

    import main
    with tempfile.TemporaryDirectory() as t:
        r = main.qucs_model(sch, Path(t), n)
    if r is None:
        return None
    z = {int(p): float(v) for p, v in re.findall(r'<Pac P\d+ [^>]*?"(\d+)" 1 "([\d.eE+-]+) Ohm"', sch.read_text())}
    if len(z) == n and any(abs(v - 50) > 1e-6 for v in z.values()):
        x = skrf.Network(f=r["f"], s=r["s"], z0=[z[k] for k in sorted(z)], f_unit="hz")
        x.renormalize(50)
        r["s"] = x.s
    return r


def circuitrf(sch, n):
    import skrf

    import versions
    import write_circuitrf
    with tempfile.TemporaryDirectory() as t:
        f = Path(t) / ("x.s%dp" % n)
        try:
            write_circuitrf._circuitrf("sparam", sch, "-o", f)
        except FileNotFoundError:
            return None
        if not f.exists():
            return None
        x = skrf.Network(str(f))
        z = {int(p): complex(float(a), float(b)) for p, a, b in re.findall(r"!\s*Port (\d+): Z0 = <([^;]+); ([^>]+)>", f.read_text(encoding="utf-8", errors="replace"))}
    if len(z) == n:                                                          # ports that are not all alike are only named in a comment, which skrf does not read
        x.z0 = [[z[k] for k in sorted(z)]] * len(x)                          # for each frequency: a plain list means something else if there are as many frequencies as ports
    x.renormalize(50)
    return dict(f=x.f, s=x.s, version=versions.of("circuitrf"))


def judge(*values):
    inside = lambda limits: all(v <= x for v, x in zip(values, limits))
    return "agrees" if inside(SAME) else "similar, look at the plot" if inside(NEAR) else "DOES NOT AGREE, look at the plot"


def reach(f, d):
    """The frequency up to which the difference stays small, or None if it is large from the start or never."""
    k = np.where(d > SAME[0])[0]
    return f[k[0] - 1] if len(k) and k[0] else None


def check(ref, files, title, png, copper=None, em=None, notes=()):
    """Lines for the summary, and a plot. `files`: {"qucs": schematic, "circuitrf-model": schematic}; `em`: the stored Momentum result; `notes` of the conversion."""
    name, n, old = ref
    with ThreadPoolExecutor(2) as pool:
        jobs = {k: pool.submit({"qucs": qucs, "circuitrf-model": circuitrf}[k], f, n.nports) for k, f in files.items()}
    results, lines = {"genesys": dict(f=n.f, s=n.s, version="Genesys")}, []
    label = lambda k: report.STYLE[k][0]
    for k, j in jobs.items():
        try:
            r = j.result()
        except Exception as e:                                          # the conversion is done: a check that fails must not lose it
            r = None
            lines.append("    %s: not calculated, %s" % (label(k), type(e).__name__))
        else:
            if r is None:
                lines.append("    %s: not calculated" % label(k))
        if r is not None and r["s"].shape[1] == n.nports:
            results[k] = r
    ideal, moved = any(": ideal" in x for x in notes), any("but the layout has" in x for x in notes)
    calculated = len(results) > 1
    if em is not None and not ideal and em.nports == n.nports:             # with parts on it the board alone is another circuit
        results["genesys-em"] = dict(f=em.f, s=em.s)
    rows, _ = report.table(results, "genesys")
    unit, u = ("MHz", 1e6) if n.f[-1] < 2e9 else ("GHz", 1e9)
    out, peak, worse = [], None, False
    for row in rows:
        k = row["name"]
        f, y = results[k]["f"], report.db(results[k]["s"][:, 1 if n.nports > 1 else 0, 0])
        t = "    %-24s best S%d1 %.2f dB at %.4g %s" % (label(k), 2 if n.nports > 1 else 1, y.max(), f[y.argmax()] / u, unit)
        peak = y.max() if k == "genesys" else peak
        if k != "genesys":
            t += "; |dS| median %.3f, largest %.3f" % (row["median"], row["worst"])
        if k not in ("genesys", "genesys-em"):
            use = (f >= n.f[0]) & (f <= n.f[-1])
            far = reach(f[use], np.abs(results[k]["s"][use] - report.on(f[use], results["genesys"])).max(axis=(1, 2)))
            verdict = judge(row["median"], row["worst"], abs(y.max() - peak))
            worse |= verdict != "agrees"
            t += ": " + verdict + (", within %g up to %.3g %s" % (SAME[0], far / u, unit) if far and verdict != "agrees" else "")
        out.append(t)
    if calculated:
        png.parent.mkdir(exist_ok=True)
        report.plot(results, "genesys", title, png, copper)
        out.append("    plot: %s/%s" % (png.parent.name, png.name))
    if worse and moved:
        out.append("    NOTE: some sizes in the layout are not those of the formulas (see below). Genesys calculates with the formulas, the schematics have the layout")
    if worse and ideal and n.f[-1] > 3e9:
        out.append("    NOTE: the R, L and C are ideal here. At some GHz the parasitics of real ones matter, and Genesys had models with them")
    if old:
        out.append("    NOTE: Genesys marks its result as out of date: something was changed after it. A difference can come from that")
    return ["  check against the stored linear result %s:" % name] + out + lines
