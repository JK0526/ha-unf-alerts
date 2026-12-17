"""Config, options and reauth flows."""
from __future__ import annotations

import re
from typing import Any

import voluptuous as vol
from homeassistant.components import webhook
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.network import NoURLAvailableError
from homeassistant.helpers.selector import (
    BooleanSelector, SelectSelector, SelectSelectorConfig, TimeSelector)

from . import line
from .const import (
    CONF_ADMIN_USER, CONF_TOKEN, CONF_WEBHOOK_ID, DEFAULT_LOGIN_TIME, DEFAULT_QUERY_TIME, DOMAIN,
    OPT_KEEPALIVE, OPT_LOGIN_TIME, OPT_NOTIFY, OPT_QUERY_TIME, OPT_REMOTE_LOGIN)

USER_ID = re.compile(r"^U[0-9a-f]{32}$")


def webhook_url(hass, webhook_id: str) -> str:
    try:
        return webhook.async_generate_url(hass, webhook_id, allow_external=False, allow_ip=True)
    except NoURLAvailableError:
        return webhook.async_generate_path(webhook_id)


class UnfConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            token = user_input[CONF_TOKEN].strip()
            admin = (user_input.get(CONF_ADMIN_USER) or "").strip()
            valid = await line.verify_token(async_get_clientsession(self.hass), token)
            if valid is None:
                errors["base"] = "cannot_connect"
            elif not valid:
                errors[CONF_TOKEN] = "invalid_auth"
            elif admin and not USER_ID.match(admin):
                errors[CONF_ADMIN_USER] = "invalid_user_id"
            else:
                self._data = {CONF_TOKEN: token, CONF_ADMIN_USER: admin,
                              CONF_WEBHOOK_ID: webhook.async_generate_id()}
                return await self.async_step_webhook()
        return self.async_show_form(step_id="user", errors=errors, data_schema=vol.Schema({
            vol.Required(CONF_TOKEN): str, vol.Optional(CONF_ADMIN_USER, default=""): str}))

    async def async_step_webhook(self, user_input=None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="美安季度歸零預警", data=self._data)
        return self.async_show_form(step_id="webhook", description_placeholders={
            "url": webhook_url(self.hass, self._data[CONF_WEBHOOK_ID])})

    async def async_step_reauth(self, entry_data) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        if user_input is not None:
            return self.async_abort(reason="reauth_waiting")
        return self.async_show_form(step_id="reauth_confirm", description_placeholders={
            "url": webhook_url(self.hass, entry.data[CONF_WEBHOOK_ID])})

    @staticmethod
    def async_get_options_flow(config_entry):
        return UnfOptionsFlow()


class UnfOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input=None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        o = self.config_entry.options
        services = sorted(self.hass.services.async_services_for_domain("notify"))
        notify = o.get(OPT_NOTIFY)
        if notify and notify not in services:
            services.append(notify)
        schema = {
            vol.Optional(OPT_NOTIFY, **({"description": {"suggested_value": notify}} if notify else {})):
                SelectSelector(SelectSelectorConfig(options=services, custom_value=True)),
            vol.Required(OPT_KEEPALIVE, default=o.get(OPT_KEEPALIVE, True)): BooleanSelector(),
            vol.Required(OPT_REMOTE_LOGIN, default=o.get(OPT_REMOTE_LOGIN, False)): BooleanSelector(),
            vol.Required(OPT_LOGIN_TIME, default=o.get(OPT_LOGIN_TIME, DEFAULT_LOGIN_TIME)): TimeSelector(),
            vol.Required(OPT_QUERY_TIME, default=o.get(OPT_QUERY_TIME, DEFAULT_QUERY_TIME)): TimeSelector(),
        }
        return self.async_show_form(step_id="init", data_schema=vol.Schema(schema), description_placeholders={
            "url": webhook_url(self.hass, self.config_entry.data[CONF_WEBHOOK_ID])})
