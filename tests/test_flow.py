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
