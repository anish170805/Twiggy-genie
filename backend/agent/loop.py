"""Agent turn loop: MCP tools, LLM fallback, and code-owned confirmation."""

from __future__ import annotations

import asyncio
import json
from datetime import timedelta

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from agent.confirm import confirmation_reply
from agent.mcp_client import mcp_session
from agent.prompts import SYSTEM, USUAL
from app.auth import service
from commerce.errors import CommerceError
from commerce.guardrails import spoken_restrictions, stricter
from commerce.usual import usual_order
from db import conversations
from utils.config import get_fallback_llm, get_primary_llm

_CART_TOOLS = {"view_cart", "add_to_cart", "preview_order", "place_order"}


def _message_text(content) -> str:
    return _raw_text(content).strip()


def _raw_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                text = block.get("text")
                if isinstance(text, str):
                    parts.append(text)
            else:
                text = getattr(block, "text", None)
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)
    return str(content or "")


def _tool_payload(result) -> tuple[bool, object]:
    if result.isError:
        if result.content:
            return True, getattr(result.content[0], "text", str(result.content[0]))
        return True, "INTERNAL: Something went wrong."
    payload = result.structuredContent
    if payload is None:
        if result.content:
            text = getattr(result.content[0], "text", "")
            try:
                payload = json.loads(text)
            except ValueError:
                payload = text
        else:
            payload = {}
    return False, payload


def _describe_args(arguments: dict) -> str:
    """Short readable inputs for the trace. Confirmation ids are never shown."""
    parts = []
    for key, value in (arguments or {}).items():
        if key == "confirmation_id" or value in (None, "", [], False):
            continue
        if isinstance(value, list):
            value = ", ".join(str(v) for v in value)
        parts.append(f"{key.replace('_', ' ')}: {value}")
    return " · ".join(parts)[:160]


def _describe_result(name: str, is_error: bool, payload) -> str:
    if is_error:
        return str(payload)[:160]
    if not isinstance(payload, dict):
        return ""
    if name == "search_restaurants":
        return f"{len(payload.get('restaurants') or [])} restaurants found"
    if name == "get_menu":
        return f"{payload.get('name')}: {len(payload.get('dishes') or [])} dishes"
    if name in ("add_to_cart", "view_cart"):
        return f"{len(payload.get('items') or [])} items, total ₹{payload.get('total')}"
    if name == "preview_order":
        return f"total ₹{payload.get('total')}, ETA {payload.get('eta_minutes')} min"
    if name == "get_vibe_context":
        parts = [str(payload.get("time_of_day") or "").replace("_", " ")]
        if payload.get("temperature_c") is not None:
            parts.append(f"{payload.get('temperature_c')}°C")
        if payload.get("weather_condition"):
            parts.append(str(payload.get("weather_condition")))
        return " · ".join(p for p in parts if p)
    return str(payload.get("status") or "")


async def _call_tool(session, name: str, arguments: dict, stats: dict, emit) -> tuple[bool, object]:
    stats["tool_calls"].append(name)
    entry = {
        "id": len(stats["tool_calls"]),
        "tool": name,
        "status": "started",
        "input": _describe_args(arguments),
        "result": "",
    }
    stats["trace"].append(entry)
    await emit("tool", dict(entry))
    try:
        result = await session.call_tool(name, arguments or {})
    except Exception:
        is_error, payload = True, "INTERNAL: Something went wrong."
    else:
        is_error, payload = _tool_payload(result)
    entry["status"] = "failed" if is_error else "completed"
    entry["result"] = _describe_result(name, is_error, payload)
    await emit("tool", dict(entry))
    if name in _CART_TOOLS:
        await emit("cart", {})
    return is_error, payload


def _preview_text(pending: dict) -> str:
    preview = pending.get("preview") or {}
    lines: list[str] = []
    for item in preview.get("items") or []:
        lines.append(f"{item.get('qty')} × {item.get('name')} ₹{item.get('line_total')}")
    if preview.get("restaurant_name"):
        lines.append(str(preview["restaurant_name"]))
    total = preview.get("total", pending.get("total", 0))
    eta = preview.get("eta_minutes", 0)
    lines.append(f"Total ₹{total} · ETA {eta} min")
    if preview.get("address"):
        lines.append(str(preview["address"]))
    if preview.get("over_budget"):
        warnings = preview.get("warnings") or []
        if warnings:
            lines.extend(str(warning) for warning in warnings)
        else:
            lines.append(f"Total ₹{total} is over your budget of ₹{preview.get('budget')}.")
    if int(total or 0) > 2000:
        lines.append("This order is above ₹2,000, so I will ask for a second confirmation.")
    lines.append("Reply yes to place this order.")
    return "\n".join(line for line in lines if line)


async def _save_turn(
    user_id: str,
    conversation_id: str,
    message: str,
    answer: str,
    tool_calls: list[str],
    pending: dict | None,
) -> None:
    await asyncio.to_thread(
        conversations.set_pending, user_id, conversation_id, pending
    )
    await asyncio.to_thread(
        conversations.add_messages,
        user_id,
        conversation_id,
        [
            {"role": "user", "content": message, "tool_trace": []},
            {
                "role": "assistant",
                "content": answer,
                "tool_trace": list(tool_calls),
            },
        ],
    )


async def run_turn(
    user_id: str,
    conversation_id: str,
    message: str,
    emit,
) -> dict:
    conversation = await asyncio.to_thread(
        conversations.load_or_create, user_id, conversation_id, message[:60]
    )
    pending = conversation.get("pending_order")
    await asyncio.to_thread(conversations.set_pending, user_id, conversation_id, None)
    history = await asyncio.to_thread(
        conversations.recent_messages, user_id, conversation_id, 12
    )

    stats = {"tool_calls": [], "trace": [], "input_tokens": 0, "output_tokens": 0}
    answer = ""
    new_pending: dict | None = None
    save_pending: dict | None = None
    handled_fast = False

    token = await asyncio.to_thread(
        service.create_api_token, user_id, timedelta(minutes=10)
    )
    async with mcp_session(token) as session:
        reply = confirmation_reply(message) if pending else None
        if pending and reply is False:
            answer = "Okay, I have not ordered. Your cart is unchanged."
            handled_fast = True
        elif pending and reply is True:
            total = int(pending.get("total") or 0)
            if total > 2000 and not pending.get("asked_twice"):
                save_pending = {**pending, "asked_twice": True}
                answer = (
                    f"This order is ₹{total}, above ₹2,000. "
                    "Reply yes again to place it."
                )
                handled_fast = True
            else:
                is_error, payload = await _call_tool(
                    session,
                    "place_order",
                    {
                        "confirmation_id": pending.get("confirmation_id"),
                        "confirm_high_value": total > 2000,
                    },
                    stats,
                    emit,
                )
                if is_error:
                    answer = str(payload)
                else:
                    order = payload if isinstance(payload, dict) else {}
                    answer = (
                        f"Order {order.get('order_id')} placed. "
                        f"Status: {order.get('status')}. "
                        f"ETA: {order.get('eta_minutes')} min."
                    )
                handled_fast = True

        if not handled_fast:
            profile = await asyncio.to_thread(service.get_profile, user_id)
            if profile is None:
                raise CommerceError("NOT_FOUND", "User not found.")
            tool_defs = []
            for tool in (await session.list_tools()).tools:
                if tool.name == "place_order":
                    continue
                tool_defs.append(
                    {
                        "type": "function",
                        "function": {
                            "name": tool.name,
                            "description": tool.description,
                            "parameters": tool.inputSchema,
                        },
                    }
                )
            allowed_names = {tool["function"]["name"] for tool in tool_defs}
            llm = get_primary_llm().bind_tools(tool_defs).with_fallbacks(
                [get_fallback_llm().bind_tools(tool_defs)]
            )
            history_messages = []
            for item in history:
                if item["role"] == "user":
                    history_messages.append(HumanMessage(content=item["content"]))
                elif item["role"] == "assistant":
                    history_messages.append(AIMessage(content=item["content"]))
            allergens = ", ".join(profile.get("allergens") or []) or "none"
            budget = profile.get("default_budget")
            system = SYSTEM.format(
                diet=profile.get("diet"),
                allergens=allergens,
                city=profile.get("city"),
                budget=budget if budget is not None else "none",
            )
            usual = await asyncio.to_thread(usual_order, user_id)
            if usual:
                system += USUAL.format(usual=json.dumps(usual, ensure_ascii=False))
            messages = [
                SystemMessage(content=system),
                *history_messages,
                HumanMessage(content=message),
            ]

            # Restrictions said in chat are applied by code, even if the model omits them.
            said = [m["content"] for m in history if m["role"] == "user"] + [message]
            spoken_diet, spoken_allergens = spoken_restrictions(" . ".join(said))
            cart_changed = False

            ai = None
            for _ in range(8):
                ai = None
                async for chunk in llm.astream(messages):
                    ai = chunk if ai is None else ai + chunk
                    piece = _raw_text(chunk.content)
                    if piece:
                        await emit("token", {"text": piece})
                if ai is None:
                    break
                messages.append(ai)
                usage = getattr(ai, "usage_metadata", None)
                if isinstance(usage, dict):
                    stats["input_tokens"] += int(usage.get("input_tokens") or 0)
                    stats["output_tokens"] += int(usage.get("output_tokens") or 0)
                if not ai.tool_calls:
                    break
                # Text before a tool call is not the answer.
                await emit("token_reset", {})
                for call in ai.tool_calls:
                    name = call.get("name")
                    if name not in allowed_names:
                        messages.append(
                            ToolMessage(
                                content=json.dumps(
                                    {"error": f"TOOL_NOT_ALLOWED: {name} is not available."}
                                ),
                                tool_call_id=str(call.get("id") or ""),
                            )
                        )
                        continue
                    arguments = call.get("args")
                    if not isinstance(arguments, dict):
                        arguments = {}
                    if name in ("add_to_cart", "search_restaurants"):
                        if spoken_allergens:
                            given = arguments.get("exclude_allergens") or []
                            if isinstance(given, str):
                                given = [given]
                            arguments["exclude_allergens"] = sorted(
                                spoken_allergens | set(given)
                            )
                        if spoken_diet:
                            given_diet = str(arguments.get("diet") or "").strip().lower()
                            if given_diet not in ("veg", "jain", "eggetarian", "nonveg"):
                                given_diet = None
                            arguments["diet"] = stricter(given_diet, spoken_diet)
                    is_error, payload = await _call_tool(
                        session, name, arguments, stats, emit
                    )
                    messages.append(
                        ToolMessage(
                            content=json.dumps(payload),
                            tool_call_id=str(call.get("id") or ""),
                        )
                    )
                    if name == "preview_order" and not is_error:
                        if isinstance(payload, dict):
                            new_pending = {
                                "confirmation_id": payload.get("confirmation_id"),
                                "total": payload.get("total"),
                                "asked_twice": False,
                                "preview": payload,
                            }
                    elif name == "add_to_cart" and not is_error:
                        new_pending = None
                        cart_changed = True

            # A changed cart is always followed by a preview.
            if cart_changed and new_pending is None:
                is_error, payload = await _call_tool(
                    session, "preview_order", {}, stats, emit
                )
                if not is_error and isinstance(payload, dict):
                    new_pending = {
                        "confirmation_id": payload.get("confirmation_id"),
                        "total": payload.get("total"),
                        "asked_twice": False,
                        "preview": payload,
                    }

            answer = _message_text(ai.content) if ai is not None else ""
            if not answer:
                answer = "I couldn't finish that. Please rephrase."
            if new_pending:
                preview_text = _preview_text(new_pending)
                # Said by code, so a specific repeat request is recognised too.
                items = new_pending["preview"].get("items") or []
                if usual and {i.get("dish_id") for i in items} == {
                    d["dish_id"] for d in usual["dishes"]
                }:
                    preview_text = f"Your usual from {usual['restaurant']}:\n{preview_text}"
                answer = f"{answer}\n\n{preview_text}" if answer else preview_text

    if not handled_fast:
        save_pending = new_pending
    await _save_turn(
        user_id,
        conversation_id,
        message,
        answer,
        stats["trace"],
        save_pending,
    )
    return {"conversation_id": conversation_id, "answer": answer, "stats": stats}
