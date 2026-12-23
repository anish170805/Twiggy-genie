"""Reusable current-user, Origin, and CSRF request checks."""

from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request, status
from jwt import InvalidTokenError

from app.auth import service
from app.auth.csrf import validate_csrf_token
from app.auth.service import UserIdentity
from app.auth.tokens import TokenClaims, decode_access_token
from app.config import Settings, get_settings


def unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"code": "UNAUTHENTICATED", "message": "Authentication required."},
    )


def forbidden_csrf() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={"code": "FORBIDDEN", "message": "Request could not be verified."},
    )


def require_origin(request: Request, settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    received = request.headers.get("origin")
    if not received:
        raise forbidden_csrf()
    try:
        expected = urlsplit(settings.frontend_origin)
        actual = urlsplit(received)
        expected_origin = (expected.scheme.lower(), expected.netloc.lower())
        actual_origin = (actual.scheme.lower(), actual.netloc.lower())
    except ValueError:
        raise forbidden_csrf() from None
    if (
        expected.scheme.lower() not in {"http", "https"}
        or not expected.netloc
        or expected.path not in {"", "/"}
        or actual.path not in {"", "/"}
        or actual.username is not None
        or actual.password is not None
        or actual_origin != expected_origin
    ):
        raise forbidden_csrf()


def require_csrf(request: Request, binding: str, settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    if not validate_csrf_token(
        request.cookies.get(settings.csrf_cookie_name),
        request.headers.get("x-csrf-token"),
        binding,
        settings.csrf_secret,
    ):
        raise forbidden_csrf()


def decode_request_token(request: Request, settings: Settings | None = None) -> TokenClaims:
    settings = settings or get_settings()
    token = request.cookies.get(settings.auth_cookie_name)
    if not token:
        raise unauthorized()
    try:
        return decode_access_token(token, settings)
    except InvalidTokenError:
        raise unauthorized() from None


def get_current_user(request: Request) -> UserIdentity:
    claims = decode_request_token(request)
    user = service.get_active_user(claims.user_id, claims.session_id)
    if user is None:
        raise unauthorized()
    return user


def get_current_user_for_state_change(request: Request) -> UserIdentity:
    """Authenticate and enforce Origin plus session-bound CSRF for mutations."""
    settings = get_settings()
    user = get_current_user(request)
    require_origin(request, settings)
    require_csrf(request, str(user.session_id), settings)
    return user
