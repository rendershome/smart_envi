# Remaining work

Last updated 2026-12-10. v3.2.1 is installed and working in Home Assistant. Remove an item once it's done.

## Waiting on someone

- [ ] **Upstream PR [rendershome/smart_envi#15](https://github.com/rendershome/smart_envi/pull/15)** (v3.2.1) is open and unreviewed. It must not be merged together with rendershome/smart_envi#13: an 80°F setpoint would show as 176°F.

## Bugs

Reproduced in tests unless marked otherwise.

- [ ] **Offline heater shows old values.** When Envi reports a heater offline (`device_status` 0), the climate entity becomes unavailable, but its sensors, night light and calendar don't. Fix in `EnviEntity.available` (`entity.py`); the Online sensor must stay available to say Off.
- [ ] **New heaters need a reload.** Entities are only created at setup, in each platform's `async_setup_entry`.
- [ ] **Permanent errors are retried.** A 404 is tried four times, with waits of 1, 2 and 4 seconds, then reported as a network error. The retry block in `EnviApiClient._request` (`api.py`) catches every `ClientError`.
- [ ] **Actions stay registered after the integration is unloaded.** The `services_setup` flag keeps `hass.data[DOMAIN]` from ever being empty, so `async_unload_entry` (`__init__.py`) never reaches the cleanup.
- [ ] **Several Envi accounts** (from reading the code): `get_schedule` and `get_status` always use the first account. See `_get_client_from_domain` (`services.py`).

## Unknown

- [ ] **Schedules on a Celsius account with API v2.** Only tested in Fahrenheit.

## Cleanup

- [ ] **Links to the old repository name:** `manifest.json` and `CODEOWNERS` name `raeapps`. GitHub redirects its links to `rendershome`, so the integration's help link opens upstream's `HELP.md`, not the fork's.
