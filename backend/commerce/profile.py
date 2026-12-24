"""Load the authenticated user's profile inside a commerce transaction."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import text

from .errors import CommerceError


def valid_uuid(value, *, message: str = "User not found.") -> str:
    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        raise CommerceError("NOT_FOUND", message) from None


def load_profile(conn, user_id: str) -> dict:
    uid = valid_uuid(user_id)
    row = conn.execute(
        text(
            "SELECT id::text AS user_id, email, name, address, city, lat, lng, "
            "diet, allergens, default_budget "
            "FROM users WHERE id = :user_id"
        ),
        {"user_id": uid},
    ).mappings().first()
    if row is None:
        raise CommerceError("NOT_FOUND", "User not found.")
    profile = dict(row)
    if not str(profile.get("address") or "").strip():
        profile["address"] = f"City centre, {profile['city']}"
    if profile.get("lat") is None or profile.get("lng") is None:
        centre = conn.execute(
            text(
                "SELECT avg(lat) AS lat, avg(lng) AS lng "
                "FROM restaurants WHERE city = :city"
            ),
            {"city": profile["city"]},
        ).mappings().first()
        if centre is not None and centre["lat"] is not None and centre["lng"] is not None:
            profile["lat"] = float(centre["lat"])
            profile["lng"] = float(centre["lng"])
    profile["allergens"] = list(profile.get("allergens") or [])
    return profile
