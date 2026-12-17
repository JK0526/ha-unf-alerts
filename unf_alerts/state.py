"""Private on-disk state. Holds member IDs, so it must live outside the shared folder."""
import json
import os
import tempfile
from datetime import date
from pathlib import Path

from .rules import Baseline, Report, Warning

PROJECT = Path(__file__).resolve().parent.parent


def default_home() -> Path:
    return Path(os.environ.get("UNF_HOME") or Path.home() / ".unf-alerts")


def _encode(baseline: Baseline) -> dict:
    return {
        "scope": baseline.report.scope,
        "day": baseline.day.isoformat(),
        "people": {k: {"due": w.due.isoformat(), "codes": sorted(w.codes)}
                   for k, w in baseline.report.people.items()},
        "notified": sorted([k, d.isoformat(), s] for k, d, s in baseline.notified),
    }


def _decode(data: dict) -> Baseline:
    people = {k: Warning(date.fromisoformat(v["due"]), frozenset(v["codes"]))
              for k, v in data["people"].items()}
    return Baseline(Report(data["scope"], people), date.fromisoformat(data["day"]),
                    frozenset((k, date.fromisoformat(d), s) for k, d, s in data["notified"]))


class Store:
    def __init__(self, root):
        self.root = Path(root).expanduser().resolve()
        if self.root == PROJECT or PROJECT in self.root.parents:
            raise ValueError("state directory must be outside the project folder")
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.root / "state.json"

    def load(self) -> dict:
        """Return state with the baseline decoded. A corrupt file raises, never resets."""
        if not self.path.exists():
            return {}
        data = json.loads(self.path.read_text("utf-8"))
        if data.get("baseline"):
            data["baseline"] = _decode(data["baseline"])
        return data

    def save(self, data: dict) -> None:
        out = dict(data)
        if out.get("baseline"):
            out["baseline"] = _encode(out["baseline"])
        fd, tmp = tempfile.mkstemp(dir=self.root, prefix=".state-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(out, handle, ensure_ascii=False, indent=1)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
