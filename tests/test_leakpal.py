"""Tests for the LeakPal custom integration."""

from datetime import timedelta

import pytest

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.leakpal.const import DOMAIN

TOKEN = "0123456789abcdef0123456789abcdef"
URL = f"https://mcp.leakpal.com/hook/{TOKEN}"
OK = {"ok": True, "incident": "abc", "deduped": False, "mode": "simulated"}


async def _entry(hass: HomeAssistant, sensors, wet=0) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=TOKEN,
        data={"webhook_url": URL},
        options={"sensors": sensors, "wet_seconds": wet},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_flow_rejects_bad_url(hass: HomeAssistant) -> None:
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    for bad in ("https://evil.example/hook/" + TOKEN, URL + "zz", "mcp.leakpal.com/hook/" + TOKEN):
        r2 = await hass.config_entries.flow.async_configure(r["flow_id"], {"webhook_url": bad})
        assert r2["type"] is FlowResultType.FORM
        assert r2["errors"] == {"webhook_url": "invalid_url"}


async def test_flow_creates_entry_and_blocks_duplicate(hass: HomeAssistant) -> None:
    hass.states.async_set("binary_sensor.basement", "off", {"device_class": "moisture"})
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"webhook_url": f"  {URL}/ "})
    assert r["step_id"] == "sensors"
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"], {"sensors": ["binary_sensor.basement"], "wet_seconds": 5}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert r["data"] == {"webhook_url": URL}
    assert r["options"] == {"sensors": ["binary_sensor.basement"], "wet_seconds": 5}

    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"webhook_url": URL})
    assert r["type"] is FlowResultType.ABORT
    assert r["reason"] == "already_configured"


async def test_wet_sensor_posts_alert(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.post(URL, json=OK)
    hass.states.async_set("binary_sensor.basement", "off", {"friendly_name": "Basement leak"})
    await _entry(hass, ["binary_sensor.basement"])
    hass.states.async_set("binary_sensor.basement", "on", {"friendly_name": "Basement leak"})
    await hass.async_block_till_done()
    assert aioclient_mock.call_count == 1
    _, url, body, _ = aioclient_mock.mock_calls[0]
    assert str(url) == URL
    assert body == {"source": "Basement leak", "hazard": "water"}


async def test_ignores_unknown_and_unwatched(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.post(URL, json=OK)
    hass.states.async_set("binary_sensor.basement", "unavailable")
    hass.states.async_set("binary_sensor.other", "off")
    await _entry(hass, ["binary_sensor.basement"])
    hass.states.async_set("binary_sensor.basement", "on")  # came back online already wet
    hass.states.async_set("binary_sensor.other", "on")  # not watched
    hass.states.async_set("binary_sensor.basement", "on", {"x": 1})  # attribute change only
    await hass.async_block_till_done()
    assert aioclient_mock.call_count == 0


async def test_wet_seconds_waits_and_cancels(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.post(URL, json=OK)
    hass.states.async_set("binary_sensor.basement", "off")
    await _entry(hass, ["binary_sensor.basement"], wet=30)

    hass.states.async_set("binary_sensor.basement", "on")
    await hass.async_block_till_done()
    hass.states.async_set("binary_sensor.basement", "off")  # splash dried
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=31))
    await hass.async_block_till_done()
    assert aioclient_mock.call_count == 0

    hass.states.async_set("binary_sensor.basement", "on")
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=31))
    await hass.async_block_till_done()
    assert aioclient_mock.call_count == 1


async def test_send_alert_service(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.post(URL, json=OK)
    await _entry(hass, [])
    resp = await hass.services.async_call(
        DOMAIN, "send_alert", {"source": "Crawlspace temp", "hazard": "freeze"},
        blocking=True, return_response=True,
    )
    assert resp["incident"] == "abc"
    assert aioclient_mock.mock_calls[0][2] == {"source": "Crawlspace temp", "hazard": "freeze"}


async def test_send_alert_404(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.post(URL, status=404, json={"ok": False})
    await _entry(hass, [])
    with pytest.raises(HomeAssistantError, match="does not recognise"):
        await hass.services.async_call(DOMAIN, "send_alert", {}, blocking=True)


async def test_options_change_sensors_and_unload(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.post(URL, json=OK)
    hass.states.async_set("binary_sensor.a", "off")
    hass.states.async_set("binary_sensor.b", "off")
    entry = await _entry(hass, ["binary_sensor.a"])
    r = await hass.config_entries.options.async_init(entry.entry_id)
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {"sensors": ["binary_sensor.b"], "wet_seconds": 0}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    hass.states.async_set("binary_sensor.a", "on")
    hass.states.async_set("binary_sensor.b", "on")
    await hass.async_block_till_done()
    assert aioclient_mock.call_count == 1
    assert aioclient_mock.mock_calls[0][2]["source"] == "binary_sensor.b"

    assert await hass.config_entries.async_unload(entry.entry_id)
    hass.states.async_set("binary_sensor.b", "off")
    hass.states.async_set("binary_sensor.b", "on")
    await hass.async_block_till_done()
    assert aioclient_mock.call_count == 1
