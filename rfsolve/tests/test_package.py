"""rfsolve as an installed package, and what differs between Linux and Windows. Building and installing it for real: .github/workflows/tests.yml."""
import argparse
import os
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "core"), str(ROOT.parent)]
import main  # noqa: E402
import system  # noqa: E402
import rfsolve  # noqa: E402

PROJECT = tomllib.loads((ROOT.parent / "pyproject.toml").read_text(encoding="utf-8"))


class Package(unittest.TestCase):
    def test_every_file_of_the_program_is_in_the_package(self):
        packed = {f for pattern in PROJECT["tool"]["setuptools"]["package-data"]["rfsolve"] for f in ROOT.glob(pattern)}
        left_out = [str(f.relative_to(ROOT)) for f in ROOT.rglob("*") if f.is_file() and f not in packed and not {"tests", "__pycache__"} & set(f.relative_to(ROOT).parts)]
        self.assertEqual(sorted(left_out), ["README.md", "__init__.py", "__main__.py", "translate.py"])           # the two in the middle are always packed

    @unittest.skipIf(system.WINDOWS, "no solvers on Windows")
    def test_the_command_goes_to_the_solvers_only_where_they_are(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, RFSOLVE_HOME=t), mock.patch.object(rfsolve.runpy, "run_path") as here, \
                mock.patch.object(rfsolve.os, "execve", side_effect=SystemExit) as there, mock.patch.object(rfsolve.os, "name", "posix"), mock.patch.object(sys, "argv", ["x", "formats"]):
            home = Path(t) / "main"
            (home / "bin").mkdir(parents=True)
            (home / "bin/python").touch()
            for kind, away in ((None, False), ("convert", False), ("all of them", True)):
                with self.subTest(kind):
                    if kind:
                        (home / ".version").write_text(kind)
                    here.reset_mock(), there.reset_mock()
                    with self.assertRaises(SystemExit) if away else mock.patch.object(sys, "argv", ["x", "formats"]):
                        rfsolve.main()
                    self.assertEqual((here.called, there.called), (not away, away))
            self.assertEqual(there.call_args[0][1][1:], [str(ROOT / "core/main.py"), "formats"])

    def test_windows_starts_with_utf_8(self):
        with mock.patch.object(rfsolve, "Path"), mock.patch.object(rfsolve.os, "name", "nt"), mock.patch.object(rfsolve, "sys", mock.Mock(flags=mock.Mock(utf8_mode=0), argv=["x", "formats"], executable="py")), \
                mock.patch.object(rfsolve.subprocess, "run", return_value=mock.Mock(returncode=3)) as run, self.assertRaises(SystemExit) as end:
            rfsolve.main()
        self.assertEqual((end.exception.code, run.call_args[1]["env"]["PYTHONUTF8"], run.call_args[0][0][2:]), (3, "1", ["formats"]))

    def test_install_says_where_it_does_not_work(self):
        with mock.patch.object(main.sys, "platform", "win32"), mock.patch.object(main.subprocess, "run") as run, self.assertRaisesRegex(SystemExit, "Linux only.*docs/install.md"):
            main.cmd_install(argparse.Namespace(what="solvers"))
        run.assert_not_called()

    def test_translating_needs_nothing_that_only_linux_has(self):
        code = "import sys; [sys.modules.__setitem__(m, None) for m in ('fcntl', 'pwd', 'grp', 'resource', 'termios')]; sys.path.insert(0, %r); import main, convert, window, study_window, study, sweep" % str(ROOT / "core")
        p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)


class System(unittest.TestCase):
    def test_a_lock_holds_until_the_file_is_closed(self):
        with tempfile.TemporaryDirectory() as t:
            name = Path(t) / "lock"
            with open(name, "w") as a, open(name, "w") as b:
                self.assertTrue(system.lock(a))
                self.assertFalse(system.lock(b))
            with open(name, "w") as c:
                self.assertTrue(system.lock(c))

    def test_end_also_stops_what_the_program_started(self):
        with tempfile.TemporaryDirectory() as t:
            sign = Path(t) / "sign"
            child = "import time\nwhile True:\n    open(%r, 'a').write('x'); time.sleep(0.05)" % str(sign)
            p = subprocess.Popen([sys.executable, "-c", "import subprocess, sys; subprocess.run([sys.executable, '-c', %r])" % child], start_new_session=True)
            until = time.monotonic() + 30
            while not sign.exists() and time.monotonic() < until:
                time.sleep(0.05)
            self.assertTrue(sign.exists())
            system.end(p)
            p.wait(10)
            time.sleep(0.5)
            size = sign.stat().st_size
            time.sleep(0.5)
            self.assertEqual(sign.stat().st_size, size)
            system.end(p)                                               # already gone: no error


if __name__ == "__main__":
    unittest.main()
