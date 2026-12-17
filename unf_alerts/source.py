"""Authenticated, single report query using the website's normal report flow."""
import hashlib
import json
import re
import time
from urllib.parse import parse_qs, urljoin, urlsplit

from .rules import parse_tables

BASE = "https://tw.unfranchise.com/"
ENDPOINT = BASE + "index.cfm"
CRITERIA = ENDPOINT + "?action=reports.unfReportCriteria&reportName=purgeWarning"
FIELDS = ("distID", "extension", "leg", "volumeLocation", "volumeType", "cutoffDate", "accrualDate", "reportName")
DEFAULTS = re.compile(r"""defaultValues\['purgeWarning'\]\s*=\s*\$\.extend\(true,\s*\{'reportID':\s*"([^"]*)"\},\s*""")


class LoginRequired(Exception):
    pass


class NetworkFailure(Exception):
    pass


def authorized_response(response):
    from bs4 import BeautifulSoup

    location = urlsplit(urljoin(BASE, response.headers.get("Location", "")))
    actions = parse_qs(location.query).get("action", [])
    if response.is_redirect and location.netloc == "tw.unfranchise.com" and any(
        action.lower().startswith("main.unflogin") for action in actions
    ):
        raise LoginRequired
    if response.status_code in {408, 429, 500, 502, 503, 504}:
        raise NetworkFailure
    if response.status_code != 200:
        raise ValueError("unexpected response")
    if b'unflogin-process' in response.content.lower() and BeautifulSoup(
        response.content, "html.parser"
    ).select_one('input[type="password"]'):
        raise LoginRequired
    return response


def criteria_parameters(html):
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    scripts = "\n".join(tag.string or "" for tag in soup.select("script:not([src])"))
    match = DEFAULTS.search(scripts)
    wait = re.search(r"\buseWaitState\s*=\s*(true|false)", scripts)
    form = soup.select_one('form[name="criteria"]')
    if not match or not wait or not form:
        raise ValueError("unknown criteria format")
    defaults, _ = json.JSONDecoder().raw_decode(scripts[match.end():])
    params = {}
    if not isinstance(defaults, dict):
        raise ValueError("invalid criteria defaults")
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
    for field in FIELDS:
        if field not in params:
            if field not in defaults:
                raise ValueError("incomplete criteria")
            params[field] = defaults[field]
    if params["reportName"] != "purgeWarning" or not params["cutoffDate"] or not params["distID"]:
        raise ValueError("unexpected report scope")
    params.setdefault("reportID", match[1])
    return params, wait[1] == "true"


def report_tables(html):
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    tables = []
    for table in soup.select("table"):
        rows = [[c.get_text(" ", strip=True) for c in row.find_all(["td", "th"], recursive=False)]
                for row in table.find_all("tr")
                if row.find_parent("table") is table and not row.find_parent("tfoot")]
        if rows:
            tables.append({"headers": rows[0], "rows": rows[1:]})
    return tables


def fetch_report(session, pause=time.sleep):
    """Use an explicitly supplied authenticated session. Never persist or auto-login."""
    def get(url, **kwargs):
        return authorized_response(session.get(url, timeout=(5, 20), allow_redirects=False, **kwargs))

    params, wait = criteria_parameters(get(CRITERIA).content)

    def ajax(action):
        reply = get(ENDPOINT, params=params | {"action": action, "contentPrefix": "reports-"},
                    headers={"Referer": CRITERIA, "X-Requested-With": "XMLHttpRequest"})
        data = reply.json()
        if not isinstance(data, dict) or str(data.get("svrstatus")) != "0":
            raise ValueError("report AJAX failure")
        return data

    if wait:
        created = ajax("reports.unfCreateReportAJAX")
        report_id = str(created.get("reportid") or "")
        if not report_id:
            raise ValueError("missing report ID")
        params["reportID"] = report_id
        if str(created.get("cached")).lower() != "true":
            for _ in range(6):
                pause(5)
                if str(ajax("reports.unfGetReportStatusAJAX").get("isdone")) == "1":
                    break
            else:
                raise ValueError("report generation timeout")
    reply = get(ENDPOINT, params=params | {"action": "reports.unfGetReport"},
                headers={"Referer": CRITERIA})
    identity = [params[key] for key in FIELDS if key != "accrualDate"]
    scope = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    return parse_tables(scope, report_tables(reply.content))
