"""Qucs-S schematics as a layout: Qucs-RFlayout draws them. The way goes through a board, so it needs KiCad and Qucs-S."""
import re
import tempfile
from pathlib import Path

from formats.records import NOTE, Message, Refused


def missing(read):
    from os import environ
    home = Path(environ.get("RFSOLVE_HOME", "~/.local/share/rfsolve")).expanduser()
    return "" if (home / "rflayout" / "bin" / "qucsrflayout").exists() else "Qucs-RFlayout is not installed"


def read(path, answers, drawn=None):
    """drawn: reads the board; `table` gives it, because formats do not know each other."""
    if not Path(path).read_bytes().lstrip().startswith(b"<Qucs"):
        raise Refused("%s is no Qucs-S schematic." % Path(path).name)
    with tempfile.TemporaryDirectory(prefix="rfsolve-qucs-") as t:
        board = Path(t) / (Path(path).stem + ".kicad_pcb")
        said = drawn.system_python("from_qucs.py", Path(path).resolve(), board, drawn.HOME / "rflayout" / "bin" / "qucsrflayout")
        (layout, messages), = drawn.read(board, answers)
    layout.source = "Qucs-S"
    rough = re.search(r"^NOTE: .*: roughness = ([\d.eE+-]+)$", said, re.M)          # the board cannot hold it, this record can
    layout.top.rough = float(rough[1]) if rough else None
    return [(layout, [Message("qucs-read", NOTE, l[6:]) for l in said.splitlines() if l.startswith("NOTE: ") and not (rough and l == rough[0])] + messages)]
