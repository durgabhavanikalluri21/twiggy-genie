import json, logging
from contextlib import asynccontextmanager
from pathlib import Path
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from . import agent, auth, services
from .guardrails import Refused
from .mcp_server import mcp, mcp_app
from .seed import seed

def endpoint(handler):
    async def wrapped(request: Request):
        try:
            return JSONResponse(handler(await request.json()))
        except (KeyError, TypeError, AttributeError) as e:
            return JSONResponse({"error": f"bad request: {e}"}, 400)
        except ValueError as e:
            return JSONResponse({"error": str(e)}, 400)
        except Exception as e:
            if type(e).__name__ == "IntegrityError":
                return JSONResponse({"error": "email already registered"}, 409)
            raise
    return wrapped

def eval_token(b):
    uid = auth.create_user(b["diet"], b.get("allergens", []), b["city"], b.get("budget", 500))
    return {"token": auth.issue_token(uid)}

def signup(b):
    if not b["email"] or len(b["password"]) < 8:
        raise ValueError("email and a password of 8+ characters are required")
    allergens = b.get("allergens", [])
    if isinstance(allergens, str):
        allergens = auth.parse_allergies(allergens)
    uid = auth.create_user(b["diet"], allergens, b["city"], b.get("budget", 500),
                           b["email"].lower(), b["password"], b["address"],
                           str(b.get("name") or "").strip()[:60] or None, b.get("gender"), any_city=True)
    return {"token": auth.issue_token(uid)}

def login(b):
    return {"token": auth.login(b["email"].lower(), b["password"])}

PAGE = Path(__file__).resolve().parent.parent / "web" / "index.html"

async def home(request: Request):
    return FileResponse(PAGE)

async def hero(request: Request):
    return FileResponse(PAGE.with_name("hero.jpg"))

async def cart(request: Request):
    uid = auth.user_for_token(request.headers.get("authorization", "").removeprefix("Bearer "))
    if uid is None:
        return JSONResponse({"error": "not logged in"}, 401)
    try:
        if request.method == "DELETE":
            return JSONResponse(services.clear_cart(uid))
        if request.method == "POST":        # +, - and Remove on the cart page
            try:
                b = await request.json()
                dish_id, quantity = str(b["dish_id"]), int(b["quantity"])
            except (ValueError, KeyError, TypeError):
                return JSONResponse({"error": "send dish_id and quantity"}, 400)
            return JSONResponse(services.add_to_cart(uid, dish_id, quantity))    # same rules as Genie
        return JSONResponse(services.view_cart(uid))
    except Refused as e:
        return JSONResponse({"error": str(e)}, 409)

async def orders(request: Request):
    uid = auth.user_for_token(request.headers.get("authorization", "").removeprefix("Bearer "))
    if uid is None:
        return JSONResponse({"error": "not logged in"}, 401)
    return JSONResponse(services.list_orders(uid))

async def for_you(request: Request):
    uid = auth.user_for_token(request.headers.get("authorization", "").removeprefix("Bearer "))
    if uid is None:
        return JSONResponse({"error": "not logged in"}, 401)
    return JSONResponse(services.for_you(uid))

async def profile(request: Request):
    token = request.headers.get("authorization", "").removeprefix("Bearer ")
    uid = auth.user_for_token(token)
    if uid is None:
        return JSONResponse({"error": "not logged in"}, 401)
    if request.method == "PUT":
        try:
            b = await request.json()
            allergens = b.get("allergens", [])
            allergens = auth.parse_allergies(allergens) if isinstance(allergens, str) else list(allergens)
            auth.update_profile(uid, b["diet"], allergens, b["city"], int(b.get("budget") or 500),
                                b["address"], str(b.get("name") or "").strip()[:60] or None, b.get("gender"))
        except ValueError as e:
            return JSONResponse({"error": str(e)}, 400)
        except (KeyError, TypeError, AttributeError) as e:
            return JSONResponse({"error": f"invalid profile: {e}"}, 400)
        agent.SESSIONS.pop(token, None)     # Genie forgets the chat made under the old profile
    return JSONResponse(auth.get_profile(uid))

async def chat(request: Request):
    token = request.headers.get("authorization", "").removeprefix("Bearer ")
    if auth.user_for_token(token) is None:
        return JSONResponse({"error": "not logged in"}, 401)
    try:
        message = str((await request.json())["message"])[:2000]
    except (ValueError, KeyError, TypeError):
        return JSONResponse({"error": "send {\"message\": \"...\"}"}, 400)

    async def stream():
        try:
            async for event in agent.turn(token, message):
                yield f"data: {json.dumps(event)}\n\n"
        except Exception:
            logging.exception("chat failed")
            yield f'data: {json.dumps({"type": "error", "text": "Genie had a problem. Please try again."})}\n\n'
    return StreamingResponse(stream(), media_type="text/event-stream")

@asynccontextmanager
async def lifespan(app):
    seed()
    async with mcp.session_manager.run():
        yield

app = Starlette(lifespan=lifespan, routes=[
    Route("/api/eval/token", endpoint(eval_token), methods=["POST"]),
    Route("/api/signup", endpoint(signup), methods=["POST"]),
    Route("/", home),
    Route("/hero.jpg", hero),
    Route("/api/cart", cart, methods=["GET", "POST", "DELETE"]),
    Route("/api/orders", orders),
    Route("/api/profile", profile, methods=["GET", "PUT"]),
    Route("/api/foryou", for_you),
    Mount("/assets", StaticFiles(directory=PAGE.parent / "assets")),
    Route("/api/chat", chat, methods=["POST"]),
    Route("/api/login", endpoint(login), methods=["POST"]),
    Mount("/", mcp_app),          # serves /mcp
])
