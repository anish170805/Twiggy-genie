"""Plain PostgreSQL functions for conversations and messages, scoped by user_id."""

from __future__ import annotations

import json

from sqlalchemy import text

from commerce.errors import CommerceError
from .connection import get_engine

_CONVERSATION_COLUMNS = (
    "conversation_id, user_id::text AS user_id, title, pending_order, "
    "created_at, updated_at"
)


def _json_value(value, default=None):
    if value is None:
        return default
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return default
    return value


def _conversation_dict(row) -> dict:
    item = dict(row)
    item["pending_order"] = _json_value(item.get("pending_order"), None)
    return item


def load_or_create(
    user_id: str, conversation_id: str, title: str | None = None
) -> dict:
    """Load an owned conversation or create it; other users' ids are NOT_FOUND."""
    with get_engine().begin() as conn:
        row = conn.execute(
            text(
                f"SELECT {_CONVERSATION_COLUMNS} FROM conversations "
                "WHERE conversation_id = :conversation_id AND user_id = :user_id"
            ),
            {"conversation_id": conversation_id, "user_id": user_id},
        ).mappings().first()
        if row is not None:
            return _conversation_dict(row)

        clean_title = (title or "New chat").strip()[:60] or "New chat"
        inserted = conn.execute(
            text(
                "INSERT INTO conversations (conversation_id, user_id, title) "
                "VALUES (:conversation_id, :user_id, :title) "
                "ON CONFLICT (conversation_id) DO NOTHING "
                f"RETURNING {_CONVERSATION_COLUMNS}"
            ),
            {
                "conversation_id": conversation_id,
                "user_id": user_id,
                "title": clean_title,
            },
        ).mappings().first()
        if inserted is not None:
            return _conversation_dict(inserted)

        existing = conn.execute(
            text(
                f"SELECT {_CONVERSATION_COLUMNS} FROM conversations "
                "WHERE conversation_id = :conversation_id AND user_id = :user_id"
            ),
            {"conversation_id": conversation_id, "user_id": user_id},
        ).mappings().first()
        if existing is None:
            raise CommerceError("NOT_FOUND", "Conversation not found.")
        return _conversation_dict(existing)


def set_pending(user_id: str, conversation_id: str, pending: dict | None) -> bool:
    payload = None if pending is None else json.dumps(pending, ensure_ascii=False)
    with get_engine().begin() as conn:
        row = conn.execute(
            text(
                "UPDATE conversations "
                "SET pending_order = CAST(:pending AS jsonb), updated_at = now() "
                "WHERE conversation_id = :conversation_id AND user_id = :user_id "
                "RETURNING conversation_id"
            ),
            {
                "pending": payload,
                "conversation_id": conversation_id,
                "user_id": user_id,
            },
        ).first()
    return row is not None


def recent_messages(
    user_id: str, conversation_id: str, limit: int = 12
) -> list[dict]:
    with get_engine().connect() as conn:
        rows = conn.execute(
            text(
                "SELECT m.id, m.role, m.content FROM messages AS m "
                "JOIN conversations AS c ON c.conversation_id = m.conversation_id "
                "WHERE m.conversation_id = :conversation_id AND c.user_id = :user_id "
                "ORDER BY m.id DESC LIMIT :limit"
            ),
            {
                "conversation_id": conversation_id,
                "user_id": user_id,
                "limit": limit,
            },
        ).mappings().all()
    return [dict(row) for row in reversed(rows)]


def add_messages(
    user_id: str, conversation_id: str, messages: list[dict]
) -> None:
    with get_engine().begin() as conn:
        owned = conn.execute(
            text(
                "SELECT 1 FROM conversations "
                "WHERE conversation_id = :conversation_id AND user_id = :user_id"
            ),
            {"conversation_id": conversation_id, "user_id": user_id},
        ).first()
        if owned is None:
            raise CommerceError("NOT_FOUND", "Conversation not found.")
        for message in messages:
            conn.execute(
                text(
                    "INSERT INTO messages (conversation_id, role, content, tool_trace) "
                    "VALUES (:conversation_id, :role, :content, CAST(:tool_trace AS jsonb))"
                ),
                {
                    "conversation_id": conversation_id,
                    "role": message["role"],
                    "content": message["content"],
                    "tool_trace": json.dumps(
                        message.get("tool_trace") or [], ensure_ascii=False
                    ),
                },
            )
        conn.execute(
            text(
                "UPDATE conversations SET updated_at = now() "
                "WHERE conversation_id = :conversation_id AND user_id = :user_id"
            ),
            {"conversation_id": conversation_id, "user_id": user_id},
        )


def list_conversations(user_id: str, limit: int = 50) -> list[dict]:
    with get_engine().connect() as conn:
        rows = conn.execute(
            text(
                "SELECT conversation_id, title, created_at, updated_at "
                "FROM conversations WHERE user_id = :user_id "
                "ORDER BY updated_at DESC, conversation_id DESC LIMIT :limit"
            ),
            {"user_id": user_id, "limit": limit},
        ).mappings().all()
    return [dict(row) for row in rows]


def transcript(user_id: str, conversation_id: str) -> dict | None:
    with get_engine().connect() as conn:
        conversation = conn.execute(
            text(
                "SELECT conversation_id, title FROM conversations "
                "WHERE conversation_id = :conversation_id AND user_id = :user_id"
            ),
            {"conversation_id": conversation_id, "user_id": user_id},
        ).mappings().first()
        if conversation is None:
            return None
        rows = conn.execute(
            text(
                "SELECT m.id, m.role, m.content, m.tool_trace FROM messages AS m "
                "JOIN conversations AS c ON c.conversation_id = m.conversation_id "
                "WHERE m.conversation_id = :conversation_id AND c.user_id = :user_id "
                "ORDER BY m.id ASC"
            ),
            {"conversation_id": conversation_id, "user_id": user_id},
        ).mappings().all()
    return {
        "conversation_id": conversation["conversation_id"],
        "title": conversation["title"],
        "messages": [
            {
                "id": row["id"],
                "role": row["role"],
                "content": row["content"],
                # Older rows hold only tool names; those are skipped.
                "tools": [
                    t for t in _json_value(row["tool_trace"], []) if isinstance(t, dict)
                ],
            }
            for row in rows
        ],
    }


def delete(user_id: str, conversation_id: str) -> bool:
    with get_engine().begin() as conn:
        row = conn.execute(
            text(
                "DELETE FROM conversations "
                "WHERE conversation_id = :conversation_id AND user_id = :user_id "
                "RETURNING conversation_id"
            ),
            {"conversation_id": conversation_id, "user_id": user_id},
        ).first()
    return row is not None


__all__ = [
    "add_messages",
    "delete",
    "list_conversations",
    "load_or_create",
    "recent_messages",
    "set_pending",
    "transcript",
]
