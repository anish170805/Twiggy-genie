"""Database operations for authentication, profiles, sessions and API tokens."""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import text

from app.auth.password import dummy_password_hash, hash_password, verify_password
from app.config import Settings
from commerce.cities import normalize_city
from db.connection import get_engine


@dataclass(frozen=True)
class UserIdentity:
    user_id: str
    email: str | None
    name: str | None
    session_id: UUID


def _value(profile, key: str, default=None):
    if profile is None:
        return default
    if isinstance(profile, dict):
        return profile.get(key, default)
    return getattr(profile, key, default)


def _clean_allergens(values) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for value in values or []:
        item = str(value).strip().lower()
        if item and item not in seen:
            seen.add(item)
            cleaned.append(item)
    return cleaned


def _city_coords(conn, city: str) -> tuple[float | None, float | None]:
    row = conn.execute(
        text("SELECT avg(lat) AS lat, avg(lng) AS lng FROM restaurants WHERE city = :city"),
        {"city": city},
    ).mappings().first()
    if row is None or row["lat"] is None or row["lng"] is None:
        return None, None
    return float(row["lat"]), float(row["lng"])


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def create_user(email: str | None, password: str | None, profile, is_eval: bool = False) -> str:
    """Create a user and return its UUID string. Duplicate email raises ValueError."""
    city = normalize_city(str(_value(profile, "city", "")))
    normalized_email = email.strip().lower() if isinstance(email, str) and email.strip() else None
    name = _value(profile, "name", None)
    if isinstance(name, str):
        name = name.strip() or None
    address = str(_value(profile, "address", "") or "").strip() or f"City centre, {city}"
    diet = _value(profile, "diet", None)
    allergens = _clean_allergens(_value(profile, "allergens", []))
    budget = _value(profile, "default_budget", None)
    if budget is None:
        budget = _value(profile, "budget", None)
    password_hash = hash_password(password) if password is not None else None

    with get_engine().begin() as conn:
        lat, lng = _city_coords(conn, city)
        row = conn.execute(
            text(
                "INSERT INTO users (email, name, password_hash, address, city, lat, lng, "
                "diet, allergens, default_budget, is_eval) "
                "VALUES (:email, :name, :password_hash, :address, :city, :lat, :lng, "
                ":diet, CAST(:allergens AS text[]), :default_budget, :is_eval) "
                "ON CONFLICT (email) DO NOTHING RETURNING id::text"
            ),
            {
                "email": normalized_email,
                "name": name,
                "password_hash": password_hash,
                "address": address,
                "city": city,
                "lat": lat,
                "lng": lng,
                "diet": diet,
                "allergens": allergens,
                "default_budget": budget,
                "is_eval": is_eval,
            },
        ).scalar()
    if row is None:
        raise ValueError("Email already registered.")
    return row


def failed_login_state(
    failed_attempts: int,
    updated_at: datetime | None,
    now_utc: datetime,
    settings: Settings,
    *,
    previous_lock_until: datetime | None = None,
) -> tuple[int, datetime | None]:
    """Calculate the atomic lockout update after one invalid password."""
    now = _aware(now_utc)
    assert now is not None
    previous_time = _aware(updated_at)
    lock_until = _aware(previous_lock_until)
    window_start = now - timedelta(minutes=settings.login_tracking_window_minutes)
    if lock_until is not None and lock_until <= now:
        previous_failures = 0
    else:
        previous_failures = (
            failed_attempts if previous_time and previous_time >= window_start else 0
        )
    next_attempts = previous_failures + 1
    locked_until = (
        now + timedelta(minutes=settings.login_lockout_minutes)
        if next_attempts >= settings.login_max_failed_attempts
        else None
    )
    return next_attempts, locked_until


def authenticate_login(
    email: str,
    password: str,
    session_id: UUID,
    expires_at: datetime,
    settings: Settings,
) -> UserIdentity | None:
    """Verify credentials and atomically record failure or create a session."""
    normalized_email = email.strip().lower()
    with get_engine().begin() as conn:
        row = conn.execute(
            text(
                "SELECT id::text AS user_id, email, name, password_hash, is_active, "
                "failed_attempts, locked_until, updated_at "
                "FROM users WHERE email = :email FOR UPDATE"
            ),
            {"email": normalized_email},
        ).mappings().first()
        if row is None or not row["password_hash"]:
            verify_password(password, dummy_password_hash())
            return None
        password_ok = verify_password(password, row["password_hash"])
        now = conn.execute(text("SELECT clock_timestamp()")).scalar_one()
        locked_until = _aware(row["locked_until"])
        if locked_until is not None and locked_until > now:
            return None
        if not row["is_active"]:
            return None
        if not password_ok:
            failed_attempts, next_lock = failed_login_state(
                row["failed_attempts"],
                row["updated_at"],
                now,
                settings,
                previous_lock_until=locked_until,
            )
            conn.execute(
                text(
                    "UPDATE users SET failed_attempts = :attempts, "
                    "locked_until = :locked_until, updated_at = :now "
                    "WHERE id = :user_id"
                ),
                {
                    "attempts": failed_attempts,
                    "locked_until": next_lock,
                    "now": now,
                    "user_id": row["user_id"],
                },
            )
            return None
        conn.execute(
            text(
                "UPDATE users SET failed_attempts = 0, locked_until = NULL, "
                "updated_at = :now WHERE id = :user_id"
            ),
            {"now": now, "user_id": row["user_id"]},
        )
        conn.execute(
            text(
                "INSERT INTO auth_sessions (session_id, user_id, expires_at) "
                "VALUES (:session_id, :user_id, :expires_at)"
            ),
            {
                "session_id": session_id,
                "user_id": row["user_id"],
                "expires_at": expires_at,
            },
        )
        return UserIdentity(row["user_id"], row["email"], row["name"], session_id)


def get_active_user(user_id: str, session_id: UUID) -> UserIdentity | None:
    try:
        uid = str(UUID(str(user_id)))
    except (ValueError, TypeError, AttributeError):
        return None
    with get_engine().connect() as conn:
        row = conn.execute(
            text(
                "SELECT u.id::text AS user_id, u.email, u.name, s.session_id "
                "FROM auth_sessions AS s JOIN users AS u ON u.id = s.user_id "
                "WHERE s.session_id = :session_id AND s.user_id = :user_id "
                "AND s.revoked_at IS NULL "
                "AND s.expires_at > CURRENT_TIMESTAMP AND u.is_active = TRUE"
            ),
            {"session_id": session_id, "user_id": uid},
        ).mappings().first()
    if row is None:
        return None
    return UserIdentity(row["user_id"], row["email"], row["name"], row["session_id"])


def revoke_session(user_id: str, session_id: UUID) -> None:
    try:
        uid = str(UUID(str(user_id)))
    except (ValueError, TypeError, AttributeError):
        return
    with get_engine().begin() as conn:
        conn.execute(
            text(
                "UPDATE auth_sessions SET revoked_at = CURRENT_TIMESTAMP "
                "WHERE session_id = :session_id AND user_id = :user_id "
                "AND revoked_at IS NULL"
            ),
            {"session_id": session_id, "user_id": uid},
        )


def get_profile(user_id: str) -> dict | None:
    try:
        uid = str(UUID(str(user_id)))
    except (ValueError, TypeError, AttributeError):
        return None
    with get_engine().connect() as conn:
        row = conn.execute(
            text(
                "SELECT id::text AS id, email, name, address, city, diet, "
                "allergens, default_budget FROM users WHERE id = :user_id"
            ),
            {"user_id": uid},
        ).mappings().first()
    if row is None:
        return None
    profile = dict(row)
    profile["allergens"] = list(profile.get("allergens") or [])
    if not str(profile.get("address") or "").strip():
        profile["address"] = f"City centre, {profile['city']}"
    return profile


def update_profile(user_id: str, profile) -> dict | None:
    uid = str(UUID(str(user_id)))
    city = normalize_city(str(_value(profile, "city", "")))
    name = str(_value(profile, "name", "")).strip()
    address = str(_value(profile, "address", "") or "").strip() or f"City centre, {city}"
    diet = _value(profile, "diet", None)
    allergens = _clean_allergens(_value(profile, "allergens", []))
    budget = _value(profile, "default_budget", None)
    with get_engine().begin() as conn:
        lat, lng = _city_coords(conn, city)
        updated = conn.execute(
            text(
                "UPDATE users SET name = :name, address = :address, city = :city, "
                "lat = :lat, lng = :lng, diet = :diet, "
                "allergens = CAST(:allergens AS text[]), default_budget = :default_budget, "
                "updated_at = now() WHERE id = :user_id RETURNING id"
            ),
            {
                "name": name,
                "address": address,
                "city": city,
                "lat": lat,
                "lng": lng,
                "diet": diet,
                "allergens": allergens,
                "default_budget": budget,
                "user_id": uid,
            },
        ).first()
    if updated is None:
        return None
    return get_profile(uid)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_api_token(user_id: str, ttl: timedelta) -> str:
    uid = str(UUID(str(user_id)))
    token = "tw_" + secrets.token_urlsafe(32)
    seconds = max(1.0, ttl.total_seconds())
    with get_engine().begin() as conn:
        conn.execute(
            text(
                "INSERT INTO api_tokens (token_hash, user_id, expires_at) "
                "VALUES (:token_hash, :user_id, now() + make_interval(secs => :seconds))"
            ),
            {
                "token_hash": _token_hash(token),
                "user_id": uid,
                "seconds": seconds,
            },
        )
    return token


def user_id_for_token(token: str) -> str | None:
    if not isinstance(token, str) or not token:
        return None
    with get_engine().connect() as conn:
        row = conn.execute(
            text(
                "SELECT user_id::text AS user_id FROM api_tokens "
                "WHERE token_hash = :token_hash AND revoked_at IS NULL "
                "AND expires_at > now()"
            ),
            {"token_hash": _token_hash(token)},
        ).scalar()
    return row
