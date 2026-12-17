import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from unf_alerts.login import import_cookies, parse_cookies, read_cookie_file
from unf_alerts.source import LoginRequired
from unf_alerts.state import Store


class LoginTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / "home")
        self.path = self.store.root / "cookies.json"

    def test_parse_header_and_json(self):
        self.assertEqual(parse_cookies("Cookie: a=1; b=x=y;"), {"a": "1", "b": "x=y"})
        self.assertEqual(parse_cookies('{"a": "1"}'), {"a": "1"})

    def test_parse_rejects_bad_input(self):
        for text in ("", "   ", "a=1\nb=2", "bad name=1", "a=1 2", '{"a": 1}', "[1]"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_cookies(text)

    def test_verified_import_writes_private_file(self):
        self.assertEqual(import_cookies("a=1; b=2", self.store, verify=Mock()), 2)
        self.assertEqual(oct(self.path.stat().st_mode & 0o777), "0o600")
        self.assertEqual(read_cookie_file(self.path), {"a": "1", "b": "2"})

    def test_failed_verification_keeps_old_cookies(self):
        import_cookies("a=old", self.store, verify=Mock())
        for error in (LoginRequired, OSError):
            with self.subTest(error=error), self.assertRaises(error):
                import_cookies("a=new", self.store, verify=Mock(side_effect=error))
        self.assertEqual(read_cookie_file(self.path), {"a": "old"})

    def test_open_permissions_refused(self):
        import_cookies("a=1", self.store, verify=Mock())
        self.path.chmod(0o644)
        with self.assertRaises(PermissionError):
            read_cookie_file(self.path)


if __name__ == "__main__":
    unittest.main()
