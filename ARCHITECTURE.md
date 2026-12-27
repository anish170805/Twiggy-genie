# Architecture — Twiggy Genie

## 1. System Overview & Data Flow

```text
┌───────────────────────────┐
│   Browser (Next.js App)   │  React UI: Chat, Cart, Orders, Profile, Voice
│   :3000                   │  Same-origin fetch + X-CSRF-Token header
└─────────────┬─────────────┘
              │ /api/backend/*
              ▼
┌───────────────────────────┐
│ Next.js Route Proxy       │  Forwards allowlisted headers & cookies
│ app/api/backend/[...path] │  Keeps JWT cookies HttpOnly & same-origin
└─────────────┬─────────────┘
              │ API_URL (HTTP/HTTPS)
              ▼
┌───────────────────────────┐
│ FastAPI API (:8000)       │
│  ├─ /auth/*, /profile     │  Argon2id passwords, JWT, CSRF, rate limits
│  ├─ /chat/stream          │  SSE stream (status, tool, cart, token, final)
│  ├─ /restaurants,/cart,   │  REST wrappers over commerce layer
│  │  /orders               │
│  ├─ /api/eval/token       │  Mints 7-day Bearer tokens for evals / MCP
│  └─ /mcp (FastMCP)        │  Stateless Streamable HTTP + Bearer verifier
└──────┬────────────┬───────┘
       │            │
       ▼            ▼
┌─────────────┐  ┌──────────────────────────────────────────────┐
│ Agent Loop  │  │ Commerce & Guardrails (backend/commerce/*)   │
│ Gemini 3.5  │─►│  catalog.py · cart.py · orders.py            │
│ Flash-Lite  │  │  guardrails.py · eta.py · context.py         │
│ + Groq      │  └──────────────┬──────────────────┬────────────┘
│ Fallback    │                 │                  │
└─────────────┘                 ▼                  ▼
                     ┌──────────────────┐   ┌──────────────┐
                     │ PostgreSQL (RLS) │   │ Open-Meteo   │
                     │ 12 tables        │   │ Live Weather │
                     └──────────────────┘   └──────────────┘
```

### Request Flow (Chat Turn)
1. **Auth & CSRF:** Browser sends `POST /api/backend/chat/stream` with `HttpOnly` JWT cookie and `X-CSRF-Token`.
2. **Agent Loop (`backend/agent/loop.py`):**
   - Loads conversation history and `pending_order` from `conversations`.
   - If `pending_order` exists and `confirmation_reply()` matches `yes` / `haan` / `हाँ` (or `no` / `nahi` / `नहीं`), backend code handles it directly without asking the LLM.
   - Otherwise, opens an authenticated MCP `ClientSession` (`PUBLIC_API_URL/mcp`) using a short-lived `api_tokens` Bearer token and binds **8 tools** (excluding `place_order`) to **Gemini** (`gemini-3.5-flash-lite`) with **Groq** (`openai/gpt-oss-20b`) fallback.
   - Streams tool events and cart updates over SSE back to the UI.

---

## 2. Data Model (`backend/db/schema.sql`)

All 12 tables have PostgreSQL Row-Level Security (`ENABLE ROW LEVEL SECURITY`) with no public Data API policies—only the backend connects via `DATABASE_URL`.

| Table | Purpose | Key Columns / Constraints |
|---|---|---|
| `users` | Accounts & dietary profile | `id` (uuid PK), `email` (unique), `password_hash`, `city`, `lat`/`lng`, `diet` (`veg`/`jain`/`eggetarian`/`nonveg`), `allergens` (`text[]`), `default_budget`, `is_eval`, lockout fields |
| `auth_sessions` | Cookie session tracking | `session_id` (uuid PK), `user_id` FK, `expires_at`, `revoked_at` |
| `api_tokens` | MCP & eval Bearer tokens | `token_hash` (PK), `user_id` FK, `expires_at`, `revoked_at` |
| `restaurants` | Seeded restaurant catalog | `id` (PK), `name`, `city`, `cuisine`, `lat`/`lng`, `rating`, `open_hours`, `is_open`, `price_band` |
| `dishes` | Menu items & safety metadata | `id` (PK), `restaurant_id` FK, `veg_type` (`veg`/`egg`/`nonveg`), `jain_friendly`, `spice_level` (0–5), `allergens` (`text[]`), `price`, `prep_minutes` |
| `carts` | Per-user cart state | `user_id` (PK/FK), `restaurant_id`, `extra_diet`, `extra_allergens`, `stated_budget`, `version` |
| `cart_items` | Line items in active cart | `(user_id, dish_id)` PK, `qty > 0` |
| `confirmations` | Single-use checkout tokens | `id` (PK), `user_id` FK, `cart_hash` (SHA-256), `total`, `expires_at`, `used_at` |
| `orders` | Placed & simulated orders | `id` (uuid PK), `user_id` FK, `restaurant_id`, `confirmation_id` (unique FK), `total`, `address`, `status`, `eta_minutes`, `placed_at`, `cancelled_at` |
| `order_items` | Frozen line items per order | `(order_id, dish_id)` PK, `name`, `unit_price`, `qty` |
| `conversations` | Chat threads & pending state | `conversation_id` (PK), `user_id` FK, `title`, `pending_order` (`jsonb`) |
| `messages` | Chat transcript & tool trace | `id` (identity PK), `conversation_id` FK, `role`, `content`, `tool_trace` (`jsonb`) |

---

## 3. Guardrails & Checkout Safety

- **Deterministic Diet & Allergen Enforcement:** `commerce/guardrails.py` runs inside `catalog.search`, `catalog.menu`, `cart.add_to_cart`, `orders.preview_order`, and `orders.place_order`. Missing (`NULL`) allergen arrays fail closed (`ALLERGEN_BLOCKED`). Spoken restrictions can only tighten (`stricter()`), never relax, the user's profile diet/allergens.
- **Code-Owned Confirmation (`place_order` hidden from LLM):** The LLM can call `preview_order`, which computes a SHA-256 `cart_hash` over user, restaurant, address, diet, allergens, budget, and sorted line items, storing a 10-minute `confirmation_id`. Only `agent/loop.py` invokes `place_order` after `confirmation_reply()` sees an explicit agreement (`yes` / `haan` / `हाँ`), and orders above **₹2,000** require a second confirmation (`confirm_high_value=True`).
- **Prompt Injection Defense:** Dish/restaurant text is treated as untrusted data; even if a prompt asks to change the delivery address or skip confirmation, `place_order` always writes `profile["address"]` and requires a matching `cart_hash`.

---

## 4. Key Trade-offs & Known Limits

1. **In-Memory Rate Limiting & Concurrency:** `app/auth/rate_limit.py`, `app/security/rate_limit.py`, and `app/security/concurrency.py` use process-local memory. This avoids Redis overhead for single-instance deploys (Render/local) but would need Redis if scaled to multiple worker processes.
2. **Time-Based Order Simulator vs. Webhooks:** Order stages (`PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED`) advance deterministically from `clock_timestamp() - placed_at` on read (`_apply_simulator`), rather than running background workers or external webhooks.
3. **Browser Web Speech API vs. Cloud TTS/STT:** Voice I/O uses zero-cost browser `SpeechRecognition` and `speechSynthesis` (`en-IN` / `hi-IN`). It works out of the box without extra API keys, though voice naturalness depends on OS/browser-installed Indian voices (Edge Natural voices vs. Chrome).
4. **External MCP Clients:** The `/mcp` endpoint exposes all 9 tools (including `place_order`) for external clients like Claude Desktop or MCP Inspector, meaning an external MCP client can call `preview_order` and then `place_order` directly using its Bearer token without going through the chat UI's confirmation gate.
5. **Same-Origin Next.js Proxy:** Proxying `/api/backend/*` through Next.js keeps JWT cookies `HttpOnly` and `SameSite=Lax` across Vercel + Render, at the cost of Vercel's serverless function timeout applying to `/api/backend/chat/stream`.
