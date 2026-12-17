"""aiohttp session with its own cookie jar, wrapped for core.report."""
from __future__ import annotations

import asyncio

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from yarl import URL

from .core.report import BASE, NetworkFailure, Reply

TIMEOUT = aiohttp.ClientTimeout(total=30)


class UnfSession:
    def __init__(self, hass: HomeAssistant, cookies: dict[str, str]) -> None:
        self._session = async_create_clientsession(
            hass, False, cookie_jar=aiohttp.CookieJar(unsafe=True), timeout=TIMEOUT)
        self._jar = self._session.cookie_jar
        self._jar.update_cookies(dict(cookies), URL(BASE))

    async def http(self, url, params=None, headers=None) -> Reply:
        """GET without following redirects; network problems become NetworkFailure."""
        try:
            async with self._session.get(
                    url, params=params, headers=headers, allow_redirects=False) as response:
                body = await response.read()
                return Reply(response.status, body, dict(response.headers))
        except (aiohttp.ClientError, asyncio.TimeoutError) as error:
            raise NetworkFailure(type(error).__name__) from error

    def cookies(self) -> dict[str, str]:
        morsels = self._jar.filter_cookies(URL(BASE))
        return {name: morsel.value for name, morsel in morsels.items()}

    async def close(self) -> None:
        await self._session.close()

