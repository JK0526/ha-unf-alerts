import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "unf_alerts"))

from core.report import (  # noqa: E402
    CRITERIA, LoginRequired, NetworkFailure, Reply, ReportFormatError, check_login, fetch_report)

CRITERIA_HTML = b"""<html><script>
var useWaitState = true;
defaultValues['purgeWarning'] = $.extend(true, {'reportID': ""}, {"distID": "D1", "extension": "001",
 "leg": "0", "volumeLocation": "1", "volumeType": "1", "cutoffDate": "2027-01-08",
 "accrualDate": "2026-12-17", "reportName": "purgeWarning"});
</script><form name="criteria"><input name="leg" value="0"></form></html>"""

REPORT_HTML = """<table><tr><th>姓名</th><th>超連鎖®編號</th><th>為什麼</th><th>點數歸零</th></tr>
<tr><td>匿名甲</td><td>member-a</td><td>F</td><td>2027/01/08</td></tr></table>""".encode()


class FakeSite:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    async def __call__(self, url, params=None, headers=None):
        self.calls.append((url, (params or {}).get("action")))
        return self.replies.pop(0)


def run(coro):
    return asyncio.run(coro)


def ajax(**data):
    import json
    return Reply(200, json.dumps({"svrstatus": 0, **data}).encode())


class ReportTests(unittest.TestCase):
    def test_full_flow_with_polling(self):
        site = FakeSite(Reply(200, CRITERIA_HTML), ajax(reportid="R9", cached="false"),
                        ajax(isdone=0), ajax(isdone=1), Reply(200, REPORT_HTML))
        report = run(fetch_report(site, poll_seconds=0))
        self.assertEqual(list(report.people), ["member-a"])
        self.assertEqual([a for _, a in site.calls], [
            None, "reports.unfCreateReportAJAX", "reports.unfGetReportStatusAJAX",
            "reports.unfGetReportStatusAJAX", "reports.unfGetReport"])

    def test_scope_ignores_daily_accrual_date(self):
        other = CRITERIA_HTML.replace(b"2026-12-17", b"2026-12-18")
        a = run(fetch_report(FakeSite(Reply(200, CRITERIA_HTML), ajax(reportid="R", cached="true"),
                                      Reply(200, REPORT_HTML))))
        b = run(fetch_report(FakeSite(Reply(200, other), ajax(reportid="R", cached="true"),
                                      Reply(200, REPORT_HTML))))
        self.assertEqual(a.scope, b.scope)

    def test_login_redirect(self):
        site = FakeSite(Reply(302, headers={"Location": "/index.cfm?action=main.unfLogin&permissionViolation"}))
        with self.assertRaises(LoginRequired):
            run(check_login(site))
        self.assertEqual(site.calls, [(CRITERIA, None)])

    def test_login_form_page(self):
        page = b'<form action="index.cfm?action=main.unfLogin-process"><input type="password"></form>'
        with self.assertRaises(LoginRequired):
            run(check_login(FakeSite(Reply(200, page))))

    def test_temporary_failure_is_retryable(self):
        with self.assertRaises(NetworkFailure):
            run(check_login(FakeSite(Reply(503))))

    def test_unknown_page_is_format_error(self):
        with self.assertRaises(ReportFormatError):
            run(check_login(FakeSite(Reply(200, b"<html>maintenance</html>"))))

    def test_broken_report_is_format_error_not_empty(self):
        site = FakeSite(Reply(200, CRITERIA_HTML), ajax(reportid="R", cached="true"),
                        Reply(200, b"<table><tr><td>error</td></tr></table>"))
        with self.assertRaises(ReportFormatError):
            run(fetch_report(site))


if __name__ == "__main__":
    unittest.main()
