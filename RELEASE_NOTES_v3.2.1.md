# Release v3.2.1

Fixes since `v3.2.0`. Still requires Home Assistant 2026.11 or later.

## 🐛 Fixes

- **Child Lock and Freeze Protection were worded backwards.** With both turned off, Home Assistant showed "Locked" and "Safe". They now show On or Off, as the Envi app does.
- **Old readings no longer look current.** If Envi can't read a heater, that heater and its sensors now show as unavailable until it can be read again. Before, they kept showing the last values.
- **Setting a temperature and a mode together now changes both.** An automation that set 70°F and Heat didn't turn on a heater that was off.
- **The `smart_envi.get_schedule` action now returns the real schedule.** It always said the schedule was disabled and listed no times. It now lists every event in the week, with its day, time, temperature and title.

## ⚠️ Check your automations

- **Child Lock and Freeze Protection:** their on and off states haven't changed, so automations keep working.
- **Heaters can now become unavailable** when Envi can't read them. If an automation reacts to any change in a heater's state, it may run when that happens.

No other action is needed after updating.
