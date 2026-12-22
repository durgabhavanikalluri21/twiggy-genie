# Twiggy Genie (backend + MCP)

    pip install -r requirements.txt
    uvicorn app.main:app --port 8000      # seeds the database on start

Test token:

    curl -X POST localhost:8000/api/eval/token -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'

Use it as `Authorization: Bearer <token>` on `/mcp`. When deployed, set `BASE_URL=https://your-host`.

Tests: `python -m pytest`, then with the server running `python tests/smoke_mcp.py http://localhost:8000`.

## Genie agent

Set `LLM_API_KEY` (Gemini by default). Optional: `LLM_MODEL`, `LLM_BASE_URL` for another OpenAI-compatible provider.
`POST /api/chat` with a bearer token and `{"message": "..."}` streams events. Terminal chat: `python chat.py`.

The model cannot call `place_order`; the server places the order only after the user replies yes.
