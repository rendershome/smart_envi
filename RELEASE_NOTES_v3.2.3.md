# Release v3.2.3

Changes since `v3.2.2`. Still requires Home Assistant 2026.11 or later.

## 🐛 Fixes

- **Heaters added in the Envi app now appear in Home Assistant by themselves.** Before, they only appeared after you reloaded the integration. They now appear at the next check, by default within 30 seconds. A heater you remove and re-add in the Envi app keeps its entities and history.

  To add the new heater, the integration reloads itself once. Your other heaters show as unavailable for a few seconds while it does.

No action is needed after updating.
