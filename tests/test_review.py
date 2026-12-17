import unittest
from datetime import date, timedelta
from unittest.mock import Mock

from unf_alerts.preview import message_quota_footer, preview
from unf_alerts.rules import compare, parse_tables
from unf_alerts.source import LoginRequired, fetch_report, report_tables

TODAY = date(2026, 12, 17)
HEAD = ["姓名", "超連鎖®編號", "為什麼", "點數歸零"]
ROW = ["匿名甲", "member-a", "F", "2027/01/08"]
EMPTY = [["查無資料"]]


def report(rows, scope="q1"):
    return parse_tables(scope, [{"headers": HEAD, "rows": rows}])


def response(data):
    result = Mock(status_code=200, headers={}, is_redirect=False, content=b"")
    result.json.return_value = data
    return result


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.first, self.base = compare(report([ROW]), TODAY)

    def test_first_is_not_a_new_event(self):
        self.assertTrue(self.first.baseline)
        self.assertEqual(self.first.added, 0)
        self.assertIn("基準", preview(TODAY, self.first))

    def test_merge_and_anonymity(self):
        extra = [*ROW[:2], "B", ROW[3]]
        parsed = report([ROW, extra, ROW])
        self.assertEqual(parsed.people[ROW[1]].codes, {"B", "F"})
        result, baseline = compare(parsed, TODAY, self.base)
        self.assertEqual((result.count, result.changed), (1, 1))
        for raw in ROW:
            self.assertNotIn(raw, preview(TODAY, result) + repr(baseline))

    def test_separate_ids_with_same_name(self):
        result, _ = compare(report([ROW, [ROW[0], "member-b", *ROW[2:]]]), TODAY, self.base)
        self.assertEqual((result.count, result.added), (2, 1))

    def test_invalid_report_never_becomes_empty(self):
        for rows in ([], [["網站異常"]], [*EMPTY, ROW], [[ROW[0], "", *ROW[2:]]],
                     [[*ROW[:2], "X", ROW[3]]], [[*ROW[:3], "2027/02/31"]],
                     [ROW, [*ROW[:3], "2027/02/12"]], [ROW, ["匿名乙", *ROW[1:]]]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                report(rows)

    def test_only_explicit_empty_resolves(self):
        result, _ = compare(report(EMPTY), TODAY, self.base)
        self.assertEqual((result.count, result.resolved), (0, 1))

    def test_expired_is_not_resolved(self):
        result, _ = compare(report(EMPTY), date(2027, 1, 9), self.base)
        self.assertEqual(result.resolved, 0)

    def test_scope_change_resets_baseline(self):
        result, _ = compare(report(EMPTY, "q2"), TODAY, self.base)
        self.assertTrue(result.baseline)
        self.assertEqual(result.resolved, 0)

    def test_countdown_and_deduplication(self):
        baseline = self.base
        for remaining, expected in [(14, 1), (14, 0), (12, 0), (6, 1), (3, 1),
                                    (2, 0), (1, 1), (0, 1), (0, 0), (-1, 0)]:
            day = date(2027, 1, 8) - timedelta(days=remaining)
            result, baseline = compare(report([ROW]), day, baseline)
            self.assertEqual(result.reminders, expected)

    def test_missing_event_and_failed_report_have_distinct_messages(self):
        result, _ = compare(report([ROW]), TODAY, self.base)
        self.assertIn("沒有新事件", preview(TODAY, result))
        self.assertIn("查詢未完成", preview(TODAY, None))
        self.assertNotIn("0 人", preview(TODAY, None))

    def test_quota(self):
        client = Mock()
        client.get.side_effect = [response({"type": "limited", "value": 200}),
                                  response({"totalUsage": 130})]
        self.assertTrue(preview(TODAY, self.first, quota=("demo", client)).endswith("70 則"))
        self.assertEqual(client.get.call_count, 2)
        client.post.assert_not_called()

    def test_quota_unavailable(self):
        client = Mock()
        client.get.side_effect = TimeoutError()
        self.assertIn("暫無法取得", message_quota_footer("demo", client))

    def test_html_uses_only_the_date_column(self):
        html = """<table><tr><th>點數歸零 日期</th><th>其他</th></tr>
        <tr><td>2027/01/08</td><td>2026/12/31</td></tr></table>
        <table><tr><th>姓名</th><th>超連鎖®編號</th><th>為什麼</th></tr>
        <tr><td>匿名甲</td><td>member-a</td><td>F</td></tr></table>"""
        self.assertEqual(parse_tables("q1", report_tables(html)), self.base.report)

    def test_login_redirect_halts_query(self):
        client = Mock()
        client.get.return_value = Mock(status_code=302, is_redirect=True, content=b"",
                                       headers={"Location": "/index.cfm?action=main.unflogin"})
        with self.assertRaises(LoginRequired):
            fetch_report(client)
        client.get.assert_called_once()
        self.assertFalse(client.get.call_args.kwargs["allow_redirects"])
        client.post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
