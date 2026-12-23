"""FastAPI entry point for Twiggy Genie."""

from __future__ import annotations

import contextlib

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.auth.routes import profile_router, router as auth_router
from app.chat.routes import router as chat_router
from app.eval_routes import router as eval_router
from commerce.errors import CommerceError
from commerce.routes import router as commerce_router
from mcp_server.server import mcp


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy Genie API", lifespan=lifespan)
app.include_router(auth_router)
app.include_router(profile_router)
app.include_router(eval_router)
app.include_router(commerce_router)
app.include_router(chat_router)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.exception_handler(StarletteHTTPException)
async def http_error(_r: Request, exc: StarletteHTTPException):
    d = (
        exc.detail
        if isinstance(exc.detail, dict)
        else {"code": "ERROR", "message": str(exc.detail)}
    )
    return JSONResponse({"error": d}, status_code=exc.status_code, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def invalid(_r: Request, _e: RequestValidationError):
    return JSONResponse(
        {
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Request input is invalid.",
            }
        },
        status_code=422,
    )


@app.exception_handler(CommerceError)
async def commerce_error(_r: Request, exc: CommerceError):
    if exc.code == "NOT_FOUND":
        status_code = 404
    elif exc.code == "VALIDATION_ERROR":
        status_code = 422
    else:
        status_code = 409
    return JSONResponse(
        {"error": {"code": exc.code, "message": exc.message}},
        status_code=status_code,
    )


app.mount("/", mcp.streamable_http_app())
