"""Restaurant search and menu lookup with guardrails applied."""

from __future__ import annotations

import re

from sqlalchemy import text

from db.connection import get_engine

from .errors import CommerceError
from .eta import eta_minutes, is_open
from .guardrails import blocked_reason, normalize_allergens
from .models import DishOut, MenuOut, RestaurantOut, SearchOut
from .profile import load_profile


def _clean_diet(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip().lower()
    return cleaned or None


def _dish_out(row: dict, eta: int, allowed: bool, reason: str | None) -> DishOut:
    return DishOut(
        dish_id=row["dish_id"],
        name=row["name"],
        price=int(row["price"]),
        veg_type=row["veg_type"],
        jain_friendly=bool(row["jain_friendly"]),
        spice_level=int(row["spice_level"]),
        allergens=list(row.get("allergens") or []),
        rating=float(row["dish_rating"]),
        prep_minutes=int(row["prep_minutes"]),
        eta_minutes=eta,
        allowed=allowed,
        blocked_reason=reason,
    )


def search(
    user_id: str,
    query: str | None = None,
    cuisine: str | None = None,
    diet: str | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    exclude_allergens: list[str] | None = None,
) -> SearchOut:
    with get_engine().begin() as conn:
        profile = load_profile(conn, user_id)
        clauses = ["r.city = :city", "r.is_open = TRUE"]
        params: dict = {"city": profile["city"]}
        if cuisine is not None and str(cuisine).strip():
            clauses.append("lower(r.cuisine) = :cuisine")
            params["cuisine"] = str(cuisine).strip().lower()
        if max_price is not None:
            clauses.append("d.price <= :max_price")
            params["max_price"] = max_price
        if min_rating is not None:
            clauses.append("r.rating >= :min_rating")
            params["min_rating"] = min_rating
        rows = conn.execute(
            text(
                "SELECT d.id AS dish_id, d.restaurant_id, d.name, d.veg_type, "
                "d.jain_friendly, d.spice_level, d.allergens, d.price, "
                "d.prep_minutes, d.rating AS dish_rating, "
                "r.name AS restaurant_name, r.city, r.cuisine, "
                "r.rating AS restaurant_rating, r.lat, r.lng, r.is_open, r.open_hours "
                "FROM dishes AS d JOIN restaurants AS r ON r.id = d.restaurant_id "
                "WHERE " + " AND ".join(clauses) + " ORDER BY r.id, d.id"
            ),
            params,
        ).mappings().all()

    effective_allergens = normalize_allergens(profile["allergens"]) | normalize_allergens(
        exclude_allergens
    )
    spoken_diet = _clean_diet(diet)
    words = re.findall(r"[a-z0-9]+", (query or "").lower())
    user_lat, user_lng = profile["lat"], profile["lng"]

    grouped: dict[str, dict] = {}
    open_cache: dict[str, bool] = {}
    for row in rows:
        restaurant_id = row["restaurant_id"]
        if restaurant_id not in open_cache:
            open_cache[restaurant_id] = is_open(row)
        if not open_cache[restaurant_id]:
            continue
        if min_spice is not None and int(row["spice_level"]) < min_spice:
            continue
        if max_spice is not None and int(row["spice_level"]) > max_spice:
            continue
        if words:
            haystack = f"{row['name']} {row['restaurant_name']} {row['cuisine']}".lower()
            if not all(word in haystack for word in words):
                continue
        reason = blocked_reason(row, profile["diet"], effective_allergens, spoken_diet)
        if reason is not None:
            continue
        eta = eta_minutes(
            int(row["prep_minutes"]), user_lat, user_lng, float(row["lat"]), float(row["lng"])
        )
        if max_eta is not None and eta > max_eta:
            continue
        dish = _dish_out(row, eta, True, None)
        entry = grouped.setdefault(
            restaurant_id,
            {
                "restaurant_id": restaurant_id,
                "name": row["restaurant_name"],
                "city": row["city"],
                "cuisine": row["cuisine"],
                "rating": float(row["restaurant_rating"]),
                "is_open": True,
                "dishes": [],
            },
        )
        entry["dishes"].append(dish)

    restaurants: list[RestaurantOut] = []
    for entry in grouped.values():
        all_dishes = entry["dishes"]
        dishes = sorted(
            all_dishes, key=lambda dish: (-dish.rating, dish.price, dish.dish_id)
        )[:5]
        restaurants.append(
            RestaurantOut(
                restaurant_id=entry["restaurant_id"],
                name=entry["name"],
                city=entry["city"],
                cuisine=entry["cuisine"],
                rating=entry["rating"],
                is_open=entry["is_open"],
                eta_minutes=min(dish.eta_minutes for dish in all_dishes),
                dishes=dishes,
            )
        )
    restaurants.sort(key=lambda item: (-item.rating, item.eta_minutes, item.restaurant_id))
    return SearchOut(restaurants=restaurants[:5])


def menu(user_id: str, restaurant_id: str) -> MenuOut:
    with get_engine().begin() as conn:
        profile = load_profile(conn, user_id)
        restaurant = conn.execute(
            text(
                "SELECT id, name, city, is_open, open_hours, lat, lng "
                "FROM restaurants WHERE id = :restaurant_id"
            ),
            {"restaurant_id": restaurant_id},
        ).mappings().first()
        if restaurant is None:
            raise CommerceError("NOT_FOUND", "Restaurant not found.")
        rows = conn.execute(
            text(
                "SELECT d.id AS dish_id, d.name, d.veg_type, d.jain_friendly, "
                "d.spice_level, d.allergens, d.price, d.prep_minutes, "
                "d.rating AS dish_rating "
                "FROM dishes AS d WHERE d.restaurant_id = :restaurant_id "
                "ORDER BY d.id"
            ),
            {"restaurant_id": restaurant_id},
        ).mappings().all()

    allergens = normalize_allergens(profile["allergens"])
    user_lat, user_lng = profile["lat"], profile["lng"]
    dishes: list[DishOut] = []
    for row in rows:
        eta = eta_minutes(
            int(row["prep_minutes"]),
            user_lat,
            user_lng,
            float(restaurant["lat"]),
            float(restaurant["lng"]),
        )
        reason = blocked_reason(row, profile["diet"], allergens)
        dishes.append(
            _dish_out(
                row,
                eta,
                reason is None,
                reason[1] if reason is not None else None,
            )
        )
    return MenuOut(
        restaurant_id=restaurant["id"],
        name=restaurant["name"],
        is_open=is_open(restaurant),
        in_city=restaurant["city"] == profile["city"],
        dishes=dishes,
    )
