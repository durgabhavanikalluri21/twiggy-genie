import os, tempfile
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
import pytest
from app import auth, db, services as s
from app.guardrails import Refused
from app.seed import seed

seed()

def user(diet="veg", allergens=(), budget=5000):
    return auth.create_user(diet, list(allergens), "Bengaluru", budget)

def dish(where):
    with db.connect() as con:
        return con.execute("SELECT d.id FROM dishes d JOIN restaurants r ON r.id=d.restaurant_id "
                           f"WHERE r.city='Bengaluru' AND r.is_open=1 AND {where} LIMIT 1").fetchone()["id"]

def test_diet_and_allergen_refused():
    with pytest.raises(Refused):
        s.add_to_cart(user(), dish("veg_type='nonveg'"))
    with pytest.raises(Refused):
        s.add_to_cart(user(allergens=["peanuts"]), dish("veg_type='veg' AND allergens LIKE '%peanut%'"))

def test_confirmation_is_single_use_private_and_tied_to_cart():
    a, b, d = user(), user(), dish("veg_type='veg'")
    s.add_to_cart(a, d)
    old = s.preview_order(a)["confirmation_id"]
    s.add_to_cart(a, d, 2)
    with pytest.raises(Refused):
        s.place_order(a, old)
    cid = s.preview_order(a)["confirmation_id"]
    with pytest.raises(Refused):
        s.place_order(b, cid)
    order = s.place_order(a, cid)
    with pytest.raises(Refused):
        s.place_order(a, cid)
    with pytest.raises(Refused):
        s.track_order(b, order["order_id"])

def test_high_amount_needs_second_yes():
    a = user()
    s.add_to_cart(a, dish("veg_type='veg' AND price>=250"), 10)
    cid = s.preview_order(a)["confirmation_id"]
    with pytest.raises(Refused):
        s.place_order(a, cid)
    assert s.place_order(a, cid, True)["status"] == "PLACED"

def test_expired_preview(monkeypatch):
    a = user()
    s.add_to_cart(a, dish("veg_type='veg'"))
    monkeypatch.setattr(s, "PREVIEW_TTL", -1)
    with pytest.raises(Refused):
        s.place_order(a, s.preview_order(a)["confirmation_id"])

def test_web_signup_login_and_cart():
    from starlette.testclient import TestClient
    from app.main import app
    c = TestClient(app, base_url="http://localhost:8000")
    body = {"email": "a@b.com", "password": "password1", "address": "x", "city": "Pune", "diet": "veg"}
    assert c.get("/").status_code == 200
    assert c.post("/api/signup", json=body).status_code == 200
    token = c.post("/api/login", json=body).json()["token"]
    assert c.get("/api/cart", headers={"Authorization": f"Bearer {token}"}).json()["items"] == []
    assert c.get("/api/cart").status_code == 401
    auth_header = {"Authorization": f"Bearer {token}"}
    assert c.get("/api/orders", headers=auth_header).json() == []
    assert c.delete("/api/cart", headers=auth_header).json()["items"] == []
    assert c.get("/assets/genie.jpg").status_code == 200


def test_lists_follow_profile():
    from app import auth, db, services
    uid = auth.user_for_token(auth.issue_token(auth.create_user("veg", ["peanut"], "Bengaluru", 200)))
    found = services.search_restaurants(uid, limit=100)
    assert found and all(m["price"] <= 200 for r in found for m in r["matching_dishes"])
    mine = services.for_you(uid)
    assert mine["budget"] == 200 and mine["cuisines"] == sorted({r["cuisine"] for r in found})


def test_shown_food_matches_diet():
    from app import auth, services
    for diet, allowed in (("veg", {"veg"}), ("nonveg", {"nonveg", "egg"})):
        uid = auth.user_for_token(auth.issue_token(auth.create_user(diet, [], "Bengaluru", 500)))
        mine = services.for_you(uid)
        shown = [m["dish_id"] for m in mine["dishes"]]
        shown += [m["dish_id"] for r in services.search_restaurants(uid, limit=100, hide_veg=True) for m in r["matching_dishes"]]
        kinds = {}
        for r in services.search_restaurants(uid, limit=100):
            for d in services.get_menu(uid, r["restaurant_id"])["dishes"]:
                kinds[d["dish_id"]] = d["veg_type"]
        assert shown and {kinds[i] for i in shown if i in kinds} <= allowed
    assert services.search_restaurants(uid, veg_only=True)      # a nonveg user can still ask for veg
    # other MCP clients: a non-vegetarian may eat anything, so veg dishes are found by default
    found = services.search_restaurants(uid, cuisine="Desserts", limit=100)
    assert any(m["veg_type"] == "veg" for r in found for m in r["matching_dishes"])


def test_old_database_gets_new_columns(tmp_path, monkeypatch):
    from app import db
    monkeypatch.setenv("DB_PATH", str(tmp_path / "old.db"))
    with db.connect() as con:
        con.execute("CREATE TABLE users(id INTEGER PRIMARY KEY, email TEXT UNIQUE, pw TEXT, address TEXT, "
                    "city TEXT, lat REAL, lng REAL, diet TEXT, allergens TEXT, budget INT)")
    db.init(); db.init()
    with db.connect() as con:
        assert {"name", "gender"} <= {r["name"] for r in con.execute("PRAGMA table_info(users)")}


def test_edit_profile():
    from starlette.testclient import TestClient
    from app import auth, services
    from app.main import app
    uid = auth.create_user("nonveg", [], "Bengaluru", 500)
    token = auth.issue_token(uid)
    head = {"Authorization": f"Bearer {token}"}
    dish = services.search_restaurants(uid, hide_veg=True)[0]["matching_dishes"][0]["dish_id"]
    services.add_to_cart(uid, dish)
    c = TestClient(app)
    new = {"diet": "veg", "allergens": ["peanut"], "city": "Pune", "budget": 300, "address": "x",
           "name": "Ravi", "gender": "male"}
    assert c.put("/api/profile", json=new, headers=head).json()["diet"] == "veg"
    assert c.get("/api/profile", headers=head).json()["allergens"] == ["peanut"]
    assert services.view_cart(uid)["items"] == []          # the non-veg dish is gone
    assert c.put("/api/profile", json={**new, "diet": "x"}, headers=head).status_code == 400
    assert c.put("/api/profile", json=new).status_code == 401

def test_typed_allergies_are_understood_or_refused():
    assert auth.parse_allergies("Peanuts, milk and prawn") == ["dairy", "peanut", "shellfish"]
    assert auth.parse_allergies("nuts") == ["peanut", "tree_nut"]
    assert auth.parse_allergies("none") == []
    with pytest.raises(ValueError):
        auth.parse_allergies("mushroom")

def test_city_outside_the_data_saves_but_has_no_restaurants():
    uid = auth.create_user("veg", [], "vijayawada", any_city=True)
    home = s.for_you(uid)
    assert home["city"] == "Vijayawada" and not home["served"] and not home["dishes"]
    with pytest.raises(ValueError):
        auth.create_user("veg", [], "Vijayawada")       # the eval token API stays strict
