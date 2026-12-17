"""LINE Flex message for one day's result. Pure function, no Home Assistant."""
from __future__ import annotations

from datetime import date

from .rules import DayResult

RED, BLUE, GREEN, GRAY = "#D93025", "#1F3A8A", "#188038", "#666666"
BACKOFFICE = "https://tw.unfranchise.com/"
WEEKDAY = "一二三四五六日"
MAX_ROWS = 12       # people per bubble before switching to a carousel
MAX_BUBBLES = 12    # LINE's carousel limit


def _md(d: date) -> str:
    return f"{d.month}/{d.day}"


def _text(text, **kw) -> dict:
    return {"type": "text", "text": text, "wrap": True, **kw}


def _person(entry, mode: str) -> dict:
    """One person: name with a right-hand note, then one gray line per reason."""
    if mode == "resolved":
        return _text(entry.name, color=GREEN, size="sm")
    note = {"countdown": f"剩 {entry.days_left} 天",
            "added": f"{_md(entry.due)} · 剩 {entry.days_left} 天",
            "changed": _md(entry.due), "last": ""}[mode]
    top = [_text(entry.name, weight="bold", size="sm", flex=3)]
    if note:
        top.append(_text(note, size="sm", align="end", color=RED if mode == "last" else "#333333", flex=2))
    rows = [{"type": "box", "layout": "horizontal", "contents": top}]
    rows += [_text(r, size="xs", color=GRAY) for r in entry.reasons]
    return {"type": "box", "layout": "vertical", "spacing": "xs", "margin": "md", "contents": rows}


def _sections(result: DayResult) -> list:
    """[(title, color, mode, entries)] in display order; empty ones are left out."""
    last = tuple(e for e in result.reminders if e.days_left == 0)
    rest = tuple(e for e in result.reminders if e.days_left != 0)
    added_title = "🆕 本期預警名單" if result.new_period else "🆕 新增預警"
    items = [("🚨 今天是最後一天", RED, "last", last), ("⏰ 倒數提醒", "#B26A00", "countdown", rest),
             (added_title, BLUE, "added", result.added), ("🔄 原因變更", BLUE, "changed", result.changed),
             ("✅ 預警解除", GREEN, "resolved", result.resolved)]
    return [s for s in items if s[3]]


def _alt_text(result: DayResult) -> str:
    last = sum(e.days_left == 0 for e in result.reminders)
    counting = len(result.reminders) - last
    parts = []
    if last:
        parts.append(f"🚨 {last} 人今天最後一天" + (f"、{counting} 人倒數中" if counting else ""))
    elif counting:
        parts.append(f"⏰ {counting} 人倒數中")
    if result.added:
        parts.append(f"🆕 本期預警 {len(result.added)} 人" if result.new_period
                     else f"🆕 新增 {len(result.added)} 人預警")
    if result.changed:
        parts.append(f"🔄 {len(result.changed)} 人原因變更")
    if result.resolved:
        parts.append(f"✅ {len(result.resolved)} 人預警解除")
    return ("、".join(parts) or "目前沒有需要提醒的事項")[:400]


def _pages(sections: list) -> list:
    """Split sections into pages of at most MAX_ROWS people; a split section repeats its title."""
    pages, current, room = [], [], MAX_ROWS
    for title, color, mode, entries in sections:
        entries = list(entries)
        while entries:
            if room == 0:
                pages.append(current)
                current, room = [], MAX_ROWS
            chunk, entries = entries[:room], entries[room:]
            current.append((title, color, mode, chunk))
            room -= len(chunk)
    if current:
        pages.append(current)
    return pages or [[]]


def _bubble(page: list, day: date, urgent: bool, count: int, label: str) -> dict:
    body = []
    for title, color, mode, entries in page:
        body.append(_text(title, weight="bold", color=color, margin="lg" if body else "none"))
        body += [_person(e, mode) for e in entries]
    if not body:
        body = [_text("目前沒有預警", color=GRAY)]
    header = {"type": "box", "layout": "horizontal", "backgroundColor": RED if urgent else BLUE,
              "paddingAll": "md", "contents": [
                  _text("美安事業提醒" + label, weight="bold", color="#FFFFFF", flex=3),
                  _text(f"{_md(day)}（{WEEKDAY[day.weekday()]}）", color="#FFFFFF", size="sm",
                        align="end", flex=2)]}
    footer = {"type": "box", "layout": "vertical", "spacing": "sm", "contents": [
        _text(f"目前預警 {count} 人 · 請以官方後台為準", size="xs", color=GRAY, align="center"),
        {"type": "button", "style": "primary", "height": "sm",
         "action": {"type": "uri", "label": "開啟美安後台", "uri": BACKOFFICE}}]}
    return {"type": "bubble", "header": header, "footer": footer,
            "body": {"type": "box", "layout": "vertical", "contents": body}}


def build_message(result: DayResult) -> dict:
    sections = _sections(result)
    urgent = any(e.days_left == 0 for e in (*result.added, *result.changed, *result.reminders))
    pages = _pages(sections)
    cut = len(pages) > MAX_BUBBLES
    pages = pages[:MAX_BUBBLES]
    bubbles = [_bubble(p, result.day, urgent, result.count, f" {i}/{len(pages)}" if len(pages) > 1 else "")
               for i, p in enumerate(pages, 1)]
    if cut:
        bubbles[-1]["body"]["contents"].append(_text("其餘請見美安後台", size="xs", color=GRAY, margin="lg"))
    contents = bubbles[0] if len(bubbles) == 1 else {"type": "carousel", "contents": bubbles}
    return {"type": "flex", "altText": _alt_text(result), "contents": contents}
