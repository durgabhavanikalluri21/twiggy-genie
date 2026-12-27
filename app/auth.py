import hashlib, hmac, json, os, re, secrets, time
from . import db

GENDERS = {"female", "male", "other"}
DIETS = {"veg", "jain", "eggetarian", "nonveg"}
ALIASES = {"peanuts": "peanut", "tree nut": "tree_nut", "tree nuts": "tree_nut", "tree_nuts": "tree_nut",
           "eggs": "egg", "milk": "dairy", "lactose": "dairy", "wheat": "gluten", "soya": "soy", "prawn": "shellfish"}

# words people type, mapped to the allergens the dish data records
ALLERGY_WORDS = {
    "peanut": "peanut", "groundnut": "peanut", "ground nut": "peanut",
    "tree nut": "tree_nut", "treenut": "tree_nut", "cashew": "tree_nut", "almond": "tree_nut",
    "walnut": "tree_nut", "pistachio": "tree_nut", "hazelnut": "tree_nut",
    "dairy": "dairy", "milk": "dairy", "lactose": "dairy", "paneer": "dairy", "curd": "dairy",
    "cheese": "dairy", "butter": "dairy", "ghee": "dairy",
    "gluten": "gluten", "wheat": "gluten", "maida": "gluten",
    "soy": "soy", "soya": "soy", "egg": "egg",
    "shellfish": "shellfish", "shell fish": "shellfish", "prawn": "shellfish", "shrimp": "shellfish",
    "crab": "shellfish", "lobster": "shellfish",
}
CAN_CHECK = "peanut, tree nut, dairy, gluten, soy, egg, shellfish"
CITY_NAMES = {"bangalore": "Bengaluru", "bombay": "Mumbai", "new delhi": "Delhi", "madras": "Chennai",
              "poona": "Pune"}

def parse_allergies(text):
    """Typed text -> allergen codes. A word we cannot check is refused, never silently dropped."""
    found, unknown = set(), []
    for part in re.split(r"[,;.\n/&+]|\band\b", text.lower().replace("_", " ")):
        word = " ".join(re.sub(r"\b(i am|i'm|im|i have|allergic|allergy|allergies|to)\b", " ", part).split())
        if word in ("", "no", "none", "nil", "nothing", "na"):
            continue
        if word in ("nut", "nuts"):
            found |= {"peanut", "tree_nut"}
            continue
        code = ALLERGY_WORDS.get(word) or ALLERGY_WORDS.get(word.removesuffix("s"))
        if code:
            found.add(code)
        else:
            unknown.append(word)
    if unknown:
        raise ValueError(f"We can't check for '{', '.join(unknown)}', so we can't protect you from it. "
                         f"We can check: {CAN_CHECK}. Separate them with commas.")
    return sorted(found)

def _sha(s): return hashlib.sha256(s.encode()).hexdigest()
def _scrypt(pw, salt): return hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1).hex()

def _profile_values(con, diet, allergens, city, gender, any_city=False):
    """Check and normalise what sign-up and edit profile send."""
    if diet not in DIETS:
        raise ValueError(f"diet must be one of {sorted(DIETS)}")
    allergens = [ALIASES.get(a.strip().lower(), a.strip().lower()) for a in allergens]
    if gender and gender not in GENDERS:
        raise ValueError(f"gender must be one of {sorted(GENDERS)}")
    # the user's position is the centre of the city's restaurants
    c = con.execute("SELECT city, AVG(lat) lat, AVG(lng) lng FROM restaurants "
                    "WHERE lower(city)=lower(?)", (city,)).fetchone()
    if c["lat"] is None:
        # web users may live anywhere; they just see no restaurants there yet
        name = " ".join(str(city).split())
        if not any_city or not re.fullmatch(r"[A-Za-z][A-Za-z .()-]{1,39}", name):
            raise ValueError("Unknown city")
        name = CITY_NAMES.get(name.lower(), name.title())
        c = con.execute("SELECT city, AVG(lat) lat, AVG(lng) lng FROM restaurants "
                        "WHERE city=?", (name,)).fetchone()
        if c["lat"] is None:
            c = {"city": name, "lat": None, "lng": None}
    return allergens, c

def create_user(diet, allergens, city, budget=500, email=None, password=None, address=None,
                name=None, gender=None, any_city=False):
    pw = None
    if password:
        salt = os.urandom(16)
        pw = salt.hex() + ":" + _scrypt(password, salt)
    with db.connect() as con:
        allergens, c = _profile_values(con, diet, allergens, city, gender, any_city)
        return con.execute("INSERT INTO users(email,pw,address,city,lat,lng,diet,allergens,budget,name,gender) "
                           "VALUES(?,?,?,?,?,?,?,?,?,?,?)", (email, pw, address, c["city"], c["lat"], c["lng"],
                           diet, json.dumps(allergens), budget, name, gender)).lastrowid

def get_profile(user_id):
    with db.connect() as con:
        u = dict(con.execute("SELECT name,gender,address,city,diet,allergens,budget FROM users WHERE id=?",
                             (user_id,)).fetchone())
    u["allergens"] = json.loads(u["allergens"])
    return u

def update_profile(user_id, diet, allergens, city, budget, address, name, gender):
    with db.connect() as con:
        allergens, c = _profile_values(con, diet, allergens, city, gender, any_city=True)
        con.execute("UPDATE users SET address=?,city=?,lat=?,lng=?,diet=?,allergens=?,budget=?,name=?,gender=? "
                    "WHERE id=?", (address, c["city"], c["lat"], c["lng"], diet, json.dumps(allergens),
                                   budget, name, gender, user_id))
        # the old cart and previews may break the new rules
        con.execute("DELETE FROM cart_items WHERE user_id=?", (user_id,))
        con.execute("DELETE FROM previews WHERE user_id=?", (user_id,))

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
