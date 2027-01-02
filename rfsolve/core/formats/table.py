"""What each format can hold. The command line, the refusals and the list of `rfsolve formats` all come from here."""
import importlib
from dataclasses import dataclass
from pathlib import Path

from formats.records import LOST, NOTE, REFUSED, Layout, Message, Question, Refused, Schematic

# what a layout can have, and whether the circuit is another one without it
THINGS = {"stackup": False, "ports": False, "vias": True, "parts": True, "mask": True, "box": False, "roughness": False, "band": False}

CAN_GO = [k for k, other in THINGS.items() if other]        # what --allow leaves out
SHIFT = "by 1 to 2 % for coupled lines on 0.5 mm, by 4 to 5 % on 0.25 mm (0.02 mm of mask; docs/solver-notes.md)"


def solder_mask(layers):
    return " + ".join("%.4g mm of er %.4g" % (d.t, d.er) for d in layers)


@dataclass(frozen=True)
class Format:
    name: str
    files: str                 # what the files look like
    reads: bool
    writes: bool
    holds: frozenset           # of THINGS. Copper is always there
    needs: str = ""            # programs, beyond Python
    note: str = ""
    gives: tuple = ("layout",)      # what is in its files
    takes: str = "layout"           # what it is written from


holds = lambda text: frozenset(text.split())
FORMATS = {
    "kicad": Format("KiCad board", ".kicad_pcb, or a folder with circuit.toml", True, True, holds("stackup ports vias parts box roughness band"), "KiCad 10",
                    "box, roughness and band are in circuit.toml beside the board"),
    "dxf": Format("DXF", ".dxf", True, True, holds("ports vias"), "", "ports and vias on layers of their own, that only rfsolve understands; the stackup is typed when it is read"),
    "sonnet": Format("Sonnet", ".sonx", True, True, holds("stackup ports vias box roughness band"), "", "copper moves to the cells"),
    "circuitrf": Format("circuitRF layout", ".clay, or its cell folder", True, True, holds("stackup ports vias roughness"), "circuitRF, to read", "a cell folder can have a schematic too", ("layout", "schematic")),
    "hertzon": Format("Hertzon", ".hzn", False, True, holds("stackup ports box roughness band"), "Hertzon"),
    "emerge": Format("EMerge script", "_emerge.py", False, True, holds("stackup ports vias band"), "", "a commented Python script that draws, meshes and solves the board; to run it: pip install emerge"),
    "freecad": Format("FreeCAD model", ".FCStd", False, True, holds("stackup ports vias"), "FreeCAD 1.0 or later", "every line has a width and a length with a name, for `rfsolve sweep`, which also reads such models"),
    "genesys": Format("Genesys", ".wsg, .wsx", True, True, holds("stackup ports vias parts mask box roughness band"), "", "it writes schematics; Genesys makes the layout from them", ("layout", "schematic"), "schematic"),
    "qucs": Format("Qucs-S schematic", ".sch", True, True, holds("stackup ports vias roughness"), "Qucs-S, Qucs-RFlayout and KiCad, to make a layout of it", "", ("layout", "schematic"), "schematic"),
    "circuitrf-sch": Format("circuitRF schematic", ".csch", True, True, frozenset(), "", "steps and open ends of lines are not drawn there: circuitRF adds them itself", ("schematic",), "schematic"),
    "kicad-sch": Format("KiCad schematic", ".kicad_sch", False, True, frozenset(), "", "KiCad has no microstrip parts and does not calculate them: they come with a library", ("schematic",), "schematic"),
    "ltspice": Format("LTspice schematic", ".asc", True, True, frozenset(), "", "microstrip parts come with a library of subcircuits, with the speed and loss of the middle of the band", ("schematic",), "schematic"),
    "netlist": Format("neutral netlist", ".rfnet", True, True, frozenset(), "", "JSON, for programs that have no translator of their own: docs/translate.md", ("schematic",), "schematic"),
}


def module(key):
    return importlib.import_module("formats." + key)


def missing(key, read=False):
    """The program that is not on this computer, in words, or "". Schematics need none."""
    if FORMATS[key].takes == "schematic" and not read or key.endswith("-sch") or key in ("ltspice", "netlist"):
        return ""
    m = module(key)
    why = m.missing(read) if hasattr(m, "missing") else ""
    return why or (module("kicad").missing(True) if key == "qucs" else "")


def kind(path):
    """The format of a file or folder, or None. Old kinds that the reader refuses are here too, so that a folder full of files does not leave them out silently."""
    p = Path(path)
    if p.is_dir():
        return "kicad" if (p / "circuit.toml").exists() else "circuitrf" if list((p / "layout").glob("*.clay")) + list((p / "schematic").glob("*.csch")) else None
    return {".kicad_pcb": "kicad", ".dxf": "dxf", ".sonx": "sonnet", ".clay": "circuitrf", ".wsg": "genesys", ".wsx": "genesys", ".sch": "qucs",
            ".son": "sonnet", ".wsp": "genesys", ".csch": "circuitrf-sch", ".rfnet": "netlist", ".asc": "ltspice"}.get(p.suffix.lower())


def read(path, answers=None, want=("layout",)):
    """[(Layout or Schematic, [Message])]; for a design that cannot be read: [(its name, [Message])]. want: "layout", "schematic" or both."""
    key = kind(path)
    if not Path(path).exists():
        raise Refused("%s does not exist." % path)
    if not key:
        raise Refused("%s is no file that can be read. Known: %s" % (path, "; ".join("%s (%s)" % (f.name, f.files) for f in FORMATS.values() if f.reads)))
    propose = "schematic" in want and "layout" in FORMATS[key].gives                # a layout without a schematic: one can be recognized in its copper
    gives = [w for w in FORMATS[key].gives if w in want or w == "layout" and propose]
    if key == "circuitrf" and Path(path).is_file():
        gives = [w for w in gives if w == "layout"]
    elif key == "circuitrf":
        gives = [w for w in gives if list((Path(path) / w).iterdir() if (Path(path) / w).is_dir() else [])]
    if not gives:
        other = "schematic" if "layout" in want else "layout"
        return [(Path(path).stem, [Message("only-" + other, NOTE, "it is a %s, and none of the chosen formats takes one" % other)])]
    if "layout" not in want:
        gives.sort(reverse=True)                                                # the schematic first
    out = []
    for w in gives:
        if w == "layout" and w not in want and key in ("qucs", "circuitrf") and any(isinstance(o, Schematic) or m[0].level == REFUSED for o, m in out):
            continue                                                            # one design with its schematic: nothing to recognize, and the layout would need more programs
        try:
            out += _layouts(key, path, answers or {}) if w == "layout" else _drawings(key, path, answers or {})
        except Question:
            raise
        except SystemExit as e:
            if len(gives) == 1:
                raise
            out.append((Path(path).stem, [Message("not-read", REFUSED, "%s: %s" % (w, e))]))
    master = _master_sheet(key, path) if propose else None
    if master:                                                                  # the schematic that people edit beside the board is read, not guessed from its copper
        out = out + _drawings(master[0], master[1], answers or {})
    if propose:
        out = _proposed(out, "layout" in want, bool((answers or {}).get("joints")))
    there = {o.name for o, _ in out if not isinstance(o, str)}                  # nothing to say about the layout that a design lacks if its schematic comes
    told = set()
    return [(o, m) for o, m in out if not (isinstance(o, str) and m[0].level == NOTE and (o in there or o in told or told.add(o)))]


def _proposed(found, both, joints=False):
    """The same list, with a schematic for each layout that has none. both: whether the layouts are wanted too; then a layout that gives no schematic only says why."""
    from formats import recognized
    drawn = {o if isinstance(o, str) else o.name for o, m in found if isinstance(o, Schematic) or isinstance(o, str) and m[0].level == REFUSED}      # one that is there and cannot be read is not replaced by a guess
    out = []
    for o, m in found:
        if not isinstance(o, Layout) or o.name in drawn:
            out += [(o, m)] if both or not isinstance(o, Layout) else []
            continue
        try:
            sheet, said = recognized.recognize(o, joints)
        except Refused as e:
            out.append((o, m + [Message("no-schematic", NOTE, str(e))]) if both else (o.name, [Message("no-schematic", REFUSED, str(e))]))
        else:
            out += ([(o, m)] if both else []) + [(sheet, said if both else m + said)]
    return out


def _drawings(key, path, answers):
    from formats import drawings
    out = []
    for s, m in drawings.read(key, Path(path)):
        if isinstance(s, Schematic) and answers.get("band"):
            s.band, m = answers["band"], [x for x in m if x.code != "no-band"]
        out.append((s, m))
    return out


def _master_sheet(key, path):
    """The schematic beside a KiCad board, with the name of the board: the master of the schematic in a circuit folder. A Qucs-S .sch or a circuitRF .csch.
    Returns (format, file), or None if there is none."""
    if key != "kicad":
        return None
    p = Path(path)
    if p.is_dir():
        import settings_file
        entry = settings_file.load(p / "circuit.toml", "circuit", tell=lambda *_: None)
        if entry.get("schematic"):                                              # named by the circuit: the master, whatever its name
            sheet = p / entry["schematic"]
            return (("circuitrf-sch" if sheet.suffix == ".csch" else "qucs"), sheet) if sheet.is_file() else None
        board = entry.get("board")
        if not board:
            return None
        p = p / board
    for suffix, fmt in ((".csch", "circuitrf-sch"), (".sch", "qucs")):
        sheet = p.with_suffix(suffix)
        if sheet.is_file():
            return fmt, sheet
    return None


def _layouts(key, path, answers):
    if missing(key, True):
        raise Refused("%s cannot be read here: %s." % (FORMATS[key].name, missing(key, True)))
    found = module(key).read(path, answers, module("kicad")) if key == "qucs" else module(key).read(path, answers)
    out = []
    for l, m in found:
        if isinstance(l, Layout):
            l.band = answers.get("band") or l.band
            out.append((l, m))
        else:
            out.append((l, [m if isinstance(m, Message) else Message("not-read", REFUSED, str(m))]))
    return out


def has(layout):
    """Which of THINGS a layout has."""
    s = layout.signals
    there = dict(stackup=True, ports=layout.ports, vias=layout.vias, parts=layout.parts, mask=layout.mask, box=layout.box, roughness=any(l.rough for l in s), band=layout.band)
    return [k for k in THINGS if there[k]]


def losses(layout, key, allow=()):
    """Messages about what the format cannot hold, before anything is written. Refuses if the circuit would be another one, unless it is allowed by name."""
    out = []
    for k in has(layout):
        if k in FORMATS[key].holds:
            continue
        names = ", ".join(p.name for p in layout.parts) if k == "parts" else "%d" % len(layout.vias) if k == "vias" else solder_mask(layout.mask) if k == "mask" else ""
        what = "%s%s: %s cannot hold %s" % (k, " (%s)" % names if names else "", FORMATS[key].name, "them" if THINGS[k] and k != "mask" else "it")
        if (key, k) == ("sonnet", "parts"):
            what = what.replace("Sonnet cannot hold them", "they do not go over in a conversion. `rfsolve to-sonnet` on a KiCad board takes them along")
        if THINGS[k] and k not in allow:
            raise Refused(("%s. Without it this is another circuit. --allow %s leaves it out." if k == "mask" else "%s. Without them it is another circuit. --allow %s leaves them out.") % (what, k))
        if k == "mask":
            what += ". With it the circuit is lower in frequency: %s" % SHIFT
        if (key, k) != ("dxf", "stackup"):                      # the DXF writer tells that itself, with the numbers
            out.append(Message("no-" + k, NOTE if k == "band" else LOST, what))
    return out


def write(layout, key, folder, allow=()):
    """(files, messages). The folder must exist."""
    f = FORMATS.get(key)
    if not f or not f.writes:
        raise Refused("%s cannot be written. Possible: %s" % (f.name if f else key, ", ".join(k for k, f in FORMATS.items() if f.writes)))
    if missing(key):
        raise Refused("%s cannot be written here: %s." % (f.name, missing(key)))
    if isinstance(layout, Schematic):
        from formats import drawings
        return drawings.write(layout, key, folder, allow)
    messages = losses(layout, key, allow)
    keep = {k: [] for k in CAN_GO if k in allow and k not in f.holds}
    if keep:
        import dataclasses
        layout = dataclasses.replace(layout, **keep)
    files, more = module(key).write(layout, folder)
    return files, messages + more


def _lines(rows):
    wide = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    return ["  ".join(c.ljust(w) for c, w in zip(r, wide)).rstrip() for r in rows]


def text():
    yes = lambda b: "yes" if b else "-"
    lines = ["Layouts", ""] + _lines([("format", "files", "read", "write", *THINGS)] + [
        (k, f.files, yes(f.reads and "layout" in f.gives), yes(f.writes and f.takes == "layout"), *(yes(t in f.holds) for t in THINGS)) for k, f in FORMATS.items() if f.holds])
    lines += ["", "All hold the copper of one signal layer over a ground plane. A layout with vias, parts or a solder mask is refused by a format that cannot hold them; the rest is left out with a message."]
    lines += ["", "Schematics", ""] + _lines([("format", "files", "read", "write")] + [
        (k, f.files, yes(f.reads and "schematic" in f.gives), yes(f.writes and f.takes == "schematic")) for k, f in FORMATS.items() if "schematic" in (*f.gives, f.takes)])
    lines += ["", "All hold microstrip parts, R, L, C, vias and ports, with names and formulas. A schematic with other parts is refused, unless --allow parts leaves them out. --allow placeholders draws a box for each that Genesys has: with its pins, nets and values, but not to be simulated.", ""]
    gone = [(k, w) for k, f in FORMATS.items() for w in [f.reads and missing(k, True) or f.writes and missing(k)] if w]
    lines += ["NOT on this computer: %s" % "; ".join("%s (%s)" % g for g in gone), ""] if gone else []
    return "\n".join(lines + _lines([(k, "; ".join(x for x in ("needs " + f.needs if f.needs else "", f.note) if x)) for k, f in FORMATS.items() if f.needs or f.note]))
