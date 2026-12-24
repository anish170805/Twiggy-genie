"""Per-user cart operations and cart output assembly."""

from __future__ import annotations

from sqlalchemy import text

from db.connection import get_engine

from .errors import CommerceError
from .eta import eta_minutes, is_open
from .guardrails import RANK, check_dish, normalize_allergens, stricter
from .models import CartOut, Line
from .profile import load_profile, valid_uuid


def _as_list(value) -> list:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return list(value)


def clean_diet(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip().lower()
    if not cleaned:
        return None
    if cleaned not in RANK:
        raise CommerceError("VALIDATION_ERROR", "Unknown diet.")
    return cleaned


def effective_budget(profile: dict, cart_row: dict | None) -> int | None:
    stated = cart_row.get("stated_budget") if cart_row is not None else None
    return stated if stated is not None else profile.get("default_budget")


def load_cart_row(conn, user_id: str, *, lock: bool = False) -> dict | None:
    sql = (
        "SELECT user_id::text AS user_id, restaurant_id, extra_diet, "
        "extra_allergens, stated_budget, version FROM carts "
        "WHERE user_id = :user_id"
    )
    if lock:
        sql += " FOR UPDATE"
    row = conn.execute(text(sql), {"user_id": user_id}).mappings().first()
    return dict(row) if row is not None else None


def load_cart_lines(conn, user_id: str) -> list[dict]:
    rows = conn.execute(
        text(
            "SELECT ci.dish_id, ci.qty, d.name, d.veg_type, d.jain_friendly, "
            "d.allergens, d.price AS unit_price, d.prep_minutes, "
            "r.id AS restaurant_id, r.name AS restaurant_name, r.city, "
            "r.is_open, r.open_hours, r.lat, r.lng "
            "FROM cart_items AS ci "
            "JOIN dishes AS d ON d.id = ci.dish_id "
            "JOIN restaurants AS r ON r.id = d.restaurant_id "
            "WHERE ci.user_id = :user_id ORDER BY ci.dish_id"
        ),
        {"user_id": user_id},
    ).mappings().all()
    return [dict(row) for row in rows]


def cart_eta_minutes(profile: dict, lines: list[dict]) -> int | None:
    if not lines:
        return None
    max_prep = max(int(line["prep_minutes"]) for line in lines)
    restaurant = lines[0]
    if profile.get("lat") is None or profile.get("lng") is None:
        return None
    return eta_minutes(
        max_prep,
        profile["lat"],
        profile["lng"],
        float(restaurant["lat"]),
        float(restaurant["lng"]),
    )


def build_cart_out(
    profile: dict, cart_row: dict | None, lines: list[dict]
) -> CartOut:
    items = [
        Line(
            dish_id=line["dish_id"],
            name=line["name"],
            qty=int(line["qty"]),
            unit_price=int(line["unit_price"]),
            line_total=int(line["qty"]) * int(line["unit_price"]),
        )
        for line in lines
    ]
    total = sum(item.line_total for item in items)
    budget = effective_budget(profile, cart_row)
    over_budget = budget is not None and total > budget
    warnings: list[str] = []
    if over_budget:
        warnings.append(f"Total ₹{total} is over your budget of ₹{budget}.")
    if lines:
        restaurant_id = (cart_row or {}).get("restaurant_id") or lines[0]["restaurant_id"]
        restaurant_name = lines[0]["restaurant_name"]
        eta = cart_eta_minutes(profile, lines)
    else:
        restaurant_id = None
        restaurant_name = None
        eta = None
    return CartOut(
        restaurant_id=restaurant_id,
        restaurant_name=restaurant_name,
        items=items,
        total=total,
        eta_minutes=eta,
        budget=budget,
        over_budget=over_budget,
        warnings=warnings,
    )


def add_to_cart(
    user_id: str,
    dish_id: str,
    quantity: int,
    diet: str | None = None,
    exclude_allergens: list[str] | None = None,
    budget: int | None = None,
    replace_cart: bool = False,
) -> CartOut:
    if isinstance(quantity, bool) or not isinstance(quantity, int) or not 0 <= quantity <= 50:
        raise CommerceError("VALIDATION_ERROR", "Quantity must be between 0 and 50.")
    if budget is not None and (
        isinstance(budget, bool) or not isinstance(budget, int) or budget <= 0
    ):
        raise CommerceError("VALIDATION_ERROR", "Budget must be a positive integer.")
    spoken_diet = clean_diet(diet)
    uid = valid_uuid(user_id)

    with get_engine().begin() as conn:
        profile = load_profile(conn, uid)
        conn.execute(
            text(
                "INSERT INTO carts (user_id) VALUES (:user_id) "
                "ON CONFLICT (user_id) DO NOTHING"
            ),
            {"user_id": uid},
        )
        cart_row = load_cart_row(conn, uid, lock=True)
        assert cart_row is not None

        new_extra_diet = stricter(cart_row["extra_diet"], spoken_diet)
        new_extra_allergens = sorted(
            normalize_allergens(_as_list(cart_row["extra_allergens"]))
            | normalize_allergens(_as_list(exclude_allergens))
        )
        stated_candidates = [
            value
            for value in (cart_row["stated_budget"], budget)
            if value is not None
        ]
        new_stated_budget = min(stated_candidates) if stated_candidates else None
        new_restaurant_id = cart_row["restaurant_id"]

        if quantity == 0:
            conn.execute(
                text(
                    "DELETE FROM cart_items WHERE user_id = :user_id AND dish_id = :dish_id"
                ),
                {"user_id": uid, "dish_id": dish_id},
            )
        else:
            dish = conn.execute(
                text(
                    "SELECT d.id AS dish_id, d.restaurant_id, d.name, d.veg_type, "
                    "d.jain_friendly, d.allergens, d.price, d.prep_minutes, "
                    "d.rating AS dish_rating, r.name AS restaurant_name, r.city, "
                    "r.is_open, r.open_hours, r.lat, r.lng "
                    "FROM dishes AS d JOIN restaurants AS r ON r.id = d.restaurant_id "
                    "WHERE d.id = :dish_id"
                ),
                {"dish_id": dish_id},
            ).mappings().first()
            if dish is None:
                raise CommerceError("NOT_FOUND", "Dish not found.")
            if dish["city"] != profile["city"]:
                raise CommerceError(
                    "OUT_OF_CITY", "That restaurant is not in your city."
                )
            if not is_open(dish):
                raise CommerceError(
                    "RESTAURANT_CLOSED", "That restaurant is currently closed."
                )
            effective_allergens = normalize_allergens(
                profile["allergens"]
            ) | normalize_allergens(new_extra_allergens)
            check_dish(dish, profile["diet"], effective_allergens, new_extra_diet)
            if new_restaurant_id is not None and new_restaurant_id != dish["restaurant_id"]:
                if replace_cart:
                    conn.execute(
                        text("DELETE FROM cart_items WHERE user_id = :user_id"),
                        {"user_id": uid},
                    )
                else:
                    raise CommerceError(
                        "DIFFERENT_RESTAURANT",
                        "Your cart holds items from another restaurant.",
                    )
            new_restaurant_id = dish["restaurant_id"]
            conn.execute(
                text(
                    "INSERT INTO cart_items (user_id, dish_id, qty) "
                    "VALUES (:user_id, :dish_id, :qty) "
                    "ON CONFLICT (user_id, dish_id) "
                    "DO UPDATE SET qty = EXCLUDED.qty"
                ),
                {"user_id": uid, "dish_id": dish_id, "qty": quantity},
            )

        remaining = conn.execute(
            text("SELECT count(*) FROM cart_items WHERE user_id = :user_id"),
            {"user_id": uid},
        ).scalar_one()
        if remaining == 0:
            new_restaurant_id = None
            new_extra_diet = None
            new_extra_allergens = []
            new_stated_budget = None

        conn.execute(
            text(
                "UPDATE carts SET restaurant_id = :restaurant_id, "
                "extra_diet = :extra_diet, "
                "extra_allergens = CAST(:extra_allergens AS text[]), "
                "stated_budget = :stated_budget, version = version + 1 "
                "WHERE user_id = :user_id"
            ),
            {
                "restaurant_id": new_restaurant_id,
                "extra_diet": new_extra_diet,
                "extra_allergens": new_extra_allergens,
                "stated_budget": new_stated_budget,
                "user_id": uid,
            },
        )
        lines = load_cart_lines(conn, uid)
        cart_row = load_cart_row(conn, uid)
        return build_cart_out(profile, cart_row, lines)


def view_cart(user_id: str) -> CartOut:
    uid = valid_uuid(user_id)
    with get_engine().begin() as conn:
        profile = load_profile(conn, uid)
        cart_row = load_cart_row(conn, uid)
        lines = load_cart_lines(conn, uid)
        return build_cart_out(profile, cart_row, lines)
