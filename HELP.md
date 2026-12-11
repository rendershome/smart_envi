# Smart Envi Integration - Help & Configuration Guide

## Integration Options

### Polling Interval (Scan Interval)

**Default**: 30 seconds (recommended)

**Range**: 10-300 seconds

**Guidelines**:
- **Lower values** (10-20 seconds): More frequent updates but higher API usage
- **Recommended** (30 seconds): Good balance between responsiveness and API usage
- **Higher values** (60-300 seconds): Less API usage but slower response to changes
- **Minimum**: 10 seconds to avoid API rate limiting

**When to adjust**:
- Decrease if you need faster updates for automations
- Increase if you're experiencing API rate limiting issues
- Keep at default for most use cases

### API Timeout

**Default**: 15 seconds (recommended)

**Range**: 5-60 seconds

**Guidelines**:
- **Lower values** (5-10 seconds): Faster failure detection but may timeout on slow connections
- **Recommended** (15 seconds): Works well for most internet connections
- **Higher values** (30-60 seconds): Better for slow/unstable internet connections

**When to adjust**:
- Increase if you have slow internet or frequent timeout errors
- Decrease if you want faster failure detection
- Keep at default for most use cases

## Schedules

Schedules are view-only in Home Assistant, because Envi's API offers no way to save them. Create and edit them in the Envi app.

There are three ways to see a heater's schedule:

- **Calendar**: each heater has a Schedule calendar
- **Options**: open the integration's options and choose **View schedules**
- **Action**: `smart_envi.get_schedule` returns every event in the week, for use in scripts and automations

## Troubleshooting

### Common Issues

**"Authentication failed"**
- Check your Envi account credentials
- Ensure your account has active heaters
- Try re-authenticating via the integration settings

**"No devices found"**
- Verify you have Envi heaters in your account
- Check the Envi app to ensure heaters are online
- Restart the integration

**"Device unavailable"**

A heater shows as unavailable when Envi can't be reached, can't read the heater, or reports it offline. It comes back by itself once it can be read again.

- Check the "Online" binary sensor: **Off** means Envi reports the heater offline, and **unavailable** means Envi couldn't be read
- Check your internet connection, and whether the Envi app can see the heater
- Check the Home Assistant logs for specific errors

### Debug Logging

Enable debug logging to see detailed information:

```yaml
logger:
  logs:
    custom_components.smart_envi: debug
```

## Additional Resources

- [Full Documentation](https://github.com/rendershome/smart_envi)
- [Report Issues](https://github.com/rendershome/smart_envi/issues)

