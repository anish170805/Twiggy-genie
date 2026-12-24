"""The user's usual order, read from their own order history."""

from __future__ import annotations

from sqlalchemy import text

from db.connection import get_engine

from .eta import is_open
from .guardrails import blocked_reason, normalize_allergens
from .profile import load_profile

_SQL = """
WITH top AS (
    SELECT restaurant_id, count(*) AS n, max(placed_at) AS last
    FROM orders
    WHERE user_id = :user_id AND status <> 'CANCELLED'
    GROUP BY restaurant_id
    HAVING count(*) >= 2
    ORDER BY n DESC, last DESC
    LIMIT 1
), latest AS (
    SELECT o.id
    FROM orders AS o JOIN top ON top.restaurant_id = o.restaurant_id
    WHERE o.user_id = :user_id AND o.status <> 'CANCELLED'
    ORDER BY o.placed_at DESC
    LIMIT 1
)
SELECT r.name AS restaurant_name, r.city, r.is_open, r.open_hours,
       d.id AS dish_id, d.name, d.veg_type, d.jain_friendly, d.allergens, i.qty
FROM latest
JOIN order_items AS i ON i.order_id = latest.id
JOIN dishes AS d ON d.id = i.dish_id
JOIN restaurants AS r ON r.id = d.restaurant_id
ORDER BY d.id
"""


def usual_order(user_id: str) -> dict | None:
    """None unless every dish can still be ordered safely."""
    with get_engine().begin() as conn:
        profile = load_profile(conn, user_id)
        rows = conn.execute(
            text(_SQL), {"user_id": profile["user_id"]}
        ).mappings().all()
    if not rows:
        return None
    allergens = normalize_allergens(profile["allergens"])
    for row in rows:
        if row["city"] != profile["city"] or not is_open(row):
            return None
        if blocked_reason(row, profile["diet"], allergens):
            return None
    return {
        "restaurant": rows[0]["restaurant_name"],
        "dishes": [
            {"dish_id": row["dish_id"], "name": row["name"], "qty": int(row["qty"])}
            for row in rows
        ],
    }
