"""Daily activity windows, including mixed and random boundaries."""
from datetime import datetime, time, timedelta, timezone
import hashlib
import random

from homeassistant.helpers.sun import get_astral_event_date
from homeassistant.util import dt as dt_util

from . import const as c

WINDOWS = "activity_windows"
MODES = ["fixed", "sunrise", "sunset", "random"]


def get_windows(options):
    """Read new windows or adapt legacy options without changing entry IDs."""
    if WINDOWS in options:
        return options[WINDOWS]
    if options.get(c.CONF_ACTIVITY_WINDOW_MODE) == c.ACTIVITY_WINDOW_MODE_SUN:
        return [{
            "weekdays": c.DEFAULT_FIXED_WEEKDAYS,
            "start": {"mode": options.get(c.CONF_SUN_START_EVENT, c.DEFAULT_SUN_START_EVENT),
                      "offset": options.get(c.CONF_SUN_START_OFFSET_MINUTES, c.DEFAULT_SUN_START_OFFSET_MINUTES)},
            "end": {"mode": options.get(c.CONF_SUN_END_EVENT, c.DEFAULT_SUN_END_EVENT),
                    "offset": options.get(c.CONF_SUN_END_OFFSET_MINUTES, c.DEFAULT_SUN_END_OFFSET_MINUTES)},
        }]
    return [{
        "weekdays": options.get(c.CONF_FIXED_WEEKDAYS, c.DEFAULT_FIXED_WEEKDAYS),
        "start": {"mode": "fixed", "time": options.get(c.CONF_FIXED_START_TIME, c.DEFAULT_FIXED_START_TIME)},
        "end": {"mode": "fixed", "time": options.get(c.CONF_FIXED_END_TIME, c.DEFAULT_FIXED_END_TIME)},
    }]


def boundary(hass, entry_id, day, index, side, spec):
    """Resolve a boundary for its local reference date."""
    mode = spec["mode"]
    if mode in ("sunrise", "sunset"):
        event = get_astral_event_date(hass, mode, day)
        if event is None:
            return None
        return event + timedelta(minutes=int(spec.get("offset", 0)))
    tz = dt_util.DEFAULT_TIME_ZONE
    first = datetime.combine(day, time.fromisoformat(spec["time"]), tzinfo=tz)
    if mode == "random":
        last = datetime.combine(day, time.fromisoformat(spec["latest"]), tzinfo=tz)
        if last < first:
            last += timedelta(days=1)
        seed = hashlib.sha256(f"{entry_id}:{day}:{index}:{side}".encode()).digest()
        seconds = random.Random(seed).randint(0, int((last-first).total_seconds()))
        first += timedelta(seconds=seconds)
    return first.astimezone(timezone.utc)


def interval(hass, entry_id, day, index, window):
    """Resolve a window and its overnight end using its nominal boundaries."""
    start_spec = window["start"]
    end_spec = window["end"]
    start = boundary(hass, entry_id, day, index, "start", start_spec)
    if start is None:
        return None
    nominal_start = boundary(hass, entry_id, day, index, "start",
        dict(start_spec, mode="fixed") if start_spec["mode"] == "random" else start_spec)
    nominal_end = boundary(hass, entry_id, day, index, "end",
        dict(end_spec, mode="fixed") if end_spec["mode"] == "random" else end_spec)
    if nominal_start is None or nominal_end is None:
        return None
    end_day = day
    if nominal_end <= nominal_start:
        end_day += timedelta(days=1)
    end = boundary(hass, entry_id, end_day, index, "end", end_spec)
    if end is None or end <= start:
        return None
    return start, end


def active_at(hass, entry_id, windows, now):
    """Evaluate the union of windows, including overnight reference dates."""
    local_day = dt_util.as_local(now).date()
    now = now.astimezone(timezone.utc)
    for index, window in enumerate(windows):
        for delta in (-2, -1, 0, 1):
            day = local_day + timedelta(days=delta)
            if c.DEFAULT_FIXED_WEEKDAYS[day.weekday()] not in window["weekdays"]:
                continue
            bounds = interval(hass, entry_id, day, index, window)
            if bounds is not None and bounds[0] <= now < bounds[1]:
                return True
    return False


def window_details(hass, entry_id, windows, now):
    """Return current and next continuous periods in local ISO format."""
    local_day = dt_util.as_local(now).date()
    now = now.astimezone(timezone.utc)
    periods = []
    # Include previous overnight windows and at least one full weekday cycle.
    for index, window in enumerate(windows):
        for delta in range(-2, 15):
            day = local_day + timedelta(days=delta)
            if c.DEFAULT_FIXED_WEEKDAYS[day.weekday()] not in window["weekdays"]:
                continue
            bounds = interval(hass, entry_id, day, index, window)
            if bounds is not None:
                periods.append(bounds)
    merged = []
    for start, end in sorted(periods):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    current = next((p for p in merged if p[0] <= now < p[1]), None)
    upcoming = next((p for p in merged if p[0] > now), None)

    def format_boundary(period, index):
        return dt_util.as_local(period[index]).isoformat() if period else None

    return {
        "current_window_start": format_boundary(current, 0),
        "current_window_end": format_boundary(current, 1),
        "next_window_start": format_boundary(upcoming, 0),
        "next_window_end": format_boundary(upcoming, 1),
    }
