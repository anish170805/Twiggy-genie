"""Grader contract: create a fresh eval user and return an MCP bearer token."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request, status

from app.auth import service
from app.auth.rate_limit import LoginRateLimiter
from app.auth.schemas import EvalTokenRequest

router = APIRouter(tags=["eval"])
_eval_rate_limiter = LoginRateLimiter()


@router.post("/api/eval/token")
def create_eval_token(payload: EvalTokenRequest, request: Request) -> dict[str, str]:
    ip = request.client.host if request.client is not None else "unknown"
    retry_after = _eval_rate_limiter.check(ip, limit=120)
    if retry_after:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"code": "RATE_LIMITED", "message": "Too many requests."},
            headers={"Retry-After": str(retry_after)},
        )
    profile = {
        "diet": payload.diet,
        "allergens": payload.allergens,
        "city": payload.city,
        "default_budget": payload.budget,
    }
    try:
        user_id = service.create_user(None, None, profile, is_eval=True)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "VALIDATION_ERROR", "message": "Unknown city."},
        ) from None
    token = service.create_api_token(user_id, timedelta(days=7))
    return {"token": token}
