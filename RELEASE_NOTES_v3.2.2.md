# Release v3.2.2

Changes since `v3.2.1`. Still requires Home Assistant 2026.11 or later.

## 🐛 Fixes

- **Outages no longer fill the log.** While Envi couldn't be reached, every check added several lines, by default every 30 seconds. An outage is now logged when it starts and when it ends. To see every retry, turn on debug logging.
- **Temperatures are sent to the heater as whole degrees.** If your heater and Home Assistant use different units, setting 21°C used to send 69.80000000000001°F. It now sends 70°F, which Home Assistant may then show as 21.1°C. If both use Celsius, a half degree is rounded up: 20.5°C becomes 21°C.

## 🧹 Cleanup

- Removed unused code. This doesn't change how anything works.
- Updated the README and help page, and removed guides for versions and tools that are no longer used.

No action is needed after updating.
