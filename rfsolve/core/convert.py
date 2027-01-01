"""`rfsolve convert`: many design files to several formats, with a report and pictures. The translation itself is in formats/.

Each input runs in its own process (`work`), so that a bad one never stops the rest. The folder .rfsolve in the output folder remembers what was made from what: the
same command again goes on where it stopped, and a file that somebody changed since is kept.
"""
import collections
import csv
import dataclasses
import glob
import hashlib
import itertools
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)] if str(HERE) not in sys.path else []
import settings_file  # noqa: E402
import system  # noqa: E402
from formats import table  # noqa: E402
from formats.records import APPROXIMATED, EXACT, LOST, NOTE, Message, Question, Schematic  # noqa: E402

MEMORY = ".rfsolve"
UNITS = {"m": 1000.0, "mm": 1.0, "um": 1e-3, "µm": 1e-3, "in": 25.4, "mil": 0.0254}
ANSWERS = ("er", "height", "tand", "copper", "unit", "layer", "port", "band")
DXF_ONLY = ("er", "height", "tand", "copper", "unit", "layer", "port")
MADE = ("ok", "losses")                      # the file is there and new
FINE = (*MADE, "skipped")                    # nothing for a person to do
WORST = ("wrong", "failed", "refused", "question", "kept", "losses", "ok", "skipped")


# ---- the job

def length(value, name, plain=None):
    """mm. plain: factor for a number without a unit, or None if it must have one."""
    m = re.fullmatch(r"\s*([-+]?[\d.]+(?:[eE][-+]?\d+)?)\s*(m|mm|um|µm|in|mil)?\s*", str(value))
    if not m or not (m[2] or plain):
        raise SystemExit('%s = %s: a length needs its unit, for example "0.254 mm", "10 mil" or "0.000254 m".' % (name, value))
    return float(m[1]) * (UNITS[m[2]] if m[2] else plain)


def answers(given, where, plain=None):
    """Checked answers as the formats want them: lengths in mm, band in GHz."""
    out = {k: v for k, v in given.items() if v not in (None, [], "")}
    if set(out) - set(ANSWERS):
        raise SystemExit("%s: unknown answer %s. Known: %s" % (where, ", ".join(sorted(set(out) - set(ANSWERS))), ", ".join(ANSWERS)))
    for k in ("height", "copper"):
        if k in out:
            out[k] = length(out[k], k, plain)
    for k in ("er", "tand"):
        if k in out:
            try:
                out[k] = float(out[k])
            except (TypeError, ValueError):
                raise SystemExit("%s: %s = %s is no number." % (where, k, out[k]))
    if out.get("er", 1) < 1 or out.get("height", 1) <= 0 or out.get("tand", 0) < 0 or out.get("copper", 1) <= 0:
        raise SystemExit("%s: er is 1 or more, height and copper are above 0, tand is 0 or more." % where)
    if out.get("unit", "mm") not in ("mm", "m", "um", "in", "mil"):
        raise SystemExit("%s: unit is mm, m, um, in or mil." % where)
    for k in ("layer", "port"):
        if isinstance(out.get(k), str):
            out[k] = [out[k]]
    for p in out.get("port", []):
        if not re.fullmatch(r"\s*[-+\d.eE]+\s*,\s*[-+\d.eE]+\s*", str(p)):
            raise SystemExit('%s: port = ["11.5,3.75", "16.7,0.25"], in mm of the drawing, not %s' % (where, p))
    if "band" in out:
        try:
            a, b = (float(x) for x in str(out["band"]).split(":"))
        except ValueError:
            a = b = 0
        if not 0 < a < b:
            raise SystemExit('%s: band is START:STOP in GHz, for example "0.1:5", not %s' % (where, out["band"]))
        out["band"] = [a, b]
    return out


def _skip(folder, out):
    return folder.name.startswith(".") or folder.name.endswith(("_results", "-backups")) or folder.resolve() == out or (folder / MEMORY).is_dir()


def search(folder, out):
    """All files and circuit folders in a folder that can be read."""
    if table.kind(folder):
        return [folder]
    found = []
    for p in sorted(folder.iterdir()):
        if p.is_dir() and not p.is_symlink():
            found += [] if _skip(p, out) else search(p, out)
        elif p.is_file() and table.kind(p):
            found.append(p)
    return found


def inputs(names, base, out):
    """[(path, label)]. The label is the folder of the results inside the output folder, and does not change when other inputs are added."""
    found = {}
    for name in names:
        p = Path(base, name)
        if p.exists():
            if p.is_dir() and not table.kind(p):
                hits = [(q, q.relative_to(p)) for q in search(p, out)]
            else:
                hits = [(p, Path(p.resolve().name))]
        else:
            root = Path(base, *itertools.takewhile(lambda x: not glob.has_magic(x), Path(name).parts)) if glob.has_magic(str(name)) else None
            hits = [(Path(q), Path(q).relative_to(root)) for q in sorted(glob.glob(str(Path(base, name)), recursive=True)) if table.kind(q)] if root else []
        if not hits:
            raise SystemExit("%s: %s" % (name, "nothing in it that can be read. See: rfsolve formats" if p.exists() else "does not exist, or no such file can be read."))
        for q, label in hits:
            found.setdefault(q.resolve(), label)
    # shortest name first; those that clash get their ending, then their folder
    plain = lambda q, l: l.with_name(l.stem if q.is_file() else l.name)
    ending = lambda q, l: l.with_name(l.stem + "_" + q.suffix[1:].lower() if q.is_file() else l.name + "_folder")
    ways = [plain, ending, lambda q, l: Path(q.parent.name) / ending(q, l), lambda q, l: Path(q.parent.parent.name, q.parent.name) / ending(q, l)]
    level = dict.fromkeys(found, 0)
    while True:
        names = {q: ways[level[q]](q, l) for q, l in found.items()}
        count = collections.Counter(str(n).lower() for n in names.values())       # on Windows and in Dropbox A and a are one folder
        clash = [q for q, n in names.items() if count[str(n).lower()] > 1 or level[q] == 0 and len(n.parts) > 1 and n.name in table.FORMATS]
        if not clash:
            return [(q, n.as_posix()) for q, n in names.items()]
        for q in clash:
            level[q] += 1
            if level[q] == len(ways):
                raise SystemExit("Two inputs have the same name: %s. Convert them with different --out folders." % q)


def load(path):
    """A job file as a dict: inputs, to, out, allow, minutes, answer (a list)."""
    j = settings_file.load(path, "convert")
    c = j.pop("convert", {})
    if not isinstance(j.get("inputs"), list):
        raise SystemExit("%s: inputs are missing. A job file has inputs = [...], [convert] with %s, and [[answer]] with files and %s." % (
            path, ", ".join(settings_file.ENTRIES["convert"]["properties"]["convert"]["properties"]), ", ".join(ANSWERS)))
    return dict(j, **c)


def save(path, job, base, replace=False, first=None):
    """Write a job file. Paths in it count from its own folder."""
    path = Path(path).resolve()
    if path.suffix != ".toml":
        raise SystemExit("A job file ends in .toml.")
    if path.exists() and not replace:
        raise SystemExit("%s exists. Choose another name, or change it in an editor." % path)
    here = lambda n: Path(system.relative(Path(base, n).resolve() if not glob.has_magic(str(n)) else os.path.abspath(Path(base).resolve() / n), path.parent)).as_posix()
    v = lambda x: json.dumps(x, ensure_ascii=False)
    text = [first or "# rfsolve convert %s" % path.name, *settings_file.head("convert"), "", "inputs = %s" % v([here(n) for n in job["inputs"]]), "", "[convert]", "to  = %s" % v(job["to"]), "out = %s" % v(here(job["out"]))]
    text += ["allow = %s" % v(job["allow"])] if job["allow"] else []
    text += ["minutes = %g" % job["minutes"]] if job.get("minutes", 5) != 5 else []
    for a in job["answer"]:
        text += ["", "[[answer]]"] + (["files  = %s" % v([here(n) for n in a["files"]])] if "files" in a else ["# for all files. files = \"dxf/*.dxf\" picks some"])
        text += ["%-6s = %s" % (k, v("%.9g mm" % length(x, k, 1.0) if k in ("height", "copper") else x)) for k, x in a.items() if k != "files" and x not in (None, [], "")]
    path.write_text("\n".join(text) + "\n", encoding="utf-8")


def settled(job, base, out, last=None):
    """[(path, label, answers, those that were given for this file by name)] of all inputs of a job."""
    found, hits, rules = inputs(job["inputs"], base, out), collections.defaultdict(dict), []
    for i, x in enumerate(job["answer"], 1):
        x = dict(x)
        files, where = x.pop("files", None), "answer %d of the job file" % i
        given, match = answers(x, where), None
        if files is not None:
            files = [files] if isinstance(files, str) else files
            match = {Path(p).resolve() for f in files for p in ([str(Path(base, f))] if Path(base, f).exists() else glob.glob(str(Path(base, f)), recursive=True))}
            if not match & {p for p, _ in found}:
                raise SystemExit("%s: files = %s fits none of the inputs." % (where, ", ".join(files)))
        rules.append((match, given))
    all_of_them = []
    for path, label in found:
        own = {}
        for match, x in rules:
            if match is None or path in match:
                hits[path].update(x)
                own.update(x if match is not None else {})
        hits[path].update(last or {})
        all_of_them.append((path, label, hits[path], own))
    return all_of_them


# ---- what was made from what

def digest(path):
    """Of a file, or of all files in a folder with their names."""
    path, h = Path(path), hashlib.sha256()
    for f in sorted(p for p in path.rglob("*") if p.is_file() and not any(x.startswith(".") or x.endswith("_results") for x in p.relative_to(path).parts)) if path.is_dir() else [path]:
        h.update(str(f.relative_to(path) if path.is_dir() else f.name).encode() + b"\0" + f.read_bytes())
    if table.kind(path) in ("circuitrf", "circuitrf-sch"):       # its stackup is in a file further up
        for up in list(path.resolve().parents)[:4]:
            for f in sorted(up.glob("*.ctech")):
                h.update(f.read_bytes())
    return h.hexdigest()


def program():
    return hashlib.sha256(b"".join(f.read_bytes() for f in sorted(HERE.rglob("*.py")))).hexdigest()


def _record(out, label):
    return out / MEMORY / label / "record.json"


def remembered(out, label):
    try:
        return json.loads(_record(out, label).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _remember(out, label, record):
    f = _record(out, label)
    f.parent.mkdir(parents=True, exist_ok=True)
    t = f.with_suffix(".new")
    t.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
    t.replace(f)


def touched(folder, files):
    """What became of files that we wrote: "" as we wrote them, "gone" or "changed"."""
    now = [digest(folder / n) if (folder / n).is_file() else None for n in files]
    return "gone" if not files or all(n is None for n in now) else "" if now == list(files.values()) else "changed"


def _begun(spec, dest):
    """Where it stands what is about to be written to a folder. The record follows only after the check: stopped before that, the next run would take the files for somebody else's."""
    return _record(Path(spec["out"]), spec["label"]).with_name("begun-%s.json" % hashlib.sha256(str(dest).encode()).hexdigest()[:12])


def _ours(note, dest):
    """Are all files there as we were about to write them?"""
    try:
        files = json.loads(note.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return all(files.get(str(f.relative_to(dest))) == digest(f) for f in dest.rglob("*") if f.is_file())


def _place(source, dest, files, near):
    """Each file whole or not at all. near: a folder of ours on the same disk."""
    for n in files:
        (dest / n).parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="write-", dir=near) as t:
            shutil.copy2(source / n, Path(t) / "file").replace(dest / n)


# ---- one input, in its own process

def _state(messages):
    return "losses" if any(m.level in (LOST, APPROXIMATED) for m in messages) else "ok"


def _read_layout(layout, key, spec, file, messages):
    """(Layout in the file, Difference) of a file that was written."""
    import readback
    left = {k: [] for k in table.CAN_GO if k in spec["allow"] and k not in table.FORMATS[key].holds}
    want = dataclasses.replace(layout, **left)
    module = table.module(key)
    if hasattr(module, "with_pads"):
        want = dataclasses.replace(want, signals=[dataclasses.replace(want.top, copper=module.with_pads(want))])
    found = readback.read(key, file, want)
    d = readback.compare(want, found, table.FORMATS[key].holds, sum(m.size for m in messages))
    messages.append(Message("read-back", EXACT, "read again from the file: " + ", ".join(d.same)))
    return found, d


def _read_sheet(sch, key, spec, file, messages):
    """The same for a schematic. What to expect comes from writing it once more, to nowhere: it takes no time."""
    import readback
    from formats import drawings
    with tempfile.TemporaryDirectory(prefix="rfsolve-convert-") as t:
        _, _, expect = drawings.write(sch, key, Path(t), spec["allow"])
    found, wrong, same, bad, unseen = drawings.compare(key, drawings.wanted(sch, key, spec["allow"]), file, expect)
    messages.append(Message("read-back", EXACT, "read again from the file: " + ", ".join(same)))
    if unseen:
        messages.append(Message("not-asked", NOTE, unseen))
    return found, readback.Difference(marks=bad, wrong=wrong, same=same)


def _target(layout, key, spec, folder, old):
    """Write one format, unless it is there already. Returns (its entry in the record, Layout or Schematic from the file or None, Difference or None)."""
    sheet = isinstance(layout, Schematic)
    again = _read_sheet if sheet else _read_layout
    dest, was = folder / key, (old or {}).get("files") or {}
    now = touched(dest, was) if was else "foreign" if dest.is_dir() and any(dest.iterdir()) else "gone"
    note = _begun(spec, dest)
    if now in ("changed", "foreign") and _ours(note, dest):                 # stopped after writing and before the check
        now = "gone"
    entry = dict(state="ok", text="", needs=[], files=was, main=(old or {}).get("main"), key=spec["key"], messages=(old or {}).get("messages", []))
    if now in ("changed", "foreign") and not spec["force"]:
        same = now == "changed" and old["key"] == spec["key"]
        entry.update(state="kept", key=old["key"] if old else None, uptodate=same, text="changed by hand since it was written, and kept" + (
            "" if same else ". The input or the answers are different now: --force writes it again") if now == "changed" else "there are files that this command did not make. --force writes over them")
        if was and entry["main"]:
            try:
                return entry, again(layout, key, spec, dest / entry["main"], [])[0], None
            except SystemExit:
                pass
        return entry, None, None
    if now or old["key"] != spec["key"] or old["state"] not in MADE:
        with tempfile.TemporaryDirectory(prefix="rfsolve-convert-") as t:        # nothing half finished is left behind
            files, messages = table.write(layout, key, Path(t), spec["allow"])[:2]
            entry["files"] = {str(f.relative_to(t)): digest(f) for f in sorted(Path(t).rglob("*")) if f.is_file()}
            entry["main"] = str(files[0].relative_to(t))
            note.parent.mkdir(parents=True, exist_ok=True)
            note.write_text(json.dumps(entry["files"]), encoding="utf-8")
            _place(Path(t), dest, entry["files"], note.parent)
    else:
        messages = [Message(**m) for m in entry["messages"] if m["code"] not in ("read-back", "not-checked", "not-asked")]
    found = d = None
    try:
        found, d = again(layout, key, spec, dest / entry["main"], messages)
    except SystemExit as e:
        messages.append(Message("not-checked", NOTE, "the file could not be read again to check it: %s" % e))
    entry.update(state="wrong" if d and d.wrong else _state(messages), messages=[vars(m) for m in messages],
                 text="the written file is not the same: " + "; ".join(d.wrong) if d and d.wrong else "")
    return entry, found, d


def _guard(call, log):
    """(result, None) or (None, entry with state, text, needs). No Python error reaches the user."""
    try:
        return call(), None
    except Question as e:
        return None, dict(state="question", text=str(e), needs=e.needs, layout=e.layout)
    except SystemExit as e:
        return None, dict(state="refused", text=str(e), needs=[])
    except Exception as e:
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "a", encoding="utf-8") as f:
            f.write(traceback.format_exc() + "\n")
        return None, dict(state="failed", text="error in the program (%s). Details: %s" % (type(e).__name__, log), needs=[])


def work(spec):
    """Translate one input. Writes the record after every format, so that a time limit loses only the one that was in work."""
    import picture
    from formats import drawings
    out, label = Path(spec["out"]), spec["label"]
    log, before = _record(out, label).with_name("error.txt"), {(d["name"], d.get("what")): d for d in remembered(out, label).get("designs", [])}
    log.unlink(missing_ok=True)
    record = dict(input=spec["input"], kind=table.kind(spec["input"]), key=spec["key"], designs=[], done=False)
    given = dict(spec["answers"], band=tuple(spec["answers"]["band"])) if spec["answers"].get("band") else spec["answers"]
    given = dict(given, joints=True) if "joints" in spec["allow"] else given
    want = {table.FORMATS[k].takes for k in spec["to"]}
    found, bad = _guard(lambda: table.read(spec["input"], given, want), log)
    known = None
    if bad:
        known = bad.pop("layout", None)
        name = Path(spec["input"]).stem
        found = []
        record["designs"].append(dict(name=name, folder=label, messages=[], targets={}, **bad))
    many, used = record["kind"] == "genesys", collections.Counter()
    for l, messages in found:
        name = l if isinstance(l, str) else l.name
        what = "" if isinstance(l, str) else "schematic" if isinstance(l, Schematic) else "layout"
        used[name, what] += 1
        name += "_%d" % used[name, what] if used[name, what] > 1 else ""
        keys = [k for k in spec["to"] if table.FORMATS[k].takes == what]
        if what == "schematic" and keys:                                    # a part that gets a box everywhere is not left out
            drawn = set.intersection(*(set(l.notes) - set(drawings.wanted(l, k, spec["allow"]).notes) for k in keys))
            messages = [m for m in messages if m.text not in drawn]
        d = dict(name=name, what=what, folder=os.path.join(label, name) if many else label, state="ok", text="", needs=[], messages=[vars(m) for m in messages], targets={})
        record["designs"].append(d)
        if isinstance(l, str):
            d.update(state="skipped" if messages[0].level == NOTE else "refused", text=messages[0].text, messages=[])
            continue
        if spec["unused"]:
            d["messages"].append(vars(Message("answer-not-used", NOTE, "%s not used: the file says it itself" % ", ".join(spec["unused"]))))
        folder, panels = out / d["folder"], []
        for key in (k for k in spec["to"] if table.FORMATS[k].takes == what):
            made, bad = _guard(lambda: _target(l, key, spec, folder, before.get((name, what), {}).get("targets", {}).get(key)), log)
            entry, back, diff = made or (dict(bad, files={}, main=None, key=spec["key"], messages=[]), None, None)
            entry.pop("layout", None)
            d["targets"][key] = entry
            unseen = next((m["text"] for m in entry["messages"] if m["code"] == "not-checked"), "")
            panels.append((key, entry["state"], entry["text"] or unseen, back, diff))
            _remember(out, label, record)
            if entry["state"] != "kept":
                _begun(spec, folder / key).unlink(missing_ok=True)
        d["state"] = min([_state(messages)] + [t["state"] for t in d["targets"].values()], key=WORST.index)
        _pictures(picture, l, panels, d, out, label, log)
    if known:
        d = record["designs"][0]
        _pictures(picture, known, [], d, out, label, log)
    record["done"] = True
    _remember(out, label, record)


def _pictures(picture, l, panels, d, out, label, log):
    sheet = isinstance(l, Schematic)                              # a design can have both
    big = out / d["folder"] / ("schematic.png" if sheet else "picture.png")
    small = _record(out, label).with_name(re.sub(r"[^\w.-]", "_", d["name"]) + ("_schematic" if sheet else "") + ".png")

    def draw():
        big.parent.mkdir(parents=True, exist_ok=True)
        small.parent.mkdir(parents=True, exist_ok=True)
        d["scale"] = picture.design(d["folder"] + ("" if panels else ": " + d["text"]), l, panels, big)
        picture.small(l, panels, small)
        d["picture"], d["small"] = str(big.relative_to(out)), str(small.relative_to(out))
    _, bad = _guard(draw, log)
    if bad:
        d["messages"].append(vars(Message("no-picture", NOTE, "no picture: " + bad["text"])))


# ---- all inputs

def finished(record, spec, out):
    """Nothing to do for this input: all formats were made from the same input, answers and program, and are still there."""
    if not record.get("done") or record.get("key") != spec["key"] or spec["force"]:
        return False
    for d in record["designs"]:
        if d["state"] == "skipped":
            continue
        if any(d.get(k) and not (out / d[k]).exists() for k in ("picture", "small")) or not d["targets"]:
            return False
        for key in (k for k in spec["to"] if table.FORMATS[k].takes == d.get("what", "layout")):
            t = d["targets"].get(key)
            if not t or t["state"] not in MADE or t["key"] != spec["key"] or touched(out / d["folder"] / key, t["files"]):
                return False
    return True


def run(specs, out, minutes, jobs, tell):
    """Every input in its own process. Calls tell(spec, record, whether it was there already) as each one ends."""
    running, stop, lock = {}, threading.Event(), threading.Lock()

    def one(spec):
        record = remembered(out, spec["label"])
        if finished(record, spec, out):
            return record, True
        env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", QT_QPA_PLATFORM="offscreen", MPLBACKEND="agg")
        for k in ("DISPLAY", "WAYLAND_DISPLAY"):
            env.pop(k, None)
        with lock:
            if stop.is_set():
                return None, False
            p = subprocess.Popen([sys.executable, str(HERE / "convert.py")], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, env=env,
                                 start_new_session=True)
            running[p.pid] = p
        why = ""
        try:
            _, err = p.communicate(json.dumps(spec), timeout=60 * minutes)
            if p.returncode and not stop.is_set():
                why = "the program ended with status %d. %s" % (p.returncode, (err.strip().splitlines() or [""])[-1])
        except subprocess.TimeoutExpired:
            system.end(p)
            p.communicate()
            why = "stopped after %g minutes. --minutes gives it more time" % minutes
        finally:
            running.pop(p.pid, None)
        if stop.is_set():
            return None, False
        record = remembered(out, spec["label"])
        if why:
            if record.get("key") != spec["key"] or record.get("done"):
                record = dict(input=spec["input"], kind=table.kind(spec["input"]), key=spec["key"], designs=[])
            record["designs"] = record["designs"] or [dict(name=Path(spec["input"]).stem, folder=spec["label"], state="failed", text=why, needs=[], messages=[], targets={})]
            last = record["designs"][-1]
            last["state"] = "failed"
            for key in spec["to"]:
                if last["targets"] and key not in last["targets"]:
                    last["targets"][key] = dict(state="failed", text=why, needs=[], files={}, main=None, key=spec["key"], messages=[])
            record["done"] = False
            _remember(out, spec["label"], record)
        return record, False

    done = {}
    with ThreadPoolExecutor(jobs) as pool:
        waiting = {pool.submit(one, s): s for s in specs}
        try:
            for f in as_completed(waiting):
                record, before = f.result()
                done[waiting[f]["label"]] = record
                tell(waiting[f], record, before)
        except BaseException:
            with lock:
                stop.set()
            for f in waiting:
                f.cancel()
            for p in list(running.values()):
                system.end(p)
            raise
    return [(s, done[s["label"]]) for s in specs]


# ---- the report

def lines(done, to):
    """One dict for each design and format."""
    out = []
    for spec, record in done:
        for d in record["designs"]:
            base = dict(input=spec["input"], label=spec["label"], design=d["name"], folder=d["folder"], picture=d.get("picture"), small=d.get("small"))
            if not d["targets"]:
                out.append(dict(base, format="", state=d["state"], text=d["text"], needs=d["needs"], messages=d["messages"], file=""))
            for i, key in enumerate(k for k in to if k in d["targets"]):
                t = d["targets"][key]
                out.append(dict(base, format=key, state=t["state"], text=t["text"], needs=t["needs"], uptodate=t.get("uptodate"), file=os.path.join(d["folder"], key, t["main"]) if t["main"] else "",
                                messages=[dict(m, reading=True) for m in d["messages"]] * (i == 0) + t["messages"]))
    return out


def good(row):
    return row["state"] in FINE or row["state"] == "kept" and row.get("uptodate")


def grouped(rows):
    """[(how often, format, level or state, text, [folders])]: the same thing on many files is one line. Numbers in the text may differ."""
    found, same = collections.OrderedDict(), collections.OrderedDict()
    for r in rows:
        for m in r["messages"]:
            if m["level"] == EXACT:
                continue
            where = "reading" if m.get("reading") or not r["format"] else r["format"]
            found.setdefault((where, m["level"], m["code"]), []).append((r["folder"], str(Message(**{k: v for k, v in m.items() if k not in ("reading", "level")}, level=m["level"]))))
        if r["text"] and r["state"] not in MADE:
            same.setdefault((r["state"], re.sub(r"[-+]?\d[\d.e+-]*|\([^)]*\)", "#", r["text"])), []).append((r["format"] or "reading", r["folder"], r["text"]))
    for (state, text), v in same.items():                                       # one reason that stops several formats is one line
        found[(", ".join(dict.fromkeys(f for f, _, _ in v)), state, text)] = list(dict.fromkeys((folder, t) for _, folder, t in v))
    rank = lambda k: (WORST + ("lost", "approximated", "note")).index(k[1]) if k[1] in WORST + ("lost", "approximated", "note") else 99
    return [(len(v), k[0], k[1], v[0][1], list(dict.fromkeys(f for f, _ in v))) for k, v in sorted(found.items(), key=lambda i: (rank(i[0]), -len(i[1])))]


def near(path, base):
    """A path from `base`, or the whole path where that would only climb up."""
    p = Path(system.relative(path, base)).as_posix()
    return Path(os.path.abspath(path)).as_posix() if p.startswith("../../../") else p


def questions(rows):
    """Lines for the job file, ready to be filled in."""
    need = collections.OrderedDict()
    for r in rows:
        if r["needs"]:
            need.setdefault(r["input"], [])
            need[r["input"]] += [n for n in r["needs"] if n not in need[r["input"]]]
    example = dict(unit='= "mil"      # of the drawing: mm, mil, in, um or m', er="= 3.6", height='= "0.254 mm"', tand="= 0.0015", port='= ["11.5,3.75", "16.7,0.25"]    # mm, read them in picture.png', band='= "0.1:5"    # GHz')
    same = collections.OrderedDict()
    for f, n in need.items():
        same.setdefault(tuple(n), []).append(f)
    return same, example


def _title(d):
    return d["folder"] + (" (schematic)" if d.get("what") == "schematic" else "")


def report(done, to, out, base):
    import picture
    rows, text = lines(done, to), ["# Translated designs", ""]
    count = collections.Counter(r["state"] for r in rows)
    text += ["%d inputs, %d lines: %s." % (len(done), len(rows), ", ".join("%d %s" % (count[s], picture.STATES[s][1]) for s in WORST if count[s])), ""]
    tiles = []
    for spec, record in done:
        for d in record["designs"]:
            tiles.append((_title(d), d["state"], str(out / d["small"]) if d.get("small") else None, d["text"]))
    pages = picture.overview(tiles, out / "overview.png")
    text += ["![overview](%s)" % p.name for p in pages] + [""]
    cell = lambda s: str(s).replace("|", "\\|").replace("\n", " ")
    link = lambda name, path: "[%s](<%s>)" % (cell(name), path)
    text += ["| Design | %s | Picture |" % " | ".join(to), "| --- |" + " --- |" * (len(to) + 1)]
    for spec, record in done:
        for d in record["designs"]:
            states = [picture.STATES[d["targets"][k]["state"]][1] if k in d["targets"] else "-" if d["targets"] else picture.STATES[d["state"]][1] for k in to]
            files = [os.path.join(d["folder"], k, d["targets"][k]["main"]) if d["targets"].get(k, {}).get("main") else None for k in to]
            text.append("| %s | %s | %s |" % (cell(_title(d)), " | ".join(link(s, f) if f else s for s, f in zip(states, files)), link("picture", d["picture"]) if d.get("picture") else "-"))
    text += ["", "## What to know", "", "| How often | Format | Kind | For example | Where |", "| --- | --- | --- | --- | --- |"]
    text += ["| %d | %s | %s | %s | %s |" % (n, f, k, cell(t), cell(", ".join(w[:3]) + (" and %d more" % (len(w) - 3) if len(w) > 3 else ""))) for n, f, k, t, w in grouped(rows)]
    same, example = questions(rows)
    if same:
        text += ["", "## Waiting for an answer", "", "Fill in the numbers, put this into the job file, and run it again:", "", "```toml"]
        for needs, files in same.items():
            names = [near(f, base) for f in files]
            text += ["[[answer]]", "files = %s" % json.dumps(names if len(names) > 1 else names[0], ensure_ascii=False)] + ["# %-6s %s" % (n, example[n]) for n in needs] + [""]
        text += ["```"]
    (out / "report.md").write_text("\n".join(text) + "\n", encoding="utf-8")
    with open(out / "report.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["input", "design", "format", "state", "file", "text", "messages"])
        for r in rows:
            said = [str(Message(**{k: v for k, v in m.items() if k != "reading"})) for m in r["messages"]]
            w.writerow([near(r["input"], base), r["design"], r["format"], picture.STATES[r["state"]][1], r["file"], r["text"], " / ".join(said)])
    return rows, pages


# ---- the command

def command(a):
    import picture
    base, job = Path.cwd(), dict(inputs=a.files, to=None, out="converted", allow=[], minutes=5, answer=[])
    if any(f.endswith(".toml") for f in a.files):
        if len(a.files) > 1:
            raise SystemExit("One job file at a time, and no other inputs beside it.")
        if a.save:
            raise SystemExit("--save writes a job file from a command without one.")
        if not Path(a.files[0]).is_file():
            raise SystemExit("%s does not exist." % a.files[0])
        base = Path(a.files[0]).resolve().parent
        job.update(load(a.files[0]))
    listed = lambda x: [t.strip() for t in x.split(",") if t.strip()] if isinstance(x, str) else list(x or [])
    job["to"], job["allow"] = listed(a.to) or listed(job["to"]), listed(a.allow) or listed(job["allow"])
    writes = [k for k, f in table.FORMATS.items() if f.writes]
    if not job["to"] or set(job["to"]) - set(writes):
        raise SystemExit("--to %s: possible are %s" % (",".join(job["to"]) or "is missing", ", ".join(writes)))
    job["to"] = list(dict.fromkeys(job["to"]))
    if set(x for x in job["allow"] if not x.startswith("taper-steps=")) - {*table.CAN_GO, "placeholders", "joints"}:
        raise SystemExit("--allow takes vias, parts, mask, placeholders, joints and taper-steps=N.")
    typed = {k: getattr(a, k) for k in ANSWERS}
    typed = {k: v for k, v in typed.items() if v not in (None, [])}
    last = answers(typed, "command line", 1.0)
    if a.save:
        save(a.save, dict(job, out=a.out or job["out"], answer=[typed] if typed else []), base)
        print("%s written. From now on: rfsolve convert %s" % (a.save, a.save))
    out = (Path(a.out) if a.out else Path(base, job["out"])).resolve()
    minutes = a.minutes or job["minutes"]
    if not isinstance(minutes, (int, float)) or minutes <= 0:
        raise SystemExit("minutes must be above 0.")
    code, specs = program(), []
    for path, label, given, own in settled(job, base, out, last):
        kind = table.kind(path)
        unused = [k for k in DXF_ONLY if k in own] if kind != "dxf" else []
        use = {k: v for k, v in given.items() if kind == "dxf" or k not in DXF_ONLY}
        key = hashlib.sha256(json.dumps([digest(path), use, sorted(job["allow"]), code], sort_keys=True).encode()).hexdigest()
        specs.append(dict(input=str(path), label=label, out=str(out), to=job["to"], answers=use, unused=unused, allow=job["allow"], force=a.force, key=key))
    wide = max(len(s["label"]) for s in specs)
    if a.list:
        for s in specs:
            print("%-*s  %-9s %s" % (wide, s["label"], table.kind(s["input"]), "".join("%s=%s " % (k, v) for k, v in s["answers"].items())))
        print("%d inputs to %s, in %s. Nothing was written." % (len(specs), ", ".join(job["to"]), out))
        return
    (out / MEMORY).mkdir(parents=True, exist_ok=True)
    (out / MEMORY / ".gitignore").write_text("*\n", encoding="utf-8")
    with open(out / MEMORY / "lock", "w", encoding="utf-8") as lock:
        if not system.lock(lock):
            raise SystemExit("Another rfsolve convert works in %s now." % out)
        start, detail, step = time.time(), len(specs) <= 3, [0]

        def tell(spec, record, before):
            step[0] += 1
            states = [t["state"] for d in record["designs"] for t in d["targets"].values()] + [d["state"] for d in record["designs"] if not d["targets"]]
            say = ", ".join("%d %s" % (n, picture.STATES[s][1]) for s, n in sorted(collections.Counter(states).items(), key=lambda i: WORST.index(i[0])))
            print("%*d/%d  %-*s  %s%s" % (len(str(len(specs))), step[0], len(specs), wide, spec["label"], say, "  (there already)" if before else ""), flush=True)
            for d in record["designs"] if detail else []:
                print("  %s%s%s" % (d["name"], " (schematic)" if d.get("what") == "schematic" else "", ": %s: %s" % (picture.STATES[d["state"]][1], d["text"]) if d["text"] else ""))
                for m in d["messages"]:
                    print("    %s" % Message(**m))
                for key, t in d["targets"].items():
                    where = system.relative(out / d["folder"] / key / t["main"]) if t["main"] else ""
                    print("    -> %-10s %s" % (key, where if t["state"] in MADE else ": ".join(x for x in (picture.STATES[t["state"]][1], t["text"], where) if x)))
                    for m in t["messages"]:
                        print("         %s" % Message(**m))
        before = signal.signal(signal.SIGTERM, signal.default_int_handler)              # also when something else ends it, nothing goes on in the background
        try:
            done = run(specs, out, minutes, a.jobs or max(1, min(4, (os.cpu_count() or 2) // 2)), tell)
        except KeyboardInterrupt:
            raise SystemExit("Stopped. The same command again goes on from here.")
        finally:
            signal.signal(signal.SIGTERM, before)
        rows, pages = report(done, job["to"], out, base)
    if not detail:
        print()
        say = [g for g in grouped(rows) if g[2] != NOTE]
        for n, f, k, t, w in say[:12]:
            print("%4d x %-10s %s" % (n, f, t if t.startswith(k) else "%s: %s" % (picture.STATES[k][1] if k in picture.STATES else k, t)))
        if len(say) > 12:
            print("       and %d more kinds of message, in the report" % (len(say) - 12))
    print("%s in %.0f s: %s" % (system.relative(out / "report.md"), time.time() - start, ", ".join(system.relative(p) for p in pages)))
    if a.show:
        show(pages[0] if len(rows) > len(job["to"]) or not rows[0]["picture"] else out / rows[0]["picture"])
    left = [r for r in rows if not good(r)]
    if left:
        raise SystemExit("NOT EVERYTHING was translated: %s." % ", ".join("%d %s" % (n, picture.STATES[s][1]) for s, n in collections.Counter(r["state"] for r in left).items()))


def show(file):
    if not system.show(file):
        print("No screen here to show %s." % file)


if __name__ == "__main__":
    work(json.load(sys.stdin))
