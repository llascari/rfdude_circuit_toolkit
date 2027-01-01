"""Qucs or Qucs-S schematic -> KiCad board that is ready to solve. Runs in the system Python (needs pcbnew).

Qucs-RFlayout draws the copper. This adds what a solver needs: ground plane, board outline, stackup and ports.
"""
import atexit
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile

import pcbnew

import kicad_parts
import microstrip
from formulas import with_numbers

MM = pcbnew.FromMM
UNIT = {"m": 1.0, "cm": 1e-2, "mm": 1e-3, "um": 1e-6, "mil": 25.4e-6, "in": 25.4e-3, "": 1.0}


def mm(text):
    v, u = re.fullmatch(r"([-+0-9.eE]+)\s*([a-z]*)", text.strip()).groups()
    return float(v) * UNIT[u] * 1e3


def in_mm(text):
    """The schematic with every length of its microstrip parts in mm: Qucs-RFlayout does not know mil and in, and draws such a line with no width."""
    length = lambda m: '"%.9g mm"' % mm(m[1] + m[2])
    return re.sub(r"^\s*<(?:M[A-Z]+|SUBST) .*$", lambda l: re.sub(r'"\s*([-+]?[\d.]+(?:[eE][-+]?\d+)?)\s*(m|cm|um|mil|in)\s*"', length, l[0]), text, flags=re.M)


def without_edges(text):
    """(the schematic with a wire in place of each inductor that `rfsolve` put beside a step for the common edge of its lines, their names). On the board that edge is copper."""
    found = re.findall(r'^ *<L (\w+_common_edge) 1 (-?\d+) (-?\d+) -?\d+ -?\d+ \d (\d) .*>$', text, flags=re.M)
    for name, x, y, turns in found:
        dx, dy = (0, 30) if int(turns) % 2 else (30, 0)
        x, y = int(x), int(y)
        text = re.sub(r"^ *<L %s .*\n" % name, "", text, flags=re.M).replace("<Wires>\n", '<Wires>\n  <%d %d %d %d "" 0 0 0 "">\n' % (x - dx, y - dy, x + dx, y + dy), 1)
    return text, [f[0] for f in found]


def with_wires(text):
    """The schematic with a wire in place of each net name. Qucs-RFlayout knows only the names that Qucs makes up itself (_net0): what is joined by name it draws apart."""
    start, end = text.index("<Wires>"), text.index("</Wires>")
    first, more, out = {}, [], []
    for line in text[start:end].splitlines(keepends=True):
        w = re.match(r'(\s*<(-?\d+ -?\d+) -?\d+ -?\d+) "([^"]+)" -?\d+ -?\d+ -?\d+ "[^"]*">', line)
        if w and w[3] != "gnd":
            line = w[1] + ' "" 0 0 0 "">\n'
            if first.setdefault(w[3], w[2]) != w[2]:
                more.append('  <%s %s "" 0 0 0 "">\n' % (first[w[3]], w[2]))
        out.append(line)
    return text[:start] + "".join(out + more) + text[end:]


def wanted_pieces(parts, drawn):
    """How many pieces of copper the netlist asks for, or None if a part is drawn whose copper is not known here."""
    up = {}

    def root(a):
        while a in up:
            a = up[a]
        return a

    def join(a, b):
        if root(a) != root(b):
            up[root(a)] = root(b)
    copper = set()
    for n in drawn:
        kind, nets, _ = parts.get(n, ("", (), {}))
        if kind == "MCOUPLED":                                              # its pins go around it: 1 and 4 are one line, 2 and 3 the other
            lines = [(nets[0], nets[3]), (nets[1], nets[2])]
        elif kind in ("MLIN", "MTEE", "MCROSS", "MCORN", "MMBEND"):
            lines = [nets]
        else:
            return None
        for i, of in enumerate(lines):
            copper.add((n, i))
            for k in of:
                if k != "gnd":
                    join((n, i), k)
    for kind, nets, _ in parts.values():
        if kind == "MSTEP":
            join(*nets)
    return len({root(c) for c in copper})


def misplaced(parts, owner, found):
    """Why the copper is not the circuit, or "". Qucs-RFlayout goes by how each symbol is turned: with a bend whose lines do not leave it as they should, it draws them over each other."""
    size = lambda s: max(0.0, min(s.BBox().GetWidth(), s.BBox().GetHeight()) / 1e6) if s.OutlineCount() else 0.0
    grown = []
    for p in found:
        g = pcbnew.SHAPE_POLY_SET(p)
        g.Inflate(MM(0.003), pcbnew.CORNER_STRATEGY_ALLOW_ACUTE_CORNERS, MM(0.001))
        grown.append(g)
    step = {}                                                               # both nets of a step are one place
    for kind, nets, _ in parts.values():
        if kind == "MSTEP":
            step[nets[1]] = nets[0]

    def place(n):
        seen = set()
        while n in step and n not in seen:
            seen.add(n)
            n = step[n]
        return n
    known = ("MLIN", "MCOUPLED", "MTEE", "MCROSS", "MCORN", "MMBEND")
    at = [{place(k) for k in parts[n][1] if k != "gnd"} if parts.get(n, ("",))[0] in known else set() for n, _ in owner]
    together = {}
    for i in range(len(found)):
        for j in range(i):
            (a, _), (b, _) = owner[i], owner[j]
            if a == b or not grown[i].BBox().Intersects(grown[j].BBox()):
                continue
            over = pcbnew.SHAPE_POLY_SET(found[i])
            over.BooleanIntersection(found[j])
            if size(over) > 0.01:
                return "%s and %s lie over each other" % (b, a)
            if at[i] & at[j]:
                touch = pcbnew.SHAPE_POLY_SET(grown[i])
                touch.BooleanIntersection(grown[j])
                wide = max(touch.BBox().GetWidth(), touch.BBox().GetHeight()) / 1e6 if touch.OutlineCount() else 0.0
                together[frozenset((a, b))] = max(wide, together.get(frozenset((a, b)), 0.0))
    width = lambda n: min(mm(v) for k, v in parts[n][2].items() if k in ("W", "W1", "W2", "W3", "W4"))
    for (a, b), wide in ((sorted(k), v) for k, v in together.items()):
        if wide < 0.8 * min(width(a), width(b)):
            return "%s and %s belong together, but meet over %.2g mm only" % (a, b, wide)
    return ""


def as_drawn(parts, where):
    """Refuses if a line on the board has not the size that the schematic says."""
    for n, (_, b) in where.items():
        if parts[n][0] == "MLIN":
            want, got = sorted(mm(parts[n][2][k]) for k in "WL"), sorted((b[2] - b[0], b[3] - b[1]))
            if max(abs(u - v) for u, v in zip(want, got)) > 0.002:
                raise SystemExit("Qucs-RFlayout drew %s with %.4g x %.4g mm, but the schematic says %.4g x %.4g mm. No board was written." % (n, *got, *want))


def net(path):
    """Component lines of a Qucs netlist: {name: (type, nets, {parameter: value})}."""
    o = {}
    for line in open(path):
        h = re.match(r"([\w.]+):(\w+)\s*(.*)", line)
        if h:
            par = dict(re.findall(r'(\w+)="([^"]*)"', h[3]))
            o[h[2]] = (h[1], [t for t in h[3].split() if "=" not in t and '"' not in t], par)
    return o


def connected(parts, drawn):
    """Names of everything that hangs together with the drawn copper, not counting ground."""
    links = {n: {k for k in v[1] if k != "gnd"} for n, v in parts.items() if v[0] not in ("SUBST", "Eqn") and not v[0].startswith(".")}
    found, nets = set(), {k for n in drawn for k in links.get(n, ())}
    while True:
        new = {n for n, k in links.items() if n not in found and k & nets}
        if not new:
            return found, set(links) - found
        found |= new
        nets |= {k for n in new for k in links[n]}


def losses(parts, drawn, vias):
    """Notes for what is not on the board. Refuses if the board would be another circuit than the schematic."""
    inside, beside = connected(parts, drawn)
    kind = lambda n: "%s (%s)" % (n, parts[n][0])
    lost = sorted(n for n in inside if n not in drawn and parts[n][0] not in ("MSTEP", "MOPEN", "MVIA", "Pac"))
    if lost:
        raise SystemExit("These parts cannot be drawn, and without them the board would be another circuit: %s. No board was written." % ", ".join(map(kind, lost)))
    if sum(parts[n][0] == "MVIA" for n in inside) != vias:
        raise SystemExit("Qucs-RFlayout did not draw every via of the schematic. No board was written.")
    lines = {k for n in inside if parts[n][0] == "MLIN" for k in parts[n][1]}
    ports = {n: v for n, v in parts.items() if v[0] == "Pac" and n in inside}
    away = sorted(n for n, v in ports.items() if v[1][0] not in lines)
    if away:
        raise SystemExit("Each port must sit on the end of a microstrip line (MLIN); not so: %s. No board was written." % ", ".join(away))
    numbers = sorted(int(v[2]["Num"]) for v in ports.values())
    if not numbers:
        raise SystemExit("No port found. Each port (power source) must sit on the end of a microstrip line (MLIN).")
    if numbers != list(range(1, len(numbers) + 1)):
        raise SystemExit("The ports of the lines must be numbered 1, 2, 3 ... without gaps, not %s. No board was written." % ", ".join(map(str, numbers)))
    notes = []
    if beside:
        notes.append("not connected to the lines, so not on the board: " + ", ".join(map(kind, sorted(beside))))
    other = sorted(n for n, v in ports.items() if re.match(r"\s*[\d.]+", v[2].get("Z", "50")) and float(re.match(r"\s*([\d.]+)", v[2].get("Z", "50"))[1]) != 50)
    if other:
        notes.append("the results of the solvers are in 50 ohm, but the schematic has another impedance at " + ", ".join(other))
    return notes


def aligned(parts, strips):
    """({part: (dx, dy)}, [steps that stay centred], [(width, width) of the others]), mm. Qucs-RFlayout centres every step. Where a coupled line meets a wider one, that brings a corner of the wide
    one into the gap, close to the end of the line beside. Here both share the edge at the gap, and all that hangs on the wide line moves along.
    parts: as from `net`; strips: {part: [its rectangles x0, y0, x1, y1]}."""
    move, centred, shared = {n: (0.0, 0.0) for n in strips}, [], []
    for step, (kind, nets, _) in sorted(parts.items()):
        if kind != "MSTEP":
            continue
        sides = [[n for n, v in parts.items() if n != step and k in v[1] and n in strips] for k in nets]
        if any(len(s) != 1 for s in sides):
            continue
        for one, other in ((sides[0][0], sides[1][0]), (sides[1][0], sides[0][0])):
            if parts[one][0] != "MCOUPLED" or len(strips[one]) != 2:
                continue
            for i, a in enumerate(strips[one]):
                for b in strips[other]:
                    for u in (0, 1):                                        # the way of the lines: x or y
                        v, near = 1 - u, 0.003                              # mm: Qucs-RFlayout rounds
                        ends = min(abs(a[u + 2] - b[u]), abs(b[u + 2] - a[u])) < near
                        more = (b[v + 2] - b[v]) - (a[v + 2] - a[v])
                        if not ends or abs(a[v] + a[v + 2] - b[v] - b[v + 2]) > 2 * near or more <= near:
                            continue
                        gap = strips[one][1 - i]
                        away = -1 if gap[v] > a[v] else 1
                        rest = {n: k for n, k in parts.items() if n != step}
                        moved = beyond(rest, other)
                        if one in moved:                                    # both ends hang together over another way
                            centred.append(step)
                            continue
                        shared.append((a[v + 2] - a[v], b[v + 2] - b[v]))
                        for n in moved & set(move):
                            m = list(move[n])
                            m[v] += away * more / 2
                            move[n] = tuple(m)
    return {n: m for n, m in move.items() if max(map(abs, m)) > 1e-6}, centred, shared


def beyond(parts, first):
    """Everything that hangs together with this part, not over ground."""
    links = {n: {k for k in v[1] if k != "gnd"} for n, v in parts.items() if v[0] not in ("SUBST", "Eqn") and not v[0].startswith(".")}
    found, nets = {first}, set(links[first])
    while new := {n for n, k in links.items() if n not in found and k & nets}:
        found |= new
        nets |= {k for n in new for k in links[n]}
    return found


def pieces(shapes):
    whole = pcbnew.SHAPE_POLY_SET()
    for s in shapes:
        whole.BooleanAdd(s)
    whole.Inflate(MM(0.002), pcbnew.CORNER_STRATEGY_CHAMFER_ALL_CORNERS, MM(0.001))
    return whole.OutlineCount()


def shorted(shapes, vias):
    """For each shape: does its piece of copper touch a via? KiCad keeps the ground plane away from a via that is not on the net of the ground."""
    whole = pcbnew.SHAPE_POLY_SET()
    for s in shapes:
        whole.BooleanAdd(s)
    whole.Inflate(MM(0.002), pcbnew.CORNER_STRATEGY_CHAMFER_ALL_CORNERS, MM(0.001))      # Qucs-RFlayout rounds: pieces can be 1 um apart
    ground = [i for i in range(whole.OutlineCount()) if any(whole.Contains(v.GetPosition(), i) for v in vias)]
    return [any(whole.Contains(s.COutline(0).CPoint(0), i) for i in ground) for s in shapes]


def main(sch, out, rflayout, given="{}"):
    """given: other values for names of the schematic, as JSON, lengths in m."""
    work = tempfile.mkdtemp(prefix="rfsolve-qucs-")
    atexit.register(shutil.rmtree, work, ignore_errors=True)
    # Qucs writes a netlist beside the schematic, with full paths in it: let it work in a folder of links
    here, links = os.path.dirname(os.path.abspath(sch)), os.path.join(work, "schematic")
    os.mkdir(links)
    for f in os.listdir(here):
        if not f.endswith(".net"):
            os.symlink(os.path.join(here, f), os.path.join(links, f))
    text, edges_out = without_edges(open(sch, encoding="utf-8").read())
    sch = os.path.join(links, os.path.basename(sch))
    os.remove(sch)                                              # the link, not the file
    with open(sch, "w", encoding="utf-8") as f:
        f.write(with_wires(in_mm(with_numbers(text, json.loads(given)))))
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    p = subprocess.run([rflayout, "-i", os.path.abspath(sch), "-f", ".kicad_pcb", "-k", "-v", "-o", work], env=env, cwd=work,
                       capture_output=True, text=True, timeout=300)
    stem = os.path.splitext(os.path.basename(sch))[0]
    raw = os.path.join(work, stem + ".kicad_pcb")
    nets = next((os.path.join(d, stem + ".net") for d in (work, os.path.dirname(os.path.abspath(sch)))
                 if os.path.exists(os.path.join(d, stem + ".net"))), None)
    if p.returncode or not os.path.exists(raw) or not nets:
        raise SystemExit("Qucs-RFlayout could not make a layout:\n" + (p.stdout + p.stderr)[-1500:])
    parts = net(nets)
    subs = [v[2] for v in parts.values() if v[0] == "SUBST"]
    if len(subs) != 1:
        raise SystemExit("The schematic needs exactly one substrate; it has %d." % len(subs))
    named = ["%s %s=%s" % (n, k, v[2][k]) for n, v in parts.items() if v[0] in ("SUBST", "MLIN", "MCOUPLED", "MSTEP", "MTEE", "MOPEN", "MCORN", "MMBEND")
             for k in ("er", "h", "t", "tand", "W", "L", "S", "W1", "W2", "W3") if k in v[2] and not re.match(r"\s*[-+.]?\d", v[2][k])]
    if named:                                                   # before the board is touched
        raise SystemExit("The schematic has names or formulas whose value is not known: %s%s. The board was not changed." % (
            ", ".join(named[:3]), " and %d more" % (len(named) - 3) if len(named) > 3 else ""))
    sub = subs[0]
    er, h, t, tand = float(sub["er"]), mm(sub["h"]), mm(sub["t"]), float(sub["tand"])
    src = pcbnew.LoadBoard(raw)
    where, found, owner = {}, [], []
    for fp in src.GetFootprints():
        for g in fp.GraphicalItems():
            if g.GetLayer() != pcbnew.F_Cu or g.GetClass() not in ("PCB_SHAPE", "FP_SHAPE", "MGRAPHIC"):
                continue
            found.append(g.GetPolyShape())
            b = g.GetPolyShape().BBox()
            edges = [v / 1e6 for v in (b.GetLeft(), b.GetTop(), b.GetRight(), b.GetBottom())]      # plain numbers: boxes of KiCad share memory after a Merge
            where[fp.GetReference()] = (fp, edges)
            owner.append((fp.GetReference(), edges))
    vias = [v for v in src.GetTracks() if v.GetClass() == "PCB_VIA"]
    notes = losses(parts, where, len(vias))
    if edges_out:
        notes.append("%s: not on the board. The schematic does not say on which side the lines share their edge, so these steps are centred here" % ", ".join(edges_out))
    as_drawn(parts, where)
    strips = {}
    for n, b in owner:
        strips.setdefault(n, []).append(b)
    move, centred, shared = aligned(parts, strips)
    shift = lambda n: pcbnew.VECTOR2I(*(MM(round(m, 6)) for m in move.get(n, (0, 0))))
    if move:
        before, at_part = pieces(found), [next((n for (n, _), p in zip(owner, found) if p.Collide(v.GetPosition(), MM(0.002))), None) for v in vias]
        for (n, _), p in zip(owner, found):
            p.Move(shift(n))
        if pieces(found) != before:                             # lines that touch now, or no longer
            for (n, _), p in zip(owner, found):
                p.Move(-shift(n))
            move = {}
            notes.append("steps at coupled lines stay centred: with a common edge other lines would touch")
        else:
            for v, n in zip(vias, at_part):
                v.SetPosition(v.GetPosition() + shift(n))
            more = max(microstrip.step_inductance(*w, h, er, True) - microstrip.step_inductance(*w, h, er, False) for w in shared) * 1e12
            notes.append("a wider line at the end of coupled lines shares the edge at the gap with them. Its circuit model, MSTEP, takes both as centred: the common edge adds "
                         "up to about %.2g pH (estimate at low frequency; Wadell 1991, eq. 5.5.13.4, corrected: docs/literature.md)" % more)
    if centred:
        notes.append("these steps at coupled lines stay centred, because their ends hang together: " + ", ".join(sorted(set(centred))))
    wrong = misplaced(parts, owner, found)
    if wrong:
        raise SystemExit("Qucs-RFlayout did not draw the circuit of the schematic: %s. Turn the symbols in Qucs-S as the lines shall lie on the board: a bend turns the way by 90 degrees, "
                         "and two parts must not be drawn over each other. No board was written." % wrong)
    want, got = wanted_pieces(parts, where), pieces(found)
    if want not in (None, got):
        raise SystemExit("Qucs-RFlayout drew %d pieces of copper, but the parts of the schematic make %d: %s. No board was written." % (
            got, want, "lines that belong together lie apart" if got > want else "lines touch that do not belong together. Turn a stub to the other side, or make a line longer"))
    edges = [p.BBox() for p in found]
    box = [f(g(b) for b in edges) / 1e6 for f, g in ((min, lambda b: b.GetLeft()), (min, lambda b: b.GetTop()), (max, lambda b: b.GetRight()), (max, lambda b: b.GetBottom()))]
    board = pcbnew.NewBoard(out)                                                    # writes the file at once: only after the last refusal
    sig, gnd = (pcbnew.NETINFO_ITEM(board, n) for n in ("RF", "GND"))
    board.Add(sig), board.Add(gnd)
    short = shorted(found, vias)
    for poly, low in zip(found, short):
        s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_POLY)
        s.SetPolyShape(poly)
        s.SetFilled(True), s.SetWidth(0), s.SetLayer(pcbnew.F_Cu), s.SetNetCode((gnd if low else sig).GetNetCode())
        board.Add(s)
    for v in vias:
        drill = v.GetDrillValue() / 1e6
        kicad_parts.via(board, v.GetPosition().x / 1e6, v.GetPosition().y / 1e6, drill, drill + 0.3, gnd)
    # a port is the free end of the line that its net goes to
    inside, _ = connected(parts, where)
    ports = [(int(v[2]["Num"]), v[1][0]) for n, v in parts.items() if v[0] == "Pac" and n in inside]
    for num, node in sorted(ports):
        line = next(n for n, v in parts.items() if v[0] == "MLIN" and node in v[1])
        fp, b = where[line]
        w, l = mm(parts[line][2]["W"]), mm(parts[line][2]["L"])
        end = -1 if parts[line][1].index(node) == 0 else 1
        a = fp.GetOrientation().AsRadians()
        c = fp.GetPosition() + shift(line)
        ex, ey = c.x + end * MM(l / 2) * math.cos(a), c.y - end * MM(l / 2) * math.sin(a)
        low = any(s and p.Collide(pcbnew.VECTOR2I(int(ex), int(ey)), MM(0.002)) for p, s in zip(found, short))
        kicad_parts.port(board, num, ex / 1e6, ey / 1e6, min(w, 0.5), gnd if low else sig)
    m = max(10 * h, 5)
    kicad_parts.outline_and_ground(board, box[0] - m, box[1] - m, box[2] + m, box[3] + m, gnd)
    pcbnew.SaveBoard(out, board)
    kicad_parts.write_stackup(out, [(h, er, tand)], t)
    rough = mm(sub["D"]) * 1e3 if re.match(r"\s*[-+.]?\d", sub.get("D", "")) else 0
    if rough:
        notes.append("the roughness of %.4g um is not in the board file. A circuit.toml beside it can hold it: roughness = %.4g" % (rough, rough))
    print("%s: %d ports, %d vias, er %g, height %g mm, tan d %g" % (out, len(ports), len(vias), er, h, tand))
    for n in notes:
        print("NOTE: " + n)


if __name__ == "__main__":
    main(*sys.argv[1:5])
