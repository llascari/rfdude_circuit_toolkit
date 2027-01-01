"""Where the truth of a circuit is, and whether its files agree with it: the table [truth] of circuit.toml. Used by `rfsolve examples`.

Three questions, each with its own answer:
1. Is the board the same copper as its origin, the file that a person or another program made?
2. Is the board the same as the schematic beside it?
3. Does a solver give the values that somebody else measured, published or calculated? Only with --solve.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = Path(os.environ.get("LAYOUT_TOOLS", "~/.local/share/layout-tools/bin/python")).expanduser()     # docs/other-formats.md
FORMAT = {".sch": "Qucs-S", ".csch": "circuitRF schematic", ".clay": "circuitRF layout", ".dxf": "DXF", ".gds": "GDSII", ".kicad_pcb": "KiCad board", ".kicad_sch": "KiCad schematic",
          ".asc": "LTspice", ".gbr": "Gerber", ".gtl": "Gerber"}
OFFLINE = {"DISPLAY", "WAYLAND_DISPLAY"}


class Missing(Exception):
    """A program that the check needs is not on this computer. That is not a pass."""


def circuits():
    """{name: entries of its circuit.toml}"""
    import settings_file
    return {f.parent.name: settings_file.load(f, "circuit") for f in sorted((ROOT / "circuits").glob("*/circuit.toml"))}


def schematic(name, c):
    """The schematic beside the board, or None: the one that circuit.toml names, else a file of the board's name."""
    folder = ROOT / "circuits" / name
    found = [folder / c["schematic"]] if c.get("schematic") else [(folder / c["board"]).with_suffix(e) for e in (".sch", ".csch")]
    return next((f for f in found if f.exists()), None)


def _call(*command):
    env = dict({k: v for k, v in os.environ.items() if k not in OFFLINE}, QT_QPA_PLATFORM="offscreen")
    p = subprocess.run([str(x) for x in command], env=env, capture_output=True, text=True, timeout=300)
    if p.returncode:
        raise SystemExit("%s: %s" % (Path(str(command[0])).name, ((p.stderr or p.stdout).strip().splitlines() or ["no message"])[-1][:300]))
    return p.stdout


def _tool(script, *args):
    if not TOOLS.exists():
        raise Missing("the Python environment of docs/other-formats.md is not here")
    return _call(TOOLS, ROOT / "rfsolve" / "extra" / script, *args)


def origins(name, c):
    """The origin files of a circuit."""
    o = c.get("truth", {}).get("origin", [])
    return [ROOT / "circuits" / name / f for f in ([o] if isinstance(o, str) else o)]


def layout_of(file, to, layer=None):
    """(copper, ports, vias, dielectric) that an origin file gives; None for what its format does not hold. `to` is an empty folder."""
    kind = FORMAT.get(file.suffix.lower())
    if kind in ("Gerber", "GDSII"):
        dxf = to / "copper.dxf"
        _tool("gerber_to_dxf.py", file, dxf) if kind == "Gerber" else _tool("gds_and_dxf.py", file, layer or "1/0", dxf)
        file, kind = dxf, "DXF"
    if kind == "DXF":
        import read_dxf
        return read_dxf.outlines(file)[0], None, None, None
    if kind == "Qucs-S":
        import main
        if not (main.HOME / "rflayout" / "bin" / "qucsrflayout").exists() or not shutil.which("qucs-s"):
            raise Missing("Qucs-S or Qucs-RFlayout is not here")
        board = to / "board.kicad_pcb"
        main.system_python("from_qucs.py", file, board, main.HOME / "rflayout" / "bin" / "qucsrflayout")
        d = main.read(board, to / "read", None)
        return d.copper, [(p["x"], p["y"], p["w"]) for p in d.ports], [(v["x"], v["y"], v["drill"]) for v in d.vias], [(l["t"], l["er"], l["tand"]) for l in d.diel]
    if kind in ("circuitRF schematic", "circuitRF layout"):
        import read_clay
        if kind == "circuitRF schematic":
            if not shutil.which("circuitrf"):
                raise Missing("circuitRF is not here")
            file = _drawn_by_circuitrf(file, to)
        m = read_clay.load(file)
        return m["copper"], m["ports"], m["vias"], m["diel"]
    raise SystemExit("%s: no way from this format to copper" % file.name)


def _drawn_by_circuitrf(file, to):
    """The layout that circuitRF itself makes from a schematic: in a workspace of its own, for it writes beside the schematic."""
    import json
    name = file.stem
    root = next((p for p in file.parents if (p / ".cws").exists()), None)
    if root:                                                                    # it has a workspace: a copy without its layouts
        shutil.copytree(root, to / "ws", ignore=shutil.ignore_patterns("*.clay"))
        cell = to / "ws" / file.parent.parent.relative_to(root)
        _call("circuitrf", "new", "layout", cell, "--from-schematic")
        return next((cell / "layout").glob("*.clay"))
    cell = to / "ws" / name
    (cell / "schematic").mkdir(parents=True)
    (to / "ws" / "tech").mkdir()
    shutil.copy(file, cell / "schematic" / file.name)
    tech = json.loads(file.read_text(encoding="utf-8")).get("TechRef") or name + ".ctech"
    shutil.copy(file.parent / tech, to / "ws" / "tech" / Path(tech).name)
    (to / "ws" / ".cws").write_text(json.dumps({"FormatVersion": 2, "LibraryRefs": [], "KnownFiles": [], "DefaultTechRef": "tech/" + Path(tech).name}))
    (cell / ".ccell").write_text(json.dumps({"FormatVersion": 1, "Parameters": [], "PrimarySchematic": file.name, "IsTestBench": True, "NumPorts": 0}))
    _call("circuitrf", "new", "layout", cell, "--from-schematic")
    return next((cell / "layout").glob("*.clay"))


def without_pieces(copper, board, n):
    """The copper without n pieces that touch nothing on the board: what circuit.toml says was left out. Any other number is a difference."""
    from shapely.affinity import translate
    from shapely.ops import unary_union
    pieces = list(getattr(copper, "geoms", [copper]))
    keep = [p for p in pieces if p.intersection(board).area > 0.5 * p.area]
    if not n or len(pieces) - len(keep) != n:
        # it may count from another corner: then the pieces cannot be told by their place, only by the board's area
        from itertools import combinations
        for out in combinations(range(len(pieces)), n) if n and len(pieces) < 12 else ():
            rest = unary_union([p for i, p in enumerate(pieces) if i not in out])
            (x, y), (u, v) = board.bounds[:2], rest.bounds[:2]
            if translate(rest, x - u, y - v).symmetric_difference(board).area < 1e-3 * board.area:
                return rest
        return copper
    return unary_union(keep)


def _top(file, ports, to):
    """(all copper of the top layer, vias, dielectric or None) of a KiCad board as it is drawn, whatever is at its ports."""
    import json
    import design
    import main
    from solverenv import split_rings
    main.system_python("read_board.py", file, to / "board.json", ports or "", main.HOME / "rfsim" / "plugins")
    m = json.loads((to / "board.json").read_text())
    diel = None if m["stackup_source"] == "default" else [(round(l["z_top"] - l["z_bottom"], 6), l["epsilon"], l["loss_tangent"]) for l in m["dielectric_layers"]]
    return design.closed([design._polygon(p, split_rings) for p in m["polygons"][m["ports"][0]["layer"]]]), sorted((v["x"], v["y"], v["r"]) for v in m["vias"]), diel


def same_board(name, c, file):
    """(text, differences) of a KiCad board against another one, in the same coordinates."""
    import main                                                                 # it knows where the reader of boards is
    sys.path.insert(0, str(main.HOME / "rfsim" / "plugins"))
    with tempfile.TemporaryDirectory() as t:
        (a, u, p), (b, v, q) = _top(ROOT / "circuits" / name / c["board"], c.get("ports"), Path(t)), _top(file, c["truth"].get("ports", c.get("ports")), Path(t))
    edge = a.hausdorff_distance(b)
    edge = max(edge, a.boundary.hausdorff_distance(b.boundary))
    wrong = ["the edges differ by up to %.4g mm" % edge] if edge > 0.001 else []
    wrong += ["%d vias instead of %d, or at another place" % (len(u), len(v))] if u != v else []
    wrong += ["the dielectric is %s instead of %s" % (p, q)] if q and p != q else []
    return "copper to %.1f um, vias%s" % (1000 * edge, ", stackup" if q else "; it holds no stackup"), wrong


def same_copper(name, c, file, limit, layer=None, left_out=0):
    """(text, differences) of the board against one of its sources."""
    from formats import kicad
    if why := kicad.missing(True):
        raise Missing(why)
    import examples
    if file.suffix == ".kicad_pcb":
        return same_board(name, c, file)
    d, _ = examples.master(name)
    with tempfile.TemporaryDirectory() as t:
        copper, ports, vias, diel = layout_of(file, Path(t), layer)
    if left_out:
        copper = without_pieces(copper, d.copper, left_out)
    edge, wrong = examples.compare(d, copper, ports, vias, diel, limit)
    also = [w for w, v in (("ports", ports), ("vias", vias), ("stackup", diel)) if v is not None]
    return "copper to %.1f um%s%s" % (edge, ", " + ", ".join(also) if also else "; it holds no stackup or ports", ", without %d pieces that circuit.toml names" % left_out if left_out else ""), wrong


def _value(text):
    """The value of a part, such as 15n, 15nH or 1.8 pF. What is written otherwise, such as 4k7, is not a number and so never the same."""
    m = re.fullmatch(r"([\d.]+(?:e[-+]?\d+)?)\s*(meg|[fpnuµmk]?)(?:H|F|ohm|Ω)?", text.strip(), re.I)
    return float(m[1]) * {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3, "k": 1e3, "meg": 1e6, "": 1.0}[m[2].lower()] if m else float("nan")


def _netlist(file, to):
    """([(name, net, net, value)] of the R, L and C, names of the voltage sources) of a KiCad schematic, as KiCad itself writes them for SPICE."""
    out = to / "netlist.cir"
    _call("kicad-cli", "sch", "export", "netlist", "--format", "spice", file, "-o", out)
    text = out.read_text(encoding="utf-8")
    return _parts(text, "RLC"), re.findall(r"^(V\w+) ", text, re.M)


def _parts(text, kinds):
    """[(name, net, net, value)] of a SPICE netlist, up to its commands."""
    lines = [line.split() for line in re.split(r"(?m)^\.control", text)[0].splitlines()[1:] if re.match("[%s]\\w* " % kinds, line)]
    return [(p[0], p[1], p[2], _value(p[3])) for p in lines]


def ideal(parts, f, ends, z0=50.0):
    """S-parameters of ideal R, L and C between two nets, by nodal analysis. GND is the ground."""
    import numpy as np
    nets = {n: i for i, n in enumerate(sorted({n for p in parts for n in p[1:3]} - {"GND", "0"}))}
    y = np.zeros((len(f), len(nets), len(nets)), complex)
    w = 2j * np.pi * np.asarray(f)
    for name, a, b, v in parts:
        g = w * v if name[0] == "C" else 1 / (w * v) if name[0] == "L" else np.full(len(w), 1 / v)
        for m in (a, b):
            for n in (a, b):
                if m in nets and n in nets:
                    y[:, nets[m], nets[n]] += g if m == n else -g
    k = [nets[e] for e in ends]
    y[:, k, k] += 1 / z0
    return 2 * np.linalg.inv(y)[:, k][:, :, k] / z0 - np.eye(len(k))


def kicad_schematic(name, c, file):
    """(text, differences) of a KiCad schematic: against the board, by KiCad's own comparison and the values of the parts, and against a published curve by circuit theory."""
    import json
    if not shutil.which("kicad-cli"):
        raise Missing("KiCad is not here")
    board, said, wrong = ROOT / "circuits" / name / c["board"], [], []
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        shutil.copy(file, t / "x.kicad_sch"), shutil.copy(board, t / "x.kicad_pcb")
        (t / "x.kicad_pro").write_text("{}")
        _call("kicad-cli", "pcb", "drc", "--schematic-parity", "--format", "json", "-o", t / "drc.json", t / "x.kicad_pcb")
        found = json.loads((t / "drc.json").read_text(encoding="utf-8"))
        parts, sources = _netlist(t / "x.kicad_sch", t)
        # other description texts are no other circuit, and a source of a simulation is on no board
        # KiCad compares the text of a value, r=50 with 50; the numbers of R, L and C are compared below
        known = {"Footprint " + p[0] for p in parts}
        fine = lambda x, items: (x.startswith("Field 'Description' differs") or any(re.match(r"Missing footprint %s\b" % re.escape(v), x) for v in sources)
                                 or "match symbol value" in x and bool(items) and set(items) <= known)
        for x in found["schematic_parity"]:
            items = [i["description"] for i in x["items"]]
            wrong += [] if fine(x["description"], items) else ["KiCad: %s: %s" % (x["description"], ", ".join(items))]
        wrong += ["KiCad: %d pads are not connected" % len(found["unconnected_items"])] if found["unconnected_items"] else []
    text = board.read_text(encoding="utf-8")
    on_board = dict(re.findall(r'\((?:property "Reference"|fp_text reference) "([^"]+)".*?\((?:property "Value"|fp_text value) "([^"]*)"', text, re.S))    # fp_text: up to KiCad 7
    for n, _, _, v in parts:
        there = _value(on_board.get(n, "").removeprefix("r="))
        if not abs(there - v) <= 1e-9 * v:
            wrong.append("%s is %.4g in the schematic and %s on the board" % (n, v, on_board.get(n, "missing")))
    said.append("%d parts, connections and values as on the board" % len(parts))
    if c["truth"].get("curve"):
        import numpy as np
        import skrf
        curve = ROOT / "circuits" / name / c["truth"]["curve"]
        if curve.suffix == ".spice":                                            # a deck: its L and C between IN and OUT. Its R are the source and the load
            f = np.linspace(1e7, 3e9, 300)
            s = ideal(_parts(curve.read_text(encoding="utf-8"), "LC"), f, ["IN", "OUT"])
        else:
            n = skrf.Network(str(curve))
            f, s = n.f, n.s
        off = float(np.abs(ideal(parts, f, c["truth"]["nets"]) - s).max())
        said.append("theory gives the published curve, largest |dS| %.1g" % off)
        wrong += ["circuit theory and the published curve differ by up to %.3g" % off] if off > 1e-3 else []
    return "; ".join(said), wrong


def crossings(f, db, level):
    """The frequencies where a curve in dB crosses a level, between its points on a straight line."""
    import numpy as np
    d = np.asarray(db) - level
    i = np.flatnonzero(d[:-1] * d[1:] <= 0)
    return [float(f[k] + (f[k + 1] - f[k]) * (d[k] / (d[k] - d[k + 1]) if d[k] != d[k + 1] else 0)) for k in i]


def nearest(net, p):
    """Where a result passes the level of one [[truth.point]], or is lowest: the frequency in GHz next to the outside value, or None."""
    import numpy as np
    a, b = (int(x) - 1 for x in re.fullmatch(r"S(\d)(\d)", p["path"]).groups())
    db, f = 20 * np.log10(np.maximum(np.abs(net.s[:, a, b]), 1e-12)), net.f / 1e9
    near = [float(f[np.argmin(db)])] if p["level"] == "lowest" else crossings(f, db, p["level"])
    return min(near, key=lambda x: abs(x - p["ghz"])) if near else None


def values(net, points):
    """[(text, difference in percent or None, True if it is inside its limit)] for [[truth.point]]."""
    out = []
    for p in points:
        what = "%s %s" % (p["path"], "lowest" if p["level"] == "lowest" else "%g dB" % p["level"])
        got = nearest(net, p)
        if got is None:
            out.append(("%s: never, instead of %.4g GHz (%s)" % (what, p["ghz"], p["kind"]), None, False))
            continue
        off = 100 * (got / p["ghz"] - 1)
        out.append(("%s: %.4g GHz, %s %.4g (%+.1f %%, limit %g %%)" % (what, got, p["kind"], p["ghz"], off, p["within"]), off, abs(off) <= p["within"]))
    return out


def solve(name, c, to, fleet=False):
    """The S-parameters of the board from the solver that [truth] names."""
    import skrf
    t = c["truth"]
    command = [sys.executable, str(Path(__file__).with_name("main.py")), "run", str(ROOT / "circuits" / name), "--solvers", t.get("solver", "mom25d"), "--out", str(to)]
    p = subprocess.run(command + (["--box"] if t.get("box") else []) + (["--fleet"] if fleet else []), capture_output=True, text=True)
    found = list(Path(to).glob(t.get("solver", "mom25d") + ".s*p"))
    if not found:
        raise SystemExit("no result: " + ((p.stderr or p.stdout).strip().splitlines() or ["no message"])[-1][:300])
    return skrf.Network(str(found[0]))


def check(name, c, solving=False, fleet=False):
    """[(question, "same" | "DIFFERENT" | "skipped" | "none", text, [differences])] for one circuit."""
    rows, t, sch = [], c.get("truth"), schematic(name, c)
    files = origins(name, c)

    def ask(question, work):
        try:
            text, wrong = work()
            rows.append((question, "DIFFERENT" if wrong else "same", text, wrong))
        except Missing as e:
            rows.append((question, "skipped", str(e), []))
        except (SystemExit, Exception) as e:                                    # one bad file must not hide the others
            rows.append((question, "DIFFERENT", "not checked", ["%s: %s" % (type(e).__name__, e)]))
    for file in files:
        if file.suffix == ".kicad_sch":
            ask("origin", lambda: kicad_schematic(name, c, file))
        else:
            ask("origin", lambda: same_copper(name, c, file, t.get("limit", 0.001), t.get("layer"), t.get("left_out", 0)))
    if not files:
        rows.append(("origin", "none", "no [truth] in circuit.toml: made by a script here", []))
    if sch and sch not in files:
        ask("schematic", lambda: same_copper(name, c, sch, 0.001))
    if solving and t and t.get("point"):
        def work():
            with tempfile.TemporaryDirectory() as to:
                found = values(solve(name, c, to, fleet), t["point"])
            return "; ".join(x[0] for x in found), [x[0] for x in found if not x[2]]
        ask("values", work)
    return rows


def origin_formats(name, c):
    return {FORMAT.get(f.suffix.lower(), "?") for f in origins(name, c)}


# a format whose only origin files are circuits that RFSOLVE_MEASURED points to
ELSEWHERE = {"Qucs-S": "| Qucs-S | [not in this repository](#measured-circuits-not-in-the-repository) | Qucs, by the authors of Qucs-RFlayout | lowpass-measured: measured, stub-measured: measured |"}


def table(all_circuits):
    """The formats with their origin files, for circuits/README.md."""
    order = list(dict.fromkeys(FORMAT.values()))
    rows = ["| Format | Origin files | Saved by | Outside values |", "| --- | --- | --- | --- |"]
    for f in order:
        mine = [(n, c["truth"]) for n, c in all_circuits.items() if f in origin_formats(n, c)]
        if not mine and f in ELSEWHERE:
            rows.append(ELSEWHERE[f])
            continue
        rows.append("| %s | %s | %s | %s |" % (f, ", ".join("[`%s`](%s/README.md)" % (n, n) for n, _ in mine) or "**none yet**", ", ".join(dict.fromkeys(t["saved_by"] for _, t in mine)) or "-",
                                               ", ".join(dict.fromkeys("%s: %s" % (n, "/".join(dict.fromkeys(p["kind"] for p in t.get("point", []) + ([{"kind": "published"}] if t.get("curve") else []))) or "none") for n, t in mine)) or "-"))
    return "\n".join(rows)
