"""Login, signup, logout, CSRF bootstrap and profile endpoints."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from jwt import InvalidTokenError

from app.auth import service
from app.auth.csrf import create_csrf_token
from app.auth.dependencies import (
    get_current_user,
    get_current_user_for_state_change,
    require_csrf,
    require_origin,
    unauthorized,
)
from app.auth.rate_limit import login_rate_limiter
from app.auth.schemas import LoginRequest, Profile, SignupRequest, UserResponse
from app.auth.service import UserIdentity
from app.auth.tokens import create_access_token, decode_access_token
from app.config import Settings, get_settings

router = APIRouter(prefix="/auth", tags=["auth"])
profile_router = APIRouter(tags=["profile"])
GENERIC_LOGIN_ERROR = {
    "code": "UNAUTHENTICATED",
    "message": "Invalid email or password.",
}


def _set_csrf_cookie(response: Response, token: str, max_age: int) -> None:
    settings = get_settings()
    response.set_cookie(
        settings.csrf_cookie_name,
        token,
        max_age=max_age,
        path="/",
        secure=settings.cookie_secure,
        httponly=False,
        samesite=settings.cookie_samesite,
    )


def _clear_auth_cookies(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        settings.auth_cookie_name,
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite=settings.cookie_samesite,
    )
    response.delete_cookie(
        settings.csrf_cookie_name,
        path="/",
        secure=settings.cookie_secure,
        httponly=False,
        samesite=settings.cookie_samesite,
    )


def _user_response(user_id: str) -> UserResponse:
    profile = service.get_profile(user_id)
    if profile is None:
        raise unauthorized()
    return UserResponse(**profile)


def _check_login_rate_limit(request: Request, settings: Settings) -> None:
    ip = request.client.host if request.client is not None else "unknown"
    retry_after = login_rate_limiter.check(
        ip, limit=settings.login_rate_limit_per_minute
    )
    if retry_after:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"code": "RATE_LIMITED", "message": "Too many login attempts."},
            headers={"Retry-After": str(retry_after)},
        )


def _set_auth_cookies(
    response: Response,
    token: str,
    session_id: UUID,
    expires_at: datetime,
    settings: Settings,
) -> None:
    max_age = settings.jwt_expire_minutes * 60
    response.set_cookie(
        settings.auth_cookie_name,
        token,
        max_age=max_age,
        expires=expires_at,
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite=settings.cookie_samesite,
    )
    _set_csrf_cookie(
        response,
        create_csrf_token(str(session_id), settings.csrf_secret),
        max_age=max_age,
    )


@router.get("/csrf", status_code=status.HTTP_204_NO_CONTENT)
def csrf_bootstrap(request: Request, response: Response) -> None:
    """Issue a signed login or current-session CSRF cookie."""
    settings = get_settings()
    binding = "login"
    max_age = 600
    raw_token = request.cookies.get(settings.auth_cookie_name)
    if raw_token:
        try:
            claims = decode_access_token(raw_token, settings)
            binding = str(claims.session_id)
            max_age = max(1, int((claims.expires_at - datetime.now(timezone.utc)).total_seconds()))
        except InvalidTokenError:
            pass
    token = create_csrf_token(binding, settings.csrf_secret)
    _set_csrf_cookie(response, token, max_age=max_age)
    response.headers["Cache-Control"] = "no-store"


@router.post("/signup", response_model=UserResponse)
def signup(payload: SignupRequest, request: Request, response: Response) -> UserResponse:
    settings = get_settings()
    require_origin(request, settings)
    require_csrf(request, "login", settings)
    _check_login_rate_limit(request, settings)
    data = payload.model_dump()
    email = data.pop("email")
    password = data.pop("password")
    try:
        user_id = service.create_user(email, password, data)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "VALIDATION_ERROR", "message": "Email already registered."},
        ) from None
    now = datetime.now(timezone.utc)
    session_id = uuid4()
    expires_at = now + timedelta(minutes=settings.jwt_expire_minutes)
    user = service.authenticate_login(email, password, session_id, expires_at, settings)
    if user is None:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            detail={"code": "INTERNAL", "message": "Account could not be signed in."})
    token, _, token_expires = create_access_token(
        user.user_id, settings, now=now, session_id=session_id
    )
    _set_auth_cookies(response, token, session_id, token_expires, settings)
    response.headers["Cache-Control"] = "no-store"
    return _user_response(user.user_id)


@router.post("/login", response_model=UserResponse)
def login(payload: LoginRequest, request: Request, response: Response) -> UserResponse:
    settings = get_settings()
    require_origin(request, settings)
    require_csrf(request, "login", settings)
    _check_login_rate_limit(request, settings)
    now = datetime.now(timezone.utc)
    session_id = uuid4()
    expires_at = now + timedelta(minutes=settings.jwt_expire_minutes)
    user = service.authenticate_login(
        payload.email, payload.password, session_id, expires_at, settings
    )
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_LOGIN_ERROR)
    token, _, token_expires = create_access_token(
        user.user_id, settings, now=now, session_id=session_id
    )
    _set_auth_cookies(response, token, session_id, token_expires, settings)
    response.headers["Cache-Control"] = "no-store"
    return _user_response(user.user_id)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response) -> None:
    settings = get_settings()
    require_origin(request, settings)
    raw_token = request.cookies.get(settings.auth_cookie_name)
    claims = None
    if raw_token:
        try:
            claims = decode_access_token(raw_token, settings)
        except InvalidTokenError:
            claims = None
    binding = str(claims.session_id) if claims is not None else "login"
    require_csrf(request, binding, settings)
    if claims is not None:
        service.revoke_session(claims.user_id, claims.session_id)
    _clear_auth_cookies(response)
    response.headers["Cache-Control"] = "no-store"


@router.get("/me", response_model=UserResponse)
def me(user: UserIdentity = Depends(get_current_user)) -> UserResponse:
    return _user_response(user.user_id)


@profile_router.get("/profile", response_model=UserResponse)
def get_profile_route(user: UserIdentity = Depends(get_current_user)) -> UserResponse:
    return _user_response(user.user_id)


@profile_router.put("/profile", response_model=UserResponse)
def put_profile_route(
    payload: Profile, user: UserIdentity = Depends(get_current_user_for_state_change)
) -> UserResponse:
    profile = service.update_profile(user.user_id, payload.model_dump())
    if profile is None:
        raise unauthorized()
    return UserResponse(**profile)
