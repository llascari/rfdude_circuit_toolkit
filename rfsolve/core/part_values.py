"""Parts after the field solver: the copper is solved once with a port across each part, and the parts are joined to it with circuit theory.

So another value costs no new field solution. A part is R, L or C with its package, or what an S-parameter file says (docs/parts.md). `put` changes parts in a prepared board, `join` adds the parts, and `kept` and `keep` hold the copper beside the result (copper.sNp, copper.json).
"""
import hashlib
import json
import math
import os
import re
from pathlib import Path

import numpy as np

from formulas import scaled

UNITS = {"ohm": "R", "h": "L", "f": "C"}
NAMES = {"R": "ohm", "L": "H", "C": "F"}
PREFIX = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "": 1.0, "k": 1e3, "M": 1e6, "G": 1e9}
MOST = {"L": 1e-3, "C": 1e-3}                               # H, F: more than that on a microwave board is a forgotten unit
E24 = (1, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2, 2.2, 2.4, 2.7, 3, 3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1)
FILE = re.compile(r"\.s\d+p$", re.I)
LOSS = {"L": 0.1, "C": 0.03}                                # ohm: what RFsim gives a part of this kind (board_reader._ESR_OHM), for a part that becomes another kind


def value(text, kind):
    """'4.7pF', '4.7 p', '4k7', '4.7e-12' -> (kind, value in ohm, H or F). kind: what the part is, if the text has no unit."""
    t = text.strip().replace("µ", "u").replace("μ", "u").replace("Ω", "ohm").replace("Ω", "ohm")
    m = re.fullmatch(r"(\d+\.?\d*(?:[eE][-+]?\d+)?|\.\d+(?:[eE][-+]?\d+)?)\s*([fpnumkMG]?)\s*(ohms?|Ohms?|OHMS?|[HF])?", t) or re.fullmatch(r"(\d+)([pnumkMG])(\d+)()", t)
    if not m:
        raise SystemExit("%s is no value of a part. Examples: 4.7pF, 8.2nH, 50ohm, 4k7, open, short" % text)
    if m.re.groups == 4:
        number, prefix, unit = float(m[1] + "." + m[3]), m[2], None
    else:
        number, prefix, unit = float(m[1]), m[2], m[3]
    kind = UNITS[unit.lower().rstrip("s")] if unit else kind
    if not kind:
        raise SystemExit("%s: say the unit, for example 4.7pF, 8.2nH or 50ohm" % text)
    v = number * PREFIX[prefix]
    if v > MOST.get(kind, 1e12) or kind != "R" and not v:
        raise SystemExit("%s is %g %s. Say the unit: %s" % (text, v, NAMES[kind], {"L": "8.2nH", "C": "4.7pF"}.get(kind, "50ohm")))
    return kind, v


def touchstone(path, ref):
    """What a file says about a part with two pads: dict(name, ghz, g) with g = [real, imaginary] of its reflection at 50 ohm, and words about it. It goes into the prepared board, which then needs the file no more.

    .s1p: the part is the load of one port. .s2p: it lies in series between two lines. Its impedance from one pad to the other is B of the chain matrix, Z = Z0 ((1 + S11)(1 + S22) - S12 S21) / (2 S21) ([Poz] in docs/literature.md),
    which a capacitance from a pad to ground does not change. That way to ground is left out."""
    import skrf
    path = Path(path)
    if not path.is_file():
        raise SystemExit("%s: there is no file %s" % (ref, path))
    if re.search(r"\.s[3-9]p$|\.s\d\d+p$", path.name, re.I):
        raise SystemExit("%s: %s has more than two ports. A part here has two pads" % (ref, path.name))
    try:
        n = skrf.Network(str(path))
        f, s = n.f, n.s
        if f.size and not np.allclose(n.z0, 50):
            n.renormalize(50)
            s = n.s
    except Exception as x:                                   # skrf fails in many ways on a broken file
        raise SystemExit("%s: %s cannot be read as S-parameters (%s)" % (ref, path.name, x))
    use = f > 0                                              # at direct current a capacitor lets nothing through, and it is not needed
    f, s = f[use], s[use]
    if len(f) < 2 or not np.isfinite(s).all():
        raise SystemExit("%s: %s needs S-parameters at two frequencies or more" % (ref, path.name))
    notes = []
    if s.shape[1] == 1:
        g = s[:, 0, 0]
    else:
        s11, s12, s21, s22 = s[:, 0, 0], s[:, 0, 1], s[:, 1, 0], s[:, 1, 1]
        if np.median(np.abs(s21 - s12)) > 0.05:
            raise SystemExit("%s: in %s S21 and S12 differ. That is no part with two pads, but something as an amplifier, which needs more ports" % (ref, path.name))
        b, two = (1 + s11) * (1 + s22) - s12 * s21, 2 * s21  # Z / 50 = b / two
        c = np.abs(((1 - s11) * (1 - s22) - s12 * s21) / np.where(two == 0, 1e-300, two))         # 50 ohm times C of the chain matrix: all of a part that lies across the line to ground, where B is nothing
        if np.median(c) > 0.05 and np.median(c) > 10 * np.median(np.abs(b / np.where(two == 0, 1e-300, two))):
            raise SystemExit("%s: %s was measured with the part from the line to ground (shunt). Take the file of the maker for the part in series" % (ref, path.name))
        g = (b - two) / (b + two)
        y = ((1 - s11) * (1 + s22) + s12 * s21 - two, (1 + s11) * (1 - s22) + s12 * s21 - two)                 # D and A, less 1, times 2 S21: at the first and at the second pad
        b_ = np.where(np.abs(b) < 1e-12, np.nan, b)
        ground = [float(np.nanmedian((x / b_ / 50).imag / (2 * np.pi * f)) * 1e12) if np.isfinite(x / b_).any() else 0.0 for x in y]
        notes.append("in series between its pads; its way to ground is left out (about %.2g and %.2g pF)" % tuple(max(0.0, x) for x in ground))
    if np.abs(g).max() > 1.01:
        notes.append("**gives out more power than it takes** at some frequencies (reflection %.3f, linear, 1 is all): noise or an error of the file" % np.abs(g).max())
    return dict(name=path.name, ghz=[float(x) / 1e9 for x in f], g=[[float(x) for x in g.real], [float(x) for x in g.imag]], ports=int(s.shape[1]), notes=notes)


def of_folder(settings, folder):
    """[parts] of a circuit.toml, as `--part` has them. A file is beside it."""
    return ["%s=%s" % (n, Path(folder) / v if FILE.search(v) else v) for n, v in settings.get("parts", {}).items()]


def from_fields(model, folder):
    """Read the files that the parts of a KiCad board name in their field. A name without a folder is beside the board."""
    for e in model.get("lumped_elements", []):
        if e.get("field"):
            e["file"] = touchstone(Path(folder) / os.path.expanduser(e["field"].replace("${KIPRJMOD}", str(folder))), e["ref"])


def covers(model, freqs):
    """Stops if a file does not have all frequencies: values outside would be a guess."""
    lo, hi = min(freqs) / 1e9, max(freqs) / 1e9
    for e in every(model):
        x = not e.get("open") and e.get("file")
        if x and (lo < x["ghz"][0] * (1 - 1e-6) or hi > x["ghz"][-1] * (1 + 1e-6)):
            raise SystemExit("%s: %s goes from %.4g to %.4g GHz, and the board is solved from %.4g to %.4g GHz. Nothing is guessed outside the file: take another --band, or a value with --part %s=..." % (
                e["ref"], x["name"], x["ghz"][0], x["ghz"][-1], lo, hi, e["ref"]))


def with_files(model):
    return [e for e in every(model) if e.get("file") and not e.get("open")]


def words(e):
    """The value of a part for people: 4.7 pF."""
    if e.get("open"):
        return "open"
    if e.get("file"):
        return e["file"]["name"]
    if not e.get("type") or e.get("value") is None:
        return "no value, open"
    if e["type"] == "R" and not e["value"]:
        return "short"
    return scaled(e["value"], NAMES[e["type"]], 4)


def as_typed(v, kind):
    """4.7pF, or with an exponent if that would lose a digit."""
    t = scaled(v, NAMES[kind], 12).replace(" ", "") if v else "0ohm"
    return t if abs(value(t, kind)[1] - v) <= 1e-12 * v else "%r%s" % (v, NAMES[kind])


def exact(e):
    """Its value as `--part` takes it, with every digit."""
    return "open" if e.get("open") else as_typed(e["value"], e["type"])


def put(model, given):
    """Other values in a prepared board. given: ['C1=4.7pF', 'R3=open', 'L1=maker_file.s2p'] with files as seen from the working folder. An open part goes to a list of its own, so that no solver sees it; mom25d still has a port there."""
    every = {e["ref"]: e for e in [*model.get("lumped_elements", []), *model.get("open_parts", [])]}
    for text in given:
        ref, eq, new = (x.strip() for x in text.partition("="))
        if not eq or not new:
            raise SystemExit("--part %s: write it as NAME=VALUE, for example C1=4.7pF, R3=open, L2=short or C1=maker_file.s2p" % text)
        if ref not in every:
            raise SystemExit("--part %s: the board has no such part with two pads. It has: %s" % (text, ", ".join(sorted(every)) or "none"))
        e = every[ref]
        file = touchstone(os.path.expanduser(new), ref) if FILE.search(new) else None
        if "drawn" not in e:
            e["drawn"] = words(e)
        for k in ("open", "file", "field"):
            e.pop(k, None)
        if file:
            e["file"] = file
        elif new.lower() == "open":
            e["open"] = True
        elif new.lower() == "short":
            e.update(type="R", value=0.0, esr=0.0)
        else:
            try:
                kind, v = value(new, e.get("type"))
            except SystemExit as x:
                raise SystemExit("--part %s: %s" % (text, x))
            if kind != e.get("type"):
                e["esr"] = LOSS.get(kind, 0.0)
            e.update(type=kind, value=v)
    model["lumped_elements"] = [e for e in every.values() if not e.get("open")]
    model["open_parts"] = [e for e in every.values() if e.get("open")]


def every(model):
    """All parts in an order that does not change: KiCad gives them in another one each time."""
    return sorted([*model.get("lumped_elements", []), *model.get("open_parts", [])], key=lambda e: (e["ref"], *e["pads"][0]))


def on_board(file):
    """Does a KiCad board have R, L or C? A quick look: to read it properly takes seconds."""
    return bool(re.search(r'"Reference"\s+"[RLC]\d', Path(file).read_text(encoding="utf-8", errors="replace")))


def copper_of(model):
    """What is left of a prepared board without the values of its parts: two boards with the same text share their copper."""
    return json.dumps(dict(model, open_parts=[], lumped_elements=[{k: e[k] for k in ("ref", "ny", "pads", "start", "stop") if k in e} for e in every(model)]), sort_keys=True)


def with_copper(model, folders):
    """Those of these folders that keep the copper of this board."""
    text = copper_of(model)
    for f in folders:
        try:
            if (f / "copper.json").exists() and copper_of(json.loads((f / "board.json").read_text(encoding="utf-8"))) == text:
                yield f
        except (OSError, ValueError):                        # it is being written
            continue


def next_value(text, kind, up):
    """The next larger or smaller value that is sold (E24 series, 24 in a decade), as text. None if the text is no value."""
    try:
        kind, v = value(text, kind)
    except SystemExit:
        return None
    if not v:
        return None
    p = math.floor(math.log10(v))
    there = [float("%ge%d" % (x, q)) for q in (p - 1, p, p + 1) for x in E24]
    return scaled(next(x for x in there if x > v * 1.000001) if up else next(x for x in reversed(there) if x < v * 0.999999), NAMES[kind], 6).replace(" ", "")


def again(model, folder):
    """(Hz, S of the board) from the copper that is kept in this folder, and the parts of this model. None if there is no copper. That it is the copper of this board, the caller knows."""
    import skrf
    try:
        about = json.loads((folder / "copper.json").read_text(encoding="utf-8"))
        n = skrf.Network(str(folder / about["file"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None
    parts = every(model)
    if about["ports"][len(about["ports"]) - len(parts):] != [e["ref"] for e in parts]:
        return None
    covers(model, n.f)
    return n.f, join(n.s, [reflection(e, n.f) for e in parts])


def reflection(e, freqs):
    """Of a part at a port of 50 ohm, at each frequency, linear. With the inductance and loss of its package, the numbers that openEMS and EMerge get from RFsim."""
    if e.get("file") and not e.get("open"):                  # it has the inductance and the loss of the part in it
        from scipy.interpolate import PchipInterpolator
        x = e["file"]
        at = np.clip(np.asarray(freqs, float) / 1e9, x["ghz"][0], x["ghz"][-1])        # `covers` has looked already
        re_, im = (PchipInterpolator(x["ghz"], y)(at) for y in x["g"])
        return re_ + 1j * im
    w, c = 2j * np.pi * np.asarray(freqs, float), {}
    if not e.get("open"):
        import solverenv                                     # of RFsim, not in the small installation
        c = solverenv.components(e, True)
    if not c:                                                # no value: open, as in the other solvers
        return np.ones(len(w), complex)
    z = c.get("R", 0.0) + w * c.get("L", 0.0) + (1 / (w * c["C"]) if "C" in c else 0.0)
    return (z - 50) / (z + 50)


def join(s, gammas):
    """S of the outer ports, when the last ports of s see these reflections. s: (frequencies, n + m, n + m), 50 ohm. gammas: m of them, each over the frequencies."""
    if not len(gammas):
        return s
    n, g = s.shape[1] - len(gammas), np.transpose(gammas)[:, None, :]
    back = np.eye(len(gammas)) - s[:, n:, n:] * g
    return s[:, :n, :n] + s[:, :n, n:] * g @ np.linalg.solve(back, s[:, n:, :n])


def key(d, freqs, quality, version, method):
    """What the copper depends on, as a hash: all that the solver gets, but no value of a part."""
    import shapely
    shape = shapely.to_wkt(shapely.normalize(d.copper), rounding_precision=6)
    m, where = d.model, [[e["ref"], e["ny"], e["pads"], e["start"][:2], e["stop"][:2]] for e in every(d.model)]
    if m.get("etch") or m.get("mesh_of"):                                   # the grid comes from the board before etching
        shape += json.dumps(m["polygons"], sort_keys=True)
    what = [shape, [[p[k] for k in ("name", "x", "y", "d", "w")] for p in d.ports], [[v[k] for k in ("x", "y", "drill", "diameter")] for v in d.vias], d.diel, d.h, d.cu_t, d.rough, d.box,
            m.get("etch"), m.get("mesh_of"), where, [float(f) for f in freqs], quality, version, method]
    return hashlib.sha256(json.dumps(what, sort_keys=True, default=float).encode()).hexdigest()


def kept(folder, key_):
    """(S of the copper with its ports across the parts, what the solver said), if the same copper was solved into this folder before; else None."""
    import skrf
    try:
        about = json.loads((folder / "copper.json").read_text(encoding="utf-8"))
        if about["key"] != key_:
            return None
        return skrf.Network(str(folder / about["file"])).s, about["info"]
    except (OSError, ValueError, KeyError, TypeError):                       # none, or not written to its end
        return None


def drop(folder):
    """The copper of an earlier board."""
    for f in [folder / "copper.json", *folder.glob("copper.s*p")]:
        f.unlink(missing_ok=True)


def keep(folder, key_, freqs, s, info, names):
    """copper.json last: without it a file that was not written to its end counts for nothing."""
    import skrf
    drop(folder)
    n = skrf.Network(f=freqs, s=s, z0=50, f_unit="hz", name="copper")
    n.port_names = names
    n.comments = "The copper alone. Ports: " + ", ".join("%d = %s" % (i + 1, x) for i, x in enumerate(names))
    n.write_touchstone("copper", dir=str(folder))
    (folder / "copper.json").write_text(json.dumps(dict(key=key_, file="copper.s%dp" % len(names), ports=names, info=info)), encoding="utf-8")
