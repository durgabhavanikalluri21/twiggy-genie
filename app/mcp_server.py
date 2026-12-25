import os
from pydantic import BaseModel
from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from . import auth, services
from .guardrails import Refused

BASE = os.getenv("BASE_URL", "http://localhost:8000")

class Verifier:
    async def verify_token(self, token):
        uid = auth.user_for_token(token)
        if uid is None:
            return None
        return AccessToken(token=token, client_id=str(uid), subject=str(uid), scopes=[])

class Item(BaseModel):
    dish_id: str
    name: str
    qty: int
    price: int
class Cart(BaseModel):
    restaurant: str | None
    items: list[Item]
    total: int
    eta_minutes: int | None
    warnings: list[str]
class Preview(Cart):
    confirmation_id: str
    expires_in_seconds: int
    needs_amount_confirmation: bool
class Order(BaseModel):
    order_id: str
    status: str
    total: int
    items: list[Item]
class Match(BaseModel):
    dish_id: str
    name: str
    price: int
    spice_level: int
    eta_minutes: int
    rating: float
    veg_type: str
class Restaurant(BaseModel):
    restaurant_id: str
    name: str
    cuisine: str
    rating: float
    matching_dishes: list[Match]
class Dish(BaseModel):
    dish_id: str
    name: str
    price: int
    veg_type: str
    spice_level: int
    allergens: list[str]
    eta_minutes: int
    not_allowed_reason: str | None
    matches_preference: bool
class Menu(BaseModel):
    restaurant_id: str
    name: str
    is_open: bool
    open_hours: str
    dishes: list[Dish]

mcp = MCPServer("twiggy", token_verifier=Verifier(),
                auth=AuthSettings(issuer_url=BASE, resource_server_url=BASE + "/mcp"))

def run(fn, *args):
    try:
        return fn(int(get_access_token().subject), *args)   # user comes only from the token
    except Refused as e:
        raise ToolError(str(e))

@mcp.tool()
def search_restaurants(cuisine: str | None = None, veg_only: bool = False, max_price: int | None = None,
                       min_rating: float | None = None, max_eta_minutes: int | None = None,
                       min_spice: int | None = None, hide_veg: bool = False) -> list[Restaurant]:
    """Open restaurants in the user's city with dishes safe for their diet and allergens. max_price is per dish and defaults to the user's budget.
    Set hide_veg only if the user wants non-veg and egg dishes and no vegetarian ones."""
    return run(services.search_restaurants, cuisine, veg_only, max_price, min_rating, max_eta_minutes, min_spice, 10, hide_veg)

@mcp.tool()
def get_menu(restaurant_id: str) -> Menu:
    """Full menu. Dishes with not_allowed_reason cannot be ordered by this user."""
    return run(services.get_menu, restaurant_id)

@mcp.tool()
def add_to_cart(dish_id: str, quantity: int = 1) -> Cart:
    """Set the quantity of a dish in the cart (0 removes it)."""
    return run(services.add_to_cart, dish_id, quantity)

@mcp.tool()
def view_cart() -> Cart:
    """Current cart."""
    return run(services.view_cart)

@mcp.tool()
def preview_order() -> Preview:
    """Show this to the user and wait for a yes before place_order."""
    return run(services.preview_order)

@mcp.tool()
def place_order(confirmation_id: str, confirm_high_amount: bool = False) -> Order:
    """Place the previewed order. Set confirm_high_amount only after the user approves the amount warnings."""
    return run(services.place_order, confirmation_id, confirm_high_amount)

@mcp.tool()
def track_order(order_id: str) -> Order:
    """Order status."""
    return run(services.track_order, order_id)

@mcp.tool()
def cancel_order(order_id: str) -> Order:
    """Cancel an order that is not yet being prepared."""
    return run(services.cancel_order, order_id)

security = TransportSecuritySettings(
    allowed_hosts=[BASE.split("://")[1], "localhost:*", "127.0.0.1:*"], allowed_origins=[BASE])
mcp_app = mcp.streamable_http_app(stateless_http=True, transport_security=security)
