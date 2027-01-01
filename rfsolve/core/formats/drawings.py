"""Schematics of Genesys, Qucs-S, circuitRF, KiCad and LTspice, and neutral netlists, for the format table: read one, write one, read the written one again and compare."""
import math
import re

import circuitrf_drawing
import devices
import genesys_drawing
import kicad_drawing
import ltspice_drawing
import netlist
import qucs_drawing
import write_circuitrf
import write_genesys
import write_kicad
import write_ltspice
import write_qucs
from formats.records import APPROXIMATED, EXACT, LOST, NOTE, REFUSED, Element, Message, Refused
from schematic import EARTH, IDEAL, PREFIX, same_nets, told, with_names, with_common_edges, with_placeholders, without_boxes

READS = {"qucs": qucs_drawing, "circuitrf-sch": circuitrf_drawing, "circuitrf": circuitrf_drawing, "kicad-sch": kicad_drawing, "ltspice": ltspice_drawing, "netlist": netlist}
PROGRAM = {"qucs": (write_qucs, "Qucs-S"), "circuitrf-sch": (write_circuitrf, "circuitRF"), "kicad-sch": (write_kicad, "KiCad"), "ltspice": (write_ltspice, "LTspice"), "genesys": (write_genesys, "Genesys"), "netlist": (netlist, "the neutral netlist")}
GONE = "not complete without it"                                            # what every note says about a part that is missing
BAND = (0.1, 10.0)                                                          # GHz, when nobody says one


def again(key, file):
    """The schematic in a file that was written."""
    if key != "genesys":
        return READS[key].read(file)
    (_, back), = genesys_drawing.load(file)
    if isinstance(back, str):
        raise Refused("the written workspace could not be read again: %s" % (back or "it has no schematic"))
    return back


def nets(key, back):
    return (genesys_drawing if key == "genesys" else READS[key]).expected(back)


def messages(notes):
    return [Message("part-left-out", LOST, n) if GONE in n else Message("one-dielectric", APPROXIMATED, n) if "in their place" in n else
            Message("part-is-ideal", APPROXIMATED, n) if ": ideal, " in n or ", the part here has none" in n else Message("taper-as-lines", APPROXIMATED, n) if "Qucs-S has no taper" in n else Message("schematic", NOTE, n) for n in notes]


def files(path):
    """The schematics of circuitRF in a cell folder, or the file itself."""
    return sorted((path / "schematic").glob("*.csch")) if path.is_dir() else [path]


def box(key, file):
    """Is this file only a placeholder, which another schematic uses?"""
    return key == "qucs" and qucs_drawing.placeholder(file) or key.startswith("circuitrf") and circuitrf_drawing.placeholder(file.parent.parent)


def read(key, path):
    """[(Schematic, [Message])]; for a design that has none: [(its name, [Message])]."""
    if key == "genesys":
        found = genesys_drawing.load(path)
    else:
        found = [(f.stem, "" if box(key, f) else without_boxes(READS[key].read(f))) for f in files(path)]
    out = []
    for name, s in found:
        if isinstance(s, str):
            out.append((name, [Message("no-schematic", REFUSED if s else NOTE, s or ("a placeholder of another schematic" if name.startswith(PREFIX) else "it has no schematic"))]))
            continue
        ports = sorted(p.num for p in s.parts if isinstance(p, Element) and p.kind == "PORT")
        if not ports or ports != list(range(1, len(ports) + 1)):
            out.append((name, [Message("ports", REFUSED, "the ports must be numbered 1, 2, 3 without gaps, not %s" % (", ".join(map(str, ports)) or "missing"))]))
            continue
        more = []
        if not s.band:
            s.band = BAND
            more.append(Message("no-band", NOTE, "it does not say its band. The new one has %g to %g GHz; --band changes it" % BAND))
        out.append((s, messages(s.notes) + more))
    return out


def wanted(sch, key, allow=()):
    """What is to be written: with a placeholder for each part that is not known, if that is allowed and the format has them."""
    sch = with_placeholders(sch) if key != "genesys" and "placeholders" in allow and sch.unknown else sch
    return with_common_edges(sch) if key == "qucs" else sch


def taper_steps(allow):
    """How many lines a taper becomes in Qucs-S: --allow taper-steps=N, from 2 to 20. Three if it is not given."""
    for x in allow:
        if x.startswith("taper-steps="):
            n = int(x.split("=", 1)[1])
            if not 2 <= n <= 20:
                raise SystemExit("--allow taper-steps=N: N is from 2 to 20.")
            return n
    return 3


def write(sch, key, folder, allow=()):
    """(files, messages, {part: its nets in the new program}). The folder must exist."""
    module, name = PROGRAM[key]
    before = sch.notes
    sch = wanted(sch, key, allow)
    boxes = ["%s (%s)" % (p.name, p.model[0]) for p in sch.parts if isinstance(p, Element) and p.kind == "BOX"]
    active = ["%s (%s)" % (p.name, p.model[0] if p.model else p.kind) for p in sch.parts if isinstance(p, Element) and (p.kind in devices.USUAL or p.kind == "CPL")]
    if key == "genesys" and active:
        raise Refused("parts (%s%s): rfsolve cannot write them for Genesys yet." % (", ".join(active[:6]), " and %d more" % (len(active) - 6) if len(active) > 6 else ""))
    if not any(isinstance(p, Element) and p.kind not in ("PORT", "GND") for p in sch.parts):
        raise Refused("nothing is left to write: it has no part that can be translated.")
    safe = re.sub(r"[^\w.-]", "_", sch.name)

    def right(file, expect):
        """Is the written drawing joined as the source?"""
        back = again(key, file)
        return not same_nets(expect, nets(key, back), "", EARTH) and not (key == "genesys" and genesys_drawing.drawn_apart(back))

    def drawn(s):
        if key == "circuitrf-sch":
            return module.write(s, folder, safe)
        file = folder / (safe + {"qucs": ".sch", "kicad-sch": ".kicad_sch", "ltspice": ".asc", "genesys": ".wsg", "netlist": ".rfnet"}[key])
        if key == "genesys":                                                # its symbols are larger than some of the source: as large a drawing as they need
            for scale in (1, 2, 3, 4):
                notes, expect = module.write(s, file, scale)
                if right(file, expect):
                    break
            return file, notes, expect
        return (file, *(module.write(s, file, taper_steps(allow)) if key == "qucs" else module.write(s, file)))
    placed = all(q for p in sch.parts if isinstance(p, Element) for q in p.pins)      # nothing told the pins of a placeholder if not
    file, notes, expect = drawn(sch if placed else with_names(sch))
    if not placed:
        notes = notes + ["laid out anew, with named nets in place of wires: the source does not tell where the pins of some placeholders are"]
    elif not right(file, expect):
        file, notes, expect = drawn(with_names(sch))
        notes = notes + ["laid out anew, with named nets in place of wires: its wires do not join what its nets join, or the pins of some symbols are at other places than here"]
    gone = [n for n in notes if GONE in n]
    if gone and "parts" not in allow:
        for them, why in (([n for n in gone if n in sch.notes], "rfsolve does not know them, or not their values"), ([n for n in gone if n not in sch.notes], name + " cannot hold them")):
            names = [n.split(":")[0] for n in them]
            if names:
                raise Refused("parts (%s%s): %s. Without them it is another circuit. --allow parts leaves them out%s." % (
                    ", ".join(names[:6]), " and %d more" % (len(names) - 6) if len(names) > 6 else "", why, (", --allow placeholders draws a box for each" if key != "genesys" and sch.unknown else "") + (", --allow joints takes each edge as one point, a rough guess" if any("one edge where" in n for n in them) else "")))
    more = [Message("placeholder", APPROXIMATED, "%d placeholders, with pins and nets but without a model: %s" % (len(boxes), ", ".join(boxes)))] if boxes else []
    return [file], more + messages([n for n in notes if n not in before]) + [m for m in messages(gone) if m.text in sch.notes], expect


def compare(key, sch, file, expect):
    """(Schematic in the file, [wrong], [same], [names of the parts that differ], what was not checked). The nets come from the drawing, and once more from the program itself."""
    back = again(key, file)
    module, program = PROGRAM[key]
    wrong, same = list(dict.fromkeys(same_nets(expect, nets(key, back), "the written file", EARTH))), []
    bad = [m[1] for m in (re.match(r"(\w+) is ", w) for w in wrong) if m]
    other = kicad_drawing.references(file) if key == "kicad-sch" else {}
    have = {p.num if p.kind == "PORT" else re.sub(r"\W", "_", p.name): p for p in back.parts}
    count = 0
    close = lambda a, b: math.isclose(a, b, rel_tol=2e-5, abs_tol=2e-6)
    for p in sch.parts:
        if not isinstance(p, Element) or p.kind in ("GND", "MEN") or key == "circuitrf-sch" and p.kind == "MST" or key == "qucs" and p.kind == "MTAPER":
            continue
        q = have.pop(p.num if p.kind == "PORT" else re.sub(r"\W", "_", other.get(p.name, p.name)), None)
        count += 1
        if not q or q.kind != p.kind and not (key in ("qucs", "ltspice") and {p.kind, q.kind} <= {"TLE", "TLP"}):
            why = "is missing"
        elif p.kind == "BOX":
            why = "" if p.model == q.model else "has another model, other values or other names of pins"
        elif p.kind in devices.USUAL:
            holds = {"qucs": lambda: devices.QUCS[p.kind][3].split(), "circuitrf-sch": lambda: devices.CIRCUITRF[p.kind][3], "ltspice": lambda: [k for k in p.device if k != "Temp"], "netlist": lambda: list(p.device), "kicad-sch": lambda: [k for k in p.device if k not in ("Temp", *devices.KICAD_LACKS.get(p.kind, ()))]}[key]()
            why = next(("has %s = %.6g instead of %.6g" % (k, q.device[k][1], v) for k, (_, v) in p.device.items() if k in holds and not math.isclose(v, q.device[k][1], rel_tol=2e-5)), "")
        elif p.kind in IDEAL:                                               # Qucs-S and LTspice have only the length in air: what counts is the delay
            why = next(("has %s of %.6g %s instead of %.6g" % (k, b, u, a) for (k, u, a), (_, _, b) in zip(told(p.line), told(q.line)) if not math.isclose(a, b, rel_tol=2e-5)), "")
        elif p.kind in "RLC" and not math.isclose(p.value[1], q.value[1], rel_tol=2e-5):
            why = "has %.6g instead of %.6g" % (q.value[1], p.value[1])
        elif p.kind == "PORT" and not math.isclose(p.ohm, q.ohm, rel_tol=2e-5):
            why = "has %.6g ohm instead of %.6g" % (q.ohm, p.ohm)
        elif p.kind == "MBN" and p.square != q.square:
            why = "has the other kind of corner"
        else:
            why = next(("has %s %.6g mm instead of %.6g" % (k, q.sizes[k][3], s[3]) for k, s in p.sizes.items() if s[3] is not None and not close(s[3], q.sizes[k][3])), "")
        if why:
            wrong.append("%s %s" % (p.name, why))
            bad.append(p.name)
    more = [p.name for p in have.values() if p.kind not in ("GND", "MEN", "MST") and not re.search(r"_\d$", p.name)]
    wrong += ["%s: too many" % ", ".join(more)] if more else []
    same += ["%d parts with their values" % count, "connections"]
    if sch.board and back.board and any(p.sizes for p in back.parts):
        flat = lambda b: [v for u in b.under for v in u] + [b.copper, b.rough]
        a, b = flat(sch.board), flat(back.board)
        if len(a) == len(b):
            if all(close(x, y) for x, y in zip(a, b)):
                same.append("stackup")
            else:
                wrong.append("stackup: %s instead of %s" % (" ".join("%.6g" % v for v in b), " ".join("%.6g" % v for v in a)))
    if key == "genesys":
        wrong += [w for w in genesys_drawing.drawn_apart(back) if w not in wrong]
        return back, wrong, same + ["wires"], bad, "Genesys itself was not asked: it works only with its window"
    if key == "netlist":
        return back, wrong, same, bad, ""
    asked = module.compare(file, expect)
    if asked is None:
        return back, wrong, same, bad, "%s is not here, so its own netlist was not compared" % program
    wrong += [w for w in dict.fromkeys(asked) if w not in wrong]
    return back, wrong, same + ["the netlist of %s itself" % program], bad, ""


def result(same):
    return Message("read-back", EXACT, "read again from the file: " + ", ".join(same))
