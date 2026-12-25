# Architecture

One Python process (Starlette) serves the web page, the REST routes, the agent and the MCP server.

    Browser ──SSE──▶ /api/chat ──▶ agent.py ──▶ LLM
                                      │
    Claude / Cursor / Inspector ──▶ /mcp ◀┘      (same tools, same user token)
                                      │
                                 services.py ──▶ guardrails.py
                                      │
                                    SQLite

| File | Role |
|---|---|
| `app/services.py` | Search, menu, cart, preview, order, status |
| `app/guardrails.py` | Diet, allergen and amount rules |
| `app/mcp_server.py` | Typed MCP tools and bearer token check |
| `app/agent.py` | Tool loop and confirmation handling |
| `app/auth.py` | Sign up, login, tokens (scrypt passwords, hashed tokens) |

## Decisions

**Rules live below MCP.** Any client gets the same checks. Diet and allergens are checked when a dish is added
and again on every cart view, preview and order.

**The user comes only from the token.** No tool takes a user id, and every cart and order query filters by user.

**Confirmation.** `preview_order` stores a random id with a hash of the cart. `place_order` checks owner, expiry,
single use and that the cart is unchanged. Above Rs 2,000 or the budget it needs a second, explicit flag.

**The model cannot order.** Genie's model is not given `place_order`. Code calls it only when the user's whole
message is a clear yes to a pending preview. A bare "yes" is never sent to the model.

**Prompt injection.** Restaurant descriptions in the dataset contain injected instructions. No tool returns them,
and the order step does not depend on model output.

**Order status** is computed from the time since the order: PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY,
DELIVERED. Cancel works only in the first two.

**Replies.** The model answers with JSON: a message, dish ids and quick replies. Cards are built only from
tool results, so the page never shows a price or dish the model made up.

**Preference is not a safety rule.** Diet and allergens are enforced below MCP. Showing non-vegetarians
non-veg dishes is a web app choice (`hide_veg`, set by the agent in code), so other clients see everything allowed.

## With more time

Postgres for persistence, live order tracking pushed to the chat, preference memory, token-by-token replies.
