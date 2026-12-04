"""Isolated scheduler regression tests (no running Home Assistant required)."""
import importlib.util
import pathlib
import sys
import types
import unittest
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "custom_components" / "presence_simulator"
TZ = ZoneInfo("Europe/Paris")
DAY = date(2026, 12, 3)


def local(day, hour, minute=0, second=0):
    return datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=TZ)


def solar(_hass, event, day):
    return local(day, 8 if event == "sunrise" else 17).astimezone(timezone.utc)


def load_schedule():
    """Load real scheduler and constants with only HA's time/solar API stubbed."""
    modules = {}
    for name in ("homeassistant", "homeassistant.helpers", "homeassistant.helpers.sun",
                 "homeassistant.util", "homeassistant.util.dt", "presence_simulator"):
        modules[name] = types.ModuleType(name)
    modules["homeassistant.helpers.sun"].get_astral_event_date = solar
    dt = modules["homeassistant.util.dt"]
    dt.DEFAULT_TIME_ZONE = TZ
    dt.as_local = lambda value: value.astimezone(TZ)
    modules["homeassistant.util"].dt = dt
    modules["presence_simulator"].__path__ = [str(PACKAGE)]
    with patch.dict(sys.modules, modules):
        spec = importlib.util.spec_from_file_location(
            "presence_simulator.schedule", PACKAGE / "schedule.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


s = load_schedule()
ALL = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def fixed(t):
    return {"mode": "fixed", "time": t}


def random_time(first, last):
    return {"mode": "random", "time": first, "latest": last}


def window(start, end, days=None):
    return {"start": start, "end": end, "weekdays": ALL if days is None else days}


class ScheduleTests(unittest.TestCase):
    def active(self, windows, instant):
        return s.active_at(None, "test-entry", windows, instant)

    def interval(self, w, day=DAY, index=0):
        return s.interval(None, "test-entry", day, index, w)

    def test_fixed_half_open(self):
        w = [window(fixed("09:00"), fixed("10:00"))]
        self.assertFalse(self.active(w, local(DAY, 8, 59, 59)))
        self.assertTrue(self.active(w, local(DAY, 9)))
        self.assertTrue(self.active(w, local(DAY, 9, 59, 59)))
        self.assertFalse(self.active(w, local(DAY, 10)))

    def test_weekday(self):
        w = [window(fixed("09:00"), fixed("10:00"), ["fri"])]
        self.assertFalse(self.active(w, local(DAY, 9, 30)))
        self.assertTrue(self.active(w, local(DAY + timedelta(days=1), 9, 30)))

    def test_overnight_weekday_belongs_to_start(self):
        w = [window(fixed("23:00"), fixed("01:00"), ["thu"])]
        tomorrow = DAY + timedelta(days=1)
        self.assertTrue(self.active(w, local(tomorrow, 0, 30)))
        self.assertFalse(self.active(w, local(tomorrow, 1)))
        self.assertFalse(self.active(w, local(tomorrow, 23, 30)))

    def test_sunset_fixed_end_and_offset(self):
        w = window({"mode": "sunset", "offset": -15}, fixed("22:00"))
        start, end = self.interval(w)
        self.assertEqual(start, local(DAY, 16, 45))
        self.assertEqual(end, local(DAY, 22))

    def test_sunset_random_end_forced_after_midnight(self):
        w = window({"mode": "sunset"}, random_time("00:05", "00:15"))
        start, end = self.interval(w)
        tomorrow = DAY + timedelta(days=1)
        self.assertEqual(start, local(DAY, 17))
        self.assertGreaterEqual(end, local(tomorrow, 0, 5))
        self.assertLessEqual(end, local(tomorrow, 0, 15))
        self.assertTrue(self.active([w], local(tomorrow, 0, 4)))
        self.assertFalse(self.active([w], end))

    def test_random_end_range_crosses_midnight(self):
        w = window({"mode": "sunset"}, random_time("23:00", "01:00"))
        for n in range(60):
            day = DAY + timedelta(days=n)
            start, end = self.interval(w, day)
            self.assertGreaterEqual(end, local(day, 23))
            self.assertLessEqual(end, local(day + timedelta(days=1), 1))
            self.assertTrue(self.active([w], end - timedelta(seconds=1)))
            self.assertFalse(self.active([w], end))

    def test_random_restart_stability_and_daily_variation(self):
        w = window(random_time("09:00", "09:30"), random_time("10:00", "11:00"))
        expected = self.interval(w)
        fresh = load_schedule()
        self.assertEqual(expected, fresh.interval(None, "test-entry", DAY, 0, w))
        ends = {self.interval(w, DAY + timedelta(days=n))[1].astimezone(TZ).time()
                for n in range(10)}
        self.assertGreater(len(ends), 1)

    def test_overlapping_and_adjacent_windows(self):
        windows = [window(fixed("08:20"), fixed("08:40")),
                   window(fixed("08:30"), fixed("08:45")),
                   window(fixed("08:45"), fixed("09:00"))]
        self.assertTrue(self.active(windows, local(DAY, 8, 40)))
        self.assertTrue(self.active(windows, local(DAY, 8, 45)))
        self.assertFalse(self.active(windows, local(DAY, 9)))
        details = s.window_details(None, "test-entry", windows, local(DAY, 8, 35))
        self.assertEqual(details["current_window_start"], local(DAY, 8, 20).isoformat())
        self.assertEqual(details["current_window_end"], local(DAY, 9).isoformat())

    def test_separate_windows_and_next(self):
        windows = [window(fixed("09:00"), fixed("10:00")),
                   window(fixed("11:00"), fixed("12:00"))]
        now = local(DAY, 10, 30)
        self.assertFalse(self.active(windows, now))
        details = s.window_details(None, "test-entry", windows, now)
        self.assertIsNone(details["current_window_start"])
        self.assertEqual(details["next_window_start"], local(DAY, 11).isoformat())

    def test_legacy_fixed_and_solar(self):
        w = s.get_windows({"fixed_start_time": "21:00", "fixed_end_time": "02:00",
                           "fixed_weekdays": ["thu"]})
        self.assertTrue(self.active(w, local(DAY, 22)))
        self.assertFalse(self.active(w, local(DAY + timedelta(days=1), 22)))
        w = s.get_windows({"activity_window_mode": "sun", "sun_start_event": "sunset",
                           "sun_start_offset_minutes": -15, "sun_end_event": "sunrise",
                           "sun_end_offset_minutes": 60})
        start, end = self.interval(w[0])
        self.assertEqual(start, local(DAY, 16, 45))
        self.assertEqual(end, local(DAY + timedelta(days=1), 9))

    def test_missing_solar_event(self):
        with patch.object(s, "get_astral_event_date", return_value=None):
            self.assertIsNone(self.interval(window({"mode": "sunset"}, fixed("22:00"))))

    def test_dst_overnight_elapsed_duration(self):
        w = window(fixed("23:00"), fixed("04:00"))
        for day, expected_hours in [(date(2026, 3, 28), 4), (date(2026, 10, 24), 6)]:
            start, end = self.interval(w, day)
            self.assertEqual(end - start, timedelta(hours=expected_hours))
            self.assertFalse(self.active([w], end))

    def test_inverted_random_sample_is_skipped(self):
        w = window(random_time("09:00", "10:00"), random_time("09:30", "09:45"))
        original = s.boundary
        def fake(hass, entry_id, day, index, side, spec):
            if spec["mode"] == "random":
                return local(day, 10 if side == "start" else 9, 0 if side == "start" else 30)
            return original(hass, entry_id, day, index, side, spec)
        with patch.object(s, "boundary", side_effect=fake):
            self.assertIsNone(self.interval(w))


if __name__ == "__main__":
    unittest.main()
