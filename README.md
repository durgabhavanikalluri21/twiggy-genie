# Twiggy Genie (backend + MCP)

    pip install -r requirements.txt
    uvicorn app.main:app --port 8000      # seeds the database on start

Test token:

    curl -X POST localhost:8000/api/eval/token -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'

Use it as `Authorization: Bearer <token>` on `/mcp`. When deployed, set `BASE_URL=https://your-host`.

Tests: `python -m pytest`, then with the server running `python tests/smoke_mcp.py http://localhost:8000`.
