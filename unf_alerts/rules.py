"""Domain rules for the review build. No credentials, network or persistent state."""
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

REMIND = (0, 1, 3, 7, 14)
REASONS = {"B": "未達個人點數要求", "F": "尚未完成季度 1000 表格"}
EMPTY = re.compile(r"無符合資料|沒有資料|查無資料|No (?:records(?: found)?|data)\.?", re.I)


@dataclass(frozen=True)
class Warning:
    due: date
    codes: frozenset[str]


@dataclass(frozen=True)
class Report:
    scope: str = field(repr=False)
    people: dict[str, Warning] = field(repr=False)


@dataclass(frozen=True)
class Summary:
    count: int
    baseline: bool
    added: int
    changed: int
    resolved: int
    reminders: int


@dataclass(frozen=True)
class Baseline:
    report: Report = field(repr=False)
    day: date
    notified: frozenset[tuple[str, date, int]] = field(repr=False)


def _date(text: str) -> date:
    if not re.fullmatch(r"\d{4}[-/]\d{2}[-/]\d{2}", text):
        raise ValueError("invalid report date")
    return date.fromisoformat(text.replace("/", "-"))


def parse_tables(scope: str, tables: list) -> Report:
    """Only a verified empty report may resolve warnings. Do not retain names."""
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
    people, names = {}, {}
    for values in rows:
        if len(values) != len(headers):
            raise ValueError("incomplete detail row")
        row = dict(zip(headers, values))
        key, name = row["超連鎖®編號"].strip(), row["姓名"].strip()
        if not key or not name or names.setdefault(key, name) != name:
            raise ValueError("missing or inconsistent identity")
        reason = row["為什麼"].strip()
        if not re.fullmatch(r"[BF](?:[\s,、/／]*[BF])*", reason):
            raise ValueError("unknown reason code")
        codes = frozenset(reason).intersection(REASONS)
        value = row.get("點數歸零", "").strip()
        if not value and len(dates) != 1:
            raise ValueError("missing or ambiguous due date")
        due = _date(value) if value else next(iter(dates))
        prior = people.get(key)
        if prior and prior.due != due:
            raise ValueError("conflicting due dates")
        people[key] = Warning(due, codes | prior.codes if prior else codes)
    return Report(scope, people)


def compare(report: Report, day: date, previous: Optional[Baseline] = None):
    """Return an anonymous summary and a proposed baseline, without committing it."""
    if previous and day < previous.day:
        raise ValueError("out-of-order report")
    first = previous is None or previous.report.scope != report.scope
    old = {} if first else previous.report.people
    seen = set() if first else set(previous.notified)
    people = report.people
    keep = {item for item in seen if item[0] in people and people[item[0]].due == item[1]}
    added = changed = reminders = 0
    for key, current in people.items():
        if not first and key not in old:
            added += 1
        elif key in old and old[key] != current:
            changed += 1
        days = (current.due - day).days
        step = next((n for n in REMIND if 0 <= days <= n), None)
        if step is not None:
            marker = (key, current.due, step)
            if marker not in keep:
                reminders += 1
                keep.add(marker)
    resolved = sum(key not in people and item.due >= day for key, item in old.items())
    result = Summary(len(people), first, added, changed, resolved, reminders)
    return result, Baseline(report, day, frozenset(keep))
