# Release v3.2.0

Changes since `v3.1.0`. Still requires Home Assistant 2026.11 or later.

If you're updating from `v3.0.0`, you also get everything in [v3.1.0](https://github.com/rendershome/smart_envi/blob/main/RELEASE_NOTES_v3.1.0.md), including its note about checking automations that use Freeze Protection or Child Lock.

## ✨ New

- **The integration now uses version 2 of Envi's API**, the same one the Envi app uses. Your entities and settings stay the same, and you don't need to log in again.

## 🐛 Fixes

- **Schedules in Fahrenheit showed the wrong temperatures.** The calendar and the options menu's schedule viewer showed an 80°F event as 26.67°F. They now show the temperature set in the Envi app.
- **If Envi's list of heaters can't be read, your heaters now show as unavailable.** Before, Home Assistant could keep showing old values as if they were current.

## 🌡️ If your heaters are set to Celsius

The new API was tested on a Fahrenheit heater only. Please check that your schedule temperatures match the Envi app.

No other action is needed after updating.
