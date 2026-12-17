from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType

from custom_components.unf_alerts.const import DOMAIN


async def test_user_flow_success(hass, aioclient_mock):
    aioclient_mock.get("https://api.line.me/v2/bot/info", json={})
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"], {"line_token": "t", "admin_user_id": "U" + "a" * 32})
    assert r["step_id"] == "webhook" and "/api/webhook/" in r["description_placeholders"]["url"]
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["type"] == FlowResultType.CREATE_ENTRY
    assert r["data"]["webhook_id"] and r["data"]["line_token"] == "t"


async def test_user_flow_bad_token(hass, aioclient_mock):
    aioclient_mock.get("https://api.line.me/v2/bot/info", status=401)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"line_token": "bad"})
    assert r["errors"] == {"line_token": "invalid_auth"}


async def test_user_flow_unreachable_and_bad_user_id(hass, aioclient_mock):
    aioclient_mock.get("https://api.line.me/v2/bot/info", status=500)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"line_token": "t"})
    assert r["errors"] == {"base": "cannot_connect"}
    aioclient_mock.clear_requests()
    aioclient_mock.get("https://api.line.me/v2/bot/info", json={})
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"], {"line_token": "t", "admin_user_id": "nope"})
    assert r["errors"] == {"admin_user_id": "invalid_user_id"}


async def test_single_entry(hass, entry):
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert r["type"] == FlowResultType.ABORT


async def test_options_flow(hass, entry, site):
    site.serve()
    await hass.config_entries.async_setup(entry.entry_id)
    r = await hass.config_entries.options.async_init(entry.entry_id)
    assert r["step_id"] == "init"
    r = await hass.config_entries.options.async_configure(r["flow_id"], {
        "keep_alive": False, "login_check_time": "08:00:00", "query_time": "09:30:00"})
    assert r["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options["query_time"] == "09:30:00"
    await hass.async_block_till_done()
