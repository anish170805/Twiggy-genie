"""Distance, delivery ETA and open-hours helpers."""

from __future__ import annotations

import math
import os
from datetime import datetime, time
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def distance_km(lat1, lng1, lat2, lng2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def eta_minutes(prep_minutes, lat1, lng1, lat2, lng2):
    return prep_minutes + math.ceil(distance_km(lat1, lng1, lat2, lng2) / 25 * 60)


def _enforce_open_hours() -> bool:
    return os.getenv("ENFORCE_OPEN_HOURS", "").strip().lower() in {"1", "true", "yes", "on"}


def is_open(restaurant, *, now: datetime | None = None) -> bool:
    """Closed flag from the data wins; optional IST open-hours check fails closed."""
    if not restaurant.get("is_open"):
        return False
    if not _enforce_open_hours():
        return True
    try:
        start_text, end_text = str(restaurant.get("open_hours", "")).split("-", 1)
        sh, sm = (int(part) for part in start_text.split(":", 1))
        eh, em = (int(part) for part in end_text.split(":", 1))
        start = time(sh, sm)
        end = time(eh, em)
    except (TypeError, ValueError):
        return False
    current = now.astimezone(IST).time() if now is not None else datetime.now(IST).time()
    if start == end:
        return True
    if start < end:
        return start <= current < end
    return current >= start or current < end
