"""What a test needs beside the small installation. A test that is skipped for it says so; on GitHub the job `everything` runs them (.github/workflows/tests.yml)."""
import importlib.util
import os
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(os.environ.get("RFSOLVE_HOME", "~/.local/share/rfsolve")).expanduser()
sys.path[:0] = [str(ROOT / "core"), str(HOME / "rfsim" / "plugins")]
from formats import kicad  # noqa: E402

PATIENCE = float(os.environ.get("RFSOLVE_TEST_PATIENCE", "1"))           # times the time limits of tests that solve something: for slow computers
READER = not kicad.missing(True) and importlib.util.find_spec("solverenv") is not None
KICAD = unittest.skipUnless(READER, "needs KiCad 10 and the reader of its boards: rfsolve install kicad")
QUCS = unittest.skipUnless(READER and shutil.which("qucs-s") and (HOME / "rflayout/bin/qucsrflayout").exists(), "needs KiCad 10, Qucs-S and Qucs-RFlayout")
SHELL = unittest.skipIf(os.name == "nt", "a shell script, or a program that Windows does not have")
INSTALLED = unittest.skipUnless((HOME / "main/bin/python").exists(), "needs an installation by install.sh")
MOM25D = unittest.skipUnless(READER and importlib.util.find_spec("mom25d"), "needs KiCad 10 and mom25d")
