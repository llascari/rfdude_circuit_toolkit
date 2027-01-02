"""The settings files: circuit.toml, study.toml, sweep.toml and the job files of `convert`. One place for their format line, their versions and the entries they can have.

A file begins with format = "rfsolve study 1". Without that line it is version 1, so files that people type need not have it. The rules: docs/releases.md.
`python3 settings_file.py study` prints the JSON Schema that is in docs/schemas/."""
import copy
import difflib
import json
import re
import sys
import tomllib
from pathlib import Path

import update

VERSIONS = {"circuit": 1, "study": 1, "sweep": 1, "convert": 1}                # it goes up only when an old entry gets another meaning; then `load` brings old files up
NEEDS = frozenset()                                                         # words of `needs` that this program knows

_text, _number, _yes = {"type": "string"}, {"type": "number"}, {"type": "boolean"}
_texts = {"type": "array", "items": _text}
_one_or_more = {"type": ["string", "array"], "items": _text}


def _table(need=(), **entries):
    return {"type": "object", "properties": entries, "additionalProperties": False, **({"required": list(need)} if need else {})}


def _named(**entries):
    """A table whose entries have names of the user, each a table or its first value alone."""
    return {"type": "object", "additionalProperties": {"type": ["object", "string", "number"], "properties": entries, "additionalProperties": False}}


_study = dict(solver=_text, quality=_text, band=dict(_text, description="START:STOP, GHz"), points={"type": "integer", "minimum": 2}, box=_yes, corners=_yes, mesh_check=_yes,
              levels={"type": "array", "items": {"type": "number", "exclusiveMinimum": 0}, "description": "dB below the best"}, paths=_texts, random={"type": "integer", "minimum": 0},
              distribution={"enum": ["normal", "uniform"]}, seed={"type": "integer"}, close_gaps=dict(_number, description="mm"), allow_gaps=_yes)
_limits = {"type": "array", "items": _table(("path", "from", "to"), path=_text, **{"from": dict(_number, description="GHz"), "to": dict(_number, description="GHz"), "above": dict(_number, description="dB"),
                                                                                   "below": dict(_number, description="dB")})}
ENTRIES = {
    "circuit": _table(("board",), title=_text, board=dict(_text, description="the board file, beside this file"), schematic=dict(_text, description="the schematic that is the master of the schematic formats, beside this file: a Qucs-S .sch or a circuitRF .csch"),
                      report_schematic=dict(_one_or_more, description="the schematic to draw in the report of a run, beside this file, or a list, if it is not the master: .sch, .csch or .kicad_sch"), band=dict(_text, description="START:STOP, GHz"), measured=_text, ports=dict(_text, description="names of the ports in the board, P1,P2,..."), source=_text,
                      parts=dict(type="object", additionalProperties=_text, description="other values for R, L and C than the board has: C1 = \"4.7pF\", or open, short, or an S-parameter file beside this file"),
                      licence=_text, roughness=dict(_number, description="um"),
                      box=_table(("walls", "cover"), walls={"type": "array", "items": _number, "minItems": 4, "maxItems": 4, "description": "x0, y0, x1, y1 on the board, mm"},
                                 cover=dict(_number, description="air above the board, mm"), reference=_text),
                      truth=_table(("origin", "saved_by"), origin=dict(_one_or_more, description="the file that the board was made from, beside this file, or a list: its layout and its schematic"),
                                   saved_by=dict(_text, description="the program or people that made that file, not rfsolve"), ports=dict(_text, description="names of the ports in a KiCad origin file, if other than in the board"), layer=dict(_text, description="of a GDSII file, for example 10/0"),
                                   left_out={"type": "integer", "minimum": 0, "description": "pieces of copper of that file that the board leaves out on purpose"},
                                   limit=dict(_number, description="how far the edges may differ, mm (default 0.001)"), solver=dict(_text, description="for the values (default mom25d)"), box=_yes,
                                   curve=dict(_text, description="Touchstone file, or .spice file with nets IN and OUT, of somebody else for the schematic with ideal R, L and C; circuit theory must give the same"),
                                   nets=dict(_texts, description="for the curve: the nets of the ports in the schematic"),
                                   point={"type": "array", "description": "values that somebody else measured, published, calculated or designed for", "items": _table(
                                       ("path", "level", "ghz", "within", "kind"), path=dict(_text, description="for example S21"), level={"type": ["number", "string"], "description": "dB, or lowest"},
                                       ghz=_number, within=dict(_number, description="percent"), kind={"enum": ["measured", "published", "theory", "design"]})})),
    "study": _table(study=_table(**_study), tolerance=_named(plus_minus={"type": ["string", "number"]}, on=_yes), limits=_limits),
    "sweep": _table(study=_table(grid=_yes, goal=dict(_one_or_more, description="a band edge and where it shall be: S21 -3 dB falling = 5.6 GHz. Several with ; between them, or a list"), **_study), board=_table(part=dict(_text, description="label of the copper in a FreeCAD model, usually Copper"), er=_number, tand=_number, height=dict(_number, description="mm"),
                                                                    copper=dict(_number, description="mm"), ports=dict(_texts, description="X,Y in mm, for a FreeCAD model without points P1, P2 ...")),
                    sweep=_named(values={"type": ["string", "number"]}, on=_yes), limits=_limits),
    "convert": _table(("inputs",), inputs=_texts, convert=_table(to=_one_or_more, out=_text, allow=_one_or_more, minutes=_number),
                      answer={"type": "array", "items": _table(files=_one_or_more, er={"type": ["string", "number"]}, height={"type": ["string", "number"]}, tand={"type": ["string", "number"]},
                                                               copper={"type": ["string", "number"]}, unit=_text, layer=_one_or_more, port=_one_or_more, band=_text)}),
}


def head(kind):
    """The first lines of a file that the program writes."""
    return ['format = "rfsolve %s %d"' % (kind, VERSIONS[kind]), 'made_by = "rfsolve %s"' % update.NOW]


def unknown(t, known, where=""):
    """[(table, key, name for people, the known keys)] of all entries that the format does not have."""
    out = []
    for k, v in t.items():
        entry = known.get("properties", {}).get(k)
        if entry is None and known.get("additionalProperties") is False:
            out.append((t, k, where + k, sorted(known["properties"])))
            continue
        entry = entry if entry is not None else known.get("additionalProperties") or {}
        for x in [v] if isinstance(v, dict) else [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []:
            out += unknown(x, entry.get("items", entry) if isinstance(v, list) else entry, where + k + ".")
    return out


def load(path, kind, tell=print):
    """The entries of a settings file, without its format line. SystemExit says why it cannot be used, and `tell` gets what was left out."""
    path = Path(path)
    try:
        t = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise SystemExit("%s is not readable: %s" % (path, e))
    form, by, needs = t.pop("format", "rfsolve %s 1" % kind), t.pop("made_by", ""), t.pop("needs", [])
    m = re.fullmatch(r"rfsolve (\w+) ([1-9]\d*)", str(form))
    if not m or m[1] not in VERSIONS:
        raise SystemExit('%s: format = "%s" is not known. Here it is "rfsolve %s %d", or leave the line out.' % (path, form, kind, VERSIONS[kind]))
    if m[1] != kind:
        raise SystemExit("%s holds the settings of %s, not of %s." % (path, m[1], kind))
    who = " (%s)" % by if by else ""
    if int(m[2]) > VERSIONS[kind]:
        raise SystemExit("%s: it has version %s of the format%s. This rfsolve reads up to version %d. A newer one can read it: rfsolve update." % (path, m[2], who, VERSIONS[kind]))
    if not isinstance(needs, list) or not all(isinstance(n, str) for n in needs):
        raise SystemExit("%s: needs must be a list of words." % path)
    if set(needs) - NEEDS:
        raise SystemExit("%s: it needs %s%s, which this rfsolve does not know. A newer one may: rfsolve update" % (path, ", ".join(sorted(set(needs) - NEEDS)), who))
    was = re.fullmatch(r"rfsolve (.+)", str(by))
    newer = bool(was and (update.numbers(was[1]) or ()) > (update.numbers(update.NOW) or ()))
    # people type these files: a wrong word must be found. A circuit.toml describes a design, so it may say more than the program knows
    found = unknown(t, ENTRIES[kind])
    wrong = [f for f in found if not newer and (kind != "circuit" or difflib.get_close_matches(f[1], f[3], 1, 0.8))]
    if wrong:
        raise SystemExit("%s: unknown: %s. Known: %s" % (path, ", ".join(sorted(f[2] for f in wrong)), ", ".join(wrong[0][3])))
    for table, k, name, _ in found:
        del table[k]
        tell("NOTE: %s: %s is not known here and was not used%s" % (path.name, name, ". The file is from a newer rfsolve" + who if newer else ""))
    return t


def schema(kind):
    s = copy.deepcopy(ENTRIES[kind])
    first = {"format": {"const": "rfsolve %s %d" % (kind, VERSIONS[kind])}, "made_by": _text, "needs": dict(_texts, description="what a reader must know to use this file; it refuses the file if it does not")}
    s["properties"] = {**first, **s["properties"]}
    if kind == "circuit":
        del s["additionalProperties"]
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", "title": "Settings of rfsolve: %s, version %d" % (kind, VERSIONS[kind]), "description": "See docs/releases.md.", **s}


if __name__ == "__main__":
    print(json.dumps(schema(sys.argv[1]), indent=1, ensure_ascii=False))
