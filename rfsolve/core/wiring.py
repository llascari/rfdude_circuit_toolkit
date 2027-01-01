"""Which pins of a drawn schematic are joined: by touching, by wires, and by labels with the same name."""
import re


def plain_names(names):
    """{name: the same with letters, digits and _ only}. Two names stay two: +5V and -5V are p5V and m5V."""
    out, taken = {}, set()
    for n in sorted(set(names), key=lambda n: (bool(re.search(r"\W", n)), n)):      # those that need no change first: they keep their name
        new = base = re.sub(r"\W", "_", re.sub(r"\+", "p", re.sub(r"-(?=\w)", "m", n))) or "_"
        k = 2
        while new in taken:
            new, k = "%s_%d" % (base, k), k + 1
        taken.add(new)
        out[n] = new
    return out


def unused(labels):
    """A pattern for the names of nets without a label. A label of the drawing can be `n1` too, and equal names are one net."""
    taken, free = set(labels), "n%d"
    while any(n.startswith(free[:-2]) and n[len(free) - 2:].isdigit() for n in taken):
        free = "_" + free
    return free


class Wiring:
    """Wires end to end, an end or a pin on the middle of a wire, and equal labels are joined. Two wires that only cross are not."""

    def __init__(self, wires, labels=(), pins=()):
        """wires: [(a, b)], horizontal or vertical or not; labels: [(place, name)]; pins: all places of pins. Places are pairs of whole numbers."""
        self.up, self.wires = {}, list(wires)
        ends = {p for w in self.wires for p in w} | set(pins) | {p for p, _ in labels}
        for a, b in self.wires:
            for p in ends:
                if min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= p[1] <= max(a[1], b[1]) and (
                        (b[0] - a[0]) * (p[1] - a[1]) == (b[1] - a[1]) * (p[0] - a[0])):
                    self.join(a, p)
        self.named = {}
        self.drawn = dict(self.up)                                          # before the labels: what hangs together on the sheet
        for p, name in labels:
            self.join(self.named.setdefault(name, p), p)

    def root(self, p):
        while self.up.get(p, p) != p:
            p = self.up[p]
        return p

    def join(self, a, b):
        a, b = self.root(a), self.root(b)
        self.up.setdefault(a, a)
        self.up[b] = a

    def piece(self, p):
        """What hangs together on the sheet, without the labels."""
        while self.drawn.get(p, p) != p:
            p = self.drawn[p]
        return p
