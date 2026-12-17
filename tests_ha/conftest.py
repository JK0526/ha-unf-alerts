"""Shared fixtures: a fake site (aioclient_mock), a fake LINE, a configured entry."""
import json
from datetime import timedelta

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.unf_alerts.const import DOMAIN

TOKEN = "test-token"
ADMIN = "U" + "0" * 32
SITE = "https://tw.unfranchise.com/index.cfm"
CRITERIA_HTML = b"""<html><script>
var useWaitState = true;
defaultValues['purgeWarning'] = $.extend(true, {'reportID': ""}, {"distID": "D1", "extension": "001",
 "leg": "0", "volumeLocation": "1", "volumeType": "1", "cutoffDate": "2027-01-08",
 "accrualDate": "2026-12-17", "reportName": "purgeWarning"});
</script><form name="criteria"><input name="leg" value="0"></form></html>"""


def report_html(*people):
    """people: (name, member, code, due 'YYYY/MM/DD')."""
    rows = "".join(f"<tr><td>{n}</td><td>{m}</td><td>{c}</td><td>{d}</td></tr>" for n, m, c, d in people)
    return ("<table><tr><th>姓名</th><th>超連鎖®編號</th><th>為什麼</th><th>點數歸零</th></tr>"
            + rows + "</table>").encode()


def due_in(days):
    from datetime import date
    return (date(2026, 12, 17) + timedelta(days=days)).strftime("%Y/%m/%d")


@pytest.fixture(autouse=True)
def _enable(enable_custom_integrations):
    yield


@pytest.fixture
def site(aioclient_mock):
    """Helper to script the website and LINE."""
    class Site:
        mock = aioclient_mock

        def serve(self, *people, login=True, status=200):
            aioclient_mock.clear_requests()
            self._line()
            if status != 200:
                aioclient_mock.get(SITE, status=status)
                return
            if not login:
                aioclient_mock.get(SITE, status=302, headers={
                    "Location": "/index.cfm?action=main.unfLogin&permissionViolation"})
                return
            aioclient_mock.get(f"{SITE}?action=reports.unfReportCriteria&reportName=purgeWarning",
                               content=CRITERIA_HTML)
            aioclient_mock.get(f"{SITE}?action=reports.unfCreateReportAJAX",
                               content=json.dumps({"svrstatus": 0, "reportid": "R", "cached": "true"}).encode())
            aioclient_mock.get(f"{SITE}?action=reports.unfGetReport", content=report_html(*people))

        def _line(self, status=200):
            aioclient_mock.get("https://api.line.me/v2/bot/info", status=200, json={})
            aioclient_mock.post("https://api.line.me/v2/bot/message/broadcast", status=status, json={})
            aioclient_mock.post("https://api.line.me/v2/bot/message/push", status=status, json={})

        def line_status(self, status):
            aioclient_mock.mock_calls[:] = [c for c in aioclient_mock.mock_calls]
            aioclient_mock._mocks[:] = [m for m in aioclient_mock._mocks if "message" not in str(m.url)]
            aioclient_mock.post("https://api.line.me/v2/bot/message/broadcast", status=status, json={})
            aioclient_mock.post("https://api.line.me/v2/bot/message/push", status=status, json={})

        def line_posts(self, kind="broadcast"):
            return [c for c in aioclient_mock.mock_calls
                    if c[0] == "POST" and str(c[1]).endswith(f"/message/{kind}")]

    return Site()


@pytest.fixture
def entry(hass, hass_storage):
    e = MockConfigEntry(domain=DOMAIN, entry_id="test", title="美安季度歸零預警",
                        data={"line_token": TOKEN, "admin_user_id": ADMIN, "webhook_id": "hook"})
    e.add_to_hass(hass)
    hass_storage[f"{DOMAIN}.test"] = {"version": 1, "key": f"{DOMAIN}.test", "data": {
        "cookies": {"CFID": "abc"}, "login": {"since": "2026-12-10T08:00:00+08:00", "history": []}}}
    return e
