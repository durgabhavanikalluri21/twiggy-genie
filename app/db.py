import os, sqlite3
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS restaurants(id TEXT PRIMARY KEY, name TEXT, city TEXT, cuisine TEXT,
  description TEXT, lat REAL, lng REAL, rating REAL, open_hours TEXT, is_open INT, price_band INT);
CREATE TABLE IF NOT EXISTS dishes(id TEXT PRIMARY KEY, restaurant_id TEXT REFERENCES restaurants, name TEXT,
  veg_type TEXT, jain_friendly INT, spice_level INT, allergens TEXT, price INT, prep_minutes INT, rating REAL);
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, email TEXT UNIQUE, pw TEXT, address TEXT,
  city TEXT, lat REAL, lng REAL, diet TEXT, allergens TEXT, budget INT);
CREATE TABLE IF NOT EXISTS tokens(token_hash TEXT PRIMARY KEY, user_id INT, expires INT);
CREATE TABLE IF NOT EXISTS cart_items(user_id INT, dish_id TEXT, qty INT, PRIMARY KEY(user_id, dish_id));
CREATE TABLE IF NOT EXISTS previews(id TEXT PRIMARY KEY, user_id INT, cart_hash TEXT, expires INT, used INT DEFAULT 0);
CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, user_id INT, items TEXT, total INT, created INT, cancelled INT DEFAULT 0);
"""

@contextmanager
def connect():
    con = sqlite3.connect(os.getenv("DB_PATH", "twiggy.db"), timeout=10)
    con.row_factory = sqlite3.Row
    try:
        with con:          # commits, or rolls back on error
            yield con
    finally:
        con.close()

def init():
    with connect() as con:
        con.executescript(SCHEMA)
        have = {r["name"] for r in con.execute("PRAGMA table_info(users)")}
        for col in ("name", "gender"):          # databases created before these existed
            if col not in have:
                con.execute(f"ALTER TABLE users ADD COLUMN {col} TEXT")
