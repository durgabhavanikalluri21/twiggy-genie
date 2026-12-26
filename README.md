# Twiggy Genie

Order food from any MCP client, or from Genie, the built-in web agent.

- **Web app:** https://twiggy-genie-jm32.onrender.com
- **MCP endpoint:** https://twiggy-genie-jm32.onrender.com/mcp (Streamable HTTP, bearer token per user)

The free host sleeps when idle, so the first request can take about a minute.

## Chat and registration

Sign-up collects name, gender, address, diet, allergens and budget; the avatar is drawn from gender.
The model answers with JSON (message, dish ids, quick replies). The server builds food cards only from
tool results, and the page shows them with an order card and tap buttons.

## Profile personalisation

Dashboard and agent follow the profile. Vegetarian, Jain and Eggetarian are enforced safety rules.
Non-Vegetarian is a display preference in the web app only: the dashboard and Genie show non-veg and
egg dishes, and vegetarian dishes when asked for ("veg biryani"). Other MCP clients get every dish
the user may eat. The dataset has no non-veg desserts.

## Get a test token

    curl -X POST https://twiggy-genie-jm32.onrender.com/api/eval/token \
      -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'

Response: `{"token": "..."}`. Diet is `veg`, `jain`, `eggetarian` or `nonveg`.

PowerShell:

    Invoke-RestMethod -Method Post -Uri https://twiggy-genie-jm32.onrender.com/api/eval/token -Body '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'

## Connect an MCP client

MCP Inspector: run `npx @modelcontextprotocol/inspector`, choose **Streamable HTTP**, enter the MCP endpoint
and add the header `Authorization: Bearer <token>`.

Tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`,
`track_order`, `cancel_order`.

`place_order` needs the `confirmation_id` from `preview_order` (single use, 5 minutes, same user, unchanged cart).
If the total is above Rs 2,000 or the user's budget, it also needs `confirm_high_amount: true`.

## Voice ordering (bonus)

In Chrome or Edge, press the mic button and speak (Indian English), for example "something spicy under 300".
Genie reads its reply aloud. Say "yes" to confirm a previewed order. It uses the browser's speech features,
so the button is hidden in browsers without speech recognition.

## Run locally

    pip install -r requirements.txt
    export LLM_API_KEY=...        # PowerShell: $env:LLM_API_KEY="..."
    python -m uvicorn app.main:app --port 8000

The database is seeded from `data/` on start.

| Variable | Meaning |
|---|---|
| `LLM_API_KEY` | Key for the Genie agent (not needed for the MCP server) |
| `LLM_MODEL` | Default `gemini-3.8-flash`; the deployment and evals use `gemini-3.5-flash-lite` |
| `LLM_BASE_URL` | Any OpenAI-compatible endpoint |
| `BASE_URL` | Public URL of the deployment, without a trailing slash |

## Tests and evals

    python -m pytest
    python evals/run.py          # server must be running

The unit tests use a scripted stand-in for the model. The evals call the real model.

### Eval results (40 sample intents, gemini-3.5-flash-lite)

| Metric | Value |
|---|---|
| Task success | 38/40 (95%) |
| Constraint violations | 0 |
| Average tool calls | 2.2 |
| Average latency | 6.0 s |
| Total cost at paid-tier price | $0.10 |

Run against the live deployment on 26 Dec 2026. The two failures:

- Intent 4 ("something nice"): Genie showed vegetarian suggestions instead of asking one clarifying question.
- Intent 5 ("10 paneer biryanis", Pune): no open restaurant in Pune serves paneer biryani, so Genie offered
  an alternative and the above-Rs-2,000 confirmation was never reached. A unit test covers that rule.

How success is judged: the script checks the cart and tool calls (diet, allergen, total, no order without
a yes, food was looked up, a question where one is expected). It does not grade how good a suggestion is
or check the wording of suggestions for allergens.

## Known limitations

- SQLite on a free host: accounts, carts and orders are lost on restart. Chat history is held in memory.
- ETA uses straight-line distance at 20 km/h, from the centre of the user's city (the address is not geocoded).
- `is_open` is enforced; `open_hours` is shown but not enforced.
- Allergies typed in chat but missing from the profile are handled only by the model, not by the code guardrails.
