# Release v3.1.0

Changes since `v3.0.0`. Still requires Home Assistant 2026.11 or later.

## ✨ New

- **Night light control.** Each heater with a night light gets two new entities:
  - **Night Light** (light): on/off, brightness and colour. Turning it on sets the Envi app's On mode, and turning it off sets Off. In Auto mode it shows as off.
  - **Night Light Mode** (select): Auto, On or Off, the same choices as the Envi app.

  Changes show in Home Assistant straight away. The heater itself takes a few seconds to report them.
- **The Envi icon now shows for the integration** in Home Assistant, instead of the "icon not available" placeholder.

## 🐛 Fixes

- **Freeze Protection and Child Lock showed the opposite of their real state.** A heater with both turned off in the Envi app showed both as on. They now match the app.
- **An account with no schedules logged an error every 30 seconds.** Envi answers "no schedules" with an error code, and the integration treated it as a failure. It now counts as zero schedules, and the options menu's schedule viewer says there are none.
- **A changed password now asks you to log in again straight away.** Before, polling just kept failing until Home Assistant was restarted.
- **Losing the connection to Envi no longer counts as a wrong password.** If Envi is down or unreachable during setup, the integration now retries instead of asking you to log in again, and the setup form says "cannot connect" instead of "invalid credentials".
- **Being rate limited by Envi could cause a crash.** This happened when Envi gave its retry time as a date. The integration now waits the time Envi asks for.

## ⚠️ Check your automations

If an automation or card relied on Freeze Protection or Child Lock showing the opposite of the app, it will now see the real value. Update it to match.

No other action is needed after updating.
