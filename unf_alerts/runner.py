"""Idempotent daily run. Safe to trigger every few minutes: it acts at most once per day,
and keeps retrying (and catching up after sleep or reboot) until the day's query succeeds."""
import time
from datetime import datetime
from typing import Callable, Optional

from .preview import preview
from .rules import compare
from .source import LoginRequired, NetworkFailure
from .state import Store

START_HOUR = 9
ATTEMPTS = 3
BACKOFF = (30, 120)


def _fetch_with_retry(fetch, pause):
    for attempt in range(ATTEMPTS):
        try:
            return fetch()
        except (NetworkFailure, OSError):
            if attempt == ATTEMPTS - 1:
                raise
            pause(BACKOFF[min(attempt, len(BACKOFF) - 1)])


def _deliver(notify, state, store, key) -> bool:
    """Send state[key] if present. A failure keeps it for the next run."""
    text = state.get(key)
    if not text:
        return True
    try:
        notify(text)
    except Exception as error:  # noqa: BLE001 - any transport failure must keep the message
        state["last_notify_error"] = type(error).__name__
        store.save(state)
        return False
    state[key] = None
    state.pop("last_notify_error", None)
    store.save(state)
    return True


def run_once(now: datetime, fetch: Callable, notify: Callable[[str], None], store: Store,
             *, quota: Optional[tuple] = None, pause=time.sleep) -> str:
    """Return one of: too-early, already-done, ok, login-required, failed."""
    if now.hour < START_HOUR:
        return "too-early"
    day, today = now.date(), now.date().isoformat()
    state = store.load()
    _deliver(notify, state, store, "pending")
    _deliver(notify, state, store, "alert")
    if state.get("last_success") == today:
        return "already-done"

    reason = None
    try:
        report = _fetch_with_retry(fetch, pause)
    except LoginRequired:
        status, reason = "login-required", "登入已失效。請在瀏覽器重新登入後，執行 python -m unf_alerts.login --clipboard 更新。"
    except (NetworkFailure, OSError):
        status, reason = "failed", "網站連線失敗，稍後會自動重試。"
    except ValueError:
        status, reason = "failed", "報表格式異常，已中止且未更新基準，請檢查網站或程式。"
    else:
        summary, baseline = compare(report, day, state.get("baseline"))
        state.update(baseline=baseline, last_success=today, failures=0, last_error=None, alert=None,
                     pending=preview(day, summary, quota=quota))
        store.save(state)  # baseline and message are committed together
        _deliver(notify, state, store, "pending")
        return "ok"

    state["failures"] = state.get("failures", 0) + 1
    state["last_error"] = status
    state["last_attempt"] = now.isoformat(timespec="seconds")
    if state.get("alerted_day") != today:  # one alert a day, not one per retry
        last = state.get("last_success") or "從未成功"
        state["alerted_day"] = today
        state["alert"] = f"{preview(day, None)}\n{reason}\n上次成功查詢：{last}"
    store.save(state)
    _deliver(notify, state, store, "alert")
    return status
