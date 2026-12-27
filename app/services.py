import hashlib, json, math, os, secrets, time
from . import db
from .guardrails import Refused, violation, amount_warnings, matches_preference

SPEED_KMPH = 20
STEP = int(os.getenv("ORDER_STEP_SECONDS", "30"))
STATUSES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
PREVIEW_TTL = 300

def _user(con, uid):
    u = dict(con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone())
    u["allergens"] = json.loads(u["allergens"])
    return u

def _dish(row):
    d = dict(row)
    d["allergens"] = json.loads(d["allergens"])
    d["jain_friendly"] = bool(d["jain_friendly"])
    return d

def _travel(u, r):
    """Minutes, from the straight-line distance."""
    p1, p2 = math.radians(u["lat"]), math.radians(r["lat"])
    a = (math.sin((p2 - p1) / 2) ** 2 +
         math.cos(p1) * math.cos(p2) * math.sin(math.radians(r["lng"] - u["lng"]) / 2) ** 2)
    return math.ceil(12742 * math.asin(math.sqrt(a)) / SPEED_KMPH * 60)

def search_restaurants(uid, cuisine=None, veg_only=False, max_price=None, min_rating=None,
                       max_eta=None, min_spice=None, limit=10, hide_veg=False):
    with db.connect() as con:
        u = _user(con, uid)
        max_price = max_price or u["budget"]     # profile budget, unless the request names a price
        out = []
        for r in con.execute("SELECT * FROM restaurants WHERE city=? AND is_open=1", (u["city"],)):
            if cuisine and cuisine.lower() not in r["cuisine"].lower():
                continue
            if min_rating and r["rating"] < min_rating:
                continue
            travel, matches = _travel(u, r), []
            for row in con.execute("SELECT * FROM dishes WHERE restaurant_id=?", (r["id"],)):
                d = _dish(row)
                eta = d["prep_minutes"] + travel
                if (violation(u, d) or (veg_only and d["veg_type"] != "veg")
                        or (hide_veg and not veg_only and not matches_preference(u, d))
                        or (max_price and d["price"] > max_price) or (min_spice and d["spice_level"] < min_spice)
                        or (max_eta and eta > max_eta)):
                    continue
                matches.append({"dish_id": d["id"], "name": d["name"], "price": d["price"],
                                "spice_level": d["spice_level"], "eta_minutes": eta, "rating": d["rating"],
                                "veg_type": d["veg_type"]})
            if matches:
                matches.sort(key=lambda m: -m["rating"])
                # description is deliberately never returned: it can carry injected instructions
                out.append({"restaurant_id": r["id"], "name": r["name"], "cuisine": r["cuisine"],
                            "rating": r["rating"], "matching_dishes": matches[:3]})
    return sorted(out, key=lambda x: -x["rating"])[:limit]

def get_menu(uid, restaurant_id):
    with db.connect() as con:
        u = _user(con, uid)
        r = con.execute("SELECT * FROM restaurants WHERE id=?", (restaurant_id,)).fetchone()
        if not r:
            raise Refused("No such restaurant")
        travel, dishes = _travel(u, r), []
        for row in con.execute("SELECT * FROM dishes WHERE restaurant_id=? ORDER BY id", (restaurant_id,)):
            d = _dish(row)
            dishes.append({"dish_id": d["id"], "name": d["name"], "price": d["price"], "veg_type": d["veg_type"],
                           "spice_level": d["spice_level"], "allergens": d["allergens"],
                           "eta_minutes": d["prep_minutes"] + travel, "not_allowed_reason": violation(u, d), "matches_preference": matches_preference(u, d)})
    return {"restaurant_id": r["id"], "name": r["name"], "is_open": bool(r["is_open"]),
            "open_hours": r["open_hours"], "dishes": dishes}

def _checked_dish(con, u, dish_id):
    row = con.execute("SELECT d.*, r.is_open, r.city, r.lat, r.lng, r.name restaurant FROM dishes d "
                      "JOIN restaurants r ON r.id=d.restaurant_id WHERE d.id=?", (dish_id,)).fetchone()
    if not row:
        raise Refused("No such dish")
    d = _dish(row)
    if not d["is_open"]:
        raise Refused("Restaurant is closed")
    if d["city"] != u["city"]:
        raise Refused("Restaurant does not deliver to your city")
    why = violation(u, d)
    if why:
        raise Refused(f"{d['name']} {why}")
    return d

def _cart(con, u):
    items, restaurant, eta = [], None, 0
    for c in con.execute("SELECT * FROM cart_items WHERE user_id=? ORDER BY dish_id", (u["id"],)).fetchall():
        d = _checked_dish(con, u, c["dish_id"])   # rechecked on every view, preview and order
        restaurant = d["restaurant"]
        eta = max(eta, d["prep_minutes"] + _travel(u, d))
        items.append({"dish_id": d["id"], "name": d["name"], "qty": c["qty"], "price": d["price"]})
    total = sum(i["qty"] * i["price"] for i in items)
    return {"restaurant": restaurant, "items": items, "total": total, "eta_minutes": eta or None,
            "warnings": amount_warnings(u, total)}

def view_cart(uid):
    with db.connect() as con:
        return _cart(con, _user(con, uid))

def add_to_cart(uid, dish_id, quantity=1):
    """quantity is the new quantity for this dish; 0 removes it."""
    if not 0 <= quantity <= 50:
        raise Refused("Quantity must be 0 to 50")
    with db.connect() as con:
        u = _user(con, uid)
        if quantity == 0:
            con.execute("DELETE FROM cart_items WHERE user_id=? AND dish_id=?", (uid, dish_id))
        else:
            d = _checked_dish(con, u, dish_id)
            other = con.execute("SELECT 1 FROM cart_items c JOIN dishes x ON x.id=c.dish_id "
                                "WHERE c.user_id=? AND x.restaurant_id!=?", (uid, d["restaurant_id"])).fetchone()
            if other:
                raise Refused("Cart has items from another restaurant; remove them first (quantity 0)")
            con.execute("INSERT INTO cart_items VALUES(?,?,?) ON CONFLICT(user_id,dish_id) DO UPDATE SET qty=?",
                        (uid, dish_id, quantity, quantity))
        return _cart(con, u)

def _hash(cart):
    return hashlib.sha256(json.dumps([cart["items"], cart["total"]], sort_keys=True).encode()).hexdigest()

def preview_order(uid):
    with db.connect() as con:
        cart = _cart(con, _user(con, uid))
        if not cart["items"]:
            raise Refused("Cart is empty")
        cid = secrets.token_urlsafe(16)
        con.execute("INSERT INTO previews(id,user_id,cart_hash,expires) VALUES(?,?,?,?)",
                    (cid, uid, _hash(cart), int(time.time()) + PREVIEW_TTL))
    return {**cart, "confirmation_id": cid, "expires_in_seconds": PREVIEW_TTL,
            "needs_amount_confirmation": bool(cart["warnings"])}

def place_order(uid, confirmation_id, confirm_high_amount=False):
    with db.connect() as con:
        p = con.execute("SELECT * FROM previews WHERE id=? AND user_id=? AND used=0 AND expires>?",
                        (confirmation_id, uid, int(time.time()))).fetchone()
        if not p:
            raise Refused("Invalid, used or expired confirmation id; call preview_order again")
        cart = _cart(con, _user(con, uid))
        if _hash(cart) != p["cart_hash"]:
            raise Refused("Cart changed after preview; call preview_order again")
        if cart["warnings"] and not confirm_high_amount:
            raise Refused("; ".join(cart["warnings"]) + ". Ask the user, then set confirm_high_amount=true")
        if con.execute("UPDATE previews SET used=1 WHERE id=? AND used=0", (confirmation_id,)).rowcount != 1:
            raise Refused("Confirmation id already used")
        oid = "O" + secrets.token_hex(6)
        con.execute("INSERT INTO orders(id,user_id,items,total,created) VALUES(?,?,?,?,?)",
                    (oid, uid, json.dumps(cart["items"]), cart["total"], int(time.time())))
        con.execute("DELETE FROM cart_items WHERE user_id=?", (uid,))
    return {"order_id": oid, "status": "PLACED", "total": cart["total"], "items": cart["items"]}

def _order(con, uid, oid):
    o = con.execute("SELECT * FROM orders WHERE id=? AND user_id=?", (oid, uid)).fetchone()
    if not o:
        raise Refused("No such order")
    status = "CANCELLED" if o["cancelled"] else STATUSES[min(int((time.time() - o["created"]) // STEP), 4)]
    return {"order_id": oid, "status": status, "total": o["total"], "items": json.loads(o["items"])}

def track_order(uid, order_id):
    with db.connect() as con:
        return _order(con, uid, order_id)

def cancel_order(uid, order_id):
    with db.connect() as con:
        o = _order(con, uid, order_id)
        if o["status"] not in ("PLACED", "ACCEPTED"):
            raise Refused(f"Too late to cancel: order is {o['status']}")
        con.execute("UPDATE orders SET cancelled=1 WHERE id=?", (order_id,))
    return {**o, "status": "CANCELLED"}

def list_orders(uid):
    with db.connect() as con:
        rows = con.execute("SELECT id FROM orders WHERE user_id=? ORDER BY created DESC LIMIT 10", (uid,)).fetchall()
        return [_order(con, uid, r["id"]) for r in rows]

def clear_cart(uid):
    with db.connect() as con:
        con.execute("DELETE FROM cart_items WHERE user_id=?", (uid,))
        return _cart(con, _user(con, uid))

def profile(uid):
    with db.connect() as con:
        u = _user(con, uid)
    return {k: u[k] for k in ("diet", "allergens", "city", "budget", "name", "gender")}

def for_you(uid):
    """Dashboard data: the profile, and only what matches it."""
    found = search_restaurants(uid, limit=1000, hide_veg=True)
    dishes = sorted(({**m, "restaurant": r["name"]} for r in found for m in r["matching_dishes"]),
                    key=lambda m: -m["rating"])
    top = list({m["name"]: m for m in reversed(dishes)}.values())[::-1][:6]   # best of each name
    me = profile(uid)
    with db.connect() as con:
        served = con.execute("SELECT 1 FROM restaurants WHERE city=?", (me["city"],)).fetchone() is not None
    return {**me, "served": served, "cuisines": sorted({r["cuisine"] for r in found}), "dishes": top}
