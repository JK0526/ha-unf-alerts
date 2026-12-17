from custom_components.unf_alerts.const import DOMAIN

from .conftest import due_in
from .test_daily import start


async def post(hass, hass_client_no_auth, body):
    client = await hass_client_no_auth()
    return await client.post("/api/webhook/hook", json=body)


async def test_valid_cookies_restore_login(hass, hass_client_no_auth, entry, site, freezer):
    site.serve(("匿名甲", "member-a", "F", due_in(3)), login=False)
    s = await start(hass, entry, freezer)
    await s.async_check_login()
    assert not s.logged_in
    site.serve(("匿名甲", "member-a", "F", due_in(3)))
    freezer.move_to("2026-12-17 01:00:00")
    r = await post(hass, hass_client_no_auth, {"cookies": {"CFID": "new"}})
    assert r.status == 200 and (await r.json())["ok"]
    await hass.async_block_till_done()
    assert s.logged_in and s.data["login"]["since"]
    assert not [f for f in hass.config_entries.flow.async_progress_by_handler(DOMAIN)
                if f["context"]["source"] == "reauth"]
    assert s.data["last_success"] == "2026-12-17"      # catch-up query ran


async def test_invalid_cookies_keep_old(hass, hass_client_no_auth, entry, site, freezer):
    site.serve(login=False)
    s = await start(hass, entry, freezer)
    r = await post(hass, hass_client_no_auth, {"cookies": {"CFID": "stale"}})
    assert r.status == 400
    assert s.data["cookies"] == {"CFID": "abc"}


async def test_site_unreachable(hass, hass_client_no_auth, entry, site, freezer):
    site.serve(status=503)
    await start(hass, entry, freezer)
    r = await post(hass, hass_client_no_auth, {"cookies": {"CFID": "x"}})
    assert r.status == 502


async def test_bad_payloads(hass, hass_client_no_auth, entry, site, freezer):
    site.serve()
    await start(hass, entry, freezer)
    for body in ({}, {"cookies": {}}, {"cookies": {"a b": "x"}}, {"cookies": {"CFID": "x y"}},
                 {"cookies": {"CFID": 1}}, []):
        assert (await post(hass, hass_client_no_auth, body)).status == 400


async def test_local_only_by_default_and_remote_option(hass, entry, site, freezer):
    site.serve()
    await start(hass, entry, freezer)
    assert hass.data["webhook"]["hook"]["local_only"] is True
    r = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(r["flow_id"], {
        "allow_remote_login": True, "keep_alive": True,
        "login_check_time": "08:30:00", "query_time": "09:00:00"})
    await hass.async_block_till_done()
    assert hass.data["webhook"]["hook"]["local_only"] is False
