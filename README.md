# Envi Smart Heater Integration for Home Assistant

> **⚠️ DISCLAIMER**: This is an **UNOFFICIAL** integration. This integration is not created, maintained, or endorsed by EHEAT, Inc. or Envi. It uses the Envi API in an unofficial capacity. Use at your own risk.

A comprehensive Home Assistant integration for Envi Smart Heaters with enhanced reliability, error handling, and advanced features.

![Envi eHeat integration preview](example.png)

## Features

- **Climate Control**: Full temperature control (50°F - 86°F) and on/off functionality
- **Sensor Platform**: 11 sensors per device (signal strength, firmware, mode, schedule info, next schedule change, WiFi, location, model, serial, last update)
- **Binary Sensor Platform**: 5 binary sensors per device (freeze protect, child lock, schedule active, hold, online)
- **Night Light**: on/off, brightness and colour, plus its Auto / On / Off mode
- **DataUpdateCoordinator**: Efficient parallel updates for all devices
- **Temperature Conversion**: Automatic Celsius/Fahrenheit conversion support
- **Custom Services**: Reading schedules and heater status
- **Robust Error Handling**: A heater that can't be read shows as unavailable instead of showing old values

## Installation

### Marketplace (Recommended)

Marketplace is built into Home Assistant and replaces HACS.

1. Open Marketplace in Home Assistant
2. Add this repository's GitHub address as a custom repository (Home Assistant asks you to connect GitHub first)
3. Install "Envi Smart Heater"
4. Restart Home Assistant

### Manual Installation

1. Copy the `custom_components/smart_envi` folder to your `custom_components` directory
2. Restart Home Assistant
3. Add the integration via Settings → Devices & Services → Add Integration

## Configuration

1. Go to Settings → Devices & Services
2. Click "Add Integration"
3. Search for "Envi Smart Heater"
4. Enter your Envi account credentials
5. The integration will automatically discover your heaters and create all entities

## What Gets Created

For each Envi heater, the integration creates:
- **1 Climate Entity**: Temperature control and on/off
- **11 Sensor Entities**: Signal strength, firmware version, mode, schedule name/temperature, next schedule change, WiFi SSID, location, model, serial number, last update
- **5 Binary Sensor Entities**: Freeze protection, child lock, schedule active, hold, online status
- **Schedule** (calendar): the heater's weekly schedule, view-only
- **Night Light** (light): on/off, brightness and RGB colour. Turning it on sets the app's On mode, turning it off sets Off; in Auto mode it shows as off
- **Night Light Mode** (select): Auto, On or Off, as in the Envi app

## Usage

### Basic Climate Control

Control your heaters through the climate entities:
- Set target temperature
- Turn heaters on/off, on their own or together with a new temperature
- View current ambient temperature

### Custom Services

- `smart_envi.refresh_all`: Refresh all heaters
- `smart_envi.get_status`: Get detailed device status
- `smart_envi.get_schedule`: Get every event in a heater's weekly schedule
- `smart_envi.test_connection`: Test API connection

Schedules are view-only in Home Assistant (the Envi API offers no way to save them); edit them in the Envi app.

See the [full documentation](custom_components/smart_envi/README.md) for detailed usage examples.

## Requirements

- Home Assistant 2026.11 or later
- Envi account with active heaters
- Internet connection

## Limitations

Some device settings (freeze protect, child lock, hold) cannot be changed via the API and must be configured through the Envi mobile app.

## Troubleshooting

Enable debug logging:

```yaml
logger:
  logs:
    custom_components.smart_envi: debug
```

See the [troubleshooting guide](custom_components/smart_envi/README.md#troubleshooting) for common issues.

## Development

The dev tooling runs on Linux, macOS or WSL (Home Assistant does not run natively on Windows) and needs [uv](https://docs.astral.sh/uv/).

```bash
scripts/setup     # create the virtualenv (~/.venvs/smart_envi) and install Home Assistant, pytest and ruff
scripts/test      # run the test suite
scripts/lint      # format and lint
scripts/develop   # run a local Home Assistant at http://localhost:8123 with this integration loaded
scripts/live-check  # check the API client against your real Envi account (read-only; --write, --dump)
```

Dev dependencies in `requirements.txt` pin Home Assistant together with [`pytest-homeassistant`](https://github.com/home-assistant/core/tree/dev/packages/pytest-homeassistant), Home Assistant's own test package, whose version always matches the Home Assistant release it supports. Upgrade the two together. Set `VENV=/some/path` to use a different virtualenv location.

## Contributing

Issues and pull requests are welcome! Please check existing issues before creating a new one.

## License

This project is licensed under the MIT License.

## ⚠️ Disclaimer

This is an **UNOFFICIAL** integration. This integration is:
- **NOT** created, maintained, or endorsed by EHEAT, Inc. or Envi
- **NOT** an official Home Assistant integration
- Uses the Envi API in an **unofficial capacity**
- Provided "as-is" without warranty
- May stop working if EHEAT changes their API

Use at your own risk. The developers are not responsible for any issues that may arise from using this integration.

## Credits

- **Original Author**: [@wlatic](https://github.com/wlatic) - Initial Envi Heater integration
- **Current Maintainer**: [@rendershome](https://github.com/rendershome) - Enhanced and maintained for the Home Assistant community
- **Manufacturer**: [EHEAT, Inc.](https://www.eheat.com/) - Envi Smart Heaters
- Uses the Envi API for device communication (unofficial use)
