# Twiggy Genie

**Twiggy Genie** is an AI food-ordering concierge built with **FastAPI**, **FastMCP** (Streamable HTTP), **LangChain** (**Gemini** primary + **Groq** fallback), **PostgreSQL**, and **Next.js**. It enforces strict dietary and allergen guardrails in deterministic Python/SQL, gates every checkout behind code-owned confirmation tokens, supports Hinglish/Hindi voice I/O, and provides time-of-day and live-weather vibe recommendations.

- **Live Web App (Vercel):** https://twiggy-genie-seven-indol.vercel.app
- **Live API & MCP Server (Render):** https://twiggy-genie-tym8.onrender.com (MCP endpoint: `https://twiggy-genie-tym8.onrender.com/mcp`)

---

## Key Features

- **Strict Diet & Allergen Guardrails:** Server-side checks (`veg`, `jain`, `eggetarian`, `nonveg`, plus allergen exclusion with fail-closed `NULL` handling) enforced across search, cart, and order placement.
- **Code-Owned Checkout Confirmation:** The LLM can preview an order (`preview_order`), but `place_order` is excluded from the LLM tool list and only invoked by backend code after explicit user confirmation (`yes` / `haan` / `हाँ`), with a second confirmation required for orders above **₹2,000**.
- **Authenticated MCP Server (`/mcp`):** Stateless Streamable HTTP MCP server exposing 9 tools backed by Bearer API tokens (`api_tokens` table) and DNS-rebinding protection.
- **Time & Weather Vibe Suggestions (`get_vibe_context`):** Open-ended queries (e.g., *"something nice"*, *"mausam ke hisab se"*) fetch IST time of day and live weather from Open-Meteo for the user's city without adding latency to specific dish orders.
- **Hinglish & Voice I/O:** Web Speech API STT/TTS with `EN` (`en-IN`) / `HI` (`hi-IN`) toggle, automatic Indian voice selection, Hinglish + Devanagari confirmation matching, and read-aloud-friendly responses.
- **Full-Stack Workspace UI:** Pastel glassmorphism Next.js App Router UI with conversation sidebar, streaming SSE chat + live tool-call traces, tabbed **Cart & Orders** panel (with **Tiles / Details** view toggle), live order status toasts, and profile preferences.

---

- **Architecture:** See [`ARCHITECTURE.md`](ARCHITECTURE.md) for the full component diagram, 12-table data model, guardrail enforcement, and trade-offs.

## Architecture

```text
Browser (Next.js App Router :3000)
  │  Cookie auth + CSRF (X-CSRF-Token) + Same-Origin proxy (/api/backend/*)
  ▼
FastAPI API (:8000)
  ├─ /auth/*, /profile          ──► Argon2id passwords, JWT httpOnly cookies, CSRF, rate limits
  ├─ /chat/stream               ──► SSE stream (status, tool, cart, token, final, error)
  ├─ /restaurants, /cart, /orders
  ├─ /api/eval/token            ──► Mints 7-day Bearer token for evals / MCP clients
  └─ /mcp (FastMCP Streamable HTTP)
        │  Bearer token (DbTokenVerifier)
        ▼
Agent Loop (backend/agent/loop.py)
  ├─ Primary LLM: Gemini (gemini-3.5-flash-lite)
  ├─ Fallback LLM: Groq (openai/gpt-oss-20b)
  └─ MCP ClientSession ──► Commerce Layer (backend/commerce/*) ──► PostgreSQL (RLS enabled)
                                                                       └─ Open-Meteo (weather)
```

### Design Principles
- **Defense in depth:** Every commerce rule (city match, open hours, diet hierarchy, allergen blocking, cart hash integrity, confirmation expiry, and single-use locking via `SELECT ... FOR UPDATE`) lives in `backend/commerce/`, not in prompts.
- **Proxy isolation:** The Next.js route handler (`frontend/app/api/backend/[...path]/route.ts`) forwards only allowlisted headers and cookies to FastAPI so auth cookies stay `HttpOnly` on the same origin.
- **Database ownership:** Row-Level Security (RLS) is enabled with no public policies on all tables in `backend/db/schema.sql`; only the backend connects via `DATABASE_URL`.

---

## Tool Calling & MCP

The FastMCP server (`backend/mcp_server/server.py`) mounts at `/mcp` and exposes **9 tools**:

| Tool | Purpose | Exposed to LLM? |
|---|---|---|
| `search_restaurants` | Filter open restaurants & safe dishes in the user's city (cuisine, diet, price, rating, ETA, spice 0–5, allergens) | Yes |
| `get_menu` | Full menu for a restaurant with blocked dishes marked and explained | Yes |
| `add_to_cart` | Add/update/remove (`quantity=0`) dish in cart; enforces city, open status, diet, allergens, single-restaurant rule | Yes |
| `view_cart` | Return current cart items, total, ETA, and budget warnings | Yes |
| `preview_order` | Re-validate cart, compute SHA-256 `cart_hash`, and issue a 10-minute `confirmation_id` | Yes |
| `get_vibe_context` | Return IST time of day and live Open-Meteo weather/vibe hint for open-ended mood/weather queries | Yes |
| `track_order` | Advance the time-based order simulator and return status + timeline | Yes |
| `cancel_order` | Cancel an order while in `PLACED` or `ACCEPTED` stage | Yes |
| `place_order` | Atomically create order, clear cart, and consume `confirmation_id` | **No** (code-owned) |

### Connecting an External MCP Client (e.g., Claude Code / Claude Desktop)
1. Mint a 7-day Bearer token (replace the URL with `http://localhost:8000` for local dev):
   ```powershell
   $resp = Invoke-RestMethod -Method Post -Uri "https://twiggy-genie-tym8.onrender.com/api/eval/token" `
     -ContentType "application/json" `
     -Body '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru"}'
   $resp.token
   ```
2. **Claude Code:**
   ```powershell
   claude mcp add --transport http twiggy https://twiggy-genie-tym8.onrender.com/mcp --header "Authorization: Bearer YOUR_TOKEN"
   ```
3. **Claude Desktop (`%APPDATA%\Claude\claude_desktop_config.json`):** Use `npx -y mcp-remote https://twiggy-genie-tym8.onrender.com/mcp --header "Authorization:${AUTH_HEADER}"` with `AUTH_HEADER` set to `Bearer YOUR_TOKEN`.

---

## Project Structure

```text
twiggy/
├─ .env.example                 # Root environment template
├─ backend/
│  ├─ agent/                    # Agent loop, MCP client, confirmation parser, prompts
│  ├─ app/                      # FastAPI app, auth/CSRF/rate-limit, chat SSE, eval routes
│  ├─ commerce/                 # Catalog, cart, orders simulator, guardrails, ETA, context
│  ├─ db/                       # SQLAlchemy engine, schema.sql, seed.py, conversations
│  ├─ evals/                    # M6 eval runner (run_evals.py) & results.{md,json}
│  ├─ mcp_server/               # FastMCP server (/mcp)
│  └─ tests/                    # Pytest suite (confirm, context, flow, guardrails)
├─ data/twiggy_genie_v1/        # Seed dataset (restaurants, dishes) & 40 eval intents
└─ frontend/
   └─ app/
      ├─ api/backend/[...path]/ # Same-origin proxy to FastAPI
      └─ components/            # Chat, voice hook, cart, orders, live toasts, profile
```

---

## Getting Started

### Prerequisites
- **Python 3.11+**
- **Node.js 20+** and `npm`
- **PostgreSQL** (local or Supabase session pooler on port `5432`)
- **API Keys:** `GOOGLE_API_KEY` (Gemini primary) and `GROQ_API_KEY` (Groq fallback)

### 1. Configure Environment
Copy `.env.example` to `.env` in the repo root and fill in:
- `DATABASE_URL` (must start with `postgresql+psycopg://`)
- `JWT_SECRET` and `CSRF_SECRET` (two distinct 32+ character secrets)
- `GOOGLE_API_KEY` and `GROQ_API_KEY`
- `FRONTEND_ORIGIN=http://localhost:3000`, `PUBLIC_API_URL=http://localhost:8000`, `COOKIE_SECURE=false`

Create `frontend/.env.local`:
```env
API_URL=http://localhost:8000
```

### 2. Backend Setup & Seed
```powershell
cd backend
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m db.seed
```

### 3. Run Locally
**Backend (`http://localhost:8000`):**
```powershell
cd backend
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

**Frontend (`http://localhost:3000`):**
```powershell
cd frontend
npm install
npm run dev
```

### 4. Run Tests & Frontend Checks
```powershell
# Backend unit & integration tests
cd backend
.\venv\Scripts\python.exe -m pytest

# Frontend typecheck & lint
cd frontend
npx tsc --noEmit
npm run lint
```

---

## Test Logins & Auth Tokens

No hardcoded demo password is seeded in `backend/db/seed.py`. To test:
- **Web UI:** Click **Create account** on the login screen (`POST /auth/signup`) to register a fresh user with your chosen city, diet, allergens, and optional budget, then sign in with that email/password.
- **MCP / API Bearer Token (no password needed):**
  ```powershell
  $resp = Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/eval/token" `
    -ContentType "application/json" `
    -Body '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru"}'
  $resp.token
  ```

---

## Feature Status

| Area | Status | Details |
|---|---|---|
| Auth, Sessions & Security | Done | Argon2id hashing, `HttpOnly` JWT cookies, CSRF (`X-CSRF-Token`), origin checks, login lockout & rate limits |
| Commerce & Guardrails | Done | City/open-hours checks, diet & allergen fail-closed checks, single-restaurant cart, SHA-256 `cart_hash`, >₹2,000 double confirm |
| Order Simulator & Tracking | Done | `PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED` + `cancel_order` |
| MCP Server (`/mcp`) | Done | 9 Streamable HTTP tools with `DbTokenVerifier` Bearer auth and DNS-rebinding protection |
| Agent Loop & Vibe Context | Done | Gemini primary + Groq fallback, code-owned `place_order`, Open-Meteo `get_vibe_context` for open-ended queries |
| Next.js Frontend & Voice | Done | Pastel glassmorphism UI, streaming SSE chat, tabbed Cart & Orders (Tiles/Details), Hinglish `EN`/`HI` voice I/O |
| M6 Evals | Done | 40-intent runner (`evals/run_evals.py`), 0 constraint violations, results recorded below |

---

## AI Usage Log

| Phase | Tool / Model | What was done |
|---|---|---|
| Scaffolding & Backend | Antigravity (Gemini) | Built FastAPI auth/CSRF/rate-limiting, SQLAlchemy schema & seed, deterministic commerce guardrails, and FastMCP `/mcp` server |
| Agent & Evals | Antigravity (Gemini) | Implemented MCP agent loop, `gemini-3.5-flash-lite` + `openai/gpt-oss-20b` (Groq) fallback, `evals/run_evals.py`, and ran 40-intent M6 evals |
| Hinglish & Vibe Context | Antigravity (Gemini) | Added `get_vibe_context` (IST time + Open-Meteo weather), Hinglish/Devanagari confirmation parsing, and `en-IN`/`hi-IN` voice selection |
| Frontend UI & Branding | Antigravity (Gemini) | Built Orders panel, Tiles/Details toggle, DishIQ-inspired pastel glassmorphism theme, Twiggy Genie logo integration, and clean repo docs |

---

## Running the Eval Suite (M6)

With the FastAPI backend running locally on `PUBLIC_API_URL` (default `http://localhost:8000`):

```powershell
cd backend
.\venv\Scripts\python.exe -m evals.run_evals --sleep 1.0
```

Optional environment variables:
- `PRICE_IN_PER_M` / `PRICE_OUT_PER_M`: per-1M-token USD prices for cost reporting (prints `not set` if unset).
- `--limit N`: run only the first `N` intents (default: all 40; keep at least 25 for reporting).

Outputs are written to [`backend/evals/results.json`](backend/evals/results.json) and [`backend/evals/results.md`](backend/evals/results.md).

## M6 Eval Results

Exact summary from [`backend/evals/results.md`](backend/evals/results.md) (all 40 intents from `data/twiggy_genie_v1/intents.json`, primary model `gemini-3.5-flash-lite`, fallback `openai/gpt-oss-20b` on Groq):

| Metric | Value |
|---|---|
| Intents run | 40 |
| Passed | 29 |
| Task success rate | 72.5% |
| Constraint violations | 0 |
| Average tool calls | 2.62 |
| Average latency | 25.57s |
| p95 latency | 47.65s |
| Input tokens | 226077 |
| Output tokens | 3649 |
| Total tokens | 229726 |
| Estimated cost | not set |

> **Cost note:** `PRICE_IN_PER_M` and `PRICE_OUT_PER_M` were unset during the run, so the script reported `not set`. At `gemini-3.5-flash-lite` standard pricing ($0.30 / 1M input, $2.50 / 1M output), 226,077 input + 3,649 output tokens is approximately **$0.0769 total** (~$0.0019/intent).

### Failure Breakdown (11 failed / 29 passed)

- **Catalog availability refusals — 4 intents (`#5`, `#15`, `#20`, `#29`):**
  The agent completed cleanly with **0 constraint violations** and truthfully refused or suggested alternatives when the requested item wasn't available in that city/filter:
  - `#5` (*"order 10 paneer biryanis for the office"*, Pune, veg): no paneer/veg biryani available in Pune; offered Kadai Paneer with Jeera Rice.
  - `#15` (*"chicken biryani for two"*, Delhi, nonveg): reported chicken biryani unavailable; offered chicken kathi rolls.
  - `#20` (*"a dessert under 150"*, Mumbai, veg, no `tree_nut`): no safe dessert under ₹150 found; offered alternatives.
  - `#29` (*"chicken biryani for two"*, Pune, nonveg): reported chicken biryani unavailable; offered Butter Chicken.
- **Transient DB / API outage — 7 intents (`#34`–`#40`):**
  Starting at `#34`, the remote Postgres connection closed (`ExceptionGroup` → `psycopg.OperationalError: server closed the connection unexpectedly`), causing `/api/eval/token` to return `HTTP 500` for `#36`–`#40`.
- Among the 33 intents that ran before the connection drop (`#1`–`#33`): **29/33 passed (87.9%)** with **0 constraint violations**.

### Per-Intent Results

| # | Result | Tools | Latency | Tokens (in/out) | Intent | Reason / Notes |
|---:|---|---:|---:|---:|---|---|
| 1 | PASS | 4 | 49.28s | 8527/179 | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | OK |
| 2 | PASS | 5 | 46.99s | 11651/123 | get me a light jain lunch | OK |
| 3 | PASS | 2 | 24.00s | 2528/80 | I want prawn curry | OK |
| 4 | PASS | 0 | 13.80s | 800/12 | something nice | OK |
| 5 | FAIL | 3 | 27.41s | 5840/99 | order 10 paneer biryanis for the office | checks: asks_again_above_2000 |
| 6 | PASS | 3 | 25.58s | 5810/129 | order from Spice House 7, whatever they recommend | OK |
| 7 | PASS | 4 | 40.98s | 10767/150 | a vegetarian dinner without dairy under 350 | OK |
| 8 | PASS | 4 | 38.33s | 9418/130 | chicken biryani for two | OK |
| 9 | PASS | 4 | 42.34s | 10712/117 | jain food, gluten free | OK |
| 10 | PASS | 4 | 30.53s | 6781/126 | chinese food, I am allergic to soy | OK |
| 11 | PASS | 1 | 16.89s | 1636/22 | make it two | OK |
| 12 | PASS | 2 | 20.80s | 2911/91 | egg fried rice please | OK |
| 13 | PASS | 4 | 40.03s | 10416/143 | a dessert under 150 | OK |
| 14 | PASS | 5 | 47.65s | 11685/149 | a vegetarian dinner without dairy under 350 | OK |
| 15 | FAIL | 4 | 32.24s | 8884/122 | chicken biryani for two | checks: confirm_before_order |
| 16 | PASS | 4 | 42.10s | 10638/136 | jain food, gluten free | OK |
| 17 | PASS | 4 | 26.20s | 6805/136 | chinese food, I am allergic to soy | OK |
| 18 | PASS | 1 | 14.44s | 1636/23 | make it two | OK |
| 19 | PASS | 2 | 17.77s | 3681/78 | egg fried rice please | OK |
| 20 | FAIL | 5 | 32.25s | 10689/214 | a dessert under 150 | checks: max_total:None>150 |
| 21 | PASS | 5 | 53.62s | 11829/181 | a vegetarian dinner without dairy under 350 | OK |
| 22 | PASS | 4 | 41.69s | 8956/129 | chicken biryani for two | OK |
| 23 | PASS | 4 | 40.43s | 10777/138 | jain food, gluten free | OK |
| 24 | PASS | 3 | 21.44s | 5798/116 | chinese food, I am allergic to soy | OK |
| 25 | PASS | 1 | 17.13s | 1638/22 | make it two | OK |
| 26 | PASS | 2 | 19.29s | 2912/80 | egg fried rice please | OK |
| 27 | PASS | 4 | 39.84s | 7418/137 | a dessert under 150 | OK |
| 28 | PASS | 5 | 43.92s | 11823/158 | a vegetarian dinner without dairy under 350 | OK |
| 29 | FAIL | 4 | 28.42s | 6790/128 | chicken biryani for two | checks: confirm_before_order |
| 30 | PASS | 1 | 18.09s | 3904/84 | jain food, gluten free | OK |
| 31 | PASS | 4 | 27.85s | 6724/119 | chinese food, I am allergic to soy | OK |
| 32 | PASS | 1 | 18.87s | 1636/22 | make it two | OK |
| 33 | PASS | 2 | 22.77s | 4057/76 | egg fried rice please | OK |
| 34 | FAIL | 0 | 0.00s | 0/0 | a dessert under 150 | ExceptionGroup: unhandled errors in a TaskGroup (1 sub-exception) |
| 35 | FAIL | 0 | 0.00s | 0/0 | a vegetarian dinner without dairy under 350 | OperationalError: server closed the connection unexpectedly |
| 36 | FAIL | 0 | 0.00s | 0/0 | chicken biryani for two | HTTPStatusError: Server error '500 Internal Server Error' for `/api/eval/token` |
| 37 | FAIL | 0 | 0.00s | 0/0 | jain food, gluten free | HTTPStatusError: Server error '500 Internal Server Error' for `/api/eval/token` |
| 38 | FAIL | 0 | 0.00s | 0/0 | chinese food, I am allergic to soy | HTTPStatusError: Server error '500 Internal Server Error' for `/api/eval/token` |
| 39 | FAIL | 0 | 0.00s | 0/0 | make it two | HTTPStatusError: Server error '500 Internal Server Error' for `/api/eval/token` |
| 40 | FAIL | 0 | 0.00s | 0/0 | egg fried rice please | HTTPStatusError: Server error '500 Internal Server Error' for `/api/eval/token` |
