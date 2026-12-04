# Phantom Presence

Formerly known as **Presence Simulator**. The project was renamed in v1.1.1 to distinguish it from other presence simulation integrations. Existing installations, configurations, entity IDs and repository links are unchanged.

Phantom Presence is a custom integration for Home Assistant that simulates realistic occupancy by randomly controlling selected lights and switches during configurable activity windows.

Unlike history-based presence simulation, Phantom Presence generates activity dynamically and independently for each configured device.

## Features

- Independent random activity for each selected light or switch
- Configurable minimum and maximum ON and OFF durations
- Random initial delay when an activity window opens
- Configurable maximum number of simultaneous devices
- Up to ten activity windows, each with independent start and end conditions
- Fixed times, sunrise or sunset with offsets, and random time ranges
- Overnight windows and active weekdays per window
- Overlapping windows are combined into continuous activity
- Daily random boundary times remain stable across restarts
- Automatic cleanup when simulation stops or the activity window closes
- Protects devices that were already ON before the simulator attempted to use them
- Restores the master simulation switch after a Home Assistant restart
- Status sensor showing whether the simulator is disabled, waiting, or active, with calculated current and next window boundaries

Only select devices safe to activate unattended, such as lights and switches controlling lamps.

## Example

A typical holiday configuration could use:

- Activity window: Sunset -15 minutes to Sunrise +60 minutes
- Initial delay: 1-30 minutes
- ON duration: 5-25 minutes
- OFF duration: 20-90 minutes
- Maximum simultaneous lights: 2

Each selected light operates independently, producing natural overlapping activity rather than switching all lights together.

## Installation

### HACS

Phantom Presence is available through HACS.

[![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=GEPEGE&repository=presence_simulator&category=integration)

Open the integration using the link above, install it, and restart Home Assistant.

Then go to Settings → Devices & services → Add integration and search for Phantom Presence.

### Manual installation

Copy:

`custom_components/presence_simulator`

into your Home Assistant:

`/config/custom_components/`

Restart Home Assistant, then go to:

Settings > Devices & services > Add integration > Phantom Presence

## Configuration

After adding the integration, use Configure to select the number of activity windows (1–10). For each window, choose its start and end type independently: fixed time, sunrise, sunset, or random time range. Select the weekdays on which the window starts. Configure the two boundaries, then repeat for each additional window.

Finally select lights and switches, initial delays, ON/OFF durations and the maximum simultaneous devices. These settings apply to all windows. The master switch and status sensor retain their existing entity IDs. The status sensor also exposes the calculated current and next activity periods through four attributes: `current_window_start`, `current_window_end`, `next_window_start`, and `next_window_end`. Times include the local date and UTC offset.

Example: morning 06:00–08:00 and evening sunset minus 15 minutes until a random time between 23:00 and 01:00. Overnight windows belong to the weekday on which they start. Boundaries are checked once per minute.

Existing configurations are read automatically; no removal or reinstallation is required when upgrading.

## Status

Phantom Presence is publicly available through HACS. Feedback, bug reports and contributions are welcome.

## Disclaimer

This project is a vibe-coded initiative. I am not a professional developer, and this integration was built primarily through experimentation, testing, and AI-assisted development.
I created Phantom Presence because I missed the simple and effective presence simulation functionality I previously had with eedomus and could not find exactly the same experience in Home Assistant.
It started as a solution for my own home, but since it may be useful to others looking for the same functionality, I decided to share it with the Home Assistant community.
Please keep in mind that this is an independent community project. Use it at your own risk, and feel free to report issues, suggest improvements, or contribute fixes.

## License

Phantom Presence is open-source software released under the MIT License. See the [LICENSE](LICENSE) file for details.
