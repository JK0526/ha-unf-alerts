"""Persistent state kept in HA's .storage (never in the repo)."""
from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN


def _default() -> dict[str, Any]:
    return {
        "cookies": {},
        "login": {"since": None, "history": []},
        "baseline": None,
        "last_success": None,
        "last_success_at": None,
        "last_result": None,
        "outbox": [],
        "alerts_sent": {},
    }


class UnfStore:
    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store = Store(hass, 1, f"{DOMAIN}.{entry_id}")
        self.data: dict[str, Any] = _default()

    async def async_load(self) -> None:
        loaded = await self._store.async_load()
        if isinstance(loaded, dict):
            self.data = _default() | loaded

    async def async_save(self) -> None:
        await self._store.async_save(self.data)

    async def async_remove(self) -> None:
        await self._store.async_remove()
