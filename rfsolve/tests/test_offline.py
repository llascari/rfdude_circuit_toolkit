"""The package for a computer without the internet: what can be checked without fetching anything. Building, installing and using it for real: .github/workflows/release.yml."""
import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("offline", ROOT / "extra/offline.py")
offline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(offline)


class Offline(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)

    def test_it_finds_the_tested_versions(self):
        text = (ROOT / "install.sh").read_text(encoding="utf-8")
        tested = dict(re.findall(r"(?:^|[\s;])([A-Z0-9_]+)=([0-9A-Za-z.]+)", text))
        for n in ("RFSIM_ALL", "MOM25D_ALL", "FIELDFORGE_ALL"):
            self.assertRegex(tested[n], r"^[0-9a-f]{40}$")
        self.assertRegex(tested["CRF_SHA"], r"^[0-9a-f]{64}$")
        for n in ("CRF", "HERTZON", "EMERGE"):
            self.assertRegex(tested[n], r"^\d+(\.\d+)+$")
        for triple, sha, _, kinds in offline.SYSTEMS.values():
            self.assertTrue(re.fullmatch("[0-9a-f]{64}", sha) and triple and kinds)
        self.assertIn('files/kicad-rfsim-$RFSIM_ALL.tar.gz', text)                            # the name that offline.py gives it
        self.assertIn("### Without the internet", (ROOT.parent / "docs/install.md").read_text(encoding="utf-8"))      # README.txt of the package names it

    def test_a_damaged_copy_is_not_installed(self):
        (self.dir / "install.py").write_text(offline.INSTALL_PY, encoding="utf-8")
        (self.dir / "x.whl").write_text("half")
        (self.dir / "SHA256SUMS").write_text("%s  x.whl\n" % hashlib.sha256(b"whole").hexdigest())
        home = self.dir / "home"
        p = subprocess.run([sys.executable, "-I", str(self.dir / "install.py")], capture_output=True, text=True, env=dict(os.environ, RFSOLVE_HOME=str(home)))
        self.assertIn("x.whl is damaged or missing", p.stderr)
        self.assertFalse(p.returncode == 0 or home.exists())

    def test_a_file_with_another_checksum_is_refused(self):
        (self.dir / "a").write_bytes(b"changed")
        with self.assertRaisesRegex(SystemExit, "checksum is another one"):
            offline.fetch((self.dir / "a").as_uri(), self.dir / "b", hashlib.sha256(b"tested").hexdigest())
        self.assertEqual([f.name for f in self.dir.iterdir()], ["a"])

    @unittest.skipIf(os.name == "nt" or not shutil.which("bash"), "needs bash")
    def test_the_script_says_when_the_computer_is_another_kind(self):
        f = self.dir / "install.sh"
        f.write_text(offline.INSTALL_SH.replace("@SYSTEM@", "Other-cpu"), encoding="utf-8")
        p = subprocess.run(["bash", str(f)], capture_output=True, text=True, env=dict(os.environ, RFSOLVE_HOME=str(self.dir / "home")))
        self.assertEqual((p.returncode, (self.dir / "home").exists()), (1, False))
        self.assertIn("This package is for Other-cpu", p.stderr)


if __name__ == "__main__":
    unittest.main()
