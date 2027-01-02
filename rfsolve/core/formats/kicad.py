"""KiCad boards. The only format module that needs KiCad; its Python module runs in the system Python, in the scripts read_board.py and from_dxf.py."""
import functools
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import part_values
import settings_file
from formats.geometry import PAD, edge_distance, pads, port, union
from formats.records import APPROXIMATED, LOST, NOTE, Box, Dielectric, Layout, Message, Part, Port, Refused, Signal, Via, pads_added

HERE = Path(__file__).resolve().parents[1]
HOME = Path(os.environ.get("RFSOLVE_HOME", "~/.local/share/rfsolve")).expanduser()


@functools.cache
def missing(read):
    """Why KiCad boards cannot be read or written on this computer, or ""."""
    look = "import importlib.util, sys; sys.exit(importlib.util.find_spec('pcbnew') is None)"
    try:
        found = not subprocess.run(["/usr/bin/python3", "-c", look], capture_output=True, timeout=30).returncode
    except (OSError, subprocess.TimeoutExpired):
        found = False
    if not found:
        return "KiCad 10 is not installed"
    return "" if not read or (HOME / "rfsim" / "plugins" / "board_reader.py").exists() else "the reader of KiCad boards is not installed: run `rfsolve install kicad`"


def system_python(script, *args):
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "DISPLAY", "WAYLAND_DISPLAY")}
    try:
        p = subprocess.run(["/usr/bin/python3", str(HERE / script), *map(str, args)], env=env, capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        raise SystemExit("%s did not finish in 10 minutes." % script)
    if p.returncode:
        raise SystemExit(p.stderr.strip().splitlines()[-1] if p.stderr.strip() else "%s failed" % script)
    return p.stdout


def prepared(board, out, ports, roughness=None, metal=None, parts=True, close=0.0, values=(), files=True):
    """The board as the solvers get it. values: other ones for its parts, as C1=4.7pF, or a dict with the parts of an earlier run. files: read the S-parameter files that parts name. close: mm, add copper across gaps up to this where copper should touch."""
    if why := missing(True):
        raise SystemExit("Boards go through KiCad, and %s. How to get it: docs/install.md, or https://github.com/llascari/rfdude_circuit_toolkit/blob/main/docs/install.md" % why)
    sys.path.insert(0, str(HOME / "rfsim" / "plugins"))
    from solverenv import split_rings
    import design
    from formats.gaps import into
    if not board.exists():
        raise SystemExit("%s does not exist." % board)
    out.mkdir(parents=True, exist_ok=True)
    system_python("read_board.py", board, out / "board.json", ports or "", HOME / "rfsim" / "plugins")
    m = json.loads((out / "board.json").read_text())
    if roughness or metal or not parts:
        m["roughness"] = roughness
    if not parts:
        m["lumped_elements"] = []
    if metal:                                          # KiCad's y points down, the solvers' y points up
        x0, y0, x1, y1 = metal["walls"]
        m["box"] = dict(walls=[x0, -y1, x1, -y0], cover=metal["cover"])
    into(m, design.closed([design._polygon(p, split_rings) for p in m["polygons"].get(m["ports"][0]["layer"], [])]), close)
    if isinstance(values, dict):
        m.update(values)
    else:
        if files and parts and m.get("other_files"):
            raise SystemExit("%s: the field \"S-parameters\" works for a part with two pads beside each other on the signal layer. This is another one, and a file for it is not possible yet (docs/parts.md). --no-parts solves the copper alone." % ", ".join(m["other_files"]))
        if files:
            named = {v.partition("=")[0].strip() for v in values}                 # another value is given: its file need not be there
            for e in m["lumped_elements"]:
                if e["ref"] in named and e.get("field"):
                    e["drawn"] = Path(e.pop("field")).name
            part_values.from_fields(m, board.resolve().parent)
        if values:
            part_values.put(m, values)
    (out / "board.json").write_text(json.dumps(m))
    return design.load(out / "board.json", split_rings)


def margin(diel):
    """mm of board around the copper."""
    return max(10 * sum(l[0] for l in diel), 5)


def draw_board(copper, ports, vias, diel, cu, out, parts=(), tell=True):
    """Copper in mm, y up -> a KiCad board with ground, stackup and ports, and one line that says what it is."""
    from shapely.geometry import Point
    m = margin(diel)
    x0, y0, x1, y1 = copper.bounds                     # KiCad's y points down: mirror, so that the picture stays the same
    to = lambda x, y: (round(x - x0 + m, 6), round(y1 - y + m, 6))
    polys = list(getattr(copper, "geoms", [copper]))
    w, h = x1 - x0, y1 - y0
    # KiCad gives a via the net of the copper that it touches, and keeps the ground plane away from other nets
    shorted = [any(p.distance(Point(v[:2])) < v[2] / 2 for v in vias) for p in polys]
    grounded = lambda x, y: shorted[min(range(len(polys)), key=lambda i: polys[i].distance(Point(x, y)))]
    with tempfile.TemporaryDirectory() as t:
        f = Path(t) / "copper.json"
        f.write_text(json.dumps(dict(areas=[[[to(*c) for c in r.coords[:-1]] for r in (p.exterior, *p.interiors)] for p in polys],
                                     shorted=shorted, ports=[(*to(x, y), w, grounded(x, y)) for x, y, w in ports], vias=[(*to(x, y), d, d + PAD) for x, y, d in vias],
                                     diel=diel, copper=cu, parts=[(n, v, k, [(*to(x, y), a, b, grounded(x, y)) for x, y, a, b in pads]) for n, v, k, pads in parts],
                                     edge=[0, 0, w + 2 * m, h + 2 * m])))
        system_python("from_dxf.py", f, out)
    if tell:
        print("%s: %d copper areas, %d vias, %.3f x %.3f mm, %s" % (out.name, len(polys), len(vias), w, h, " + ".join(
            "%g mm of er %g, tan d %g" % l for l in diel)))


def _end(d, p):
    """The width of the end of the line. The prepared board has the width a little way into the line, which differs where the line is tapered."""
    try:
        x, y, w = port(d.copper, p["x"], p["y"])
    except SystemExit:
        return p["w"]
    return w if abs(x - p["x"]) + abs(y - p["y"]) < 0.01 else p["w"]


def layout_of(d, name, band=None):
    """The layout record of a prepared board."""
    # the prepared board knows the middle of each pad only; the copper of the pads is in the layout already
    parts = [Part(e["ref"], e["value"], e["package"], [(*p[:2], 0.3, 0.3) for p in e["pads"]]) for e in d.model.get("lumped_elements", []) if e.get("value") is not None]
    return Layout(name, [Signal(d.copper, d.cu_t, [Dielectric(l["t"], l["er"], l["tand"]) for l in d.diel], d.rough)],
                  [Port(p["x"], p["y"], _end(d, p)) for p in d.ports], [Via(v["x"], v["y"], v["drill"]) for v in d.vias], parts,
                  Box(tuple(d.box["walls"]), d.box["cover"]) if d.box else None, band, "KiCad")


def read(path, answers):
    """A board, or a circuit folder with its circuit.toml: that one knows the band, the roughness and the box."""
    path, c, left_out = Path(path), {}, []
    if path.is_dir():
        try:
            c = settings_file.load(path / "circuit.toml", "circuit", left_out.append)
        except SystemExit as e:
            raise Refused(str(e).replace(str(path) + os.sep, path.name + "/"))
        if not c.get("board") or not (path / c["board"]).is_file():
            raise Refused("circuit.toml of %s must name its board, for example board = \"%s.kicad_pcb\"." % (path.name, path.name))
        path = path / c["board"]
    with tempfile.TemporaryDirectory(prefix="rfsolve-board-") as t:
        d = prepared(path, Path(t), c.get("ports"), c.get("roughness"), c.get("box"), values=part_values.of_folder(c, path.parent), files=False)
    layout = layout_of(d, path.stem, tuple(float(x) for x in c["band"].split(":")) if "band" in c else None)
    warnings = [w for w in d.warnings if "R/L/C parts" not in w]
    told = [Message("part-file", LOST, "%s is given by %s and has no value that can be read. It is left out" % (e["ref"], e["field"])) if e.get("value") is None else
            Message("part-file", APPROXIMATED, "%s is given by %s. What is written has its value instead, %s" % (e["ref"], e["field"], part_values.words(e))) for e in d.model.get("lumped_elements", []) if e.get("field")]
    told += [Message("part-value", LOST, "%s has two pads and no value of R, L or C. It is left out" % e["ref"]) for e in d.model.get("lumped_elements", []) if e.get("value") is None and not e.get("field")]
    warnings = [w for w in warnings if not w.startswith("No value of R")]
    return [(layout, told + [Message("kicad-read", LOST if "ground" in w else NOTE, w) for w in warnings] + [Message("circuit-toml", NOTE, n.removeprefix("NOTE: ")) for n in left_out])]


def write(layout, folder):
    """`folder` becomes a circuit folder: the board, and circuit.toml with what a board file cannot hold."""
    s = layout.top
    board, diel = folder / (layout.name + ".kicad_pcb"), [(d.t, d.er, d.tand) for d in s.under]
    draw_board(s.copper, [(p.x, p.y, p.w) for p in layout.ports], [(v.x, v.y, v.drill) for v in layout.vias], diel, s.thickness, board,
               [(p.name, p.value, p.package, p.pads) for p in layout.parts], tell=False)
    toml = settings_file.head("circuit") + ['title     = "%s"' % layout.name, 'board     = "%s"' % board.name]
    toml += ['band      = "%.9g:%.9g"    # GHz' % layout.band] if layout.band else []
    toml += ['source    = "%s"' % layout.source, 'licence   = "not known"']
    toml += ["roughness = %.4g    # um" % s.rough] if s.rough else []
    if layout.box:
        (x0, _, _, y1), m, w = s.copper.bounds, margin(diel), layout.box.walls
        toml += ["", "[box]", "walls     = [%.4f, %.4f, %.4f, %.4f]    # mm on the board" % (w[0] - x0 + m, y1 - w[3] + m, w[2] - x0 + m, y1 - w[1] + m),
                 "cover     = %.6g" % layout.box.cover]
    (folder / "circuit.toml").write_text("\n".join(toml) + "\n", encoding="utf-8")
    more = edge_distance(s.copper, with_pads(layout))
    return [board, folder / "circuit.toml"], pads_added(pads(s.copper, layout.vias)) + ([Message("part-pads", APPROXIMATED,
        "the pads of the R/L/C parts are copper on the board. They reach up to %.2g mm beyond the copper of the source" % more)] if more > 0.004 else [])


def with_pads(layout):
    """The copper that the board has: also that of the pads of parts."""
    from shapely.geometry import box
    return union([layout.top.copper, *(box(x - w / 2, y - h / 2, x + w / 2, y + h / 2) for p in layout.parts for x, y, w, h in p.pads)]) if layout.parts else layout.top.copper
