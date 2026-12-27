from datetime import datetime
from zoneinfo import ZoneInfo

from commerce.context import _build_hint, _time_of_day

IST = ZoneInfo("Asia/Kolkata")


def test_time_of_day_buckets():
    assert _time_of_day(6) == "morning"
    assert _time_of_day(13) == "afternoon"
    assert _time_of_day(17) == "evening"
    assert _time_of_day(20) == "dinner"
    assert _time_of_day(1) == "late_night"


def test_weather_hints_override_daypart():
    vibe, hint = _build_hint("afternoon", 28.0, 63, 2.4)
    assert vibe == "rainy"
    assert "rainy" in hint

    vibe, hint = _build_hint("dinner", 36.0, 0, 0.0)
    assert vibe == "hot"
    assert "cooling" in hint

    vibe, hint = _build_hint("evening", 16.0, 1, 0.0)
    assert vibe == "cool"
    assert "warm" in hint


def test_daypart_fallback_when_weather_unavailable():
    vibe, hint = _build_hint("evening", None, None, None)
    assert vibe == "evening"
    assert "evening" in hint
    assert datetime(2026, 12, 27, 17, 0, tzinfo=IST).hour == 17
