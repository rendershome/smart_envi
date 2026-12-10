# Remaining work

Last updated 2026-12-10. v3.2.1 is installed and working in Home Assistant. Remove an item once it's done.

## Waiting on someone

- [ ] **Upstream PR [rendershome/smart_envi#15](https://github.com/rendershome/smart_envi/pull/15)** (v3.2.1) is open and unreviewed. It must not be merged together with rendershome/smart_envi#13: an 80°F setpoint would show as 176°F.

## Bugs

Reproduced in tests unless marked otherwise.

- [ ] **Offline heater shows old values.** When Envi reports a heater offline (`device_status` 0), the climate entity becomes unavailable, but its sensors, night light and calendar don't. Fix in `EnviEntity.available` (`entity.py`); the Online sensor must stay available to say Off.
- [ ] **New heaters need a reload.** Entities are only created at setup, in each platform's `async_setup_entry`.
- [ ] **Permanent errors are retried.** A 404 is tried four times, with waits of 1, 2 and 4 seconds, then reported as a network error. The retry block in `EnviApiClient._request` (`api.py`) catches every `ClientError`.
- [ ] **Outages fill the log.** When the heater list can't be read, every poll logs a traceback. See the `_LOGGER.exception` call in `_async_update_data` (`coordinator.py`).
- [ ] **Actions stay registered after the integration is unloaded.** The `services_setup` flag keeps `hass.data[DOMAIN]` from ever being empty, so `async_unload_entry` (`__init__.py`) never reaches the cleanup.
- [ ] **Fahrenheit heater with Home Assistant in Celsius** is sent values like `69.80000000000001`. Round to whole degrees in `_async_send_temperature` (`climate.py`). What Envi does with such values isn't known.
- [ ] **Several Envi accounts** (from reading the code): `get_schedule` and `get_status` always use the first account. See `_get_client_from_domain` (`services.py`).
- [ ] **Rejected login during a heater read** (from reading the code) counts as a failed read rather than asking to log in again. See `_async_update_data` (`coordinator.py`).

## Unknown

- [ ] **What `is_schedule_active` means.** A real schedule with an upcoming event reported it as false, on a schedule that hadn't run yet. The Schedule Active sensor, Next Schedule Change sensor and `get_schedule`'s `enabled` all rely on it. Check with a real schedule, before and after its first event.
- [ ] **Schedules on a Celsius account with API v2.** Only tested in Fahrenheit.
- [ ] **Changing the night light through API v2.** The Envi app sends the same request, but ours hasn't been confirmed separately.

## Cleanup

- [ ] **Unused code that would post to the wrong endpoint:** `set_mode`, `set_pilot_light_setting` and `set_display_setting` in `api.py`. Plus five unused imports (`ruff check --no-fix --select F custom_components`).
- [ ] **Out-of-date release files:** `create_release.sh` and `create_release.ps1` are tied to v2.0.0 and take a token on the command line. `README_RELEASE.md`, `DEVELOPMENT_WORKFLOW.md`, `TESTING_DEVELOP_BRANCH.md` and `HACS_SUBMISSION_GUIDE.md` also describe v2.0.0 or HACS.
- [ ] **Links to the old repository name:** `manifest.json` and `CODEOWNERS` name `raeapps`. GitHub redirects its links to `rendershome`, so the integration's help link opens upstream's `HELP.md`, not the fork's.
