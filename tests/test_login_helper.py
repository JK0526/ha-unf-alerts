import json
import stat
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mac-login"))

import login_helper as h  # noqa: E402


class ConfigTests(unittest.TestCase):
    def test_url_validation(self):
        self.assertTrue(h.valid_webhook_url("http://192.168.1.2:8123/api/webhook/abcDEF123456"))
        for bad in ("", "ftp://x/api/webhook/abcdefgh", "http://x/api/webhook/a",
                    "http://x/other", "http://x/api/webhook/abcdefgh?x=1"):
            self.assertFalse(h.valid_webhook_url(bad), bad)

    def test_save_is_private_and_roundtrips(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "sub" / "config.json"
            h.save_config(path, {"webhook_url": "http://ha:8123/api/webhook/abcdefgh1"})
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(h.load_config(path)["webhook_url"], "http://ha:8123/api/webhook/abcdefgh1")

    def test_load_missing_or_invalid(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "c.json"
            self.assertIsNone(h.load_config(path))
            path.write_text(json.dumps({"webhook_url": "nope"}))
            self.assertIsNone(h.load_config(path))

    def test_loose_permissions_are_tightened(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "c.json"
            path.write_text(json.dumps({"webhook_url": "http://ha/api/webhook/abcdefgh1"}))
            path.chmod(0o644)
            h.load_config(path)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)


class CookieTests(unittest.TestCase):
    def test_only_site_cookies(self):
        raw = [{"name": "a", "value": "1", "domain": ".unfranchise.com"},
               {"name": "b", "value": "2", "domain": "tw.unfranchise.com"},
               {"name": "c", "value": "3", "domain": "google.com"}]
        self.assertEqual(h.site_cookies(raw), {"a": "1", "b": "2"})

    def test_logged_in_detection(self):
        self.assertTrue(h.looks_logged_in(200, "<form name='criteria'>"))
        self.assertFalse(h.looks_logged_in(302, ""))
        self.assertFalse(h.looks_logged_in(
            200, '<form action="x?action=main.unfLogin-process"><input type="password">'))


class Handler(BaseHTTPRequestHandler):
    status, body = 200, {"ok": True, "message": "已更新登入"}
    received = None

    def do_POST(self):
        Handler.received = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.send_response(Handler.status)
        self.end_headers()
        self.wfile.write(json.dumps(Handler.body).encode())

    def log_message(self, *args):
        pass


class PostTests(unittest.TestCase):
    def setUp(self):
        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/api/webhook/abcdefgh1"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_success(self):
        Handler.status, Handler.body = 200, {"ok": True, "message": "已更新登入"}
        self.assertEqual(h.post_cookies(self.url, {"CFID": "x"}), (True, "已更新登入"))
        self.assertEqual(Handler.received, {"cookies": {"CFID": "x"}})

    def test_rejected(self):
        Handler.status, Handler.body = 400, {"ok": False, "message": "這組登入無效或已過期"}
        self.assertEqual(h.post_cookies(self.url, {"CFID": "x"}), (False, "這組登入無效或已過期"))

    def test_unreachable(self):
        ok, message = h.post_cookies("http://127.0.0.1:1/api/webhook/abcdefgh1", {"a": "b"}, timeout=2)
        self.assertFalse(ok)
        self.assertNotIn("a", message.replace("無法連到 HA", ""))


class ChromeTests(unittest.TestCase):
    def test_command_is_a_normal_chrome(self):
        cmd = h.chrome_command("/c/chrome", Path("/p/profile"), 9333)
        self.assertEqual(cmd[0], "/c/chrome")
        self.assertIn("--user-data-dir=/p/profile", cmd)
        self.assertIn("--remote-debugging-port=9333", cmd)
        self.assertIn("--remote-debugging-address=127.0.0.1", cmd)
        self.assertEqual(cmd[-1], h.LOGIN_URL)
        self.assertFalse([a for a in cmd if "automation" in a or "headless" in a])

    def test_free_port(self):
        self.assertGreater(h.free_port(), 1023)


if __name__ == "__main__":
    unittest.main()
