"""circuitRF layout (.clay, or its cell folder) -> copper, ports, vias, parts and stackup in mm.

circuitRF draws the copper itself (`circuitrf convert` to DXF), because lines, tees and bends are generated from their
parameters. Ports, parts and stackup come from its own files, the values of the parts from its netlist. The workspace is only read, never written.
"""
import ast
import json
import math
import operator
import os
import re
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

COPPER = 5.8e7       # S/m, what the solvers use


def find(path):
    """The .clay file that `path` stands for, or None."""
    p = Path(path).resolve()
    if p.is_dir() and not (p / "circuit.toml").exists():
        found = sorted((p / "layout").glob("*.clay"))
        return found[0] if len(found) == 1 else None
    return p if p.suffix == ".clay" else None


def _number(port):
    return int(port["Text"].removeprefix("P"))       # "1" or "P1"


def _json(f):
    try:
        found = json.loads(Path(f).read_text(encoding="utf-8-sig"))
    except ValueError as e:                                        # also what is no text at all
        raise SystemExit("%s is no circuitRF file: %s" % (Path(f).name, e))
    if not isinstance(found, dict):
        raise SystemExit("%s is no circuitRF file." % Path(f).name)
    return found


def _workspace(clay):
    return next((p for p in clay.parents if (p / ".cws").exists()), None)


def _technology(clay, c):
    root = _workspace(clay)
    f = clay.parent / c["TechRef"] if c.get("TechRef") else None
    if not f and root and _json(root / ".cws").get("DefaultTechRef"):
        f = root / _json(root / ".cws")["DefaultTechRef"]
    if not f or not f.exists():
        raise SystemExit("%s has no technology%s, so its stackup is unknown." % (clay.name, " at " + str(f) if f else ""))
    return _json(f)


def _circuitrf(*args):
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    try:
        return subprocess.run(["circuitrf", *map(str, args)], env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=300)
    except FileNotFoundError:
        raise SystemExit("circuitRF is not installed. Run rfsolve/install.sh.")


@contextmanager
def _links(clay):
    """The layout in a folder of links to its workspace: circuitRF writes missing generated cells there, and not in the original."""
    root = _workspace(clay)
    with tempfile.TemporaryDirectory(prefix="rfsolve-clay-") as t:
        if root:
            for f in root.iterdir():
                if f.name == ".generated-cells":
                    shutil.copytree(f, Path(t) / f.name)
                else:
                    os.symlink(f, Path(t) / f.name)
        yield Path(t) / clay.relative_to(root) if root else clay


def _draw(src, out):
    p = _circuitrf("convert", src, "-o", out)
    if p.returncode or not out.exists():
        raise SystemExit("circuitRF could not draw %s:\n%s" % (src.name, (p.stdout + p.stderr).strip()[-1500:]))


def _cell(src, ref):
    """The layout of the cell that an instance in `src` refers to, or None."""
    d = Path(os.path.normpath(src.parent / ref.replace("\\", "/"))) / "layout"
    f = next(iter(sorted(d.glob("*.clay"))), None)
    return _json(f) if f else None


PREFIX = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3, "": 1.0, "k": 1e3, "M": 1e6, "meg": 1e6, "G": 1e9}
UNIT = r"(meg|[fpnuµμmkMG]?)(Ohm|ohm|Ω|Ω|F|H|Hz)"


def value(text, variables, seen=()):
    """(number in ohm, H or F; had a unit) of an expression in a circuitRF netlist, or None. A unit of a variable wins over the one behind it."""
    text = text.split(";")[0].strip()
    behind = re.fullmatch(r"(.*[\w)])\s+" + UNIT, text) or re.fullmatch(r"([\d.eE+-]+)\s*()([fpnuµμmkMG])", text)
    if behind:
        got = value(behind[1], variables, seen)
        scale = PREFIX[behind[2] or (behind[3] if behind[3] in PREFIX else "")]
        return got and (got[0] * (1.0 if got[1] else scale), True)
    found = [False]
    text = re.sub(r"(?<![\w.])(\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+)\s*" + UNIT + r"(?!\w)",
                  lambda m: found.__setitem__(0, True) or repr(float(m[1]) * PREFIX[m[2]]), text)

    def go(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return float(n.value)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            return -go(n.operand) if isinstance(n.op, ast.USub) else go(n.operand)
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            return OPS[type(n.op)](go(n.left), go(n.right))
        if isinstance(n, ast.Name) and n.id == "pi" and "pi" not in variables:
            return math.pi
        if isinstance(n, ast.Name) and n.id in variables and n.id not in seen:
            got = value(variables[n.id], variables, (*seen, n.id))
            if got:
                found[0] |= got[1]
                return got[0]
        raise ValueError
    try:
        return go(ast.parse(text.replace("^", "**"), mode="eval").body), found[0]
    except (ValueError, SyntaxError, ArithmeticError):
        return None


OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow}


def _values(src):
    """{name: (R, L or C; text; number or None)} of the parts in the schematic beside the layout, from circuitRF's netlist."""
    sch = next((f for f in (src.parent.parent / "schematic" / (src.stem + ".csch"), src.with_suffix(".csch")) if f.exists()), None)
    p = sch and _circuitrf("netlist", sch)
    if not p or p.returncode:
        return {}
    top = re.sub(r"^define (\w+)\b.*?^end \1\b", "", p.stdout, flags=re.S | re.M)      # cells inside have their own names
    variables = dict(re.findall(r"^(\w+) = (.+)$", top, re.M))
    out = {}
    for kind, name, rest in re.findall(r"^([RLC]):(\S+)  (.*)$", top, re.M):
        text = next((f[2:] for f in rest.split("  ") if f.startswith(kind + "=")), "")
        got = value(text, variables)
        out[name] = (kind, text, got and got[0])
    return out


def _pads(cell, i, layer, mm):
    """[(x, y, width, height)] in mm of the two pads of instance `i`, or None if it is not such a part."""
    key = lambda k: (k["Layer"], k["Datatype"])
    pins = [p for p in cell.get("Pins") or [] if key(p["Layer"]) == layer] if cell else []
    if len(pins) != 2 or i.get("Rows", 1) * i.get("Cols", 1) != 1 or i.get("FaceDown") or i.get("Rot") not in TURN:
        return None
    (c, s), k, out = TURN[i["Rot"]], i.get("Mag", 1) * mm, []
    for p in sorted(pins, key=lambda p: p["Name"]):
        x0, y0, x1, y1 = p["X"] - p["WidthDbu"] / 2, p["Y"] - p["WidthDbu"] / 2, p["X"] + p["WidthDbu"] / 2, p["Y"] + p["WidthDbu"] / 2
        for r in cell["Shapes"]:
            if r["$type"] == "Rect" and key(r["Layer"]) == layer and r["X1"] <= p["X"] <= r["X2"] and r["Y1"] <= p["Y"] <= r["Y2"]:
                x0, y0, x1, y1 = r["X1"], r["Y1"], r["X2"], r["Y2"]
        x, y, w, h = (x0 + x1) / 2, (y0 + y1) / 2 * (-1 if i.get("MirrorX") else 1), x1 - x0, y1 - y0
        out.append((i["X"] * mm + k * (c * x - s * y), i["Y"] * mm + k * (s * x + c * y), k * (h if s else w), k * (w if s else h)))
    return out


TURN = {"R0": (1, 0), "R90": (0, 1), "R180": (-1, 0), "R270": (0, -1)}


def _parts(src, c, layer, mm, shapes):
    """([(reference, value, package, two pads)], [names left out], [cells that hold parts], [pads that touch no line])."""
    is_part = lambda i: re.fullmatch(r"smt-.*|[RLC]\d{4}\b.*", i["CellRef"].replace("\\", "/").split("/")[-1])
    name = lambda i: i.get("SchematicId") or i.get("RefDes") or i["CellRef"].split("/")[-1]
    values, parts, out, inside, loose = None, [], [], [], []
    from shapely.geometry import Point, box

    import read_dxf
    copper = read_dxf.union(shapes)
    for i in c.get("Instances") or []:
        if values is None:
            values = _values(src)
        cell = _cell(src, i["CellRef"])
        if name(i) not in values and not is_part(i):
            if cell and any(is_part(j) for j in cell.get("Instances") or []):
                inside.append(name(i))
            continue
        kind, text, number = values.get(name(i), ("", "", None))
        pads = _pads(cell, i, layer, mm)
        if number is None or number < 0 or not pads:
            out.append(name(i) + (" (%s)" % text if text else ""))
            continue
        if any(copper.distance(Point(p[:2])) > 1e-3 for p in pads):
            raise SystemExit("%s: its pads are not on the drawn copper. Update the layout in circuitRF and save it." % name(i))
        for n, (x, y, w, h) in enumerate(pads):
            pad = box(x - w / 2, y - h / 2, x + w / 2, y + h / 2)
            gap = min((g.distance(pad) for g in shapes if g.symmetric_difference(pad).area > 1e-4 * pad.area), default=1e9)
            if gap > 1e-3:
                loose.append("%s pad %d (%.3f mm)" % (name(i), n + 1, gap))
        code = re.search(r"(?<!\d)(0201|0402|0603|0805|1206|1210|2010|2512)(?!\d)", i["CellRef"].split("/")[-1])
        ref = name(i) if name(i)[0].upper() == kind else kind + "_" + name(i)            # the first letter tells KiCad's reader what it is
        parts.append((ref, number, code[1] if code else "", pads))
    return parts, out, inside, loose


def stack(tech, layer):
    """What lies between the conductor drawn on `layer` and its ground: (signal, ground, [dielectrics], index of both)."""
    s = tech.get("Stackup") or {}
    ls = s.get("Layers") or []
    keys = lambda l: [(k["Layer"], k["Datatype"]) for k in l.get("DrawingLayers") or []]
    top = next((i for i, l in enumerate(ls) if l["Kind"] == "Conductor" and layer in keys(l)), None)
    if top is None:
        raise SystemExit("The ports are on a layer that is no conductor of the technology's stackup.")
    low = next((i for i in range(top + 1, len(ls)) if ls[i]["Kind"] == "Conductor" and ls[i].get("IsGroundReference")), None)
    if low is None:
        raise SystemExit("No ground below %s: mark a conductor as ground reference in the technology." % ls[top]["Name"])
    diel = [l for l in ls[top + 1:low] if l["Kind"] == "Dielectric"]
    if not diel:
        raise SystemExit("No dielectric between %s and %s." % (ls[top]["Name"], ls[low]["Name"]))
    return ls, top, low, diel


def load(path):
    from shapely.geometry import box

    import read_dxf
    clay = find(path)
    if not clay:
        raise SystemExit("%s is not a circuitRF layout: name the .clay file, or a cell folder with one layout in it." % path)
    if not clay.exists():
        raise SystemExit("%s does not exist." % clay)
    c = _json(clay)
    tech = _technology(clay, c)
    mm = 1e-3 / c.get("DbuPerMicron", 1000)
    key = lambda k: (k["Layer"], k["Datatype"])

    marks = [s for s in c["Shapes"] if s["$type"] == "Label" and s.get("IsPort")]
    try:
        marks.sort(key=lambda s: _number(s))
    except ValueError:
        raise SystemExit("The ports need numbers: " + ", ".join(s["Text"] for s in marks))
    if not marks:
        raise SystemExit("%s has no ports. Put Port parts in the schematic and update the layout from it." % clay.name)
    if [_number(s) for s in marks] != list(range(1, len(marks) + 1)):
        raise SystemExit("The ports must be numbered 1, 2, 3 ... without gaps: " + ", ".join(s["Text"] for s in marks))
    on = {key(s.get("PortLayer") or s["Layer"]) for s in marks}
    if len(on) > 1:
        raise SystemExit("The ports are on different layers. rfsolve handles one signal layer above a ground plane.")

    signal = on.pop()
    ls, top, low, diel = stack(tech, signal)
    names = {key(l["Key"]): l["Name"] for l in tech["Layers"]}
    layers = lambda i: {names[key(k)] for k in ls[i].get("DrawingLayers") or [] if key(k) in names}
    pick = lambda want: [g for l, g, _ in drawn if l in want and g is not None]
    with tempfile.TemporaryDirectory(prefix="rfsolve-dxf-") as t, _links(clay) as src:
        f = Path(t) / "layout.dxf"
        _draw(src, f)
        drawn = read_dxf.shapes(f, "mm", grid=1e-6)
        blocks = f.read_text(encoding="utf-8-sig", errors="replace")
        copper = read_dxf.union(pick(layers(top)))
        if copper.is_empty:
            raise SystemExit("No copper on %s." % ls[top]["Name"])
        parts, without, inside, loose = _parts(src, c, signal, mm, pick(layers(top)))

    notes, warnings = [], []
    new = sorted({i.get("SchematicId") or "?" for i in c.get("Instances") or [] if ".generated-cells" in i["CellRef"]
                  and i["CellRef"].replace("\\", "/").split("/")[-1] not in blocks})
    if new:
        warnings.append("%s drawn anew by this version of circuitRF and may not fit the lines beside. Open the layout in circuitRF, "
                        "update it from the schematic and save it." % ", ".join(new))
    vias, order = [], {l["Name"]: i for i, l in enumerate(ls)}
    for i, l in enumerate(ls):
        if l["Kind"] == "Conductor" and i not in (top, low) and i < low and pick(layers(i)):
            raise SystemExit("There is copper on %s too. rfsolve handles one signal layer above a ground plane." % l["Name"])
        if l["Kind"] == "Via" and pick(layers(i)):
            a, b = sorted(order.get(l.get(k), -1) for k in ("SpanFromLayer", "SpanToLayer"))
            if not a <= top < low <= b:
                raise SystemExit("The vias on %s do not go from %s to its ground." % (l["Name"], ls[top]["Name"]))
            for name, g, circle in drawn:
                if name in layers(i) and g is not None:
                    if not circle:
                        raise SystemExit("A via on %s is not round. That is not supported yet." % l["Name"])
                    vias.append(circle)
    if top and any(l["Kind"] == "Dielectric" for l in ls[:top]):
        warnings.append("The layers above %s are left out." % ls[top]["Name"])
    if abs(ls[top].get("SigmaSm", COPPER) / COPPER - 1) > 0.05:
        warnings.append("%s has %.3g S/m, but the solvers calculate with copper, %.3g S/m." % (ls[top]["Name"], ls[top]["SigmaSm"], COPPER))
    if loose:
        warnings.append("No line touches %s: the part is not connected there. Update the layout in circuitRF and save it." % ", ".join(loose))
    if without:
        warnings.append("%s left out: no R, L or C with two pads and a known value. The solvers get a gap between their pads." % ", ".join(without))
    if inside:
        warnings.append("The parts inside the cells %s are left out: put them in the layout itself." % ", ".join(inside))
    h = sum(l["ThicknessDbu"] for l in diel) * mm
    near = copper.buffer(3 * h)
    plane = pick(layers(low))
    if plane:
        x0, y0, x1, y1 = copper.bounds                 # beyond the ends of the port lines the plane may stop
        need = near.intersection(box(x0, y0, x1, y1))
        gap = need.difference(read_dxf.union(plane)).area / need.area
        if gap > 0.002:
            warnings.append("The drawn ground leaves %.1f %% open under and beside the lines. The board gets a solid ground." % (100 * gap))

    ports = []
    for s in marks:
        x, y = s["X"] * mm, s["Y"] * mm
        px, py, w = read_dxf.port(copper, x, y, h)
        if abs(px - x) + abs(py - y) > 0.01:
            notes.append("P%d moved from %.3f,%.3f to the middle of the line's end at %.3f,%.3f mm" % (_number(s), x, y, px, py))
        ports.append((px, py, w))
    return dict(name=clay.stem, copper=copper, ports=ports, vias=vias, parts=parts, notes=notes, warnings=warnings, cu=ls[top]["ThicknessDbu"] * mm,
                rough=(ls[top].get("RoughnessRmsM") or 0) * 1e6 or None,
                diel=[(l["ThicknessDbu"] * mm, l["Epsr"], l["TanD"]) for l in diel])
