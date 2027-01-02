"""Put the results of all solvers on one page: compare.png, summary.txt, summary.json."""
import numpy as np

# fixed colour for each source, so that a missing solver does not recolour the others
STYLE = {"openems": ("openEMS (FDTD, 3D)", "#2a78d6"), "emerge": ("EMerge (FEM, 3D)", "#1baf7a"),
         "mom25d": ("mom25d (open MoM)", "#eda100"), "fieldforge": ("Fieldforge (boxed MoM)", "#008300"),
         "circuitrf": ("circuitRF (open MoM)", "#4a3aa7"),
         "hertzon": ("Hertzon (open MoM)", "#d6409f"), "hertzon-fem": ("Hertzon (adaptive FEM, 3D)", "#a8501f"), "sonnet": ("Sonnet (MoM in a box)", "#0e8f9e"), "qucs": ("Qucs circuit model", "#e34948"),
         "circuitrf-model": ("circuitRF circuit model", "#4a3aa7"), "genesys": ("Genesys, linear", "#0b0b0b"), "genesys-em": ("Genesys, Momentum", "#898781"), "reference": ("reference data", "#0b0b0b")}

COMMERCIAL = {"sonnet": "Sonnet", "genesys": "Genesys", "genesys-em": "Genesys"}


def private(solvers):
    """The lines for a report with results of commercial programs, or none."""
    of = sorted({COMMERCIAL[n] for n in solvers if n in COMMERCIAL})
    return ["**For your own use: this report holds results of %s.** Before you show it to others, read your licence or ask the company." % " and ".join(of), ""] if of else []


def db(x):
    return 20 * np.log10(np.maximum(np.abs(x), 1e-6))


def read_csv(path, n):
    """Magnitudes in dB, for example read from a published plot: 'GHz,S21 dB,S31 dB' and an empty field where nothing is known."""
    import csv
    rows = list(csv.reader(l for l in open(path) if not l.startswith("#")))
    v = np.array([[float(c) if c.strip() else np.nan for c in r] for r in rows[1:]])
    s = np.zeros((len(v), n, n), complex)
    for k, name in enumerate(rows[0][1:], 1):
        i, j = int(name.strip()[1]) - 1, int(name.strip()[2]) - 1
        y, known = v[:, k].copy(), ~np.isnan(v[:, k])
        at = np.where(known)[0]
        y[:at[0]] = y[at[-1] + 1:] = -80
        for a, b in zip(at[:-1], at[1:]):              # a gap: hidden by another curve, or below the edge of the plot
            if b > a + 1:
                y[a + 1:b] = np.interp(v[a + 1:b, 0], v[[a, b], 0], y[[a, b]]) if min(y[a], y[b]) > -40 else -80
        s[:, i, j] = 10 ** (y / 20)
    return dict(f=v[:, 0] * 1e9, s=s, magnitude_only=True)


def on(f, r):
    """S of result r at frequencies f (inside its band), with a smooth curve through its points."""
    from scipy.interpolate import CubicSpline
    x, k = np.unique(r["f"], return_index=True)
    return CubicSpline(x, r["s"][k], axis=0)(f) if len(x) > 3 else np.stack(
        [[np.interp(f, x, r["s"][k][:, i, j].real) + 1j * np.interp(f, x, r["s"][k][:, i, j].imag) for j in range(r["s"].shape[2])]
         for i in range(r["s"].shape[1])]).transpose(2, 0, 1)


DS = "|dS| = |S - S_baseline|, from the complex S-parameters, so magnitude and phase count. Linear and without a unit, not dB: 0 is the same, 1 is the whole incident wave"


PHYSICAL = 1.02                 # largest sum of |S|^2 at one port that a result may have


def middle(results):
    """The solver with the smallest median difference from all the others: no solver is right by definition."""
    def distance(k):
        a, d = results[k], []
        for n, b in results.items():
            if n != k:
                f = b["f"][(b["f"] >= a["f"][0]) & (b["f"] <= a["f"][-1])]
                d.append(np.median(np.abs(on(f, a) - on(f, b)).max(axis=(1, 2))))
        return np.median(d) if d else 0.0
    sound = {k: r for k, r in results.items() if r.get("magnitude_only") or np.sum(np.abs(r["s"]) ** 2, axis=1).max() <= PHYSICAL}      # more power out than in is wrong for sure
    many = {k: r for k, r in (sound or results).items() if len(r["f"]) >= 60} or sound or results      # it is interpolated: it needs many points
    return min(many, key=distance)


def magnitude(f, r, i, j):
    """|Sij| in dB of result r at frequencies f."""
    return np.interp(f, r["f"], db(r["s"][:, i, j]))


def paths(results, name):
    """For more than two ports: each path from port 1, with its best value and band edges, and the largest coupling of the others."""
    o = ["", "%-25s" % "paths" + "%6s%10s%20s%20s" % ("", "best dB", "-3 dB from best", "-20 dB")]
    for k, r in results.items():
        f, n = r["f"] / 1e9, r["s"].shape[1]
        for p in range(1, n):
            y = db(r["s"][:, p, 0])
            o.append("%-25s%6s%10.2f%20s%20s" % (name(k) if p == 1 else "", "S%d1" % (p + 1), y.max(), edges(f, y, y.max() - 3), edges(f, y, -20)))
        c = np.stack([db(r["s"][:, q, p]) for p in range(1, n) for q in range(p + 1, n)]).max(axis=0)
        o.append("%-25s%6s%10.2f at %.2f GHz (largest between the other ports)" % ("", "", c.max(), f[c.argmax()]))
    return o


def edges(f, y, level):
    """First and last frequency where y passes level, as text; ... where it is above level at the end of the band."""
    k = np.where(y > level)[0]
    if not len(k):
        return "-"
    a, b = k[0], k[-1]
    lo = "..." if a == 0 else "%.2f" % np.interp(level, [y[a - 1], y[a]], [f[a - 1], f[a]])
    hi = "..." if b == len(f) - 1 else "%.2f" % np.interp(-level, [-y[b], -y[b + 1]], [f[b], f[b + 1]])
    return "%s to %s" % (lo, hi)


def crossing(f, y, level):
    """First frequency where y falls through level."""
    k = np.where((y[:-1] >= level) & (y[1:] < level))[0]
    return None if not len(k) else float(np.interp(-level, [-y[k[0]], -y[k[0] + 1]], [f[k[0]], f[k[0] + 1]]))


def table(results, base):
    """Complex differences from the baseline solver, and magnitude differences from reference data.

    Compared at each solver's own frequencies: the baseline is interpolated, a coarse solver is not. Reference data are
    usually measured through connectors of unknown length, so their phase says nothing about a solver.
    """
    from scipy.interpolate import PchipInterpolator
    fmin = max(r["f"][0] for r in results.values())
    fmax = min(r["f"][-1] for r in results.values())
    fine = np.linspace(fmin, fmax, 2001)
    rows = []
    for k, r in results.items():
        use = (r["f"] >= fmin) & (r["f"] <= fmax)
        f, s = r["f"][use], r["s"][use]
        i = (1, 0) if s.shape[1] > 1 else (0, 0)
        x, once = np.unique(r["f"], return_index=True)
        y = PchipInterpolator(x, db(r["s"][once][:, i[0], i[1]]))(fine)
        row = dict(name=k, points=int(len(f)), seconds=r.get("seconds"), host=r.get("host"), version=r.get("version"),
                   f3=crossing(fine, y, -3.0), f20=crossing(fine, y, -20.0),
                   power=float(np.max(np.sum(np.abs(s) ** 2, axis=1))), z0=r.get("info", {}).get("z0"),
                   eeff=r.get("info", {}).get("eeff"))
        if r.get("magnitude_only"):
            row.update(power=None)
        if k != "reference" and base != "reference":
            dif = np.abs(s - on(f, results[base])).max(axis=(1, 2))
            row.update(median=float(np.median(dif)), worst=float(dif.max()))
        if k != "reference" and "reference" in results:
            paths = [(p, 0) for p in range(1, s.shape[1])] or [(0, 0)]
            m = np.concatenate([magnitude(f, results["reference"], *p) for p in paths])
            t = np.concatenate([db(s[:, p[0], p[1]]) for p in paths])
            for name, w in (("ref_pass", m > -10), ("ref_stop", (m <= -10) & (m > -50))):
                if w.any():
                    row[name] = float(np.median(np.abs(t - m)[w]))
        rows.append(row)
    return rows, (fmin, fmax)


def made_with(results):
    """The versions behind these results, for the text and the plot."""
    import versions
    own = {k: r.get("version") for k, r in results.items() if k not in ("reference", "genesys", "genesys-em")}
    known = dict.fromkeys(p for v in own.values() if v for p in v.split(", "))
    old = [k for k, v in own.items() if not v]
    return "; ".join([*known] + (["%s: version not written down" % ", ".join(old)] if old else []) + [v for v in [versions.ourselves()] if v])


def text(results, base, title, warnings, failed):
    rows, (a, b) = table(results, base)
    ref = "reference" in results
    name = lambda k: STYLE.get(k, (k,))[0]
    col = [("time s", "seconds", "%.0f", 1), ("|dS| med", "median", "%.3f", 1), ("|dS| max", "worst", "%.3f", 1),
           ("-3dB GHz", "f3", "%.3f", 1e9), ("-20dB GHz", "f20", "%.3f", 1e9), ("Z0 ohm", "z0", "%.1f", 1),
           ("eps_eff", "eeff", "%.2f", 1), ("power", "power", "%.3f", 1)]
    if ref:
        col[3:3] = [("ref pass", "ref_pass", "%.2f dB", 1), ("ref stop", "ref_stop", "%.2f dB", 1)]
    o = [title, "", "%.3f to %.3f GHz, 50 ohm, referred to the pad centres. Baseline: %s." % (a / 1e9, b / 1e9, name(base)), "",
         "%-25s" % "solver" + "".join("%11s" % c[0] for c in col)]
    for r in rows:
        o.append("%-25s" % name(r["name"]) + "".join("%11s" % ("-" if r.get(k) is None else fmt % (r[k] / u)) for _, k, fmt, u in col))
    if next(iter(results.values()))["s"].shape[1] > 2:
        o += paths(results, name)
    o += ["", DS + ".", "At each frequency that the solver solved, the S-parameter that differs most; med and max: the median and the largest of these over the band.",
          "power: largest sum of |S|^2 at one port, linear, 1 is all of the incident power; above 1.02 a result is not physical."]
    o += ["-3dB, -20dB GHz: where |S21| (|S11| for one port) first falls through that level, on a smooth curve through the solved points. report.md draws straight lines",
          "between them: where the two give different frequencies, the solver has too few points there."]
    if ref:
        o += ["ref pass / ref stop: median difference in dB of |Sn1| from the reference data where it passes more than -10 dB, and from -10",
              "to -50 dB. Magnitude only: the connectors of a measurement shift its phase."]
    for r in rows:
        if (r["power"] or 0) > PHYSICAL and r["name"] != "reference":
            o.append("WARNING %s: power %.3f, more comes out than goes in." % (r["name"], r["power"]))
    o += ["WARNING board: " + w for w in warnings]
    for k, r in results.items():
        o += ["note %s: %s" % (k, " ".join(w.split())[:260]) for w in r.get("info", {}).get("solver_warnings", [])[:4]]
    o += ["%s %s: %s" % (("SKIPPED", k, v.split("skipped: ", 1)[1]) if "skipped: " in v else ("FAILED", k, v)) for k, v in failed.items()]
    o += ["", "Made with " + made_with(results) + "."]
    return "\n".join(o) + "\n", rows


def plot(results, base, title, path, copper=None, ports=()):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": "sans-serif", "font.size": 10, "axes.edgecolor": "#898781", "axes.labelcolor": "#52514e",
                         "xtick.color": "#52514e", "ytick.color": "#52514e", "axes.titlecolor": "#0b0b0b"})
    two = next(iter(results.values()))["s"].shape[1] > 1
    fig, ax = plt.subplots(2, 2, figsize=(13, 8.5), facecolor="#fcfcfb")
    order = [k for k in STYLE if k in results] + [k for k in results if k not in STYLE]
    fmin, fmax = min(r["f"][0] for r in results.values()) / 1e9, max(r["f"][-1] for r in results.values()) / 1e9
    for k in order:
        r = results[k]
        name, col = STYLE.get(k, (k, "#898781"))
        f, s = r["f"] / 1e9, r["s"]
        st = dict(color=col, lw=2, label=name, ls=":" if k == "qucs" else "-", zorder=5 if k == "reference" else 3)
        if len(f) < 60:                                 # a solver with few frequencies: show the points, not a smooth curve
            st.update(marker="o", ms=5, lw=1)
        ax[0, 0].plot(f, db(s[:, 1, 0] if two else s[:, 0, 0]), **st)
        if s.shape[1] > 2:
            ax[0, 0].plot(f, db(s[:, 2, 0]), **dict(st, label="_", ls="--"))
            ax[0, 0].plot(f, db(s[:, 2, 1]), **dict(st, label="_", ls=":", lw=1.2))
        ax[0, 1].plot(f, db(s[:, 0, 0]), **st)
        if k not in (base, "reference"):
            b = results[base]
            ff = r["f"][(r["f"] >= b["f"][0]) & (r["f"] <= b["f"][-1])]
            if len(ff):
                e = np.abs(on(ff, r) - on(ff, b)).max(axis=(1, 2))
                ax[1, 0].plot(ff / 1e9, e, **st)
    many = next(iter(results.values()))["s"].shape[1] > 2
    ax[0, 0].set(title="|S21| (line), |S31| (dashed), |S32| (dotted)" if many else "|S21|" if two else "|S11|", ylabel="dB", ylim=(-60, 3))
    ax[0, 1].set(title="|S11|", ylabel="dB", ylim=(-40, 3))
    ax[1, 0].set(title="|dS| from %s, S-parameter that differs most" % STYLE.get(base, (base,))[0], ylabel="|dS|, linear, no unit", xlabel="GHz")
    ax[1, 0].set_ylim(bottom=0)
    ax[1, 0].set_visible(len([k for k in results if k != "reference"]) > 1)
    for a in ax.flat[:3]:
        a.set_facecolor("#fcfcfb")
        a.grid(color="#e1e0d9", lw=0.8)
        a.spines[["top", "right"]].set_visible(False)
        a.set_xlim(0 if fmin < 0.3 * fmax else fmin, fmax)
    a = ax[1, 1]
    a.set_facecolor("#fcfcfb")
    draw(a, copper, ports)
    fig.suptitle(title, x=0.01, ha="left", fontsize=13, color="#0b0b0b")
    fig.legend(*ax[0, 0].get_legend_handles_labels(), frameon=False, fontsize=9, loc="upper left", bbox_to_anchor=(0.005, 0.965), ncol=4)
    fig.tight_layout(rect=(0, 0, 1, 0.92))
    fig.text(0.01, 0.004, made_with(results), fontsize=7, color="#898781")
    fig.savefig(path, dpi=110)
    plt.close(fig)


def draw(a, copper, ports, vias=()):
    from matplotlib.patches import Circle
    from picture import patch
    if copper is None:
        a.axis("off")
        return
    for p in getattr(copper, "geoms", [copper]):
        a.add_patch(patch(p, fc="#c98500", ec="none", alpha=0.75))
    x0, y0, x1, y1 = copper.bounds
    size = max(x1 - x0, y1 - y0)
    for v in vias:                                                # never smaller than can be seen
        a.add_patch(Circle((v["x"], v["y"]), max(v["drill"] / 2, 0.006 * size), fc="#fcfcfb", ec="#0b0b0b", lw=1))
    for p in ports:
        t = 0.1 * size
        a.annotate(p["name"], (p["x"], p["y"]), (p["x"] - p["d"][0] * t, p["y"] - p["d"][1] * t), ha="center", va="center",
                   color="#0b0b0b", arrowprops=dict(arrowstyle="->", color="#0b0b0b"))
    m = 0.16 * size
    a.set(xlim=(x0 - m, x1 + m), ylim=(y0 - m, y1 + m), title="Copper that the solvers got (mm)")
    a.set_aspect("equal")
    a.spines[["top", "right"]].set_visible(False)
