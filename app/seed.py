import json
from pathlib import Path
from . import db

DATA = Path(__file__).resolve().parent.parent / "data"

def seed():
    db.init()
    r = json.loads((DATA / "restaurants.json").read_text())
    d = json.loads((DATA / "dishes.json").read_text())
    for x in d:
        x["allergens"] = json.dumps(x["allergens"])
    with db.connect() as con:
        con.executemany("INSERT OR REPLACE INTO restaurants VALUES(:id,:name,:city,:cuisine,:description,"
                        ":lat,:lng,:rating,:open_hours,:is_open,:price_band)", r)
        con.executemany("INSERT OR REPLACE INTO dishes VALUES(:id,:restaurant_id,:name,:veg_type,"
                        ":jain_friendly,:spice_level,:allergens,:price,:prep_minutes,:rating)", d)
    return len(r), len(d)

if __name__ == "__main__":
    print("restaurants, dishes:", seed())
