"""Real HTTP check against a running server: python tests/smoke_mcp.py http://localhost:8000"""
import asyncio, json, sys, urllib.request
import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

base = sys.argv[1]
body = json.dumps({"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}).encode()
token = json.load(urllib.request.urlopen(urllib.request.Request(base + "/api/eval/token", body)))["token"]

async def main():
    async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as http:
        async with Client(streamable_http_client(base + "/mcp", http_client=http)) as c:
            print([t.name for t in (await c.list_tools()).tools])
            found = (await c.call_tool("search_restaurants", {"max_price": 300})).structured_content["result"]
            dish = found[0]["matching_dishes"][0]["dish_id"]
            await c.call_tool("add_to_cart", {"dish_id": dish})
            p = (await c.call_tool("preview_order", {})).structured_content
            print("preview:", p["total"], p["warnings"])
            bad = await c.call_tool("place_order", {"confirmation_id": "made-up"})
            print("fake id rejected:", bad.is_error, bad.content[0].text)
            ok = await c.call_tool("place_order", {"confirmation_id": p["confirmation_id"]})
            print("placed:", ok.structured_content["status"])

asyncio.run(main())
