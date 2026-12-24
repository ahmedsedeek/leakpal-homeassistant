# LeakPal for Home Assistant

Get a phone call, not just a notification, when a Home Assistant leak sensor turns wet.

This integration watches the moisture sensors you pick and sends an alert to
[LeakPal Response](https://leakpal.com/sensor/). There's no YAML: paste your webhook URL, tick your sensors, done.

> **Beta:** alerts are detected and logged today; live phone calls switch on when the LeakPal line opens.
> Use **Run a test alert** on the [connect page](https://leakpal.com/connect/) to see the exact call script.

## Install

1. In HACS, open the ⋮ menu → **Custom repositories**, add
   `https://github.com/ahmedsedeek/leakpal-homeassistant`, category **Integration**.
2. Search HACS for **LeakPal**, download it, and restart Home Assistant.
3. Get your private webhook URL from <https://leakpal.com/connect/> (free).
4. **Settings → Devices & services → Add integration → LeakPal**, paste the URL, pick your leak sensors.

To change sensors later: **Settings → Devices & services → LeakPal → Configure**.

## What it sends

When a watched `binary_sensor` (device class `moisture`) goes from `off` to `on`, it POSTs
`{"source": "<sensor name>", "hazard": "water"}` to your webhook. It ignores sensors coming back online
already wet, and can wait a few seconds ("stay wet for") to ignore splashes. LeakPal merges repeat alerts
within 15 minutes, so a flickering sensor won't call you over and over.

## Freeze and smoke/CO alerts

Call the `leakpal.send_alert` action from any automation:

```yaml
actions:
  - action: leakpal.send_alert
    data:
      source: "Crawlspace temperature"
      hazard: freeze   # water | freeze | gas_co_smoke
```

`gas_co_smoke` gets an evacuation-only call: it tells everyone to leave and call 911 from outside.
**LeakPal does not call 911 for you and is not a replacement for working smoke and CO alarms.**

## Privacy

The webhook URL is stored in your Home Assistant config entry and sent only to `mcp.leakpal.com`.
It can only trigger an alert; it can't read or change your account.

Full guide: <https://leakpal.com/sensor/home-assistant/>

## Development

Tests use `pytest-homeassistant-custom-component`:

```sh
pip install pytest-homeassistant-custom-component
pytest
```
