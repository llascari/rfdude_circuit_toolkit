"""The documents: every link leads somewhere, and the guide names every command."""
import contextlib
import io
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
TOP = ROOT.parent
sys.path.insert(0, str(ROOT / "core"))
import main  # noqa: E402

INNER = {"one"}                                                             # started by the program itself


def without_code(text):
    return re.sub(r"^(```|~~~).*?^\1", "", text, flags=re.M | re.S)


def anchors(text):
    """The anchors that GitHub gives to the headings: small letters, no punctuation, - for spaces, a number for a second one."""
    seen, out = {}, set(re.findall(r"""<a\s+(?:name|id)=["']([^"']+)""", text))
    for h in re.findall(r"^#{1,6}\s+(.*?)\s*#*\s*$", without_code(text), re.M):
        h = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", h).replace("`", "").strip().lower()
        a = re.sub(r"[^\w\- ]", "", h).replace(" ", "-")
        out.add(a + ("-%d" % seen[a] if a in seen else ""))
        seen[a] = seen.get(a, 0) + 1
    return out


def broken(page):
    text = page.read_text(encoding="utf-8")
    for link in re.findall(r"\]\(([^)\s]+)\)", re.sub(r"`[^`\n]*`", "", without_code(text))):
        if re.match(r"[a-z]+:", link):
            continue
        file, _, part = link.partition("#")
        to = (page.parent / file).resolve() if file else page
        if not to.exists():
            yield link
        elif part and to.suffix == ".md" and part not in anchors(to.read_text(encoding="utf-8")):
            yield link


@unittest.skipUnless((TOP / ".git").exists() and shutil.which("git"), "not a clone, or no Git")
class Documents(unittest.TestCase):
    def test_every_link_leads_somewhere(self):
        pages = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "*.md"], cwd=TOP, capture_output=True, text=True, check=True).stdout.splitlines()
        self.assertGreater(len(pages), 20)
        for p in pages:
            if (TOP / p).exists():                                          # not removed just now
                with self.subTest(p):
                    self.assertEqual(list(broken(TOP / p)), [])

    def test_a_broken_link_is_found(self):
        self.assertEqual(anchors("# A `b`, c!\n## A b c\n```\n# no\n```\n## [Link](x)"), {"a-b-c", "a-b-c-1", "link"})

    def test_the_guide_names_every_command(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(sys, "argv", ["rfsolve", "--help"]), self.assertRaises(SystemExit):
            main.main()
        real = set(re.search(r"\{([\w,\-\s]+)\}", out.getvalue())[1].replace("\n", "").replace(" ", "").split(",")) - INNER
        table = re.search(r"### All commands\n(.*?)\n### ", (TOP / "docs/guide.md").read_text(encoding="utf-8"), re.S)[1]
        self.assertEqual({c for row in re.findall(r"^\| (`.*?) \|", table, re.M) for c in re.findall(r"`([\w-]+)`", row)}, real)


if __name__ == "__main__":
    unittest.main()
