"""Chat with Genie in the terminal: python chat.py  (the server must be running)"""
import json, sys, urllib.request

base = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"

def post(path, body, token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return urllib.request.urlopen(urllib.request.Request(base + path, json.dumps(body).encode(), headers))

token = json.load(post("/api/eval/token", {"diet": "veg", "allergens": ["peanut"],
                                           "city": "Bengaluru", "budget": 500}))["token"]
print("Genie ready (vegetarian, no peanuts, Bengaluru). Ctrl+C to quit.")
while True:
    for line in post("/api/chat", {"message": input("\nYou: ")}, token):
        if line.startswith(b"data: "):
            e = json.loads(line[6:])
            if e["type"] == "tool":
                print(f"  [tool] {e['name']} {e['args']}")
            elif e["type"] in ("reply", "error"):
                print("Genie:", e["text"])
