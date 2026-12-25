import asyncio
import os
from urllib.parse import urlsplit

from dotenv import load_dotenv
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings

from app.auth import service
from commerce import cart, catalog, context, orders
from commerce.errors import CommerceError
from commerce.models import CartOut, ContextOut, MenuOut, OrderOut, PreviewOut, SearchOut
from db.connection import PROJECT_ROOT

load_dotenv(PROJECT_ROOT / ".env")
BASE = os.getenv("PUBLIC_API_URL", "http://localhost:8000").rstrip("/")
HOST = urlsplit(BASE).netloc


class DbTokenVerifier(TokenVerifier):
    async def verify_token(self, token: str):
        user_id = await asyncio.to_thread(service.user_id_for_token, token)
        return AccessToken(token=token, client_id=user_id, scopes=[]) if user_id else None


mcp = FastMCP(
    "twiggy",
    stateless_http=True,
    json_response=True,
    token_verifier=DbTokenVerifier(),
    auth=AuthSettings(issuer_url=BASE, resource_server_url=BASE + "/mcp"),
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[HOST, "localhost:8000", "127.0.0.1:8000"],
        allowed_origins=[BASE, "http://localhost:8000", "http://localhost:6274"],
    ),
)


async def run(fn, *args):
    user_id = get_access_token().client_id
    try:
        return await asyncio.to_thread(fn, user_id, *args)
    except CommerceError as exc:
        raise ToolError(f"{exc.code}: {exc.message}") from None
    except Exception:
        raise ToolError("INTERNAL: Something went wrong.") from None


@mcp.tool()
async def search_restaurants(
    query: str | None = None,
    cuisine: str | None = None,
    diet: str | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    exclude_allergens: list[str] | None = None,
) -> SearchOut:
    """Find open restaurants in the user's city with dishes safe for the user. Spice is 0-5."""
    return await run(
        catalog.search,
        query,
        cuisine,
        diet,
        max_price,
        min_rating,
        max_eta,
        min_spice,
        max_spice,
        exclude_allergens,
    )


@mcp.tool()
async def get_menu(restaurant_id: str) -> MenuOut:
    """Menu of one restaurant; blocked dishes are marked."""
    return await run(catalog.menu, restaurant_id)


@mcp.tool()
async def add_to_cart(
    dish_id: str,
    quantity: int,
    diet: str | None = None,
    exclude_allergens: list[str] | None = None,
    budget: int | None = None,
    replace_cart: bool = False,
) -> CartOut:
    """Set the quantity of a dish (0 removes). Pass any diet, allergy or budget the user mentioned."""
    return await run(
        cart.add_to_cart,
        dish_id,
        quantity,
        diet,
        exclude_allergens,
        budget,
        replace_cart,
    )


@mcp.tool()
async def view_cart() -> CartOut:
    """Show the cart."""
    return await run(cart.view_cart)


@mcp.tool()
async def preview_order() -> PreviewOut:
    """Required before placing. Show the result to the user and ask them to confirm."""
    return await run(orders.preview_order)


@mcp.tool()
async def place_order(
    confirmation_id: str, confirm_high_value: bool = False
) -> OrderOut:
    """Place a previewed order, only after the user agrees. Set confirm_high_value only after a second agreement for totals above 2000."""
    return await run(orders.place_order, confirmation_id, confirm_high_value)


@mcp.tool()
async def track_order(order_id: str) -> OrderOut:
    """Order status."""
    return await run(orders.track_order, order_id)


@mcp.tool()
async def get_vibe_context() -> ContextOut:
    """Get current local time of day and live weather in the user's city. Call ONLY for open-ended mood/vibe/weather queries (e.g. 'something nice', 'kuch acha khana hai', 'mausam ke hisab se'). Do NOT call for specific dish requests."""
    return await run(context.get_vibe_context)


@mcp.tool()
async def cancel_order(order_id: str) -> OrderOut:
    """Cancel an order that is not yet being prepared."""
    return await run(orders.cancel_order, order_id)
