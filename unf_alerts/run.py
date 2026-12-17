"""Command line entry for the scheduler.

    python -m unf_alerts.run            # daily run (idempotent; safe to trigger often)
    python -m unf_alerts.run --status   # show health without querying

Private files live in $UNF_HOME (default ~/.unf-alerts), never in this folder:
    cookies.json   {"cookie-name": "value"} exported from a logged-in browser session
    line.json      optional {"token": "...", "to": "<admin userId or groupId>"}
    state.json, run.log   written by this program
"""
import json
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from .notify import Chain, LinePush, LogNotifier
from .runner import run_once
from .login import make_session, read_cookie_file
from .source import LoginRequired, fetch_report
from .state import Store, default_home

TAIPEI = ZoneInfo("Asia/Taipei")
EXIT = {"ok": 0, "already-done": 0, "too-early": 0, "failed": 1, "login-required": 2}


def _private_json(path):
    if not path.exists():
        return None
    if path.stat().st_mode & 0o077:
        raise PermissionError(f"{path.name} must be private (chmod 600)")
    return json.loads(path.read_text("utf-8"))


def status(store: Store) -> int:
    state = store.load()
    print("last_success:", state.get("last_success") or "never")
    print("failures:", state.get("failures", 0), state.get("last_error") or "")
    print("unsent message:", "yes" if state.get("pending") or state.get("alert") else "no")
    return 0


def main(argv) -> int:
    home = default_home()
    store = Store(home)
    if "--status" in argv:
        return status(store)

    import requests

    log = LogNotifier(store.root / "run.log")
    line = _private_json(store.root / "line.json")
    client = requests.Session()
    notify, quota = log, None
    if line:
        notify, quota = Chain(log, LinePush(line["token"], line["to"], client)), (line["token"], client)

    def fetch():
        try:
            cookies = read_cookie_file(store.root / "cookies.json")
        except (OSError, ValueError):  # unreadable or too-open file: re-importing fixes it
            cookies = None
        if not cookies:
            raise LoginRequired
        return fetch_report(make_session(cookies))

    result = run_once(datetime.now(TAIPEI), fetch, notify, store, quota=quota)
    print(result)
    return EXIT[result]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
