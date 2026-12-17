import json
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "unf_alerts"))

from core.card import BLUE, RED, build_message  # noqa: E402
from core.rules import DayResult, Entry  # noqa: E402

DAY = date(2026, 12, 17)  # a Thursday


def e(name, left, codes=("F",), member=None):
    return Entry(member or name, name, date.fromordinal(DAY.toordinal() + left), tuple(codes), left)


def texts(node):
    if isinstance(node, dict):
        if node.get("type") == "text":
            yield node["text"]
        for v in node.values():
            yield from texts(v)
    elif isinstance(node, list):
        for v in node:
            yield from texts(v)


def header_color(message):
    bubble = message["contents"]
    return bubble["header"]["backgroundColor"]


class CardTests(unittest.TestCase):
    def test_last_day_is_red_and_alt_text(self):
        r = DayResult(DAY, 3, reminders=(e("匿名甲", 0), e("匿名乙", 3), e("匿名丙", 5)))
        m = build_message(r)
        self.assertEqual(m["altText"], "🚨 1 人今天最後一天、2 人倒數中")
        self.assertEqual(header_color(m), RED)
        t = list(texts(m))
        self.assertIn("🚨 今天是最後一天", t)
        self.assertIn("⏰ 倒數提醒", t)
        self.assertIn("12/17（四）", t)
        self.assertIn("剩 3 天", t)
        self.assertIn("目前預警 3 人 · 請以官方後台為準", t)

    def test_blue_when_nobody_on_last_day_and_both_reasons(self):
        m = build_message(DayResult(DAY, 1, added=(e("匿名甲", 20, "BF"),)))
        self.assertEqual(header_color(m), BLUE)
        self.assertEqual(m["altText"], "🆕 新增 1 人預警")
        t = list(texts(m))
        self.assertIn("未達個人點數要求", t)
        self.assertIn("尚未完成季度 1000 表格", t)
        self.assertIn("1/6 · 剩 20 天", t)

    def test_new_period_title(self):
        m = build_message(DayResult(DAY, 2, added=(e("匿名甲", 20), e("匿名乙", 21)), new_period=True))
        self.assertIn("🆕 本期預警名單", list(texts(m)))
        self.assertEqual(m["altText"], "🆕 本期預警 2 人")

    def test_changed_and_resolved(self):
        m = build_message(DayResult(DAY, 1, changed=(e("匿名甲", 9),), resolved=(e("匿名乙", 4),)))
        t = list(texts(m))
        self.assertIn("🔄 原因變更", t)
        self.assertIn("✅ 預警解除", t)
        self.assertEqual(m["altText"], "🔄 1 人原因變更、✅ 1 人預警解除")

    def test_only_sections_with_content(self):
        t = list(texts(build_message(DayResult(DAY, 1, resolved=(e("匿名乙", 4),)))))
        self.assertNotIn("🚨 今天是最後一天", t)
        self.assertNotIn("⏰ 倒數提醒", t)

    def test_carousel_split_and_page_labels(self):
        people = tuple(e(f"匿名{i:02d}", 2 + i % 5, member=f"m{i}") for i in range(30))
        m = build_message(DayResult(DAY, 30, reminders=people))
        self.assertEqual(m["contents"]["type"], "carousel")
        bubbles = m["contents"]["contents"]
        self.assertEqual(len(bubbles), 3)
        self.assertIn("美安事業提醒 1/3", list(texts(bubbles[0])))
        self.assertIn("⏰ 倒數提醒", list(texts(bubbles[2])))   # title repeats on a split section
        shown = [x for b in bubbles for x in texts(b) if x.startswith("匿名")]
        self.assertEqual(len(shown), 30)

    def test_twelve_fit_in_one_bubble(self):
        people = tuple(e(f"匿名{i}", 3, member=f"m{i}") for i in range(12))
        self.assertEqual(build_message(DayResult(DAY, 12, reminders=people))["contents"]["type"], "bubble")

    def test_bubble_cap(self):
        people = tuple(e(f"匿名{i}", 3, member=f"m{i}") for i in range(12 * 13))
        m = build_message(DayResult(DAY, len(people), reminders=people))
        self.assertEqual(len(m["contents"]["contents"]), 12)
        self.assertIn("其餘請見美安後台", list(texts(m["contents"]["contents"][-1])))

    def test_button_and_json_serializable(self):
        m = build_message(DayResult(DAY, 1, reminders=(e("匿名甲", 3),)))
        self.assertEqual(m["contents"]["footer"]["contents"][1]["action"]["uri"], "https://tw.unfranchise.com/")
        json.dumps(m, ensure_ascii=False)
        self.assertLessEqual(len(m["altText"]), 400)

    def test_empty_result(self):
        m = build_message(DayResult(DAY, 0))
        self.assertIn("目前沒有預警", list(texts(m)))


if __name__ == "__main__":
    unittest.main()
