"""Streaming chat, conversation history and delete endpoints."""

from __future__ import annotations

import asyncio
import json
import logging
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status
from fastapi.responses import StreamingResponse

from agent.loop import run_turn
from app.auth.dependencies import (
    get_current_user,
    get_current_user_for_state_change,
)
from app.auth.service import UserIdentity
from app.chat.schemas import (
    ChatRequest,
    ConversationListResponse,
    ConversationMessage,
    ConversationSummary,
    ConversationTranscript,
)
from app.security.concurrency import agent_runs
from app.security.input_validation import validate_agent_turn_request
from app.security.rate_limit import enforce_chat_rate_limit
from commerce.errors import CommerceError
from db import conversations
from utils.config import LLMConfigError
from utils.llm_errors import LLMCallError

router = APIRouter(tags=["chat"])
logger = logging.getLogger(__name__)


def _sse(event: str, data: dict) -> str:
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    return f"event: {event}\ndata: {payload}\n\n"


def _not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={"code": "NOT_FOUND", "message": "Conversation not found."},
    )


_UPSTREAM_MODULES = {
    "langchain_core",
    "langchain_google_genai",
    "langchain_groq",
    "httpx",
    "httpcore",
    "google",
    "groq",
    "openai",
}


def _is_upstream_error(exc: BaseException) -> bool:
    if isinstance(exc, (LLMConfigError, LLMCallError)):
        return True
    if isinstance(exc, BaseExceptionGroup):
        return bool(exc.exceptions) and all(_is_upstream_error(e) for e in exc.exceptions)
    module = type(exc).__module__.split(".", 1)[0]
    return module in _UPSTREAM_MODULES


def _stream_error(exc: Exception) -> dict:
    if isinstance(exc, CommerceError):
        return {"error": {"code": exc.code, "message": exc.message}}
    if isinstance(exc, HTTPException):
        detail = exc.detail if isinstance(exc.detail, dict) else {}
        code = detail.get("code") or "INTERNAL"
        message = detail.get("message") or "We could not safely complete this request."
        return {"error": {"code": code, "message": message}}
    if _is_upstream_error(exc):
        return {
            "error": {
                "code": "UPSTREAM_UNAVAILABLE",
                "message": "The assistant is temporarily unavailable. Please try again.",
            }
        }
    logger.error("Chat stream failed type=%s", type(exc).__name__)
    return {
        "error": {
            "code": "INTERNAL",
            "message": "We could not safely complete this request.",
        }
    }


@router.post("/chat/stream")
async def chat_stream(
    payload: ChatRequest,
    user: UserIdentity = Depends(get_current_user_for_state_change),
) -> StreamingResponse:
    conversation_id = payload.conversation_id or uuid4().hex
    validated = validate_agent_turn_request(payload.message, conversation_id)
    enforce_chat_rate_limit(user.user_id)
    queue: asyncio.Queue[tuple[str, dict]] = asyncio.Queue()

    async def emit(event: str, data: dict) -> None:
        queue.put_nowait((event, data))

    async def runner() -> None:
        try:
            with agent_runs.slot(user.user_id):
                await emit("status", {"stage": "understanding"})
                result = await run_turn(
                    user.user_id,
                    validated.conversation_id,
                    validated.message,
                    emit,
                )
                await emit("final", result)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            await emit("error", _stream_error(exc))

    async def body():
        task = asyncio.create_task(runner())
        try:
            while not task.done() or not queue.empty():
                try:
                    event, data = await asyncio.wait_for(queue.get(), timeout=0.2)
                except TimeoutError:
                    continue
                yield _sse(event, data)
            await task
        except asyncio.CancelledError:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            raise
        except Exception as exc:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            yield _sse("error", _stream_error(exc))
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    return StreamingResponse(
        body(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-store, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/conversations", response_model=ConversationListResponse)
async def list_conversations(
    limit: int = Query(default=50, ge=1, le=100),
    user: UserIdentity = Depends(get_current_user),
) -> ConversationListResponse:
    rows = await asyncio.to_thread(
        conversations.list_conversations, user.user_id, limit
    )
    return ConversationListResponse(
        conversations=[ConversationSummary(**row) for row in rows]
    )


@router.get(
    "/conversations/{conversation_id}/messages",
    response_model=ConversationTranscript,
)
async def conversation_messages(
    conversation_id: str = Path(
        min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$"
    ),
    user: UserIdentity = Depends(get_current_user),
) -> ConversationTranscript:
    result = await asyncio.to_thread(
        conversations.transcript, user.user_id, conversation_id
    )
    if result is None:
        raise _not_found()
    return ConversationTranscript(
        conversation_id=result["conversation_id"],
        title=result["title"],
        messages=[ConversationMessage(**message) for message in result["messages"]],
    )


@router.delete(
    "/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_conversation(
    conversation_id: str = Path(
        min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$"
    ),
    user: UserIdentity = Depends(get_current_user_for_state_change),
) -> Response:
    deleted = await asyncio.to_thread(
        conversations.delete, user.user_id, conversation_id
    )
    if not deleted:
        raise _not_found()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


__all__ = ["router"]
