"""Config flow: paste the LeakPal webhook URL, then pick leak sensors."""

from __future__ import annotations

import re
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_SENSORS,
    CONF_WEBHOOK_URL,
    CONF_WET_SECONDS,
    DEFAULT_WET_SECONDS,
    DOMAIN,
    HOOK_PREFIX,
    MAX_WET_SECONDS,
    TOKEN_RE,
)


def _token(url: str) -> str | None:
    """Return the token if url is a LeakPal webhook URL, else None."""
    url = url.strip().rstrip("/")
    if not url.startswith(HOOK_PREFIX):
        return None
    token = url[len(HOOK_PREFIX):]
    return token if re.match(TOKEN_RE, token) else None


def _sensor_schema(defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_SENSORS, default=defaults.get(CONF_SENSORS, [])): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain="binary_sensor", device_class="moisture", multiple=True
                )
            ),
            vol.Optional(
                CONF_WET_SECONDS, default=defaults.get(CONF_WET_SECONDS, DEFAULT_WET_SECONDS)
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, max=MAX_WET_SECONDS, step=1, unit_of_measurement="s",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
        }
    )


class LeakPalConfigFlow(ConfigFlow, domain=DOMAIN):
    """Two steps: webhook URL, then sensors."""

    VERSION = 1

    def __init__(self) -> None:
        self._url: str | None = None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            token = _token(user_input[CONF_WEBHOOK_URL])
            if token is None:
                errors[CONF_WEBHOOK_URL] = "invalid_url"
            else:
                await self.async_set_unique_id(token)
                self._abort_if_unique_id_configured()
                self._url = HOOK_PREFIX + token
                return await self.async_step_sensors()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_WEBHOOK_URL): str}),
            errors=errors,
            # hassfest forbids literal URLs in strings.json, so the example
            # hook URL is injected here as a placeholder too.
            description_placeholders={
                "connect_url": "https://leakpal.com/connect/",
                "hook_example": HOOK_PREFIX + "…",
            },
        )

    async def async_step_sensors(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                title="LeakPal",
                data={CONF_WEBHOOK_URL: self._url},
                options={
                    CONF_SENSORS: user_input[CONF_SENSORS],
                    CONF_WET_SECONDS: int(user_input.get(CONF_WET_SECONDS, DEFAULT_WET_SECONDS)),
                },
            )
        return self.async_show_form(step_id="sensors", data_schema=_sensor_schema({}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return LeakPalOptionsFlow()


class LeakPalOptionsFlow(OptionsFlow):
    """Change which sensors are watched."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={
                    CONF_SENSORS: user_input[CONF_SENSORS],
                    CONF_WET_SECONDS: int(user_input.get(CONF_WET_SECONDS, DEFAULT_WET_SECONDS)),
                }
            )
        return self.async_show_form(
            step_id="init", data_schema=_sensor_schema(dict(self.config_entry.options))
        )
