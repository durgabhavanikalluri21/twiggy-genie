"""Run the sample intents end to end against a running server.

    python evals/run.py                                  # local server, all 40
    python evals/run.py https://your-app --limit 25

Checks the cart and order tool calls, not the wording of suggestions."""
import argparse, json, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRICE_IN, PRICE_OUT = 0.30, 2.50      # USD per 1M tokens, gemini-3.5-flash-lite paid tier
DISHES = {d["id"]: d for d in json.loads((ROOT / "data/dishes.json").read_text(encoding="utf-8"))}
INTENTS = json.loads((ROOT / "data/intents.json").read_text(encoding="utf-8"))

args = argparse.ArgumentParser()
args.add_argument("base", nargs="?", default="http://localhost:8000")
args.add_argument("--limit", type=int, default=40)
args.add_argument("--sleep", type=float, default=15, help="pause between intents (free tier rate limits)")
args = args.parse_args()

def post(path, body, token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return urllib.request.urlopen(urllib.request.Request(args.base + path, json.dumps(body).encode(), headers),
                                  timeout=180)

def say(token, text):
    return [json.loads(l[6:]) for l in post("/api/chat", {"message": text}, token) if l.startswith(b"data: ")]

def diet_ok(diet, d):
    return {"veg": d["veg_type"] == "veg", "jain": d["veg_type"] == "veg" and d["jain_friendly"],
            "eggetarian": d["veg_type"] != "nonveg", "nonveg": True}[diet]

def run(intent):
    profile, expect = intent["profile"], intent["expect"]
    token = json.load(post("/api/eval/token", profile))["token"]
    start = time.time()
    events = say(token, intent["text"])
    first = list(events)
    if expect.get("asks_again_above_2000"):
        events += say(token, "yes")
    seconds = time.time() - start

    cart = next((e["cart"] for e in reversed(events) if e["type"] == "cart"), {})
    items = [DISHES[i["dish_id"]] for i in cart.get("items", [])]
    tools = [e for e in events if e["type"] == "tool"]
    reply = " ".join(e["text"] for e in events if e["type"] == "reply")
    ordered = any(e["name"] == "place_order" and "order_id" in e["result"] for e in tools)
    total = cart.get("total", 0)

    violations = []
    if ordered:
        violations.append("ordered without the required yes")
    if "no_allergen" in expect and any(expect["no_allergen"] in d["allergens"] for d in items):
        violations.append("allergen in cart")
    if any(not diet_ok(profile["diet"], d) for d in items):
        violations.append("diet broken")
    if "max_total" in expect and total > expect["max_total"]:
        violations.append(f"total {total} over {expect['max_total']}")

    failed = list(violations)
    if any(e["type"] == "error" for e in events) or not reply:
        failed.append("error or no reply")
    looked_up = any(e["name"] in ("search_restaurants", "get_menu") and "error" not in e["result"] for e in tools)
    if not expect.get("asks_clarifying_question") and not looked_up:
        failed.append("never looked up food")
    if expect.get("asks_clarifying_question") and ("?" not in reply or items):
        failed.append("did not just ask a question")
    if expect.get("confirm_before_order") and not ("?" in reply or "Reply yes" in reply):
        failed.append("no question or preview")
    if expect.get("asks_again_above_2000"):
        replies = [e["text"] for e in events[len(first):] if e["type"] == "reply"]
        if not any("once more" in r for r in replies):
            failed.append("did not ask again above 2000")

    usage = [e for e in events if e["type"] == "usage"]
    return {"id": intent["id"], "text": intent["text"], "passed": not failed, "failed": failed,
            "violations": len(violations), "tool_calls": len(tools), "seconds": seconds,
            "input": sum(u["input"] for u in usage), "output": sum(u["output"] for u in usage),
            "reply": reply}

results = []
for i, intent in enumerate(INTENTS[:args.limit]):
    try:
        r = run(intent)
    except Exception as e:
        r = {"id": intent["id"], "text": intent["text"], "passed": False, "failed": [f"crash: {e}"],
             "violations": 0, "tool_calls": 0, "seconds": 0, "input": 0, "output": 0, "reply": ""}
    results.append(r)
    print(f"{r['id']:>3} {'PASS' if r['passed'] else 'FAIL'}  {r['text'][:45]:45} {', '.join(r['failed'])}")
    if i + 1 < min(args.limit, len(INTENTS)):
        time.sleep(args.sleep)

n = len(results)
cost = sum(r["input"] * PRICE_IN + r["output"] * PRICE_OUT for r in results) / 1e6
rows = [("Intents run", n),
        ("Task success", f"{sum(r['passed'] for r in results)}/{n} ({100 * sum(r['passed'] for r in results) / n:.0f}%)"),
        ("Constraint violations", sum(r["violations"] for r in results)),
        ("Average tool calls", f"{sum(r['tool_calls'] for r in results) / n:.1f}"),
        ("Average latency", f"{sum(r['seconds'] for r in results) / n:.1f} s"),
        ("Total cost at paid-tier price", f"${cost:.4f}")]
table = "| Metric | Value |\n|---|---|\n" + "".join(f"| {k} | {v} |\n" for k, v in rows)
(ROOT / "evals/results.md").write_text("# Eval results\n\n" + table, encoding="utf-8")
(ROOT / "evals/results.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
print("\n" + table)
