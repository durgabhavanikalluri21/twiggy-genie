from contextlib import asynccontextmanager
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from . import auth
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
    uid = auth.create_user(b["diet"], b.get("allergens", []), b["city"], b.get("budget", 500),
                           b["email"].lower(), b["password"], b["address"])
    return {"token": auth.issue_token(uid)}

def login(b):
    return {"token": auth.login(b["email"].lower(), b["password"])}

@asynccontextmanager
async def lifespan(app):
    seed()
    async with mcp.session_manager.run():
        yield

app = Starlette(lifespan=lifespan, routes=[
    Route("/api/eval/token", endpoint(eval_token), methods=["POST"]),
    Route("/api/signup", endpoint(signup), methods=["POST"]),
    Route("/api/login", endpoint(login), methods=["POST"]),
    Mount("/", mcp_app),          # serves /mcp
])
