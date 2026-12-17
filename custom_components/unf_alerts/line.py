"""LINE Messaging API calls (token check, broadcast, push)."""
from __future__ import annotations

import asyncio

import aiohttp

from .const import LINE_BASE


async def verify_token(session: aiohttp.ClientSession, token: str) -> bool | None:
    """True = valid, False = rejected, None = could not reach LINE."""
    try:
        async with session.get(f"{LINE_BASE}/info", headers={"Authorization": f"Bearer {token}"}) as r:
            if r.status == 200:
                return True
            return False if r.status in (401, 403) else None
    except (aiohttp.ClientError, asyncio.TimeoutError):
        return None


async def send(session: aiohttp.ClientSession, token: str, item: dict, admin_user: str | None) -> bool:
    """Send one outbox item. 200 and 409 (same retry key already accepted) count as delivered."""
    payload = {"messages": [item["message"]]}
    if item["kind"] == "push":
        if not admin_user:
            return False
        url, payload["to"] = f"{LINE_BASE}/message/push", admin_user
    else:
        url = f"{LINE_BASE}/message/broadcast"
    headers = {"Authorization": f"Bearer {token}", "X-Line-Retry-Key": item["retry_key"]}
    try:
        async with session.post(url, json=payload, headers=headers) as r:
            return r.status in (200, 409)
    except (aiohttp.ClientError, asyncio.TimeoutError):
        return False
