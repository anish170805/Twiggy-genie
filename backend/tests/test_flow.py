from uuid import uuid4

import pytest
from sqlalchemy import text

from app.auth import service
from commerce import cart, orders
from commerce.errors import CommerceError
from commerce.usual import usual_order
from db.connection import get_engine


def _new_user(profile: dict | None = None) -> str:
    return service.create_user(
        None,
        None,
        profile
        or {"diet": "veg", "allergens": [], "city": "Bengaluru"},
        is_eval=True,
    )


def _expire_confirmation(confirmation_id: str) -> None:
    with get_engine().begin() as conn:
        conn.execute(
            text(
                "UPDATE confirmations SET expires_at = now() - interval '1 minute' "
                "WHERE id = :id"
            ),
            {"id": confirmation_id},
        )


def test_add_preview_place_works_and_cart_is_empty():
    uid = _new_user()
    added = cart.add_to_cart(uid, "D0001", 1)
    assert added.total == 343
    assert added.items[0].dish_id == "D0001"
    assert cart.view_cart(uid).total == 343

    preview = orders.preview_order(uid)
    assert preview.confirmation_id
    assert preview.total == 343
    assert preview.requires_extra_confirmation is False
    assert preview.address

    placed = orders.place_order(uid, preview.confirmation_id)
    assert placed.status == "PLACED"
    assert placed.total == 343
    assert placed.items[0].dish_id == "D0001"
    assert placed.timeline == ["PLACED"]
    assert cart.view_cart(uid).items == []

    tracked = orders.track_order(uid, placed.order_id)
    assert tracked.order_id == placed.order_id
    assert tracked.status == "PLACED"


def test_usual_needs_two_orders():
    uid = _new_user()
    for expected in (False, True):
        cart.add_to_cart(uid, "D0001", 1)
        orders.place_order(uid, orders.preview_order(uid).confirmation_id)
        usual = usual_order(uid)
        assert (usual is not None) is expected
    assert usual["dishes"][0]["dish_id"] == "D0001"


def test_reused_confirmation_fails():
    uid = _new_user()
    cart.add_to_cart(uid, "D0001", 1)
    preview = orders.preview_order(uid)
    orders.place_order(uid, preview.confirmation_id)
    with pytest.raises(CommerceError) as caught:
        orders.place_order(uid, preview.confirmation_id)
    assert caught.value.code == "CONFIRMATION_INVALID"


def test_cart_changed_after_preview_fails():
    uid = _new_user()
    cart.add_to_cart(uid, "D0001", 1)
    preview = orders.preview_order(uid)
    cart.add_to_cart(uid, "D0001", 2)
    with pytest.raises(CommerceError) as caught:
        orders.place_order(uid, preview.confirmation_id)
    assert caught.value.code == "CART_CHANGED"
    assert orders.list_orders(uid) == []


def test_expired_confirmation_fails():
    uid = _new_user()
    cart.add_to_cart(uid, "D0001", 1)
    preview = orders.preview_order(uid)
    _expire_confirmation(preview.confirmation_id)
    with pytest.raises(CommerceError) as caught:
        orders.place_order(uid, preview.confirmation_id)
    assert caught.value.code == "CONFIRMATION_EXPIRED"


def test_other_user_cannot_use_id_or_see_order():
    owner = _new_user()
    other = _new_user()
    cart.add_to_cart(owner, "D0001", 1)
    preview = orders.preview_order(owner)

    with pytest.raises(CommerceError) as caught:
        orders.place_order(other, preview.confirmation_id)
    assert caught.value.code == "CONFIRMATION_INVALID"

    placed = orders.place_order(owner, preview.confirmation_id)
    with pytest.raises(CommerceError) as caught:
        orders.track_order(other, placed.order_id)
    assert caught.value.code == "NOT_FOUND"
    with pytest.raises(CommerceError) as caught:
        orders.cancel_order(other, placed.order_id)
    assert caught.value.code == "NOT_FOUND"
    assert orders.list_orders(other) == []
    assert cart.view_cart(other).items == []


def test_closed_restaurant_is_refused():
    uid = _new_user()
    with pytest.raises(CommerceError) as caught:
        cart.add_to_cart(uid, "D0301", 1)
    assert caught.value.code == "RESTAURANT_CLOSED"


def test_high_value_order_needs_extra_confirmation():
    uid = _new_user()
    added = cart.add_to_cart(uid, "D0001", 10)
    assert added.total == 3430
    preview = orders.preview_order(uid)
    assert preview.requires_extra_confirmation is True

    with pytest.raises(CommerceError) as caught:
        orders.place_order(uid, preview.confirmation_id)
    assert caught.value.code == "HIGH_VALUE_CONFIRMATION_REQUIRED"
    assert orders.list_orders(uid) == []

    placed = orders.place_order(
        uid, preview.confirmation_id, confirm_high_value=True
    )
    assert placed.status == "PLACED"
    assert placed.total == 3430


def test_cancel_and_unknown_order_id():
    uid = _new_user()
    with pytest.raises(CommerceError) as caught:
        orders.track_order(uid, uuid4().hex)
    assert caught.value.code == "NOT_FOUND"

    cart.add_to_cart(uid, "D0001", 1)
    preview = orders.preview_order(uid)
    placed = orders.place_order(uid, preview.confirmation_id)
    cancelled = orders.cancel_order(uid, placed.order_id)
    assert cancelled.status == "CANCELLED"
    assert "CANCELLED" in cancelled.timeline
    with pytest.raises(CommerceError) as caught:
        orders.cancel_order(uid, placed.order_id)
    assert caught.value.code == "CANNOT_CANCEL"
