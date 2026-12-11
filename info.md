# Envi Smart Heater - Home Assistant Integration

> **⚠️ DISCLAIMER**: This is an **UNOFFICIAL** integration. This integration is not created, maintained, or endorsed by EHEAT, Inc. or Envi. It uses the Envi API in an unofficial capacity. Use at your own risk.

Custom component for Home Assistant to interact with [Envi eHeat Smart Heaters](https://www.eheat.com/).

![Envi eHeat integration preview](example.png)

## Features

- **Full Climate Control**: Temperature control (50°F - 86°F) and on/off functionality
- **Comprehensive Sensors**: 11 sensors per device
- **Status Monitoring**: 5 binary sensors for device status
- **Efficient Updates**: DataUpdateCoordinator with parallel device updates
- **Temperature Conversion**: Automatic Celsius/Fahrenheit support
- **Night Light**: on/off, brightness, colour and Auto mode
- **Custom Services**: Reading schedules and heater status

## Installation

### Via Marketplace

Marketplace is built into Home Assistant and replaces HACS.

1. Open Marketplace in Home Assistant
2. Add this repository's GitHub address as a custom repository (Home Assistant asks you to connect GitHub first)
3. Install "Envi Smart Heater"
4. Restart Home Assistant

### Manual Installation

1. Copy the `custom_components/smart_envi` folder to your `custom_components` directory
2. Restart Home Assistant
3. Add the integration via Settings → Devices & Services

## Configuration

1. Go to Settings → Devices & Services
2. Click "Add Integration"
3. Search for "Envi Smart Heater"
4. Enter your Envi account credentials
5. The integration will automatically discover your heaters

## What Gets Created

For each heater:
- **1 Climate Entity**: Temperature control and on/off
- **11 Sensor Entities**: Signal strength, firmware, mode, schedule info, next schedule change, WiFi, location, model, serial, last update
- **5 Binary Sensors**: Freeze protect, child lock, schedule active, hold, online
- **Schedule Calendar**: the weekly schedule, view-only
- **Night Light**: a light and a mode select

## Requirements

- Home Assistant 2026.11 or later
- Envi account with active heaters
- Internet connection

## Documentation

See the [full documentation](custom_components/smart_envi/README.md) for detailed usage, services, and troubleshooting.

## ⚠️ Disclaimer

This is an **UNOFFICIAL** integration. This integration is not created, maintained, or endorsed by EHEAT, Inc. or Envi. It uses the Envi API in an unofficial capacity. Use at your own risk.

## Credits

- **Original Author**: [@wlatic](https://github.com/wlatic) - Initial Envi Heater integration
- **Current Maintainer**: [@rendershome](https://github.com/rendershome) - Enhanced and maintained for the Home Assistant community
- **Manufacturer**: [EHEAT, Inc.](https://www.eheat.com/) - Envi Smart Heaters

## Support

For issues, feature requests, or questions, please open an issue on GitHub.
