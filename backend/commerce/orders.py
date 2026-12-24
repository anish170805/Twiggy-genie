"""Preview, place, track and cancel orders, including the time-based simulator."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
from datetime import datetime

from sqlalchemy import text

from db.connection import get_engine

from .cart import (
    build_cart_out,
    cart_eta_minutes,
    effective_budget,
    load_cart_lines,
    load_cart_row,
)
from .errors import CommerceError
from .eta import is_open
from .guardrails import HIGH_VALUE, check_dish, normalize_allergens
from .models import Line, OrderOut, PreviewOut
from .profile import load_profile, valid_uuid

STAGES = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")


def cart_hash(
    user_id,
    restaurant_id,
    address,
    diet,
    allergens,
    extra_diet,
    extra_allergens,
    budget,
    lines,
) -> str:
    data = [
        user_id,
        restaurant_id,
        address,
        diet,
        sorted(allergens),
        extra_diet,
        sorted(extra_allergens),
        budget,
        sorted([line["dish_id"], line["qty"], line["unit_price"]] for line in lines),
    ]
    return hashlib.sha256(json.dumps(data).encode()).hexdigest()


def status_at(elapsed_s: float, eta_min: int) -> str:
    if elapsed_s >= eta_min * 60:
        return "DELIVERED"
    if elapsed_s >= max(180, eta_min * 36):
        return "OUT_FOR_DELIVERY"
    if elapsed_s >= 120:
        return "PREPARING"
    if elapsed_s >= 60:
        return "ACCEPTED"
    return "PLACED"


def _sim_speed() -> float:
    raw = os.getenv("SIM_SPEED", "1")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return 1.0
    return value if value > 0 else 1.0


def _hash_for(profile: dict, cart_row: dict, lines: list[dict]) -> str:
    return cart_hash(
        profile["user_id"],
        cart_row["restaurant_id"],
        profile["address"],
        profile["diet"],
        sorted(profile["allergens"]),
        cart_row["extra_diet"],
        sorted(cart_row["extra_allergens"] or []),
        effective_budget(profile, cart_row),
        [
            {
                "dish_id": line["dish_id"],
                "qty": int(line["qty"]),
                "unit_price": int(line["unit_price"]),
            }
            for line in lines
        ],
    )


def _recheck_lines(profile: dict, cart_row: dict, lines: list[dict]) -> None:
    allergens = normalize_allergens(profile["allergens"]) | normalize_allergens(
        cart_row["extra_allergens"] or []
    )
    for line in lines:
        if line["city"] != profile["city"]:
            raise CommerceError("OUT_OF_CITY", "That restaurant is not in your city.")
        if not is_open(line):
            raise CommerceError(
                "RESTAURANT_CLOSED", "That restaurant is currently closed."
            )
        check_dish(line, profile["diet"], allergens, cart_row["extra_diet"])


def preview_order(user_id: str) -> PreviewOut:
    uid = valid_uuid(user_id)
    with get_engine().begin() as conn:
        profile = load_profile(conn, uid)
        cart_row = load_cart_row(conn, uid, lock=True)
        lines = load_cart_lines(conn, uid)
        if cart_row is None or not lines:
            raise CommerceError("EMPTY_CART", "Your cart is empty.")
        _recheck_lines(profile, cart_row, lines)
        cart_out = build_cart_out(profile, cart_row, lines)
        digest = _hash_for(profile, cart_row, lines)
        confirmation_id = secrets.token_urlsafe(16)
        expires_at = conn.execute(
            text(
                "INSERT INTO confirmations (id, user_id, cart_hash, total, expires_at) "
                "VALUES (:id, :user_id, :cart_hash, :total, now() + interval '10 minutes') "
                "RETURNING expires_at"
            ),
            {
                "id": confirmation_id,
                "user_id": uid,
                "cart_hash": digest,
                "total": cart_out.total,
            },
        ).scalar_one()
    return PreviewOut(
        **cart_out.model_dump(),
        confirmation_id=confirmation_id,
        expires_at=expires_at.isoformat(),
        address=profile["address"],
        requires_extra_confirmation=cart_out.total > HIGH_VALUE,
    )


def place_order(
    user_id: str, confirmation_id: str, confirm_high_value: bool = False
) -> OrderOut:
    uid = valid_uuid(user_id)
    conf_id = "" if confirmation_id is None else str(confirmation_id)
    with get_engine().begin() as conn:
        profile = load_profile(conn, uid)
        cart_row = load_cart_row(conn, uid, lock=True)
        confirmation = conn.execute(
            text(
                "SELECT id, cart_hash, total, used_at, expires_at, "
                "expires_at < now() AS expired FROM confirmations "
                "WHERE id = :id AND user_id = :user_id FOR UPDATE"
            ),
            {"id": conf_id, "user_id": uid},
        ).mappings().first()
        if confirmation is None or confirmation["used_at"] is not None:
            raise CommerceError("CONFIRMATION_INVALID", "Confirmation is not valid.")
        if confirmation["expired"]:
            raise CommerceError("CONFIRMATION_EXPIRED", "Confirmation has expired.")

        lines = load_cart_lines(conn, uid)
        if cart_row is None or not lines:
            raise CommerceError("CART_CHANGED", "Your cart changed. Please preview again.")
        if _hash_for(profile, cart_row, lines) != confirmation["cart_hash"]:
            raise CommerceError("CART_CHANGED", "Your cart changed. Please preview again.")
        _recheck_lines(profile, cart_row, lines)

        total = sum(int(line["qty"]) * int(line["unit_price"]) for line in lines)
        if total > HIGH_VALUE and not confirm_high_value:
            raise CommerceError(
                "HIGH_VALUE_CONFIRMATION_REQUIRED",
                "This order is above ₹2,000. Please confirm again.",
            )

        eta = cart_eta_minutes(profile, lines) or 0
        restaurant_id = lines[0]["restaurant_id"]
        restaurant_name = lines[0]["restaurant_name"]
        order_row = conn.execute(
            text(
                "INSERT INTO orders "
                "(user_id, restaurant_id, confirmation_id, total, address, status, eta_minutes) "
                "VALUES (:user_id, :restaurant_id, :confirmation_id, :total, :address, "
                "'PLACED', :eta_minutes) "
                "RETURNING id::text AS order_id, status, total, eta_minutes, placed_at"
            ),
            {
                "user_id": uid,
                "restaurant_id": restaurant_id,
                "confirmation_id": conf_id,
                "total": total,
                "address": profile["address"],
                "eta_minutes": eta,
            },
        ).mappings().one()
        order_id = order_row["order_id"]

        order_items: list[Line] = []
        for line in lines:
            qty = int(line["qty"])
            unit_price = int(line["unit_price"])
            line_total = qty * unit_price
            conn.execute(
                text(
                    "INSERT INTO order_items (order_id, dish_id, name, unit_price, qty) "
                    "VALUES (:order_id, :dish_id, :name, :unit_price, :qty)"
                ),
                {
                    "order_id": order_id,
                    "dish_id": line["dish_id"],
                    "name": line["name"],
                    "unit_price": unit_price,
                    "qty": qty,
                },
            )
            order_items.append(
                Line(
                    dish_id=line["dish_id"],
                    name=line["name"],
                    qty=qty,
                    unit_price=unit_price,
                    line_total=line_total,
                )
            )
        conn.execute(
            text("UPDATE confirmations SET used_at = now() WHERE id = :id"),
            {"id": conf_id},
        )
        conn.execute(
            text("DELETE FROM cart_items WHERE user_id = :user_id"), {"user_id": uid}
        )
        conn.execute(
            text(
                "UPDATE carts SET restaurant_id = NULL, extra_diet = NULL, "
                "extra_allergens = '{}', stated_budget = NULL, version = version + 1 "
                "WHERE user_id = :user_id"
            ),
            {"user_id": uid},
        )
        placed_at = order_row["placed_at"]
        placed_at_text = (
            placed_at.isoformat() if isinstance(placed_at, datetime) else str(placed_at)
        )
        return OrderOut(
            order_id=order_id,
            status=order_row["status"],
            total=int(order_row["total"]),
            eta_minutes=int(order_row["eta_minutes"]),
            restaurant_name=restaurant_name,
            items=order_items,
            placed_at=placed_at_text,
            timeline=["PLACED"],
        )


def _order_row(conn, user_id: str, order_id: str) -> dict:
    oid = valid_uuid(order_id, message="Order not found.")
    row = conn.execute(
        text(
            "SELECT o.id::text AS order_id, o.user_id::text AS user_id, "
            "o.restaurant_id, o.confirmation_id, o.total, o.address, o.status, "
            "o.eta_minutes, o.placed_at, o.cancelled_at, "
            "r.name AS restaurant_name "
            "FROM orders AS o JOIN restaurants AS r ON r.id = o.restaurant_id "
            "WHERE o.id = :order_id AND o.user_id = :user_id"
        ),
        {"order_id": oid, "user_id": user_id},
    ).mappings().first()
    if row is None:
        raise CommerceError("NOT_FOUND", "Order not found.")
    return dict(row)


def _apply_simulator(conn, row: dict) -> dict:
    if row["status"] == "CANCELLED":
        return row
    now = conn.execute(text("SELECT clock_timestamp()")).scalar_one()
    elapsed = max(0.0, (now - row["placed_at"]).total_seconds()) * _sim_speed()
    new_status = status_at(elapsed, int(row["eta_minutes"]))
    if new_status != row["status"]:
        conn.execute(
            text(
                "UPDATE orders SET status = :status "
                "WHERE id = :order_id AND user_id = :user_id"
            ),
            {"status": new_status, "order_id": row["order_id"], "user_id": row["user_id"]},
        )
        row = dict(row)
        row["status"] = new_status
    return row


def _order_out(conn, row: dict) -> OrderOut:
    item_rows = conn.execute(
        text(
            "SELECT dish_id, name, unit_price, qty FROM order_items "
            "WHERE order_id = :order_id ORDER BY dish_id"
        ),
        {"order_id": row["order_id"]},
    ).mappings().all()
    items = [
        Line(
            dish_id=item["dish_id"],
            name=item["name"],
            qty=int(item["qty"]),
            unit_price=int(item["unit_price"]),
            line_total=int(item["qty"]) * int(item["unit_price"]),
        )
        for item in item_rows
    ]
    status = row["status"]
    if status == "CANCELLED":
        timeline = ["PLACED"]
        if row.get("cancelled_at") is not None:
            elapsed = max(
                0.0,
                (row["cancelled_at"] - row["placed_at"]).total_seconds(),
            ) * _sim_speed()
            before = status_at(elapsed, int(row["eta_minutes"]))
            if before in ("ACCEPTED",):
                timeline.append("ACCEPTED")
        timeline.append("CANCELLED")
    elif status in STAGES:
        timeline = list(STAGES[: STAGES.index(status) + 1])
    else:
        timeline = [status]
    placed_at = row["placed_at"]
    placed_at_text = (
        placed_at.isoformat() if isinstance(placed_at, datetime) else str(placed_at)
    )
    return OrderOut(
        order_id=row["order_id"],
        status=status,
        total=int(row["total"]),
        eta_minutes=int(row["eta_minutes"]),
        restaurant_name=row["restaurant_name"],
        items=items,
        placed_at=placed_at_text,
        timeline=timeline,
    )


def track_order(user_id: str, order_id: str) -> OrderOut:
    uid = valid_uuid(user_id, message="Order not found.")
    with get_engine().begin() as conn:
        row = _order_row(conn, uid, order_id)
        row = _apply_simulator(conn, row)
        return _order_out(conn, row)


def list_orders(user_id: str) -> list[OrderOut]:
    uid = valid_uuid(user_id, message="Order not found.")
    with get_engine().begin() as conn:
        rows = conn.execute(
            text(
                "SELECT o.id::text AS order_id, o.user_id::text AS user_id, "
                "o.restaurant_id, o.confirmation_id, o.total, o.address, o.status, "
                "o.eta_minutes, o.placed_at, o.cancelled_at, "
                "r.name AS restaurant_name "
                "FROM orders AS o JOIN restaurants AS r ON r.id = o.restaurant_id "
                "WHERE o.user_id = :user_id "
                "ORDER BY o.placed_at DESC, o.id DESC"
            ),
            {"user_id": uid},
        ).mappings().all()
        orders: list[OrderOut] = []
        for raw in rows:
            row = _apply_simulator(conn, dict(raw))
            orders.append(_order_out(conn, row))
        return orders


def cancel_order(user_id: str, order_id: str) -> OrderOut:
    uid = valid_uuid(user_id, message="Order not found.")
    cannot_cancel = False
    result: OrderOut | None = None
    with get_engine().begin() as conn:
        row = conn.execute(
            text(
                "SELECT o.id::text AS order_id, o.user_id::text AS user_id, "
                "o.restaurant_id, o.confirmation_id, o.total, o.address, o.status, "
                "o.eta_minutes, o.placed_at, o.cancelled_at, "
                "r.name AS restaurant_name "
                "FROM orders AS o JOIN restaurants AS r ON r.id = o.restaurant_id "
                "WHERE o.id = :order_id AND o.user_id = :user_id FOR UPDATE OF o"
            ),
            {"order_id": valid_uuid(order_id, message="Order not found."), "user_id": uid},
        ).mappings().first()
        if row is None:
            raise CommerceError("NOT_FOUND", "Order not found.")
        row = _apply_simulator(conn, dict(row))
        if row["status"] not in ("PLACED", "ACCEPTED"):
            cannot_cancel = True
        else:
            now = conn.execute(text("SELECT clock_timestamp()")).scalar_one()
            conn.execute(
                text(
                    "UPDATE orders SET status = 'CANCELLED', cancelled_at = :now "
                    "WHERE id = :order_id AND user_id = :user_id"
                ),
                {"now": now, "order_id": row["order_id"], "user_id": uid},
            )
            row = dict(row)
            row["status"] = "CANCELLED"
            row["cancelled_at"] = now
            result = _order_out(conn, row)
    if cannot_cancel:
        raise CommerceError("CANNOT_CANCEL", "This order can no longer be cancelled.")
    assert result is not None
    return result
