"""Pydantic request and response models for authentication and profile routes."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from commerce.cities import normalize_city

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    city: str = Field(min_length=1)
    address: str = Field(default="", max_length=300)
    diet: Diet
    allergens: list[str] = Field(default_factory=list, max_length=20)
    default_budget: int | None = Field(default=None, ge=1, le=100000)

    @field_validator("city")
    @classmethod
    def _validate_city(cls, value: str) -> str:
        return normalize_city(value)


class SignupRequest(Profile):
    email: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=200)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class UserResponse(Profile):
    id: str
    email: str | None = None


class EvalTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diet: Diet
    allergens: list[str] = Field(default_factory=list, max_length=20)
    city: str = Field(min_length=1)
    budget: int | None = Field(default=None, ge=1, le=100000)

    @field_validator("city")
    @classmethod
    def _validate_city(cls, value: str) -> str:
        return normalize_city(value)
