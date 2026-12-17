"""Purge-warning rules. Pure Python: no Home Assistant, network or file access.

Reminder schedule for each person, decided 2026-12-17:
  * first appearance (or a new period)          -> added
  * reason or due date changed                  -> changed
  * 8-14 days before the purge date             -> one reminder (caught up if a day was missed)
  * 1-7 days before                             -> a reminder every day
  * on the purge date                           -> last-day reminder
  * gone from the report before the purge date  -> resolved
  * purge date passed                           -> expired (shown in HA, never broadcast)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

REASONS = {"B": "未達個人點數要求", "F": "尚未完成季度 1000 表格"}
EARLY_STAGE = 14   # one reminder somewhere in days 8..14
DAILY_FROM = 7     # a reminder every day from 7 days before to the purge date
EMPTY = re.compile(r"無符合資料|沒有資料|查無資料|No (?:records(?: found)?|data)\.?", re.I)


@dataclass(frozen=True)
class Warning:
    name: str
    due: date
    codes: frozenset

    def same_case(self, other: "Warning") -> bool:
        """Name spelling may vary; only the date and the reasons matter."""
        return self.due == other.due and self.codes == other.codes


@dataclass(frozen=True)
class Report:
    scope: str
    people: dict  # member id -> Warning


@dataclass(frozen=True)
class Entry:
    member: str
    name: str
    due: date
    codes: tuple
    days_left: int

    @property
    def reasons(self) -> list:
        return [REASONS[c] for c in self.codes]


@dataclass(frozen=True)
class DayResult:
    day: date
    count: int                 # people still in time to act (purge date not passed)
    added: tuple = ()
    changed: tuple = ()
    reminders: tuple = ()
    resolved: tuple = ()
    expired: tuple = ()        # never broadcast
    new_period: bool = False

    @property
    def has_news(self) -> bool:
        """True when the day deserves a broadcast."""
        return bool(self.added or self.changed or self.reminders or self.resolved)


@dataclass(frozen=True)
class Baseline:
    report: Report
    day: date
    notified: frozenset = field(default_factory=frozenset)  # (member, due, stage)


def stage(days_left: int) -> Optional[int]:
    if 0 <= days_left <= DAILY_FROM:
        return days_left
    if days_left <= EARLY_STAGE and days_left > DAILY_FROM:
        return EARLY_STAGE
    return None


def _date(text: str) -> date:
    if not re.fullmatch(r"\d{4}[-/]\d{2}[-/]\d{2}", text):
        raise ValueError("invalid report date")
    return date.fromisoformat(text.replace("/", "-"))


def parse_tables(scope: str, tables: list) -> Report:
    """Turn the report's tables into a Report. Anything ambiguous raises ValueError,
    so a broken page can never look like an empty list (which would resolve everyone)."""
    required = {"姓名", "超連鎖®編號", "為什麼"}
    details = [t for t in tables if required <= set(t["headers"])]
    if not scope.strip() or len(details) != 1:
        raise ValueError("invalid scope or detail table")
    headers, rows = details[0]["headers"], details[0]["rows"]
    if len(headers) != len(set(headers)) or not rows:
        raise ValueError("ambiguous table")
    if len(rows) == 1 and len(rows[0]) == 1 and EMPTY.fullmatch(rows[0][0]):
        return Report(scope, {})

    dates = set()
    for table in tables:
        if "點數歸零 日期" in table["headers"]:
            column = table["headers"].index("點數歸零 日期")
            for row in table["rows"]:
                if len(row) > column and row[column]:
                    dates.add(_date(row[column]))
    people = {}
    for values in rows:
        if len(values) != len(headers):
            raise ValueError("incomplete detail row")
        row = dict(zip(headers, values))
        key, name = row["超連鎖®編號"].strip(), row["姓名"].strip()
        if not key or not name:
            raise ValueError("missing identity")
        reason = row["為什麼"].strip()
        if not re.fullmatch(r"[BF](?:[\s,、/／]*[BF])*", reason):
            raise ValueError("unknown reason code")
        codes = frozenset(reason).intersection(REASONS)
        value = row.get("點數歸零", "").strip()
        if not value and len(dates) != 1:
            raise ValueError("missing or ambiguous due date")
        due = _date(value) if value else next(iter(dates))
        prior = people.get(key)
        if prior and (prior.name != name or prior.due != due):
            raise ValueError("inconsistent rows for one member")
        people[key] = Warning(name, due, codes | prior.codes if prior else codes)
    return Report(scope, people)


def _entry(key: str, w: Warning, day: date) -> Entry:
    return Entry(key, w.name, w.due, tuple(sorted(w.codes)), (w.due - day).days)


def _order(entries) -> tuple:
    return tuple(sorted(entries, key=lambda e: (e.days_left, e.name, e.member)))


def compare(report: Report, day: date, previous: Optional[Baseline] = None):
    """Return (DayResult, proposed Baseline). Nothing is committed here: the caller
    saves the baseline only after the result has been handled."""
    if previous and day < previous.day:
        raise ValueError("out-of-order report")
    new_period = previous is None or previous.report.scope != report.scope
    old = {} if new_period else previous.report.people
    people = report.people

    # Keep reminder markers only for people still listed with the same purge date.
    keep = set() if new_period else {
        m for m in previous.notified if m[0] in people and people[m[0]].due == m[1]}
    added, changed, reminders, expired = [], [], [], []
    for key, current in people.items():
        entry = _entry(key, current, day)
        if entry.days_left < 0:
            expired.append(entry)
            continue
        step = stage(entry.days_left)
        marker = (key, current.due, step)
        if key not in old:
            added.append(entry)
        elif not old[key].same_case(current):
            changed.append(entry)
        elif step is not None and marker not in keep:
            reminders.append(entry)
        if step is not None:
            keep.add(marker)  # an added/changed card already shows the countdown

    resolved, gone = [], []
    for key, item in old.items():
        if key in people:
            continue
        entry = _entry(key, item, day)
        (resolved if entry.days_left >= 0 else gone).append(entry)
    expired.extend(gone)

    result = DayResult(
        day=day, count=len(people) - sum(e.member in people for e in expired),
        added=_order(added), changed=_order(changed), reminders=_order(reminders),
        resolved=_order(resolved), expired=_order(expired), new_period=new_period)
    return result, Baseline(report, day, frozenset(keep))
