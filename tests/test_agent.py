"""Runs the real server and MCP tools with a scripted stand-in for the LLM (no API key needed)."""
import asyncio, json, os, socket, tempfile, threading, time
os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "t.db"))
import httpx2
import uvicorn
from app import agent, auth, db, services
from app.seed import seed
from app.main import app
seed()

def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]

async def fake_llm(messages, tools):
    assert "place_order" not in [t["function"]["name"] for t in tools]
    last = messages[-1]
    def call(name, **args):
        return {"role": "assistant", "content": None, "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}
    if last["role"] == "user":
        return call("search_restaurants", max_price=300)
    data = json.loads(last["content"])
    if isinstance(data, list):
        return call("add_to_cart", dish_id=data[0]["matching_dishes"][0]["dish_id"], quantity=10)
    return {"role": "assistant", "content": "Added."}

async def failing_llm(messages, tools):
    """Changes the cart, then fails like a rate limit."""
    if messages[-1]["role"] == "user":
        with db.connect() as con:
            dish = con.execute("SELECT d.id FROM dishes d JOIN restaurants r ON r.id=d.restaurant_id "
                               "WHERE r.city='Bengaluru' AND r.is_open=1 AND veg_type='veg' "
                               "AND allergens='[]' AND price<250 LIMIT 1").fetchone()["id"]
        return {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "type": "function",
                "function": {"name": "add_to_cart", "arguments": json.dumps({"dish_id": dish, "quantity": 2})}}]}
    raise httpx2.HTTPError("429")

async def say(token, text):
    return [e async for e in agent.turn(token, text)]

def placed(events):
    return any(e.get("name") == "place_order" and "order_id" in e["result"] for e in events)

def test_order_needs_yes_and_second_yes_for_high_amount(monkeypatch):
    port = free_port()
    monkeypatch.setenv("PORT", str(port))
    monkeypatch.setattr(agent, "llm", fake_llm)
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    try:
        token = auth.issue_token(auth.create_user("veg", ["peanut"], "Bengaluru", 500))

        async def run():
            first = await say(token, "something spicy")
            assert not placed(first) and first[-1]["cart"]["total"] > 500
            assert not placed(await say(token, "yes"))      # over budget: asks again
            assert placed(await say(token, "yes"))
            assert not placed([e for e in await say(token, "hello") if e["type"] == "tool"])
        asyncio.run(run())

        monkeypatch.setattr(agent, "llm", failing_llm)
        other = auth.issue_token(auth.create_user("veg", [], "Bengaluru", 500))

        async def failure():
            empty = await say(other, "yes")
            assert not placed(empty) and "Nothing has been ordered" in empty[0]["text"]
            events = await say(other, "make it two")
            assert any(e.get("name") == "preview_order" for e in events)
            assert placed(await say(other, "yes"))
        asyncio.run(failure())

        async def no_llm(messages, tools):
            raise AssertionError("the model must not be needed")
        monkeypatch.setattr(agent, "llm", no_llm)
        uid = auth.create_user("veg", [], "Bengaluru", 5000)
        dish = services.for_you(uid)["dishes"][0]
        third = auth.issue_token(uid)

        async def place_button():
            assert "can't place" in (await say(third, "Place my order"))[0]["text"]     # empty cart
            services.add_to_cart(uid, dish["dish_id"])
            events = await say(third, "Place my order")
            assert not placed(events) and any(e.get("preview") for e in events)
            assert placed(await say(third, "yes"))
        asyncio.run(place_button())
    finally:
        server.should_exit = True
        thread.join(5)


def test_asks_veg_words():
    assert agent.ASKS_VEG.search("veg biryani please") and agent.ASKS_VEG.search("Vegetarian food")
    assert not agent.ASKS_VEG.search("non veg biryani") and not agent.ASKS_VEG.search("non-vegetarian")

def test_structured_reply_only_shows_real_dishes():
    seen = {}
    agent._collect("search_restaurants", [{"name": "R", "matching_dishes": [
        {"dish_id": "D1", "name": "Dosa", "price": 90, "eta_minutes": 30, "veg_type": "veg", "rating": 4}]}], seen)
    text, cards, quick = agent._structured('```json\n{"message":"Hi","dish_ids":["D1","FAKE"],"quick_replies":["yes","More"]}\n```', seen)
    assert text == "Hi" and [c["dish_id"] for c in cards] == ["D1"] and quick == ["More"]
    assert agent._structured("plain words", seen) == ("plain words", None, [])
