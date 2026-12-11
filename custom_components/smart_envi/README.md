# Envi Smart Heater Integration

> **⚠️ DISCLAIMER**: This is an **UNOFFICIAL** integration. This integration is not created, maintained, or endorsed by EHEAT, Inc. or Envi. It uses the Envi API in an unofficial capacity. Use at your own risk.

A comprehensive Home Assistant integration for Envi Smart Heaters (manufactured by [EHEAT, Inc.](https://www.eheat.com/)) with enhanced reliability, error handling, and advanced features.

## 🚀 Features

### Key Features

#### 🔧 Enhanced API Client
- **Envi API v2**: The same API version the Envi app uses
- **Smart Token Management**: Automatic token refresh with expiration tracking
- **Retry Logic**: Automatic retry on authentication failures
- **Error Classification**: Specific error types for better debugging
- **Connection Resilience**: Handles network issues gracefully
- **Schedules**: Reads heating schedules (view-only)

#### 🏠 Improved Climate Entities
- **Device Information**: Proper device registry integration with location support
- **Availability Tracking**: Real-time connection status via coordinator
- **Better State Management**: Accurate temperature and mode tracking
- **Temperature Unit Support**: Automatic conversion between Celsius and Fahrenheit
- **Extra State Attributes**: Signal strength, WiFi SSID, location, firmware version, schedule info, and more
- **Error Handling**: Specific error messages for different failure types
- **Coordinator-Based**: Uses DataUpdateCoordinator for efficient updates

#### 📊 Sensor Entities
Each heater automatically creates 11 sensors:
- **Signal Strength**: WiFi signal strength percentage
- **Firmware Version**: Device firmware version
- **Mode**: Current operating mode (Heat, Auto, etc.)
- **Schedule Name**: Name of active schedule
- **Schedule Temperature**: Temperature set by active schedule
- **Next Schedule Change**: When the schedule next changes the temperature
- **WiFi Network**: Connected WiFi SSID
- **Location**: Device location name
- **Model**: Device model number
- **Serial Number**: Device serial number
- **Last Update**: Timestamp of last device update

#### 🔘 Binary Sensor Entities
Each heater automatically creates 5 binary sensors:
- **Freeze Protection**: Freeze protection status (on/off)
- **Child Lock**: Child lock status (on/off)
- **Schedule Active**: Whether a schedule is currently active
- **Hold**: Whether device is in hold mode
- **Online**: Device connectivity status

#### 💡 Night Light and Calendar Entities
- **Night Light** (light): On/off, brightness and colour, on heaters that have one
- **Night Light Mode** (select): Auto, On or Off, as in the Envi app
- **Schedule** (calendar): The heater's weekly schedule

#### 🛠️ Custom Services
- `smart_envi.refresh_all`: Refresh all heaters via coordinator
- `smart_envi.get_schedule`: Get every event in a heater's weekly schedule
- `smart_envi.get_status`: Get detailed device status
- `smart_envi.test_connection`: Test API connection

Schedules are view-only: the Envi API has no known endpoint for saving or
deleting them, so edit them in the Envi app. In Home Assistant you can see them
as a calendar per heater, through the integration's options ("View schedules"),
or with `smart_envi.get_schedule`.

## 📋 Installation

Install it from Marketplace (see the [main README](../../README.md#installation)), or by hand:

1. Copy the `smart_envi` folder to your `custom_components` directory
2. Restart Home Assistant
3. Add the integration via the UI

## 🔧 Configuration

The integration uses the standard Home Assistant config flow:

1. Go to Settings → Devices & Services
2. Click "Add Integration"
3. Search for "Envi Smart Heater"
4. Enter your Envi account credentials
5. The integration will automatically discover your heaters and create all entities

## 🎯 Usage

### Basic Climate Control
The integration creates climate entities for each Envi heater:
- **Temperature Control**: Set target temperature (50°F - 86°F)
- **On/Off Control**: Turn heaters on/off
- **Both at once**: `climate.set_temperature` with `hvac_mode: heat` turns the heater on and sets its temperature
- **Current Temperature**: Real-time ambient temperature reading
- **Temperature Unit**: Automatically handles Celsius/Fahrenheit conversion

### Sensor Entities
All sensors are automatically created and update every 30 seconds:
- View device diagnostics in the sensor entities
- Use sensors in automations and dashboards
- Sensors are categorized as diagnostic entities

### Binary Sensors
Monitor device status with binary sensors:
- Use in automations to detect freeze protection, child lock, etc.
- Online sensor helps track device connectivity
- Schedule active sensor shows when schedules are running

### Custom Services

#### Refresh All Heaters
```yaml
action: smart_envi.refresh_all
```

#### Get Heater Schedule
Retrieve the current schedule for a heater. It lists every event in the week; edit the schedule in the Envi app.

```yaml
action: smart_envi.get_schedule
data:
  entity_id: climate.smart_envi_12345
```

**Response** (available in Developer Tools → Actions → Perform action):
```yaml
device_id: "12345"
schedule_id: 777
enabled: true
name: "My Schedule"
temperature: 68
temperature_unit: "F"
timezone: "America/Toronto"
next_change: "2026-10-12T22:00:00.000Z"  # UTC, as are trigger_time and day
trigger_time: "22:00"
day: "monday"
times:  # in the schedule's own time zone
  - day: "monday"
    time: "08:00:00"
    temperature: 72.0
    title: "Morning"
  - day: "monday"
    time: "18:00:00"
    temperature: 68.0
    title: "Evening"
```

#### Get Heater Status
```yaml
action: smart_envi.get_status
data:
  entity_id: climate.smart_envi_12345
```

#### Test Connection
```yaml
action: smart_envi.test_connection
```

**Note**: Some settings (freeze protect, child lock, hold) are read-only in Home Assistant. Change them in the Envi app.

## 🔍 Troubleshooting

### Common Issues

#### "Authentication failed"
- Check your Envi account credentials
- Ensure your account has active heaters
- Try re-authenticating via the integration settings

#### "No devices found"
- Verify you have Envi heaters in your account
- Check the Envi app to ensure heaters are online
- Restart the integration

#### "Device unavailable"

A heater shows as unavailable when Envi can't be reached, can't read the heater, or reports it offline. It comes back by itself once it can be read again.

- Check the "Online" binary sensor: **Off** means Envi reports the heater offline, and **unavailable** means Envi couldn't be read
- Check your internet connection, and whether the Envi app can see the heater
- Check the Home Assistant logs for specific errors

#### "Services not working"
- Ensure services are properly registered (check logs)
- Verify entity IDs are correct
- Some services may be read-only (see service descriptions)

### Debug Logging

Enable debug logging to see detailed information:

```yaml
logger:
  logs:
    custom_components.smart_envi: debug
```

## 🏗️ Architecture

### Components

- **API Client** (`api.py`): Handles all Envi API communication with token management
- **Coordinator** (`coordinator.py`): DataUpdateCoordinator for centralized device updates
- **Climate Platform** (`climate.py`): Home Assistant climate entities using coordinator
- **Sensor Platform** (`sensor.py`): Diagnostic sensor entities
- **Binary Sensor Platform** (`binary_sensor.py`): Status binary sensor entities
- **Light and Select Platforms** (`light.py`, `select.py`): Night light entities
- **Calendar Platform** (`calendar.py`, `schedule.py`): Schedule calendar
- **Base Entity** (`entity.py`): Shared availability rule
- **Config Flow** (`config_flow.py`): Setup and configuration
- **Services** (`services.py`): Custom Home Assistant services

### Update Mechanism

The integration uses a DataUpdateCoordinator that:
- Updates all devices in parallel every 30 seconds
- Fetches the device list on each update, and reloads the integration once to add a new heater
- Shows a heater as unavailable while it can't be read
- Provides efficient updates to all entity types

### Error Handling

The integration includes comprehensive error handling:

- **EnviApiError**: General API errors with detailed messages
- **EnviAuthenticationError**: Authentication failures with automatic retry
- **EnviDeviceError**: Device-specific errors
- **UpdateFailed**: No heater could be read, so every heater shows as unavailable

### Token Management

- Automatic token refresh before expiration (5-minute buffer)
- JWT token parsing for accurate expiration tracking
- Concurrent request protection with asyncio locks
- Graceful fallback for authentication failures

## 🔄 Updates

The integration automatically updates device states every 30 seconds via the coordinator:
- All devices update in parallel for efficiency
- Immediate refresh after user actions (temperature changes, on/off)
- A heater that can't be read shows as unavailable until it can; other heaters aren't affected

## 📊 Monitoring

Monitor your integration health through:
- Home Assistant device registry (shows all entities per device)
- Integration status in Settings → Devices & Services
- Online binary sensor for device connectivity
- Debug logs for detailed operation information
- Sensor entities for device diagnostics

## 🤝 Contributing

This integration is designed to be robust and user-friendly. If you encounter issues:

1. Check the troubleshooting section
2. Enable debug logging
3. Review the Home Assistant logs
4. Check sensor and binary sensor values for diagnostics
5. Report issues with detailed logs

## ⚠️ Disclaimer

This is an **UNOFFICIAL** integration. This integration is:
- **NOT** created, maintained, or endorsed by EHEAT, Inc. or Envi
- **NOT** an official Home Assistant integration
- Uses the Envi API in an **unofficial capacity**
- Provided "as-is" without warranty
- May stop working if EHEAT changes their API

Use at your own risk. The developers are not responsible for any issues that may arise from using this integration.

## 🙏 Credits

- **Original Author**: [@wlatic](https://github.com/wlatic) - Initial Envi Heater integration
- **Current Maintainer**: [@rendershome](https://github.com/rendershome) - Enhanced with DataUpdateCoordinator, sensor platform, binary sensor platform, and improved error handling
- **Manufacturer**: [EHEAT, Inc.](https://www.eheat.com/) - Envi Smart Heaters

## 📝 Version History

### v3.2.3 (Current)
- Heaters added in the Envi app appear without reloading the integration
- See [RELEASE_NOTES_v3.2.3.md](../../RELEASE_NOTES_v3.2.3.md) for full details

### v3.2.2
- Outages no longer fill the log, and temperatures are sent as whole degrees
- See [RELEASE_NOTES_v3.2.2.md](../../RELEASE_NOTES_v3.2.2.md) for full details

### v3.2.1
- Child Lock and Freeze Protection wording, stale readings, setting temperature and mode together, and `get_schedule` fixed
- See [RELEASE_NOTES_v3.2.1.md](../../RELEASE_NOTES_v3.2.1.md) for full details

### v3.2.0
- Moved to Envi API v2
- See [RELEASE_NOTES_v3.2.0.md](../../RELEASE_NOTES_v3.2.0.md) for full details

### v3.1.0
- Night light control, plus fixes for inverted sensors, accounts without schedules, and logging in again
- See [RELEASE_NOTES_v3.1.0.md](../../RELEASE_NOTES_v3.1.0.md) for full details

### v2.0.0
- **First Official Release**: Production-ready integration
- **Complete Feature Set**: All features consolidated from pre-release phase
- See [RELEASE_NOTES_v2.0.0.md](../../RELEASE_NOTES_v2.0.0.md) for full details

### Pre-Release Phase (v15.*)
All v15.* versions were pre-releases for testing and development. These have been consolidated into v2.0.0.

### Original Fork (v0.10.0, v1.0.0)
- **Original Author**: [@wlatic](https://github.com/wlatic)
- Initial Envi Heater integration with basic climate control
- Simple API integration and JWT authentication
