"""Pictures of layouts and schematics, to see gross mistakes at a glance: the source, what is in each translated file, and the difference in red."""
import math
from pathlib import Path

from formats.geometry import inwards
from formats.records import Element, Schematic

COPPER, RED, INK, GREY = "#c98500", "#d3222a", "#0b0b0b", "#8a8984"
# state: (colour, what a person reads)
STATES = {"ok": ("#2f7d4f", "ok"), "losses": ("#a07a10", "ok, with losses"), "question": ("#2a6fb5", "waiting for an answer"), "refused": ("#b8581b", "refused"),
          "kept": ("#6b5b95", "kept, not renewed"), "wrong": (RED, "WRONG"), "failed": (RED, "failed"), "skipped": (GREY, "not in it")}


def patch(p, **style):
    """One polygon with its holes."""
    from matplotlib.patches import PathPatch
    from matplotlib.path import Path as Outline
    v, c = [], []
    for r in (p.exterior, *p.interiors):
        q = list(r.coords)
        v += q
        c += [Outline.MOVETO] + [Outline.LINETO] * (len(q) - 2) + [Outline.CLOSEPOLY]
    return PathPatch(Outline(v, c), **style)


def _pieces(g):
    return [p for p in getattr(g, "geoms", [g]) if p.geom_type == "Polygon" and not p.is_empty] if g is not None else []


def _frame(l):
    if isinstance(l, Schematic):
        x, y = zip(*[q for p in l.parts if isinstance(p, Element) for q in (p.at, *p.pins)], *[q for w, _ in l.wires for q in w])
        m = 0.05 * max(max(x) - min(x), max(y) - min(y)) + 500
        return min(x) - m, -max(y) - m, max(x) + m, -min(y) + m          # y goes up in a picture
    x0, y0, x1, y1 = l.top.copper.bounds
    m = 0.14 * max(x1 - x0, y1 - y0)
    return x0 - m, y0 - m, x1 + m, y1 + m


def _pale(color, alpha):
    """The colour as it looks over white, so that a wire does not shine through a part."""
    from matplotlib.colors import to_rgb
    return tuple(1 - alpha * (1 - v) for v in to_rgb(color))


def _sheet(a, sch, frame, names=True, alpha=1.0):
    """A plain drawing of a schematic: where the parts are and what is joined. Not the symbols of any program."""
    from matplotlib.patches import Circle, Polygon
    size = max(frame[2] - frame[0], frame[3] - frame[1])
    letter = max(3.5, min(8, 90000 / size))
    thin = dict(color=INK, lw=0.9 if size < 25000 else 0.6, alpha=alpha, solid_capstyle="round", zorder=1)
    for points, label in sch.wires:
        a.plot([p[0] for p in points], [-p[1] for p in points], **thin)
        if label and names:
            a.annotate(label, (points[-1][0], -points[-1][1]), (1, 2), textcoords="offset points", fontsize=0.75 * letter, color=GREY)
    for p in sch.parts:
        if isinstance(p, tuple):                                    # a part that was left out
            a.text(p[1][0], -p[1][1], p[0], fontsize=letter, color=RED, alpha=alpha) if names else None
            continue
        x, y = p.at[0], -p.at[1]
        far = max((abs(q[0] - p.at[0]) + abs(q[1] - p.at[1]) for q in p.pins), default=0) or 300
        c, s = {0: (1, 0), 90: (0, -1), 180: (-1, 0), 270: (0, 1)}[p.deg % 360]
        at = lambda u, v: (x + u * c - v * s, y + u * s + v * c)          # from the middle, along the part and across it
        box = lambda u, v, w, h, **k: a.add_patch(Polygon([at(u - w, v - h), at(u + w, v - h), at(u + w, v + h), at(u - w, v + h)], **dict(k, fc=_pale(k["fc"], alpha), ec=_pale(k["ec"], alpha)), zorder=2))
        copper = dict(fc=COPPER, ec=INK, lw=0.5)
        if p.kind == "GND":
            for k in range(3):
                a.plot([x - 110 + 40 * k, x + 110 - 40 * k], [y - 60 - 55 * k] * 2, **thin)
            a.plot([x, x], [y, y - 60], **thin)
            continue
        if p.kind == "PORT":
            a.add_patch(Polygon([at(0, 0), at(130, 110), at(330, 110), at(330, -110), at(130, -110)], fc="white", ec=INK, lw=1, alpha=alpha))
            if names:
                a.text(*at(230, 0), "P%d" % p.num, ha="center", va="center", fontsize=letter, weight="bold", color=INK)
            continue
        if p.kind not in ("MCP", "CPL"):
            for q in p.pins:
                a.plot([x, q[0]], [y, -q[1]], **thin)
        if p.kind in ("MLI", "MTAPER"):
            box(0, 0, max(0.62 * far, 190), 65, **copper)
        elif p.kind in ("MCP", "CPL"):
            for q in p.pins:
                along = (q[0] - p.at[0]) * c + (p.at[1] - q[1]) * s
                a.plot(*zip(at(along, 110 if (p.at[1] - q[1]) * c - (q[0] - p.at[0]) * s > 0 else -110), (q[0], -q[1])), **thin)
            for v in (110, -110):
                box(0, v, 330, 65, **(copper if p.kind == "MCP" else dict(fc="white", ec=INK, lw=1)))
        elif p.kind in ("TLE", "TLP"):
            box(0, 0, max(0.62 * far, 190), 45, fc="white", ec=INK, lw=1)
        elif p.kind == "BOX":
            box(0, 0, 170, 130, fc="white", ec=RED, lw=1)
        elif p.kind in ("NPN", "PNP", "NJF", "NMOS", "VSRC", "ISRC", "AMP", "TR"):
            a.add_patch(Circle((x, y), 150, fc="white", ec=INK, lw=1, alpha=alpha, zorder=2))
            a.text(x, y, {"NPN": "N", "PNP": "P", "NJF": "J", "NMOS": "M", "VSRC": "V", "ISRC": "I", "AMP": "A", "TR": "T"}[p.kind], ha="center", va="center", fontsize=0.8 * letter, color=INK, alpha=alpha)
        elif p.kind == "D":
            (u, v), (s_, t_) = ((q[0] - x, -q[1] - y) for q in p.pins)
            way = math.hypot(s_ - u, t_ - v) or 1
            i, j = (s_ - u) / way, (t_ - v) / way                           # from the anode to the cathode
            a.add_patch(Polygon([(x - 90 * i - 90 * j, y - 90 * j + 90 * i), (x - 90 * i + 90 * j, y - 90 * j - 90 * i), (x + 90 * i, y + 90 * j)], fc=_pale(INK, alpha), ec=_pale(INK, alpha), zorder=2))
            a.plot([x + 90 * i - 90 * j, x + 90 * i + 90 * j], [y + 90 * j + 90 * i, y + 90 * j - 90 * i], **dict(thin, lw=1.6, zorder=3))
        elif p.kind == "R":
            box(0, 0, 170, 70, fc="white", ec=INK, lw=1)
        elif p.kind == "L":
            box(0, 0, 170, 55, fc=INK, ec=INK, lw=1)
        elif p.kind == "C":
            box(0, 0, 45, 60, fc="white", ec="white")
            for u in (-45, 45):
                a.plot(*zip(at(u, -130), at(u, 130)), **dict(thin, lw=1.6, zorder=3))
        elif p.kind == "MVH":
            a.add_patch(Circle((x, y), 110, fc="white", ec=INK, lw=1, alpha=alpha, zorder=2))
        else:
            box(0, 0, 110, 110, **copper)
        if names and p.kind != "MST":
            a.annotate(p.name, at(0, 0), (6, 2) if s else (0, 7), textcoords="offset points", ha="left" if s else "center", fontsize=letter, color=INK)


def _layout(a, l, frame, shift=(0, 0), names=True, alpha=1.0):
    if isinstance(l, Schematic):
        return _sheet(a, l, frame, names, alpha)
    from matplotlib.patches import Circle, Rectangle
    dx, dy = shift
    size = max(frame[2] - frame[0], frame[3] - frame[1])
    from shapely.affinity import translate
    for p in _pieces(translate(l.top.copper, dx, dy)):
        a.add_patch(patch(p, fc=COPPER, ec="none", alpha=0.8 * alpha))
    if l.box:
        w = l.box.walls
        a.add_patch(Rectangle((w[0] + dx, w[1] + dy), w[2] - w[0], w[3] - w[1], fc="none", ec=GREY, lw=0.8, ls="--"))
    for v in l.vias:                                              # never smaller than can be seen
        a.add_patch(Circle((v.x + dx, v.y + dy), max(v.drill / 2, 0.007 * size), fc="white", ec=INK, lw=0.9, alpha=alpha))
    if not names:
        return
    for p in l.parts:
        x, y = (sum(q[i] for q in p.pads) / len(p.pads) for i in (0, 1))
        a.plot([q[0] + dx for q in p.pads], [q[1] + dy for q in p.pads], color=INK, lw=2.2)
        a.annotate(p.name, (x + dx, y + dy), (0, 5), textcoords="offset points", ha="center", fontsize=8, color=INK)
    for i, p in enumerate(l.ports):
        a.plot(p.x + dx, p.y + dy, marker="o", ms=4, color=INK)
        way = inwards(l.top.copper, p)                             # the name stands outside, away from the line
        a.annotate("P%d" % (i + 1), (p.x + dx, p.y + dy), (-12 * way[0], -11 * way[1]), textcoords="offset points", ha="center", va="center", fontsize=9, weight="bold", color=INK)


def _marks(source, d):
    """Places of what differs. Of a schematic they are the names of parts, or P1 for a port."""
    if not isinstance(source, Schematic):
        return d.marks
    return [(p.at[0], -p.at[1]) for p in source.parts if isinstance(p, Element) and (p.name in d.marks or p.kind == "PORT" and "P%d" % p.num in d.marks)]


def _difference(a, source, d, frame):
    _layout(a, source, frame, names=False, alpha=0.35)
    for p in _pieces(d.red):
        a.add_patch(patch(p, fc=RED, ec=RED, lw=1.2))
    marks = _marks(source, d)
    if marks:
        a.plot(*zip(*marks), ls="none", marker="o", ms=15, mfc="none", mec=RED, mew=2)


def _ready(a, frame, ticks=False):
    a.set(xlim=frame[::2], ylim=frame[1::2])
    a.set_aspect("equal")
    if ticks:
        a.grid(True, color="#d9d8d3", lw=0.6)
        a.set_axisbelow(True)
        a.set_xlabel("mm")
        a.minorticks_on()
    else:
        a.set(xticks=[], yticks=[])
    for s in a.spines.values():
        s.set_color("#c9c8c2")


def _figure(w, h):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    f = Figure((w, h), dpi=100, facecolor="white", layout="constrained")
    FigureCanvasAgg(f)
    return f


def design(title, source, panels, out):
    """panels: [(format, state, text, Layout or None, Difference or None)]. The first row is what the files hold, the second the difference to the source. All at one scale.
    Returns where the drawing of the source is: its corners in pixels from the upper left, and in mm."""
    import textwrap
    frame, n = _frame(source), len(panels)
    ratio = min(2.2, max(0.35, (frame[3] - frame[1]) / (frame[2] - frame[0])))
    f = _figure(4.2 * (n + 1), (4.0 * ratio + 0.5) * 2 + 0.5) if n else _figure(11, min(11, 10 * ratio + 1.3))      # alone: large, to read places in mm
    f.suptitle(textwrap.fill(title, 50 * (n + 1) if n else 100), x=0.01, ha="left", weight="bold")
    a = f.subplots(2 if n else 1, n + 1, squeeze=False)
    _layout(a[0][0], source, frame)
    sheet = isinstance(source, Schematic)
    a[0][0].set_title("source: %s" % (source.source or "layout"), fontsize=10)
    _ready(a[0][0], frame, ticks=not sheet)
    if n:
        a[1][0].axis("off")
        a[1][0].text(0, 0.95, "Below each file:\nits difference to the source\nin red. No red: the same." + ("\n\nA plain drawing of the parts and\nwires that are in each file." if sheet else ""), va="top", transform=a[1][0].transAxes, color=INK)
    for i, (name, state, text, l, d) in enumerate(panels, 1):
        color, words = STATES[state]
        a[0][i].set_title("%s: %s" % (name, words), fontsize=10, color=color, weight="bold")
        own = _frame(l) if l and sheet else frame                  # programs count from other corners, and a schematic can be laid out anew
        _ready(a[0][i], own)
        _ready(a[1][i], frame)
        if l:
            _layout(a[0][i], l, own, d.shift if d else (0, 0))
        else:
            a[0][i].text(0.5, 0.5, textwrap.fill(text, 38), ha="center", va="center", transform=a[0][i].transAxes, fontsize=8, color=INK)
        if d:
            _difference(a[1][i], source, d, frame)
            a[1][i].set_title("; ".join(d.wrong) and textwrap.fill("; ".join(d.wrong), 62) or textwrap.fill("same: " + ", ".join(d.same), 62), fontsize=9, color=RED if d.wrong else INK)
        else:
            a[1][i].axis("off")
    f.savefig(out)
    (x0, y0), (x1, y1) = (a[0][0].transData.transform(c) for c in (frame[:2], frame[2:]))
    high = f.get_figheight() * f.dpi
    return dict(pixels=[float(x0), float(high - y0), float(x1), float(high - y1)], mm=[float(v) for v in frame])


def small(source, panels, out):
    """One small picture for the overview: the source, and on top of it in red what differs in any of the files."""
    f = _figure(2.4, 1.8)
    a, frame = f.subplots(), _frame(source)
    _layout(a, source, frame, names=False)
    for *_, d in panels:
        if d and d.wrong:
            for p in _pieces(d.red):
                a.add_patch(patch(p, fc=RED, ec=RED, lw=1))
            if _marks(source, d):
                a.plot(*zip(*_marks(source, d)), ls="none", marker="o", ms=9, mfc="none", mec=RED, mew=1.8)
    _ready(a, frame)
    a.axis("off")
    f.savefig(out)


def overview(tiles, out, columns=8, rows=12):
    """tiles: [(name, state, small picture or None, text)]. Returns the files: more than one page when there are many."""
    import matplotlib
    from PIL import Image, ImageDraw, ImageFont
    fonts = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    plain, bold = (ImageFont.truetype(str(fonts / n), 12) for n in ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"))
    w, h, gap, made = 250, 236, 10, []

    def fit(draw, text, font, room):
        while draw.textlength(text, font=font) > room and len(text) > 4:
            text = "…" + text[2:]                                 # the end of a path says more than its start
        return text

    pages = [tiles[i:i + columns * rows] for i in range(0, len(tiles), columns * rows)]
    for number, page in enumerate(pages, 1):
        across = min(columns, len(page))
        image = Image.new("RGB", (across * (w + gap) + gap, -(-len(page) // across) * (h + gap) + gap), "white")
        draw = ImageDraw.Draw(image)
        for i, (name, state, thumb, text) in enumerate(page):
            x, y = gap + i % across * (w + gap), gap + i // across * (h + gap)
            color, words = STATES[state]
            draw.rectangle((x, y, x + w, y + h), outline=color, width=6 if state in ("wrong", "failed") else 3)
            if thumb and Path(thumb).exists():
                with Image.open(thumb) as t:
                    t = t.convert("RGB")
                    t.thumbnail((w - 12, h - 50))
                    image.paste(t, (x + (w - t.width) // 2, y + 6))
            else:
                import textwrap
                draw.multiline_text((x + 12, y + 20), textwrap.fill(textwrap.shorten(text, 170), 32), fill=INK, font=plain)
            draw.text((x + 9, y + h - 40), fit(draw, name, bold, w - 18), fill=INK, font=bold)
            draw.text((x + 9, y + h - 22), words, fill=color, font=bold)
        file = Path(out) if len(pages) == 1 else Path(out).with_stem("%s_%d" % (Path(out).stem, number))
        image.save(file)
        made.append(file)
    return made
