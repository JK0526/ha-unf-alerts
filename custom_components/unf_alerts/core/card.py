"""LINE Flex message for one day's result (pure function, no HA).

Phase 2 placeholder: a plain single bubble. Phase 4 replaces it with the full design.
"""
from __future__ import annotations

from .rules import DayResult

SECTIONS = (("last", "🚨 今天是最後一天"), ("reminders", "⏰ 倒數提醒"), ("added", "🆕 新增預警"),
            ("changed", "🔄 原因變更"), ("resolved", "✅ 預警解除"))


def build_message(result: DayResult) -> dict:
    last = tuple(e for e in result.reminders if e.days_left == 0)
    rest = tuple(e for e in result.reminders if e.days_left != 0)
    groups = {"last": last, "reminders": rest, "added": result.added,
              "changed": result.changed, "resolved": result.resolved}
    body = []
    for key, title in SECTIONS:
        if groups[key]:
            body.append({"type": "text", "text": title, "weight": "bold", "wrap": True})
            for e in groups[key]:
                body.append({"type": "text", "wrap": True, "size": "sm",
                             "text": f"{e.name}（{e.due.month}/{e.due.day}，剩 {e.days_left} 天）"
                                     + "、".join(e.reasons)})
    return {"type": "flex", "altText": f"美安事業提醒 {result.day.month}/{result.day.day}",
            "contents": {"type": "bubble",
                         "header": {"type": "box", "layout": "vertical", "contents": [
                             {"type": "text", "text": "美安事業提醒", "weight": "bold"}]},
                         "body": {"type": "box", "layout": "vertical", "spacing": "sm",
                                  "contents": body}}}
