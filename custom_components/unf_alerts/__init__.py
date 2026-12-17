"""UnFranchise Alerts: daily purge-warning report with LINE reminders."""
from __future__ import annotations

import logging
import re

import voluptuous as vol
from aiohttp import web
from homeassistant.components import webhook
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.start import async_at_started

from .const import CONF_WEBHOOK_ID, DOMAIN, OPT_REMOTE_LOGIN, PLATFORMS
from .scheduler import Scheduler
from .storage import UnfStore

_LOGGER = logging.getLogger(__name__)
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
# Same rules as the old Mac version: RFC token names, printable values without spaces.
COOKIE_NAME = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+")
COOKIE_VALUE = re.compile(r"[\x21-\x7e]*")

type UnfConfigEntry = ConfigEntry[Scheduler]


def _scheduler(hass: HomeAssistant) -> Scheduler:
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        return entry.runtime_data
    raise ServiceValidationError("美安預警整合尚未設定")


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    async def query_now(call: ServiceCall) -> None:
        scheduler = _scheduler(hass)
        await scheduler.async_query_now()
        if call.data.get("send_to_me"):
            await scheduler.async_send_to_me()

    async def send_to_me(call: ServiceCall) -> None:
        await _scheduler(hass).async_send_to_me()

    hass.services.async_register(
        DOMAIN, "query_now", query_now, vol.Schema({vol.Optional("send_to_me", default=False): cv.boolean}))
    hass.services.async_register(DOMAIN, "send_to_me", send_to_me, vol.Schema({}))
    return True


def parse_cookies(payload: object) -> dict[str, str] | None:
    """Validate the webhook body; None when it is not a plain name->value mapping."""
    cookies = payload.get("cookies") if isinstance(payload, dict) else None
    if not isinstance(cookies, dict) or not 0 < len(cookies) <= 50:
        return None
    for name, value in cookies.items():
        if not (isinstance(name, str) and isinstance(value, str)
                and COOKIE_NAME.fullmatch(name) and COOKIE_VALUE.fullmatch(value)):
            return None
    return dict(cookies)


async def async_setup_entry(hass: HomeAssistant, entry: UnfConfigEntry) -> bool:
    store = UnfStore(hass, entry.entry_id)
    await store.async_load()
    scheduler = Scheduler(hass, entry, store)
    entry.runtime_data = scheduler
    await scheduler.async_start()

    async def handle_webhook(hass: HomeAssistant, webhook_id: str, request: web.Request) -> web.Response:
        try:
            cookies = parse_cookies(await request.json())
        except ValueError:
            cookies = None
        if cookies is None:
            return web.json_response({"ok": False, "message": "資料格式錯誤"}, status=400)
        status, body = await scheduler.async_apply_cookies(cookies)
        return web.json_response(body, status=status)

    webhook.async_register(hass, DOMAIN, "美安重新登入", entry.data[CONF_WEBHOOK_ID], handle_webhook,
                           local_only=not entry.options.get(OPT_REMOTE_LOGIN, False),
                           allowed_methods=["POST"])
    entry.async_on_unload(lambda: webhook.async_unregister(hass, entry.data[CONF_WEBHOOK_ID]))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload))

    @callback
    def started(hass: HomeAssistant) -> None:
        entry.async_create_background_task(hass, scheduler.async_startup_catch_up(), "unf_alerts_startup")

    entry.async_on_unload(async_at_started(hass, started))
    return True


async def _reload(hass: HomeAssistant, entry: UnfConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: UnfConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        await entry.runtime_data.async_stop()
    return ok


async def async_remove_entry(hass: HomeAssistant, entry: UnfConfigEntry) -> None:
    await UnfStore(hass, entry.entry_id).async_remove()
