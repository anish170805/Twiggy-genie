"""Pydantic models returned by the commerce layer."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class DishOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: str
    name: str
    price: int
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    rating: float
    prep_minutes: int
    eta_minutes: int
    allowed: bool = True
    blocked_reason: str | None = None


class RestaurantOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    restaurant_id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    eta_minutes: int
    dishes: list[DishOut] = Field(default_factory=list)


class SearchOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    restaurants: list[RestaurantOut] = Field(default_factory=list)


class MenuOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    restaurant_id: str
    name: str
    is_open: bool
    in_city: bool
    dishes: list[DishOut] = Field(default_factory=list)


class Line(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: str
    name: str
    qty: int
    unit_price: int
    line_total: int


class CartOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    restaurant_id: str | None = None
    restaurant_name: str | None = None
    items: list[Line] = Field(default_factory=list)
    total: int = 0
    eta_minutes: int | None = None
    budget: int | None = None
    over_budget: bool = False
    warnings: list[str] = Field(default_factory=list)


class PreviewOut(CartOut):
    confirmation_id: str
    expires_at: str
    address: str
    requires_extra_confirmation: bool = False


class OrderOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: str
    status: str
    total: int
    eta_minutes: int
    restaurant_name: str
    items: list[Line] = Field(default_factory=list)
    placed_at: str
    timeline: list[str] = Field(default_factory=list)


class ContextOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    city: str
    local_time: str
    time_of_day: str
    weather_available: bool = False
    temperature_c: float | None = None
    weather_condition: str | None = None
    vibe: str
    suggestion_hint: str
