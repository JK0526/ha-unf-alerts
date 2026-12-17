import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "unf_alerts"))

from core.codec import decode, encode  # noqa: E402
from core.rules import compare, parse_tables  # noqa: E402

DUE = date(2027, 1, 8)
TODAY = date(2026, 12, 17)  # 22 days before DUE
HEAD = ["姓名", "超連鎖®編號", "為什麼", "點數歸零"]
ROW = ["匿名甲", "member-a", "F", "2027/01/08"]
EMPTY = [["查無資料"]]


def report(rows, scope="q1"):
    return parse_tables(scope, [{"headers": HEAD, "rows": rows}])


def before(days):
    return DUE - timedelta(days=days)


class ParseTests(unittest.TestCase):
    def test_merge_reasons_and_keep_name(self):
        parsed = report([ROW, [*ROW[:2], "B", ROW[3]], ROW])
        self.assertEqual(parsed.people["member-a"].codes, {"B", "F"})
        self.assertEqual(parsed.people["member-a"].name, "匿名甲")

    def test_same_name_different_ids_are_two_people(self):
        self.assertEqual(len(report([ROW, [ROW[0], "member-b", *ROW[2:]]]).people), 2)

    def test_invalid_report_never_becomes_empty(self):
        for rows in ([], [["網站異常"]], [*EMPTY, ROW], [[ROW[0], "", *ROW[2:]]],
                     [[*ROW[:2], "X", ROW[3]]], [[*ROW[:3], "2027/02/31"]],
                     [ROW, [*ROW[:3], "2027/02/12"]], [ROW, ["匿名乙", *ROW[1:]]]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                report(rows)

    def test_date_from_summary_table(self):
        tables = [{"headers": ["點數歸零 日期", "其他"], "rows": [["2027/01/08", "2026/12/31"]]},
                  {"headers": ["姓名", "超連鎖®編號", "為什麼"], "rows": [["匿名甲", "member-a", "F"]]}]
        self.assertEqual(parse_tables("q1", tables).people["member-a"].due, DUE)


class CompareTests(unittest.TestCase):
    def setUp(self):
        self.first, self.base = compare(report([ROW]), TODAY)

    def test_first_run_announces_everyone(self):
        self.assertTrue(self.first.new_period)
        self.assertEqual([e.member for e in self.first.added], ["member-a"])
        self.assertTrue(self.first.has_news)

    def test_quiet_day_has_no_news(self):
        result, _ = compare(report([ROW]), TODAY + timedelta(days=1), self.base)
        self.assertFalse(result.has_news)
        self.assertEqual(result.count, 1)

    def test_schedule_first_14_then_daily_7_to_0(self):
        baseline, sent = self.base, []
        for days in range(21, -3, -1):
            result, baseline = compare(report([ROW]), before(days), baseline)
            if result.reminders:
                sent.append(days)
        self.assertEqual(sent, [14, 7, 6, 5, 4, 3, 2, 1, 0])

    def test_missed_14_day_reminder_is_caught_up_once(self):
        result, baseline = compare(report([ROW]), before(11), self.base)
        self.assertEqual(len(result.reminders), 1)
        result, _ = compare(report([ROW]), before(9), baseline)
        self.assertEqual(result.reminders, ())

    def test_rerun_same_day_does_not_remind_twice(self):
        result, baseline = compare(report([ROW]), before(5), self.base)
        self.assertEqual(len(result.reminders), 1)
        again, _ = compare(report([ROW]), before(5), baseline)
        self.assertEqual(again.reminders, ())

    def test_added_inside_window_is_not_also_a_reminder(self):
        result, baseline = compare(report([ROW, [ "匿名乙", "member-b", "B", ROW[3]]]), before(5), self.base)
        self.assertEqual([e.member for e in result.added], ["member-b"])
        self.assertEqual([e.member for e in result.reminders], ["member-a"])
        nxt, _ = compare(report([ROW, ["匿名乙", "member-b", "B", ROW[3]]]), before(4), baseline)
        self.assertEqual(len(nxt.reminders), 2)

    def test_reason_change(self):
        result, _ = compare(report([[*ROW[:2], "B F", ROW[3]]]), TODAY, self.base)
        self.assertEqual([e.codes for e in result.changed], [("B", "F")])

    def test_name_spelling_change_is_not_news(self):
        result, _ = compare(report([["匿名 甲", *ROW[1:]]]), TODAY, self.base)
        self.assertFalse(result.has_news)

    def test_resolved_before_due(self):
        result, _ = compare(report(EMPTY), TODAY, self.base)
        self.assertEqual([e.member for e in result.resolved], ["member-a"])
        self.assertEqual(result.count, 0)

    def test_gone_after_due_is_expired_not_resolved(self):
        result, _ = compare(report(EMPTY), DUE + timedelta(days=1), self.base)
        self.assertEqual(result.resolved, ())
        self.assertEqual([e.member for e in result.expired], ["member-a"])
        self.assertFalse(result.has_news)

    def test_listed_after_due_is_expired_and_silent(self):
        result, _ = compare(report([ROW]), DUE + timedelta(days=1), self.base)
        self.assertEqual(len(result.expired), 1)
        self.assertEqual(result.count, 0)
        self.assertFalse(result.has_news)

    def test_new_period_announces_new_list_without_resolving_old(self):
        result, _ = compare(report([["匿名乙", "member-b", "B", "2027/04/08"]], "q2"), TODAY, self.base)
        self.assertTrue(result.new_period)
        self.assertEqual([e.member for e in result.added], ["member-b"])
        self.assertEqual(result.resolved, ())

    def test_out_of_order_day_refused(self):
        with self.assertRaises(ValueError):
            compare(report([ROW]), TODAY - timedelta(days=1), self.base)

    def test_baseline_round_trip(self):
        _, baseline = compare(report([ROW]), before(5), self.base)
        self.assertEqual(decode(encode(baseline)), baseline)


if __name__ == "__main__":
    unittest.main()
