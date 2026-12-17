"""JSON round-trip for the baseline, so Home Assistant's Store can keep it."""
from __future__ import annotations

from datetime import date

from .rules import Baseline, Report, Warning

VERSION = 2


def encode(baseline: Baseline) -> dict:
    return {
        "version": VERSION,
        "scope": baseline.report.scope,
        "day": baseline.day.isoformat(),
        "people": {k: {"name": w.name, "due": w.due.isoformat(), "codes": sorted(w.codes)}
                   for k, w in baseline.report.people.items()},
        "notified": sorted([m, d.isoformat(), s] for m, d, s in baseline.notified),
    }


def decode(data: dict) -> Baseline:
    if data.get("version") != VERSION:
        raise ValueError("unsupported baseline version")
    people = {k: Warning(v["name"], date.fromisoformat(v["due"]), frozenset(v["codes"]))
              for k, v in data["people"].items()}
    return Baseline(Report(data["scope"], people), date.fromisoformat(data["day"]),
                    frozenset((m, date.fromisoformat(d), s) for m, d, s in data["notified"]))
