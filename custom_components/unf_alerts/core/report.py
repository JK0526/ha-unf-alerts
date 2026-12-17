"""Query the purge-warning report through the website's normal report flow.

Transport-agnostic: the caller passes `http`, an async function
    await http(url, params=None, headers=None) -> Reply
that sends a GET with the logged-in cookies and does NOT follow redirects.
Home Assistant wraps aiohttp in it; tests pass a fake.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urljoin, urlsplit

from .rules import Report, parse_tables

HOST = "tw.unfranchise.com"
BASE = f"https://{HOST}/"
ENDPOINT = BASE + "index.cfm"
CRITERIA = ENDPOINT + "?action=reports.unfReportCriteria&reportName=purgeWarning"
LOGIN_PAGE = ENDPOINT + "?action=main.unfLogin"
FIELDS = ("distID", "extension", "leg", "volumeLocation", "volumeType", "cutoffDate",
          "accrualDate", "reportName")
DEFAULTS = re.compile(
    r"""defaultValues\['purgeWarning'\]\s*=\s*\$\.extend\(true,\s*\{'reportID':\s*"([^"]*)"\},\s*""")
RETRYABLE = {408, 429, 500, 502, 503, 504}


class LoginRequired(Exception):
    """The cookies are missing, expired or rejected. Only a human login fixes this."""


class NetworkFailure(Exception):
    """Temporary: worth retrying later the same day."""


class ReportFormatError(ValueError):
    """The site answered, but not in the shape we know. Do not retry blindly."""


@dataclass
class Reply:
    status: int
    body: bytes = b""
    headers: dict = field(default_factory=dict)

    def json(self):
        return json.loads(self.body)


def _soup(html):
    from bs4 import BeautifulSoup
    return BeautifulSoup(html, "html.parser")


def checked(reply: Reply) -> Reply:
    """Classify a reply: login page/redirect, temporary failure, or usable."""
    location = urlsplit(urljoin(BASE, reply.headers.get("Location", "")))
    actions = parse_qs(location.query).get("action", [])
    if 300 <= reply.status < 400:
        if location.netloc == HOST and any(a.lower().startswith("main.unflogin") for a in actions):
            raise LoginRequired
        raise ReportFormatError(f"unexpected redirect {reply.status}")
    if reply.status in RETRYABLE:
        raise NetworkFailure(reply.status)
    if reply.status != 200:
        raise ReportFormatError(f"unexpected status {reply.status}")
    if b"unflogin-process" in reply.body.lower() and _soup(reply.body).select_one(
            'input[type="password"]'):
        raise LoginRequired
    return reply


def criteria_parameters(html) -> tuple:
    soup = _soup(html)
    scripts = "\n".join(tag.string or "" for tag in soup.select("script:not([src])"))
    match = DEFAULTS.search(scripts)
    wait = re.search(r"\buseWaitState\s*=\s*(true|false)", scripts)
    form = soup.select_one('form[name="criteria"]')
    if not match or not wait or not form:
        raise ReportFormatError("unknown criteria format")
    defaults, _ = json.JSONDecoder().raw_decode(scripts[match.end():])
    if not isinstance(defaults, dict):
        raise ReportFormatError("invalid criteria defaults")
    params = {}
    for control in form.select("input[name], select[name]"):
        kind = control.get("type", "").lower()
        if control.has_attr("disabled") or kind in {"submit", "button", "reset", "password", "file"}:
            continue
        if kind in {"checkbox", "radio"} and not control.has_attr("checked"):
            continue
        option = (control.select_one("option[selected]:not([disabled])") or
                  control.select_one("option:not([disabled])")) if control.name == "select" else control
        if option is not None:
            params[control["name"]] = option.get("value", "on" if kind in {"checkbox", "radio"} else "")
    for name in FIELDS:
        if name not in params:
            if name not in defaults:
                raise ReportFormatError("incomplete criteria")
            params[name] = defaults[name]
    if params["reportName"] != "purgeWarning" or not params["cutoffDate"] or not params["distID"]:
        raise ReportFormatError("unexpected report scope")
    params.setdefault("reportID", match[1])
    return params, wait[1] == "true"


def report_tables(html) -> list:
    tables = []
    for table in _soup(html).select("table"):
        rows = [[c.get_text(" ", strip=True) for c in row.find_all(["td", "th"], recursive=False)]
                for row in table.find_all("tr")
                if row.find_parent("table") is table and not row.find_parent("tfoot")]
        if rows:
            tables.append({"headers": rows[0], "rows": rows[1:]})
    return tables


async def check_login(http) -> None:
    """One light GET of the criteria page. Raises LoginRequired when logged out.
    Also used as the keep-alive request."""
    criteria_parameters(checked(await http(CRITERIA)).body)


async def fetch_report(http, *, poll_seconds: float = 5, polls: int = 6) -> Report:
    params, wait = criteria_parameters(checked(await http(CRITERIA)).body)

    async def ajax(action):
        reply = checked(await http(ENDPOINT, params=params | {"action": action, "contentPrefix": "reports-"},
                                   headers={"Referer": CRITERIA, "X-Requested-With": "XMLHttpRequest"}))
        try:
            data = reply.json()
        except ValueError as error:
            raise ReportFormatError("report AJAX is not JSON") from error
        if not isinstance(data, dict) or str(data.get("svrstatus")) != "0":
            raise ReportFormatError("report AJAX failure")
        return data

    if wait:
        created = await ajax("reports.unfCreateReportAJAX")
        report_id = str(created.get("reportid") or "")
        if not report_id:
            raise ReportFormatError("missing report ID")
        params["reportID"] = report_id
        if str(created.get("cached")).lower() != "true":
            for _ in range(polls):
                await asyncio.sleep(poll_seconds)
                if str((await ajax("reports.unfGetReportStatusAJAX")).get("isdone")) == "1":
                    break
            else:
                raise NetworkFailure("report generation timeout")
    reply = checked(await http(ENDPOINT, params=params | {"action": "reports.unfGetReport"},
                               headers={"Referer": CRITERIA}))
    # The period is identified by everything except the accrual date, which moves daily.
    identity = [params[key] for key in FIELDS if key != "accrualDate"]
    scope = hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:16]
    try:
        return parse_tables(scope, report_tables(reply.body))
    except ValueError as error:
        raise ReportFormatError(str(error)) from error
