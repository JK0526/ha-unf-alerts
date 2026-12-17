import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from unf_alerts.rules import parse_tables
from unf_alerts.runner import run_once
from unf_alerts.source import LoginRequired, NetworkFailure
from unf_alerts.state import Store

HEAD = ["姓名", "超連鎖®編號", "為什麼", "點數歸零"]
ROW = ["匿名甲", "member-a", "F", "2027/01/08"]


def at(day, hour=9):
    return datetime(2026, 12, day, hour, 5)


def good():
    return parse_tables("q1", [{"headers": HEAD, "rows": [ROW]}])


class Sent(list):
    fail = False

    def __call__(self, text):
        if self.fail:
            raise OSError("down")
        self.append(text)


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / "home")
        self.sent = Sent()
        self.pauses = []

    def run_(self, now, fetch):
        return run_once(now, fetch, self.sent, self.store, pause=self.pauses.append)

    def test_runs_once_per_day_and_catches_up_later(self):
        self.assertEqual(self.run_(at(17, 8), good), "too-early")
        self.assertEqual(self.run_(at(17, 15), good), "ok")  # late start still works
        self.assertEqual(self.run_(at(17, 16), self.fail), "already-done")
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.run_(at(18), good), "ok")
        self.assertEqual(len(self.sent), 2)

    def fail(self):
        raise AssertionError("should not query")

    def test_network_failure_retries_then_recovers_same_day(self):
        calls = []

        def flaky():
            calls.append(1)
            raise NetworkFailure
        self.assertEqual(self.run_(at(17), flaky), "failed")
        self.assertEqual(len(calls), 3)
        self.assertEqual(len(self.pauses), 2)
        self.assertEqual(self.run_(at(17, 10), flaky), "failed")
        self.assertEqual(len(self.sent), 1)  # one alert a day, not per retry
        self.assertIn("未完成", self.sent[0])
        self.assertEqual(self.run_(at(17, 11), good), "ok")
        self.assertIn("基準", self.sent[1])

    def test_login_expiry_alerts_and_keeps_baseline(self):
        self.run_(at(17), good)
        before = self.store.load()["baseline"]

        def expired():
            raise LoginRequired
        self.assertEqual(self.run_(at(18), expired), "login-required")
        self.assertIn("重新登入", self.sent[-1])
        self.assertIn("上次成功查詢：2026-12-17", self.sent[-1])
        self.assertEqual(self.store.load()["baseline"], before)

    def test_bad_report_is_not_an_empty_report(self):
        self.run_(at(17), good)

        def bad():
            return parse_tables("q1", [{"headers": HEAD, "rows": []}])
        self.assertEqual(self.run_(at(18), bad), "failed")
        self.assertEqual(self.store.load()["baseline"].report.people.keys(), {"member-a"})

    def test_undelivered_message_is_resent_not_lost(self):
        self.sent.fail = True
        self.assertEqual(self.run_(at(17), good), "ok")
        self.assertEqual(len(self.sent), 0)
        self.sent.fail = False
        self.assertEqual(self.run_(at(17, 10), self.fail), "already-done")
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.run_(at(17, 11), self.fail), "already-done")
        self.assertEqual(len(self.sent), 1)  # not sent twice

    def test_state_survives_restart_and_stays_private(self):
        self.run_(at(17), good)
        again = Store(self.store.root)
        self.assertEqual(again.load()["baseline"], self.store.load()["baseline"])
        self.assertEqual(oct(again.path.stat().st_mode & 0o777), "0o600")

    def test_state_inside_project_is_refused(self):
        with self.assertRaises(ValueError):
            Store(Path(__file__).resolve().parent.parent / "state-here")


if __name__ == "__main__":
    unittest.main()
