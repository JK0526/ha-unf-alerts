"""Daily flow, retries, login handling, alerts and outbox delivery."""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import date, datetime, time, timedelta
from typing import Any

import aiohttp
from homeassistant.components import persistent_notification
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from . import line
from .const import (
    CONF_ADMIN_USER, CONF_TOKEN, DEFAULT_LOGIN_TIME, DEFAULT_QUERY_TIME, DOMAIN,
    FAILURE_ALERT_HOUR, HISTORY_LIMIT, KEEPALIVE_EVERY_MIN, OPT_KEEPALIVE, OPT_LOGIN_TIME,
    OPT_NOTIFY, OPT_QUERY_TIME, RETRY_EVERY_MIN, RETRY_UNTIL_HOUR, TZ, signal)
from .core import codec
from .core.card import build_message
from .core.report import LoginRequired, NetworkFailure, check_login, fetch_report
from .core.rules import REASONS, DayResult, Entry, Report, compare
from .session import UnfSession
from .storage import UnfStore

_LOGGER = logging.getLogger(__name__)
NETWORK_ERRORS = (NetworkFailure, aiohttp.ClientError, asyncio.TimeoutError)


def _parse_time(text: str, default: str) -> time:
    try:
        return time.fromisoformat(text or default)
    except ValueError:
        return time.fromisoformat(default)


def people_view(report: Report, day: date) -> list[dict[str, Any]]:
    out = []
    for key, w in report.people.items():
        left = (w.due - day).days
        out.append({"name": w.name, "reasons": [REASONS[c] for c in sorted(w.codes)],
                    "due": w.due.isoformat(), "days_left": left,
                    "status": "expired" if left < 0 else "last_day" if left == 0 else "active"})
    return sorted(out, key=lambda p: (p["days_left"], p["name"]))


class Scheduler:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, store: UnfStore) -> None:
        self.hass, self.entry, self.store = hass, entry, store
        self.session: UnfSession | None = None
        self.logged_in = False
        self._lock = asyncio.Lock()
        self._unsub = None
        self._last_keepalive: datetime | None = None
        self._last_attempt: datetime | None = None
        self._login_checked: date | None = None
        self._attempt_failed_day: date | None = None

    # ---- clock -------------------------------------------------------------
    @staticmethod
    def now() -> datetime:
        return dt_util.utcnow().astimezone(TZ)

    def _opt_time(self, key: str, default: str) -> time:
        return _parse_time(self.entry.options.get(key, default), default)

    @property
    def data(self) -> dict[str, Any]:
        return self.store.data

    def _succeeded_today(self, today: date) -> bool:
        return self.data["last_success"] == today.isoformat()

    # ---- lifecycle ---------------------------------------------------------
    async def async_start(self) -> None:
        cookies = self.data["cookies"]
        self.session = UnfSession(self.hass, cookies)
        self.logged_in = bool(cookies) and self.data["login"]["since"] is not None
        if not cookies:
            self._request_reauth()
        self._unsub = async_track_time_interval(self.hass, self._tick, timedelta(minutes=1))

    async def async_stop(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None
        if self.session:
            await self.session.close()
            self.session = None

    @callback
    def _notify_entities(self) -> None:
        async_dispatcher_send(self.hass, signal(self.entry.entry_id))

    async def async_startup_catch_up(self) -> None:
        """After HA start: resend the outbox and run today's query if it is overdue."""
        await self._catch_up()

    async def _catch_up(self) -> None:
        now = self.now()
        await self._flush_outbox()
        if (self.logged_in and now.time() >= self._opt_time(OPT_QUERY_TIME, DEFAULT_QUERY_TIME)
                and not self._succeeded_today(now.date())):
            await self.async_run_daily()

    # ---- periodic tick (Asia/Taipei clock) ----------------------------------
    async def _tick(self, _now: datetime | None = None) -> None:
        now = self.now()
        today, clock = now.date(), now.time()
        if self.entry.options.get(OPT_KEEPALIVE, True) and self.logged_in and (
                self._last_keepalive is None
                or now - self._last_keepalive >= timedelta(minutes=KEEPALIVE_EVERY_MIN)):
            self._last_keepalive = now
            await self._flush_outbox()
            await self.async_check_login()
        if clock >= self._opt_time(OPT_LOGIN_TIME, DEFAULT_LOGIN_TIME) and self._login_checked != today:
            self._login_checked = today
            if self.logged_in:
                await self.async_check_login()
        query_at = self._opt_time(OPT_QUERY_TIME, DEFAULT_QUERY_TIME)
        if (self.logged_in and query_at <= clock < time(RETRY_UNTIL_HOUR)
                and not self._succeeded_today(today)
                and (self._last_attempt is None or self._last_attempt.date() != today
                     or now - self._last_attempt >= timedelta(minutes=RETRY_EVERY_MIN))):
            await self._flush_outbox()
            await self.async_run_daily()
        if (clock >= time(FAILURE_ALERT_HOUR) and self.logged_in
                and self._attempt_failed_day == today and not self._succeeded_today(today)):
            await self._alert("query_failed", "美安查詢失敗：今天仍未查詢成功，系統會每 30 分鐘重試。")
        self._notify_entities()

    # ---- login -------------------------------------------------------------
    async def async_check_login(self) -> bool:
        try:
            await check_login(self.session.http)
        except LoginRequired:
            await self._login_lost()
            return False
        except NETWORK_ERRORS:
            return self.logged_in
        except ValueError:
            _LOGGER.warning("Login check: unexpected page format")
            return self.logged_in
        self._remember_cookies()
        return True

    def _remember_cookies(self) -> None:
        cookies = self.session.cookies()
        if cookies and cookies != self.data["cookies"]:
            self.data["cookies"] = cookies
            self.hass.async_create_task(self.store.async_save())

    def _request_reauth(self) -> None:
        self.entry.async_start_reauth(self.hass)

    def _close_login_period(self, now: datetime) -> None:
        login = self.data["login"]
        if login["since"]:
            since = datetime.fromisoformat(login["since"])
            login["history"].append({"since": login["since"], "until": now.isoformat(),
                                     "days": round((now - since).total_seconds() / 86400, 1)})
            login["history"] = login["history"][-HISTORY_LIMIT:]
        login["since"] = None

    async def _login_lost(self) -> None:
        if not self.logged_in and self.data["login"]["since"] is None:
            return
        self.logged_in = False
        self._close_login_period(self.now())
        await self.store.async_save()
        await self._alert("login", "美安登入已失效，請在 Mac 雙擊「美安重新登入.command」重新登入。")
        self._request_reauth()
        self._notify_entities()

    async def async_apply_cookies(self, cookies: dict[str, str]) -> tuple[int, dict]:
        """Webhook entry: adopt new cookies only if the site accepts them."""
        candidate = UnfSession(self.hass, cookies)
        try:
            await check_login(candidate.http)
        except LoginRequired:
            await candidate.close()
            return 400, {"ok": False, "message": "這組登入無效或已過期"}
        except (*NETWORK_ERRORS, ValueError):
            await candidate.close()
            return 502, {"ok": False, "message": "HA 無法連到美安網站"}
        async with self._lock:
            old, self.session = self.session, candidate
            if old:
                await old.close()
            now = self.now()
            self._close_login_period(now)
            self.data["login"]["since"] = now.isoformat()
            self.data["cookies"] = candidate.cookies()
            self.logged_in = True
            await self.store.async_save()
        for flow in self.hass.config_entries.flow.async_progress_by_handler(
                DOMAIN, match_context={"source": SOURCE_REAUTH}):
            self.hass.config_entries.flow.async_abort(flow["flow_id"])
        persistent_notification.async_dismiss(self.hass, self._notification_id("login"))
        self._notify_entities()
        self.entry.async_create_background_task(self.hass, self._catch_up(), "unf_alerts_catch_up")
        return 200, {"ok": True, "message": "已更新登入"}

    # ---- daily query -------------------------------------------------------
    async def async_run_daily(self) -> bool:
        async with self._lock:
            now = self.now()
            today = now.date()
            self._last_attempt = now
            try:
                report = await fetch_report(self.session.http)
                baseline = codec.decode(self.data["baseline"]) if self.data["baseline"] else None
                result, new_baseline = compare(report, today, baseline)
            except LoginRequired:
                await self._login_lost()
                return False
            except NETWORK_ERRORS as error:
                _LOGGER.warning("Daily query failed: %s", type(error).__name__)
                self._attempt_failed_day = today
                return False
            except ValueError as error:
                _LOGGER.warning("Daily query: unexpected report (%s)", type(error).__name__)
                self._attempt_failed_day = today
                await self._alert("format", "美安報表格式異常，可能網站改版，請檢查。")
                return False
            self._remember_cookies()
            if result.has_news:
                self.data["outbox"].append({
                    "kind": "broadcast", "retry_key": str(uuid.uuid4()),
                    "message": build_message(result), "created": now.isoformat()})
            self.data["baseline"] = codec.encode(new_baseline)
            self.data["last_success"] = today.isoformat()
            self.data["last_success_at"] = now.isoformat()
            self.data["last_result"] = self._last_result(report, result, now, manual=False)
            self._attempt_failed_day = None
            await self.store.async_save()      # baseline and outbox together, before sending
            await self._flush_outbox_locked()
            self._notify_entities()
            _LOGGER.info("Daily query done: %s warnings, news=%s", result.count, result.has_news)
            return True

    async def async_query_now(self) -> None:
        """Manual query: refreshes the display only; never touches baseline or reminders."""
        async with self._lock:
            now = self.now()
            try:
                report = await fetch_report(self.session.http)
                baseline = codec.decode(self.data["baseline"]) if self.data["baseline"] else None
                result, _ = compare(report, now.date(), baseline)
            except LoginRequired:
                await self._login_lost()
                raise HomeAssistantError("美安登入已失效，請重新登入") from None
            except NETWORK_ERRORS as error:
                raise HomeAssistantError("無法連到美安網站") from error
            except ValueError as error:
                raise HomeAssistantError("美安報表格式異常") from error
            self.data["last_result"] = self._last_result(report, result, now, manual=True)
            await self.store.async_save()
            self._notify_entities()

    @staticmethod
    def _last_result(report: Report, result: DayResult, now: datetime, manual: bool) -> dict:
        return {"checked_at": now.isoformat(), "manual": manual, "count": result.count,
                "people": people_view(report, now.date())}

    async def async_send_to_me(self) -> None:
        admin = self.entry.data.get(CONF_ADMIN_USER)
        last = self.data["last_result"]
        if not admin:
            raise HomeAssistantError("尚未設定管理者 LINE userId")
        if not last:
            raise HomeAssistantError("尚無查詢結果")
        day = date.fromisoformat(last["checked_at"][:10])
        entries = tuple(
            Entry(str(i), p["name"], date.fromisoformat(p["due"]),
                  tuple(c for c, r in REASONS.items() if r in p["reasons"]), p["days_left"])
            for i, p in enumerate(last["people"]) if p["days_left"] >= 0)
        message = build_message(DayResult(day=day, count=last["count"], reminders=entries))
        item = {"kind": "push", "retry_key": str(uuid.uuid4()), "message": message,
                "created": self.now().isoformat()}
        if not await line.send(async_get_clientsession(self.hass), self.entry.data[CONF_TOKEN],
                               item, admin):
            raise HomeAssistantError("LINE 發送失敗")

    # ---- outbox & alerts ---------------------------------------------------
    async def _flush_outbox(self) -> None:
        async with self._lock:
            await self._flush_outbox_locked()

    async def _flush_outbox_locked(self) -> None:
        if not self.data["outbox"]:
            return
        http = async_get_clientsession(self.hass)
        remaining, failed = [], False
        for item in self.data["outbox"]:
            if await line.send(http, self.entry.data[CONF_TOKEN], item,
                               self.entry.data.get(CONF_ADMIN_USER)):
                continue
            remaining.append(item)
            failed = True
        self.data["outbox"] = remaining
        await self.store.async_save()
        if failed:
            await self._alert("line_failed", "LINE 發送失敗，系統會在下次排程自動重送。")

    def _notification_id(self, kind: str) -> str:
        return f"{DOMAIN}_{self.entry.entry_id}_{kind}"

    async def _alert(self, kind: str, text: str) -> None:
        """System alert to the HA app (never LINE), at most once per kind per day."""
        today = self.now().date().isoformat()
        sent = self.data["alerts_sent"]
        if kind in sent.get(today, []):
            return
        self.data["alerts_sent"] = {today: [*sent.get(today, []), kind]}
        await self.store.async_save()
        last = self.data["last_success"] or "尚無"
        message = f"{text}\n上次成功查詢：{last}"
        service = self.entry.options.get(OPT_NOTIFY)
        if service:
            try:
                await self.hass.services.async_call(
                    "notify", service, {"title": "美安季度歸零預警", "message": message}, blocking=True)
                return
            except Exception:  # noqa: BLE001 - fall back to a persistent notification
                _LOGGER.warning("Notify service %s failed; using persistent notification", service)
        persistent_notification.async_create(
            self.hass, message, title="美安季度歸零預警", notification_id=self._notification_id(kind))
