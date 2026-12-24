"""LeakPal: send a leak alert to LeakPal Response when a moisture sensor turns on.

The integration watches the binary_sensor entities picked in the config flow
and POSTs {"source", "hazard"} to the user's private LeakPal webhook. LeakPal
dedupes repeat alerts within 15 minutes, so a flickering sensor is safe.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    ServiceCall,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later, async_track_state_change_event

from .const import (
    CONF_SENSORS,
    CONF_WEBHOOK_URL,
    CONF_WET_SECONDS,
    DEFAULT_WET_SECONDS,
    DOMAIN,
    HAZARDS,
    SERVICE_SEND_ALERT,
    SOURCE_MAX,
)

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

SEND_ALERT_SCHEMA = vol.Schema(
    {
        vol.Optional("source", default="Home Assistant"): vol.All(cv.string, vol.Length(max=SOURCE_MAX)),
        vol.Optional("hazard", default="water"): vol.In(HAZARDS),
    }
)

IGNORED_FROM = (STATE_UNKNOWN, STATE_UNAVAILABLE, None)


async def async_send_alert(hass: HomeAssistant, url: str, source: str, hazard: str) -> dict[str, Any]:
    """POST one alert to the LeakPal webhook and return its JSON reply."""
    session = async_get_clientsession(hass)
    payload = {"source": source[:SOURCE_MAX], "hazard": hazard}
    try:
        async with asyncio.timeout(15):
            resp = await session.post(url, json=payload)
            data = await resp.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        raise HomeAssistantError(f"Could not reach LeakPal: {err}") from err
    if resp.status == 404:
        raise HomeAssistantError("LeakPal does not recognise this webhook URL (connection deleted?)")
    if resp.status == 429:
        raise HomeAssistantError("LeakPal rate limit reached; try again in a few minutes")
    if resp.status >= 400 or not isinstance(data, dict) or not data.get("ok"):
        raise HomeAssistantError(f"LeakPal rejected the alert (HTTP {resp.status})")
    return data


async def async_setup(hass: HomeAssistant, config: dict[str, Any]) -> bool:
    """Register leakpal.send_alert (for freeze, smoke/CO or custom automations)."""

    async def handle_send_alert(call: ServiceCall) -> dict[str, Any]:
        urls = list(hass.data.get(DOMAIN, {}).values())
        if not urls:
            raise HomeAssistantError("No LeakPal connection is set up")
        return await async_send_alert(hass, urls[0], call.data["source"], call.data["hazard"])

    hass.services.async_register(
        DOMAIN,
        SERVICE_SEND_ALERT,
        handle_send_alert,
        schema=SEND_ALERT_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Start watching the chosen sensors."""
    url: str = entry.data[CONF_WEBHOOK_URL]
    options = {**entry.data, **entry.options}
    sensors: list[str] = options.get(CONF_SENSORS, [])
    wet_seconds: int = int(options.get(CONF_WET_SECONDS, DEFAULT_WET_SECONDS))
    pending: dict[str, CALLBACK_TYPE] = {}

    async def fire(entity_id: str) -> None:
        state = hass.states.get(entity_id)
        if state is None or state.state != STATE_ON:
            return
        name = str(state.attributes.get("friendly_name") or entity_id)
        try:
            reply = await async_send_alert(hass, url, name, "water")
        except HomeAssistantError as err:
            _LOGGER.error("LeakPal alert for %s failed: %s", entity_id, err)
            return
        _LOGGER.warning(
            "LeakPal alert sent for %s (incident %s, deduped=%s, mode=%s)",
            entity_id,
            reply.get("incident"),
            reply.get("deduped"),
            reply.get("mode"),
        )

    @callback
    def on_change(event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        new = event.data["new_state"]
        old = event.data["old_state"]
        if new is None or new.state != STATE_ON:
            if cancel := pending.pop(entity_id, None):
                cancel()  # dried out before the wait ended: no alert
            return
        if old is None or old.state in IGNORED_FROM or old.state == STATE_ON:
            return  # startup, reconnect or attribute-only change
        if wet_seconds <= 0:
            hass.async_create_task(fire(entity_id))
            return
        if entity_id in pending:
            return

        @callback
        def after_wait(_now: Any) -> None:
            pending.pop(entity_id, None)
            hass.async_create_task(fire(entity_id))

        pending[entity_id] = async_call_later(hass, wet_seconds, after_wait)

    if sensors:
        entry.async_on_unload(async_track_state_change_event(hass, sensors, on_change))

    @callback
    def cancel_pending() -> None:
        for cancel in pending.values():
            cancel()
        pending.clear()

    entry.async_on_unload(cancel_pending)
    entry.async_on_unload(entry.add_update_listener(_reload_on_options))

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = url

    return True


async def _reload_on_options(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Stop watching (the listeners are removed by async_on_unload)."""
    hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return True
