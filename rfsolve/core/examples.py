"""The core examples: is a file that another program saved itself read back as the same circuit? See docs/plan.md, "Core examples".

A *native file* was saved by the program itself. Only such a file proves a reader: our reader and our writer can share a mistake. They are in
circuits/<example>/native/, reviewed by the maintainer. New ones go through docs/outside-material.md first.
"""
import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ("open-stub", "coupled-line-filter", "diplexer-kband", "format-test")
FILES = {"DXF": "kicad.dxf", "Sonnet": "sonnet.sonx", "circuitRF": "circuitrf", "Genesys": "genesys.wsg"}
BY = {"DXF": "KiCad", "Sonnet": "Sonnet", "circuitRF": "circuitRF", "Genesys": "Genesys"}
MISSING = {                                                                     # why there is no file. Everything else is "not yet"
    ("diplexer-kband", "circuitRF"): "not yet: we can write it, but circuitRF has not saved one",
    ("coupled-line-filter", "circuitRF"): "no: circuitRF draws each step with both lines centred, this board has them level at the gap"}
CELLS = {"coupled-line-filter": 20}                                             # of Sonnet across the narrowest line, where the usual 8 move a gap too much
ELSEWHERE = {("diplexer-kband", "Genesys"): "genesys/incoming/*_diplexer_*.wsg"}       # in the artifact folder: too large for Git, and it holds other designs
DESIGN = {"diplexer-kband": "aa_design_combined"}                               # which of the designs of a workspace is the example
START, END = "<!-- made by: rfsolve examples --table -->", "<!-- end -->"
PRIVATE = re.compile(r"(<License>)[^<]*(</License>)")                           # Sonnet writes the identifier of its licence


def store():
    import keep
    try:
        return keep.store()
    except SystemExit:                                                          # another computer: the files in Git are enough
        return None


def native(name, kind, folder=None):
    """The file of an example in one format: from `folder`, or else from Git, or else from the artifact folder."""
    if folder:
        found = [folder / name / FILES[kind]]
    else:
        found, s = [ROOT / "circuits" / name / "native" / FILES[kind]], store()
        if s and (name, kind) in ELSEWHERE:
            found += sorted(s.glob(ELSEWHERE[name, kind]), reverse=True)
    return next((f for f in found if f.exists()), None)


def master(name):
    """The board of an example as the solvers get it, with everything from its circuit.toml, and its raw board file."""
    import main
    import settings_file
    folder = ROOT / "circuits" / name
    c = settings_file.load(folder / "circuit.toml", "circuit")
    with tempfile.TemporaryDirectory() as t:
        return main.read(folder / c["board"], Path(t), c.get("ports"), c.get("roughness"), c.get("box")), folder / c["board"]


def compare(d, copper, ports=None, vias=None, diel=None, limit=0.001, fixed=False):
    """(largest distance between the edges in um, differences). limit in mm. The other file may count from another corner, but not be turned or mirrored.
    fixed: it has the coordinates of the board."""
    from shapely.affinity import translate
    (x0, y0), (u0, v0) = d.copper.bounds[:2], copper.bounds[:2]
    dx, dy = (0, 0) if fixed else (x0 - u0, y0 - v0)
    moved = translate(copper, dx, dy)
    edge = d.copper.boundary.hausdorff_distance(moved.boundary)
    wrong = ["the edges differ by up to %.4g mm" % edge] if edge > limit else []
    if ports is not None:
        if len(ports) != len(d.ports):
            wrong.append("%d ports instead of %d" % (len(ports), len(d.ports)))
        for p, (x, y, w) in zip(d.ports, ports):
            if math.dist((p["x"], p["y"]), (x + dx, y + dy)) > limit or abs(p["w"] - w) > 2 * limit:
                wrong.append("port %s is at another place or edge" % p["name"])
    if vias is not None:
        mine = [(v["x"], v["y"]) for v in d.vias]
        if len(vias) != len(mine) or any(min(math.dist(m, (v[0] + dx, v[1] + dy)) for v in vias) > limit for m in mine):
            wrong.append("%d vias instead of %d, or at another place" % (len(vias), len(mine)))
    if diel is not None:
        mine = [(l["t"], l["er"], l["tand"]) for l in d.diel]
        if len(diel) != len(mine) or any(abs(a - b) > 1e-5 * max(1, abs(b)) for l, m in zip(diel, mine) for a, b in zip(l, m)):
            wrong.append("the dielectric is %s instead of %s" % (diel, mine))
    return 1000 * edge, wrong


def check(name, kind, file):
    """(text, True if it is the same circuit) for one native file."""
    d, board = master(name)
    if kind == "DXF":
        import read_dxf
        from shapely.geometry import box
        from shapely.ops import unary_union
        # KiCad draws the pads of the ports too: squares, as wide as the line and at most 0.5 mm. Half of each stands out over the end of the line
        pads = [box(p["x"] - h, p["y"] - h, p["x"] + h, p["y"] + h) for p in d.ports for h in [min(p["w"], 0.5) / 2]]
        d.copper = unary_union([d.copper, *pads])
        edge, wrong = compare(d, read_dxf.outlines(file)[0], fixed=True)
        return "copper to %.1f um; it holds no stackup, ports or vias" % edge, wrong
    if kind == "Sonnet":
        import read_sonnet
        m, text = read_sonnet.load(file), Path(file).read_text(encoding="utf-8")
        x, y = ([float(v) for v in re.search(r'<%s X="([\d.]+)" Y="([\d.]+)"' % tag, text).groups()] for tag in ("Size", "NumCells"))
        cell = math.hypot(x[0] / y[0], x[1] / y[1]) * {"UM": 1e-3, "MM": 1, "MIL": 0.0254, "IN": 25.4}[re.search("<Length>(.*?)</", text)[1]]
        edge, wrong = compare(d, m["copper"], m["ports"], m["vias"], m["diel"], cell)
        if d.box and (not m["box"] or abs(m["box"]["cover"] - d.box["cover"]) > 1e-6):
            wrong.append("the box is another one")
        return "copper to %.1f um (cell %.0f um), ports, %sstackup%s" % (edge, 1000 * cell / math.sqrt(2), "via, " if d.vias else "", ", box" if d.box else ""), wrong
    if kind == "circuitRF":
        import read_clay
        m = read_clay.load(next(f for f in Path(file).rglob("*.clay") if ".generated-cells" not in f.parts))
        edge, wrong = compare(d, m["copper"], m["ports"], m["vias"], m["diel"])
        return "copper to %.1f um, ports, %sstackup" % (edge, "via, " if d.vias else ""), wrong + m["warnings"]
    import main
    import read_genesys
    with tempfile.TemporaryDirectory() as t:
        text, edge, wrong = read_genesys.extract(file, Path(t) / "o", main.draw_board), None, []
        if name in DESIGN:                                                      # it has a layout: through the board, as a user gets it
            import settings_file
            folder = Path(t) / "o" / DESIGN[name]
            c = settings_file.load(folder / "circuit.toml", "circuit")
            g = main.read(folder / c["board"], Path(t) / "r", None, c.get("roughness"), c.get("box"))
            edge, wrong = compare(d, g.copper, [(p["x"], p["y"], p["w"]) for p in g.ports], [(v["x"], v["y"], v["drill"]) for v in g.vias],
                                  [(l["t"], l["er"], l["tand"]) for l in g.diel])
            place = lambda q: [w - b for w, b in zip(q.box["walls"], q.copper.bounds)] + [q.box["cover"]] if q.box else []
            if len(place(g)) != len(place(d)) or any(abs(a - b) > 1e-3 for a, b in zip(place(g), place(d))) or g.rough != d.rough:
                wrong.append("the box or the roughness is another one")
            text = re.search(r"^Design %s:.*?\n\n" % DESIGN[name], text, re.S | re.M)[0]
    wrong += [x.strip() for x in read_genesys.failures(text)]
    n = len(re.findall("schematic: .*, connected as in Genesys", text))
    return "%sschematic: connections in %d of 3 programs" % ("" if edge is None else "copper to %.1f um, ports, stackup, box; " % edge, n), wrong + ([] if n == 3 else ["not every program could check it"])


def report(folder=None):
    """[(example, format, text, differences or None)]. None: there is no file."""
    rows = []
    for name in EXAMPLES:
        for kind in FILES:
            f = native(name, kind, folder)
            if f is None:
                rows.append((name, kind, MISSING.get((name, kind), "not yet"), None))
                continue
            try:
                text, wrong = check(name, kind, f)
            except (SystemExit, Exception) as e:                                # one bad file must not hide the others
                text, wrong = "not read", ["%s: %s" % (type(e).__name__, e)]
            rows.append((name, kind, text, wrong))
    return rows


def table(rows):
    head = ["Example", *("%s, saved by %s" % (k, BY[k]) if BY[k] != k else k for k in FILES)]
    cell = lambda r: r[2] if r[3] is None else ("yes: " if not r[3] else "**NO**: ") + r[2]
    return "\n".join([START, "| %s |" % " | ".join(head), "|%s" % (" --- |" * len(head)),
                      *("| [`%s`](%s/README.md) | %s |" % (n, n, " | ".join(cell(r) for r in rows if r[0] == n)) for n in EXAMPLES), END])


def make(folder, headless=("DISPLAY", "WAYLAND_DISPLAY")):
    """Native files without a window, from the programs that are here. Genesys and circuitRF start from a Genesys workspace: see run()."""
    import main
    env = dict({k: v for k, v in os.environ.items() if k not in headless}, QT_QPA_PLATFORM="offscreen")
    call = lambda *c: subprocess.run([str(x) for x in c], env=env, capture_output=True, text=True, timeout=300)
    soncmd = shutil.which(os.environ.get("SONCMD", "soncmd"))
    for name in EXAMPLES:
        to = folder / name
        to.mkdir(parents=True, exist_ok=True)
        d, board = master(name)
        if shutil.which("kicad-cli"):
            call("kicad-cli", "pcb", "export", "dxf", board, "-l", "F.Cu", "--output-units", "mm", "--mode-single", "-o", to / "kicad.dxf")
        if soncmd:
            import write_sonnet
            lo, hi = main.circuit_band(name)
            with tempfile.TemporaryDirectory() as t:
                ours = Path(t) / "ours.sonx"
                ours.write_text(write_sonnet.text(d, (lo, hi), cells=CELLS.get(name, 8))[0], encoding="utf-8")
                call(soncmd, "-ReadWrite", ours, Path(t) / "saved.sonx")
                saved = Path(t) / "saved.sonx"
                if saved.exists():
                    (to / "sonnet.sonx").write_text(PRIVATE.sub(r"\1removed\2", saved.read_text(encoding="utf-8")), encoding="utf-8")
        wsg = to / "genesys.wsg"
        if wsg.exists() and (name, "circuitRF") not in MISSING and shutil.which("circuitrf"):
            with tempfile.TemporaryDirectory() as t:
                import read_genesys
                read_genesys.extract(wsg, Path(t) / "o", main.draw_board)
                cell = next((Path(t) / "o" / "circuitrf").glob("*/.ccell")).parent
                call("circuitrf", "new", "layout", cell, "--from-schematic")
                shutil.copytree(cell.parent, to / "circuitrf", dirs_exist_ok=True)
        print("%s: %s" % (name, ", ".join(sorted(f.name for f in to.iterdir()))), flush=True)


def origins():
    """The table of the formats and their origin files in circuits/README.md."""
    import truth
    page = ROOT / "circuits" / "README.md"
    t = page.read_text(encoding="utf-8")
    start, end = "<!-- made by: rfsolve examples --table (origins) -->", "<!-- end of origins -->"
    page.write_text(t[:t.index(start)] + "\n".join([start, truth.table(truth.circuits()), end]) + t[t.index(end) + len(end):], encoding="utf-8")


def true(a):
    """`rfsolve examples [NAME] --truth [--solve]`: is each board the same as its origin file and its schematic, and does a solver give the outside values?"""
    from concurrent.futures import ThreadPoolExecutor
    import truth
    every = truth.circuits()
    names = [a.folder] if a.folder else list(every)
    if set(names) - set(every):
        raise SystemExit("There is no circuit %s. Known: %s" % (names[0], ", ".join(every)))
    with ThreadPoolExecutor(8 if a.fleet else 1 if a.solve else 4) as pool:       # a solver takes all threads of this computer
        found = dict(zip(names, pool.map(lambda n: truth.check(n, every[n], a.solve, a.fleet), names)))
    for n, rows in found.items():
        for question, state, text, wrong in rows:
            print("%-20s %-10s %s: %s" % (n, question, state, text))
            for w in wrong:
                print(" " * 32 + w)
    states = [r[1] for rows in found.values() for r in rows]
    print("\n%d same, %d different, %d skipped because a program is missing, %d circuits without an origin file" % tuple(states.count(x) for x in ("same", "DIFFERENT", "skipped", "none")))
    if "DIFFERENT" in states:
        raise SystemExit("NOT THE SAME: " + ", ".join("%s (%s)" % (n, r[0]) for n, rows in found.items() for r in rows if r[1] == "DIFFERENT"))


def run(a):
    if a.truth or a.solve:
        return true(a)
    if a.table:
        origins()
    if a.make:
        make(Path(a.make).resolve())
    rows = report(Path(a.make or a.folder).resolve() if a.make or a.folder else None)
    for name, kind, text, wrong in rows:
        print("%-20s %-10s %s" % (name, kind, text if wrong is None else ("same: " if not wrong else "DIFFERENT: ") + text.replace("\\|", "|")))
        for w in wrong or []:
            print(" " * 32 + w)
    if a.table:
        page = ROOT / "circuits" / "README.md"
        t = page.read_text(encoding="utf-8")
        page.write_text(t[:t.index(START)] + table(rows) + t[t.index(END) + len(END):], encoding="utf-8")
        print("Written into %s" % page.relative_to(ROOT))
    bad = [r for r in rows if r[3]]
    if bad:
        raise SystemExit("NOT THE SAME: " + ", ".join("%s %s" % r[:2] for r in bad))
    if all(r[3] is None for r in rows):
        raise SystemExit("There is no native file to check, neither in circuits/ nor in the artifact folder.")
