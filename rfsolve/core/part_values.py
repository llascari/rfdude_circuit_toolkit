"""Parts after the field solver: the copper is solved once with a port across each part, and the parts are joined to it with circuit theory.

So another value costs no new field solution. `put` changes values in a prepared board, `join` adds the parts, and `kept` and `keep` hold the copper beside the result (copper.sNp, copper.json).
"""
import hashlib
import json
import re

import numpy as np

UNITS = {"ohm": "R", "h": "L", "f": "C"}
NAMES = {"R": "ohm", "L": "H", "C": "F"}
PREFIX = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "": 1.0, "k": 1e3, "M": 1e6, "G": 1e9}
MOST = {"L": 1e-3, "C": 1e-3}                               # H, F: more than that on a microwave board is a forgotten unit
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


def words(e):
    """The value of a part for people: 4.7 pF."""
    if e.get("open"):
        return "open"
    if not e.get("type") or e.get("value") is None:
        return "no value, open"
    if e["type"] == "R" and not e["value"]:
        return "short"
    scale = next((k for k in ("G", "M", "k", "", "m", "u", "n", "p", "f") if e["value"] >= PREFIX[k] * 0.9999999), "f")
    return "%.4g %s%s" % (e["value"] / PREFIX[scale], scale, NAMES[e["type"]])


def put(model, given):
    """Other values in a prepared board. given: ['C1=4.7pF', 'R3=open']. An open part goes to a list of its own, so that no solver sees it; mom25d still has a port there."""
    every = {e["ref"]: e for e in [*model.get("lumped_elements", []), *model.get("open_parts", [])]}
    for text in given:
        ref, eq, new = (x.strip() for x in text.partition("="))
        if not eq or not new:
            raise SystemExit("--part %s: write it as NAME=VALUE, for example C1=4.7pF, R3=open or L2=short" % text)
        if ref not in every:
            raise SystemExit("--part %s: the board has no such part with two pads. It has: %s" % (text, ", ".join(sorted(every)) or "none"))
        if re.search(r"\.s\d+p$", new, re.I):
            raise SystemExit("--part %s: files with S-parameters are planned, and not possible yet (docs/parts.md)" % text)
        e = every[ref]
        if "drawn" not in e:
            e["drawn"] = words(e)
        e.pop("open", None)
        if new.lower() == "open":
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


def reflection(e, freqs):
    """Of a part at a port of 50 ohm, at each frequency, linear. With the inductance and loss of its package, the numbers that openEMS and EMerge get from RFsim."""
    import solverenv
    c, w = {} if e.get("open") else solverenv.components(e, True), 2j * np.pi * np.asarray(freqs, float)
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
