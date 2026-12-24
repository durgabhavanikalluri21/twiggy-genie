import hashlib, hmac, os, secrets, time
from . import db

GENDERS = {"female", "male", "other"}
DIETS = {"veg", "jain", "eggetarian", "nonveg"}
ALIASES = {"peanuts": "peanut", "tree nut": "tree_nut", "tree nuts": "tree_nut", "tree_nuts": "tree_nut",
           "eggs": "egg", "milk": "dairy", "lactose": "dairy", "wheat": "gluten", "soya": "soy", "prawn": "shellfish"}

def _sha(s): return hashlib.sha256(s.encode()).hexdigest()
def _scrypt(pw, salt): return hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1).hex()

def create_user(diet, allergens, city, budget=500, email=None, password=None, address=None,
                name=None, gender=None):
    import json
    if diet not in DIETS:
        raise ValueError(f"diet must be one of {sorted(DIETS)}")
    allergens = [ALIASES.get(a.strip().lower(), a.strip().lower()) for a in allergens]
    if gender and gender not in GENDERS:
        raise ValueError(f"gender must be one of {sorted(GENDERS)}")
    pw = None
    if password:
        salt = os.urandom(16)
        pw = salt.hex() + ":" + _scrypt(password, salt)
    with db.connect() as con:
        # the user's position is the centre of the city's restaurants
        c = con.execute("SELECT city, AVG(lat) lat, AVG(lng) lng FROM restaurants "
                        "WHERE lower(city)=lower(?)", (city,)).fetchone()
        if c["lat"] is None:
            raise ValueError("Unknown city")
        return con.execute("INSERT INTO users(email,pw,address,city,lat,lng,diet,allergens,budget,name,gender) "
                           "VALUES(?,?,?,?,?,?,?,?,?,?,?)", (email, pw, address, c["city"], c["lat"], c["lng"],
                           diet, json.dumps(allergens), budget, name, gender)).lastrowid

def issue_token(user_id, days=7):
    token = secrets.token_urlsafe(32)
    with db.connect() as con:
        con.execute("INSERT INTO tokens VALUES(?,?,?)", (_sha(token), user_id, int(time.time()) + days * 86400))
    return token

def user_for_token(token):
    with db.connect() as con:
        row = con.execute("SELECT user_id FROM tokens WHERE token_hash=? AND expires>?",
                          (_sha(token), int(time.time()))).fetchone()
    return row["user_id"] if row else None

def login(email, password):
    with db.connect() as con:
        u = con.execute("SELECT id, pw FROM users WHERE email=?", (email,)).fetchone()
    if u and u["pw"]:
        salt, h = u["pw"].split(":")
        if hmac.compare_digest(h, _scrypt(password, bytes.fromhex(salt))):
            return issue_token(u["id"])
    raise ValueError("Wrong email or password")
