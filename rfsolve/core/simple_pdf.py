"""A PDF of one of our reports with matplotlib only, for computers without pandoc and a browser.

It knows the Markdown that our reports use: headings, paragraphs, lists of one level, tables, pictures on a line of their own, bold, code and links.
Anything else appears as it is written.
"""
import functools
import re
from pathlib import Path

PAGE, MARGIN, FOOT = (612, 792), 42, 40                          # US letter, in points
INK, GREY, LINE, HEAD = "#111111", "#666666", "#bbbbbb", "#eeeeee"
INLINE = re.compile(r"\*\*(?P<bold>.+?)\*\*|`(?P<code>[^`]+)`|!?\[(?P<text>[^\]]*)\]\((?P<to><[^>]*>|[^)]*)\)")


def font(size, bold=False, code=False):
    from matplotlib.font_manager import FontProperties
    return FontProperties(family="DejaVu Sans Mono" if code else "DejaVu Sans", size=size, weight="bold" if bold else "normal")


@functools.lru_cache(20000)
def width(text, size, bold, code):
    from matplotlib.textpath import text_to_path
    return text_to_path.get_text_width_height_descent(text.replace("$", r"\$"), font(size, bold, code), False)[0] if text.strip() else 0.32 * size * len(text)


def pieces(text, bold=False):
    """[(words, bold, code, web address or None)] of a line of Markdown."""
    out, at = [], 0
    plain = lambda s: out.append((s.replace("\\|", "|"), bold, False, None)) if s else None
    for m in INLINE.finditer(text):
        plain(text[at:m.start()])
        if m["bold"]:
            out += pieces(m["bold"], True)
        elif m["code"]:
            out.append((m["code"], bold, True, None))
        else:
            to = m["to"].strip("<>")
            out += [(t, b, c, to if re.match(r"https?:", to) else None) for t, b, c, _ in pieces(m["text"], bold)]      # a file beside the report is no link in a PDF
        at = m.end()
    plain(text[at:])
    return out


def lines(text, size, room, bold=False):
    """The text broken into lines of [(words, bold, code, link, x)], none wider than room."""
    out, x = [[]], 0.0
    for t, b, c, link in pieces(text, bold):
        for word in re.findall(r"\s+|\S+", t):
            w = width(word, size, b, c)
            if word.isspace():
                x += w if out[-1] else 0
                continue
            if x + w > room and out[-1]:
                out.append([])
                x = 0.0
            while w > room and len(word) > 1:                       # a word wider than the column
                n = max(1, next((i for i in range(len(word), 0, -1) if width(word[:i], size, b, c) <= room), 1))
                out[-1].append((word[:n], b, c, link, x))
                word = word[n:]
                w = width(word, size, b, c)
                out.append([])
            out[-1].append((word, b, c, link, x))
            x += w
    return [p for p in out if p] or [[]]


def cells(row):
    return [c.strip() for c in re.split(r"(?<!\\)\|", row.strip().strip("|"))]


def columns(rows, size, room):
    """Widths of the columns: what they need, or less for the wide ones where that is too much."""
    n, pad = max(map(len, rows)), 8
    full = [max(sum(width(t, size, b or i == 0, c) for t, b, c, _ in pieces(r[k])) if k < len(r) else 0 for i, r in enumerate(rows)) + pad + 1 for k in range(n)]
    if sum(full) <= room:
        return full
    lo, hi = 0.0, max(full)                                         # the same limit for each column that is wider
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if sum(min(f, mid) for f in full) <= room else (lo, mid)
    return [min(f, lo) for f in full]


class Pages:
    def __init__(self, file, name):
        from matplotlib.backends.backend_pdf import PdfPages
        self.pdf, self.name, self.n, self.fig = PdfPages(file, metadata={"Title": name, "Creator": "rfsolve"}), name, 0, None
        self.new()

    def new(self):
        from matplotlib.figure import Figure
        self.close_page()
        self.n += 1
        self.fig, self.y = Figure((PAGE[0] / 72, PAGE[1] / 72)), PAGE[1] - MARGIN
        self.text([(self.name, False, False, None, 0)], MARGIN, 24, 7, GREY)
        self.text([(str(self.n), False, False, None, 0)], PAGE[0] - MARGIN - 10, 24, 7, GREY)

    def close_page(self):
        if self.fig is not None:
            self.pdf.savefig(self.fig)

    def end(self):
        self.close_page()
        self.pdf.close()

    def need(self, height):
        """A new page if that much does not fit on this one."""
        if self.y - height < FOOT and self.y < PAGE[1] - MARGIN:
            self.new()

    def text(self, line, x, y, size, color=INK):
        for t, b, c, link, dx in line:
            self.fig.text((x + dx) / PAGE[0], y / PAGE[1], t, fontproperties=font(size, b, c), color="#1a4fa0" if link else color, url=link, parse_math=False)

    def box(self, x, y, w, h, fill):
        from matplotlib.patches import Rectangle
        self.fig.add_artist(Rectangle((x / PAGE[0], y / PAGE[1]), w / PAGE[0], h / PAGE[1], transform=self.fig.transFigure, fc=fill, ec=LINE, lw=0.5, zorder=-1))

    def paragraph(self, text, size=9, bold=False, indent=0, before=0, after=5, mark="", keep=0):
        got, high = lines(text, size, PAGE[0] - 2 * MARGIN - indent, bold), 1.38 * size
        self.y -= before if self.y < PAGE[1] - MARGIN else 0
        self.need(len(got) * high + keep if keep else high)
        for i, line in enumerate(got):
            self.need(high)
            self.y -= high
            if mark and not i:
                self.text([(mark, False, False, None, 0)], MARGIN + indent - 10, self.y + 0.3 * size, size)
            self.text(line, MARGIN + indent, self.y + 0.3 * size, size)
        self.y -= after

    def table(self, rows):
        room = PAGE[0] - 2 * MARGIN
        size = next((s for s in (7.5, 6.5, 5.5) if min(columns(rows, s, room)) >= 30 or sum(columns(rows, s, room)) < room - 1), 5.5)
        w, high = columns(rows, size, room), 1.32 * size

        def draw(r, head):
            got = [lines(r[k] if k < len(r) else "", size, w[k] - 8, head) for k in range(len(w))]
            h, x = max(map(len, got)) * high + 5, MARGIN
            if self.y - h < FOOT and self.y < PAGE[1] - MARGIN:
                self.new()
                if not head:
                    draw(rows[0], True)                             # the head again on each page
            self.y -= h
            for k, c in enumerate(got):
                self.box(x, self.y, w[k], h, HEAD if head else "none")
                for i, line in enumerate(c):
                    self.text(line, x + 4, self.y + h - 2.5 - (i + 0.78) * high, size)
                x += w[k]
        self.need(4 * high + 10)                                    # not the head alone at the end of a page
        for i, r in enumerate(rows):
            draw(r, not i)
        self.y -= 9

    def picture(self, file, wanted=0):
        """wanted: how high it is, without drawing it."""
        from PIL import Image
        import numpy as np
        with Image.open(file) as im:
            k = min((PAGE[0] - 2 * MARGIN) / im.width, 0.62 * PAGE[1] / im.height, 0.9)
            w, h = k * im.width, k * im.height
            if wanted:
                return h
            self.need(h + 8)
            self.y -= h
            a = self.fig.add_axes((((PAGE[0] - w) / 2) / PAGE[0], self.y / PAGE[1], w / PAGE[0], h / PAGE[1]))
            a.imshow(np.asarray(im.convert("RGB")), aspect="auto", interpolation="none")
            a.axis("off")
            self.y -= 8


def make(source, to):
    """Write the PDF of a Markdown report. Pictures are looked for beside the report."""
    source, rows = Path(source), Path(source).read_text(encoding="utf-8").splitlines()
    title = next((r[2:] for r in rows if r.startswith("# ")), Path(source).stem)
    p, i = Pages(to, re.sub(r"[*`]", "", title)), 0
    shown = lambda r: re.fullmatch(r"!\[([^\]]*)\]\((<[^>]*>|[^)]*)\)", r.strip())
    special = lambda r: not r.strip() or r.lstrip().startswith(("|", "- ")) or re.match(r"#{1,4} ", r) or shown(r)
    try:
        while i < len(rows):
            r = rows[i]
            i += 1
            if not r.strip():
                continue
            if m := re.match(r"(#{1,4}) (.*)", r):
                size = (15, 12, 10, 9)[len(m[1]) - 1]
                after = next((q for q in rows[i:] if q.strip()), "")
                pic = shown(after) and source.parent / shown(after)[2].strip("<>")
                p.paragraph(m[2], size, True, before=(0, 11, 8, 6)[len(m[1]) - 1], after=5, keep=p.picture(pic, 1) + 14 if pic and pic.exists() else 60)      # a heading stays with what follows
            elif m := shown(r):
                f = source.parent / m[2].strip("<>")
                p.picture(f) if f.exists() else p.paragraph("(The picture %s is not there.)" % f.name)
            elif r.lstrip().startswith("|"):
                t = [r]
                while i < len(rows) and rows[i].lstrip().startswith("|"):
                    t.append(rows[i])
                    i += 1
                p.table([cells(q) for q in t if not re.fullmatch(r"[\s|:-]+", q)])
            else:
                item = r.lstrip().startswith("- ")
                t = r.strip()[2:] if item else r.strip()
                while i < len(rows) and not special(rows[i]):       # a paragraph goes on until an empty line
                    t += " " + rows[i].strip()
                    i += 1
                p.paragraph(t, indent=14 if item else 0, after=2 if item else 5, mark="•" if item else "")
    finally:
        p.end()
