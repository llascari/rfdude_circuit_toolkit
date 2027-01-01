"""The look for a new version, with a made-up server on this computer. Nothing here asks GitHub."""
import contextlib
import http.server
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import update  # noqa: E402


class Update(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.answer, self.asked = (200, json.dumps({"tag_name": "v99.0.1"})), []
        test = self

        class Server(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                test.asked.append(dict(self.headers))
                if test.answer is None:
                    time.sleep(1.5)
                    return
                self.send_response(test.answer[0])
                self.end_headers()
                self.wfile.write(test.answer[1].encode())

            def log_message(self, *a):
                pass
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        env = {k: v for k, v in os.environ.items() if k not in ("CI", "RFSOLVE_NO_UPDATE_CHECK")}
        for p in (mock.patch.dict(os.environ, dict(env, XDG_CONFIG_HOME=t.name + "/config", XDG_CACHE_HOME=t.name + "/cache"), clear=True),
                  mock.patch.object(update, "WHERE", "http://127.0.0.1:%d/latest" % server.server_port), mock.patch.object(update.subprocess, "Popen")):
            self.popen = p.start()
            self.addCleanup(p.stop)

    def test_first_it_says_so_then_it_asks_once_a_day(self):
        self.assertEqual(update.look(), update.FIRST)
        self.popen.assert_not_called()
        self.assertIsNone(update.look())
        self.assertEqual(self.popen.call_count, 1)
        self.assertTrue(update.ask())                                       # what the background does
        self.assertIn("99.0.1 is out", update.look())
        self.assertEqual(self.popen.call_count, 1)
        update.remember(asked=time.time() - 2 * update.DAY)
        update.look()
        self.assertEqual(self.popen.call_count, 2)

    def test_it_sends_nothing_about_the_user(self):
        update.ask()
        (sent,) = self.asked
        self.assertEqual((set(sent), sent["User-Agent"]), ({"Accept-Encoding", "Host", "User-Agent", "Connection"}, "version-check"))

    def test_odd_answers_and_no_network_change_nothing(self):
        update.remember(told=True, asked=time.time())
        for a in ((404, "{}"), (200, "no json"), (200, "[]"), (200, '{"tag_name": "nightly"}'), (200, '{"tag_name": null}')):
            self.answer = a
            self.assertFalse(update.ask(), a)
        self.answer = None
        with mock.patch.object(update, "PATIENCE", 0.2):
            self.assertFalse(update.ask())
        with mock.patch.object(update, "WHERE", "http://127.0.0.1:9/"):
            self.assertFalse(update.ask())
        self.assertIsNone(update.look())
        for same in (update.NOW, "0.0.1"):
            update.remember(newest=same)
            self.assertIsNone(update.look())
        update.memory().write_text("broken")
        self.assertEqual(update.look(), update.FIRST)

    def test_off_is_off(self):
        with mock.patch.dict(os.environ, RFSOLVE_NO_UPDATE_CHECK="1"):
            self.assertIsNone(update.look())
        f = update.settings()
        f.parent.mkdir(parents=True)
        f.write_text("# mine\nother = 3\n")
        with contextlib.redirect_stdout(io.StringIO()):
            update.run(types.SimpleNamespace(off=True, on=False))
            self.assertIsNone(update.look())
            self.assertIn("other = 3", f.read_text())
            update.run(types.SimpleNamespace(off=False, on=True))
        self.assertEqual((f.read_text().count("update_check"), update.look()), (1, update.FIRST))
        f.write_text("not toml")
        self.assertIsNone(update.look())
        self.assertEqual((self.asked, self.popen.call_count), ([], 0))

    def test_scripts_are_not_told(self):
        out = io.StringIO()
        with contextlib.redirect_stderr(out):
            update.after_command()                                          # no terminal
        self.assertEqual((out.getvalue(), update.memory().exists()), ("", False))

    def test_a_development_version_is_before_its_release(self):
        order = ["0.1.0.dev0", "0.1.0", "0.1.1.dev0", "0.1.1", "0.2.0", "1.0.0"]
        self.assertEqual(sorted(reversed(order), key=update.numbers), order)
        self.assertEqual([update.numbers(x) for x in ("nonsense", "1.2", "1.2.3rc1", None)], [None] * 4)

    def test_the_version_is_said_without_git_too(self):
        import versions
        with mock.patch.object(versions.subprocess, "run", side_effect=FileNotFoundError("git")):
            self.assertEqual(versions.ourselves(), "rfsolve " + update.NOW)

    def test_an_installed_copy_knows_its_commit(self):
        import versions
        with tempfile.TemporaryDirectory() as d:
            core = Path(d) / "rfsolve" / "core"
            core.mkdir(parents=True)
            self.assertEqual(versions._installed_from(core), "")
            info = Path(d) / "rfsolve-0.1.0.dist-info"
            info.mkdir()
            (info / "direct_url.json").write_text('{"url": "x", "vcs_info": {"vcs": "git", "commit_id": "0123456789"}}', encoding="utf-8")
            self.assertEqual(versions._installed_from(core), "0123456789")

    def test_the_commands(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch("versions.ourselves", return_value="rfsolve 0.0.9"):      # starts Git, and nothing may start here
            update.run(types.SimpleNamespace(off=False, on=False))
        self.assertIn("Newest: 99.0.1", out.getvalue())
        self.assertRegex(update.NOW, r"^\d+\.\d+\.\d+(\.dev0)?$")
        self.assertIn("## " + update.NOW.partition(".dev")[0], (ROOT.parent / "CHANGELOG.md").read_text())


if __name__ == "__main__":
    unittest.main()
