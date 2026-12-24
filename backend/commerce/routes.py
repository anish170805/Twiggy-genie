"""REST wrappers around the shared commerce functions."""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from app.auth.dependencies import (
    get_current_user,
    get_current_user_for_state_change,
)
from app.auth.service import UserIdentity
from commerce import cart, catalog, orders
from commerce.models import CartOut, MenuOut, OrderOut, PreviewOut, SearchOut

router = APIRouter(tags=["commerce"])


class AddToCartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(min_length=1, max_length=64)
    quantity: int
    diet: str | None = None
    exclude_allergens: list[str] | None = None
    budget: int | None = None
    replace_cart: bool = False


class PlaceOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_id: str = Field(min_length=1, max_length=64)
    confirm_high_value: bool = False


@router.get("/restaurants", response_model=SearchOut)
async def search_restaurants(
    query: str | None = None,
    cuisine: str | None = None,
    diet: str | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    exclude_allergens: list[str] | None = Query(default=None),
    user: UserIdentity = Depends(get_current_user),
) -> SearchOut:
    return await asyncio.to_thread(
        catalog.search,
        user.user_id,
        query,
        cuisine,
        diet,
        max_price,
        min_rating,
        max_eta,
        min_spice,
        max_spice,
        exclude_allergens,
    )


@router.get("/restaurants/{restaurant_id}/menu", response_model=MenuOut)
async def get_menu(
    restaurant_id: str,
    user: UserIdentity = Depends(get_current_user),
) -> MenuOut:
    return await asyncio.to_thread(catalog.menu, user.user_id, restaurant_id)


@router.get("/cart", response_model=CartOut)
async def get_cart(user: UserIdentity = Depends(get_current_user)) -> CartOut:
    return await asyncio.to_thread(cart.view_cart, user.user_id)


@router.post("/cart/items", response_model=CartOut)
async def add_cart_item(
    payload: AddToCartRequest,
    user: UserIdentity = Depends(get_current_user_for_state_change),
) -> CartOut:
    return await asyncio.to_thread(
        cart.add_to_cart,
        user.user_id,
        payload.dish_id,
        payload.quantity,
        payload.diet,
        payload.exclude_allergens,
        payload.budget,
        payload.replace_cart,
    )


@router.post("/orders/preview", response_model=PreviewOut)
async def preview_order(
    user: UserIdentity = Depends(get_current_user_for_state_change),
) -> PreviewOut:
    return await asyncio.to_thread(orders.preview_order, user.user_id)


@router.post("/orders", response_model=OrderOut)
async def place_order(
    payload: PlaceOrderRequest,
    user: UserIdentity = Depends(get_current_user_for_state_change),
) -> OrderOut:
    return await asyncio.to_thread(
        orders.place_order,
        user.user_id,
        payload.confirmation_id,
        payload.confirm_high_value,
    )


@router.post("/orders/{order_id}/cancel", response_model=OrderOut)
async def cancel_order(
    order_id: str,
    user: UserIdentity = Depends(get_current_user_for_state_change),
) -> OrderOut:
    return await asyncio.to_thread(orders.cancel_order, user.user_id, order_id)


@router.get("/orders", response_model=list[OrderOut])
async def list_orders(
    user: UserIdentity = Depends(get_current_user),
) -> list[OrderOut]:
    return await asyncio.to_thread(orders.list_orders, user.user_id)


@router.get("/orders/{order_id}/events")
async def order_events(
    order_id: str,
    user: UserIdentity = Depends(get_current_user),
) -> StreamingResponse:
    # Looked up before streaming, so an unknown or foreign order is a normal 404.
    first = await asyncio.to_thread(orders.track_order, user.user_id, order_id)

    async def body():
        order, sent = first, None
        while True:
            if order.status != sent:
                sent = order.status
                data = {"status": order.status, "eta_minutes": order.eta_minutes}
                yield f"event: order\ndata: {json.dumps(data)}\n\n"
            else:
                yield ": keep-alive\n\n"
            if order.status in ("DELIVERED", "CANCELLED"):
                return
            await asyncio.sleep(5)
            order = await asyncio.to_thread(orders.track_order, user.user_id, order_id)

    return StreamingResponse(
        body(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"},
    )


@router.get("/orders/{order_id}", response_model=OrderOut)
async def get_order(
    order_id: str,
    user: UserIdentity = Depends(get_current_user),
) -> OrderOut:
    return await asyncio.to_thread(orders.track_order, user.user_id, order_id)
