"""Time-of-day and live weather context for open-ended vibe suggestions."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from db.connection import get_engine

from .models import ContextOut
from .profile import load_profile, valid_uuid

IST = ZoneInfo("Asia/Kolkata")
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"

_WMO_LABELS: dict[int, str] = {
    0: "clear",
    1: "mostly clear",
    2: "partly cloudy",
    3: "cloudy",
    45: "foggy",
    48: "foggy",
    51: "light drizzle",
    53: "drizzle",
    55: "heavy drizzle",
    56: "freezing drizzle",
    57: "freezing drizzle",
    61: "light rain",
    63: "rainy",
    65: "heavy rain",
    66: "freezing rain",
    67: "heavy freezing rain",
    71: "light snow",
    73: "snowy",
    75: "heavy snow",
    77: "snow",
    80: "rain showers",
    81: "rain showers",
    82: "heavy rain showers",
    85: "snow showers",
    86: "heavy snow showers",
    95: "thunderstorm",
    96: "thunderstorm",
    99: "thunderstorm",
}

_RAIN_CODES = {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99}


def _time_of_day(hour: int) -> str:
    if 5 <= hour < 11:
        return "morning"
    if 11 <= hour < 16:
        return "afternoon"
    if 16 <= hour < 19:
        return "evening"
    if 19 <= hour < 23:
        return "dinner"
    return "late_night"


def _build_hint(time_of_day: str, temp_c: float | None, weather_code: int | None, precip: float | None) -> tuple[str, str]:
    is_rainy = (weather_code in _RAIN_CODES) or ((precip or 0.0) > 0.1)
    if is_rainy:
        return "rainy", "rainy weather calls for hot, crispy or comforting dishes like pakora, chai snacks, soup, noodles or hot biryani"
    if temp_c is not None:
        if temp_c >= 33:
            return "hot", "hot weather calls for light, cooling options like salads, curd rice, lassi, chilled desserts or light South Indian meals"
        if temp_c <= 20:
            return "cool", "cool weather calls for warm, hearty comfort food like rich curries, biryani, fried rice, rolls or hot desserts"

    daypart_hints = {
        "morning": ("morning", "breakfast vibe: light, fresh options like idli, dosa, poha, parathas or chai snacks"),
        "afternoon": ("afternoon", "lunch vibe: balanced meals like thali, rice bowls, biryani, dal-roti or salads"),
        "evening": ("evening", "evening snack vibe: street food, chaat, dosa, rolls, momos or light crispy bites"),
        "dinner": ("dinner", "dinner vibe: comforting main courses like curries with bread, biryani, fried rice or hearty bowls"),
        "late_night": ("late_night", "late-night vibe: quick, satisfying bites like rolls, noodles, fried rice or biryani"),
    }
    return daypart_hints[time_of_day]


def _fetch_weather(lat: float, lng: float) -> tuple[float | None, int | None, float | None]:
    try:
        resp = httpx.get(
            OPEN_METEO_URL,
            params={
                "latitude": lat,
                "longitude": lng,
                "current": "temperature_2m,precipitation,weather_code",
                "timezone": "Asia/Kolkata",
            },
            timeout=4.0,
        )
        resp.raise_for_status()
        current = resp.json().get("current") or {}
        temp_raw = current.get("temperature_2m")
        code_raw = current.get("weather_code")
        precip_raw = current.get("precipitation")
        temp_c = float(temp_raw) if temp_raw is not None else None
        code = int(code_raw) if code_raw is not None else None
        precip = float(precip_raw) if precip_raw is not None else None
        return temp_c, code, precip
    except Exception:
        return None, None, None


def get_vibe_context(user_id: str, *, now: datetime | None = None) -> ContextOut:
    uid = valid_uuid(user_id)
    with get_engine().connect() as conn:
        profile = load_profile(conn, uid)

    current_dt = now.astimezone(IST) if now is not None else datetime.now(IST)
    time_of_day = _time_of_day(current_dt.hour)
    local_time = current_dt.strftime("%I:%M %p").lstrip("0")

    temp_c: float | None = None
    code: int | None = None
    precip: float | None = None
    lat = profile.get("lat")
    lng = profile.get("lng")
    if lat is not None and lng is not None:
        temp_c, code, precip = _fetch_weather(float(lat), float(lng))

    weather_available = temp_c is not None or code is not None
    weather_condition = _WMO_LABELS.get(code, "unknown") if code is not None else None
    vibe, hint = _build_hint(time_of_day, temp_c, code, precip)

    return ContextOut(
        city=profile["city"],
        local_time=f"{local_time} IST",
        time_of_day=time_of_day,
        weather_available=weather_available,
        temperature_c=round(temp_c, 1) if temp_c is not None else None,
        weather_condition=weather_condition,
        vibe=vibe,
        suggestion_hint=hint,
    )
