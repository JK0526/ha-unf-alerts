from datetime import timedelta

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.unf_alerts.const import DOMAIN
from custom_components.unf_alerts.core import codec

from .conftest import due_in

A = ("匿名甲", "member-a", "F", due_in(3))
B = ("匿名乙", "member-b", "B", due_in(20))


async def start(hass, entry, freezer, at="2026-12-17 00:00:00"):
    """Set up before the query time (Taipei 08:00 = 00:00 UTC) so nothing runs by itself."""
    freezer.move_to(at)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data


def nine(freezer):
    freezer.move_to("2026-12-17 01:00:00")


async def test_success_broadcasts_once_and_sets_entities(hass, entry, site, freezer):
    site.serve(A, B)
    s = await start(hass, entry, freezer)
    nine(freezer)
    assert await s.async_run_daily()
    await hass.async_block_till_done()
    posts = site.line_posts()
    assert len(posts) == 1
    assert posts[0][3]["X-Line-Retry-Key"]
    assert hass.states.get("sensor.unf_alerts_warnings").state == "2"
    people = hass.states.get("sensor.unf_alerts_warnings").attributes["people"]
    assert [p["days_left"] for p in people] == [3, 20]
    assert hass.states.get("sensor.unf_alerts_last_success").state.startswith("2026-12-17")
    assert hass.states.get("binary_sensor.unf_alerts_login").state == "on"
    assert s.data["outbox"] == []
    assert codec.decode(s.data["baseline"]).day.isoformat() == "2026-12-17"
    # a second query the same day has nothing new
    assert await s.async_run_daily()
    assert len(site.line_posts()) == 1


async def test_no_news_sends_nothing(hass, entry, site, freezer):
    site.serve(B)
    s = await start(hass, entry, freezer)
    nine(freezer)
    await s.async_run_daily()
    first = len(site.line_posts())          # B is new: one broadcast
    freezer.tick(timedelta(days=1))
    await s.async_run_daily()               # next day, still far from the date
    assert len(site.line_posts()) == first


async def test_login_lost(hass, entry, site, freezer):
    site.serve(A, login=False)
    s = await start(hass, entry, freezer)
    nine(freezer)
    assert not await s.async_run_daily()
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.unf_alerts_login").state == "off"
    assert s.data["baseline"] is None and s.data["login"]["history"]
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert any(f["context"]["source"] == "reauth" for f in flows)
    assert site.line_posts() == []
    assert "login" in s.data["alerts_sent"]["2026-12-17"]


async def test_network_failure_then_same_day_recovery(hass, entry, site, freezer):
    site.serve(status=503)
    s = await start(hass, entry, freezer)
    nine(freezer)
    assert not await s.async_run_daily()
    assert s.data["baseline"] is None and s.data["last_success"] is None
    site.serve(A)
    freezer.tick(timedelta(minutes=30))
    assert await s.async_run_daily()
    assert len(site.line_posts()) == 1


async def test_format_error_alerts_once(hass, entry, site, freezer):
    site.serve(status=200)
    s = await start(hass, entry, freezer)
    nine(freezer)
    site.mock.clear_requests()
    site.mock.get("https://tw.unfranchise.com/index.cfm", content=b"<html>maintenance</html>")
    assert not await s.async_run_daily()
    assert not await s.async_run_daily()
    assert s.data["alerts_sent"]["2026-12-17"] == ["format"]
    assert s.data["baseline"] is None


async def test_restart_catches_up_after_query_time(hass, entry, site, freezer):
    site.serve(A)
    s = await start(hass, entry, freezer, at="2026-12-17 03:00:00")  # 11:00 Taipei
    await hass.async_block_till_done()
    assert s.data["last_success"] == "2026-12-17"
    assert len(site.line_posts()) == 1


async def test_outbox_resend_keeps_retry_key_and_409_counts(hass, entry, site, freezer):
    site.serve(A)
    site.line_status(500)
    s = await start(hass, entry, freezer)
    nine(freezer)
    await s.async_run_daily()
    assert len(s.data["outbox"]) == 1
    key = s.data["outbox"][0]["retry_key"]
    assert "line_failed" in s.data["alerts_sent"]["2026-12-17"]
    site.line_status(409)
    await s._flush_outbox()
    assert s.data["outbox"] == []
    assert {c[3]["X-Line-Retry-Key"] for c in site.line_posts()} == {key}


async def test_manual_query_leaves_baseline_alone(hass, entry, site, freezer):
    site.serve(A)
    s = await start(hass, entry, freezer)
    nine(freezer)
    await s.async_query_now()
    assert s.data["baseline"] is None and s.data["last_success"] is None
    assert s.data["last_result"]["manual"] is True
    assert hass.states.get("sensor.unf_alerts_warnings").state == "1"
    assert site.line_posts() == []
    await hass.services.async_call(DOMAIN, "query_now", {"send_to_me": True}, blocking=True)
    assert len(site.line_posts("push")) == 1
    await s.async_run_daily()           # the real run still announces A as new
    assert len(site.line_posts()) == 1


async def test_manual_query_failure_raises(hass, entry, site, freezer):
    site.serve(status=503)
    s = await start(hass, entry, freezer)
    with pytest.raises(HomeAssistantError):
        await s.async_query_now()


async def test_tick_runs_daily_and_retries(hass, entry, site, freezer):
    site.serve(status=503)
    s = await start(hass, entry, freezer)
    nine(freezer)
    await s._tick()
    assert s.data["last_success"] is None and s._attempt_failed_day is not None
    site.serve(A)
    freezer.tick(timedelta(minutes=10))
    await s._tick()
    assert s.data["last_success"] is None          # too soon to retry
    freezer.tick(timedelta(minutes=25))
    await s._tick()
    assert s.data["last_success"] == "2026-12-17"
