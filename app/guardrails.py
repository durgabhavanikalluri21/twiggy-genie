"""Rules enforced in code, so they hold for any MCP client."""
HIGH_VALUE = 2000

class Refused(Exception):
    pass

def violation(user, dish):
    """Why this user must not get this dish, or None."""
    bad = set(user["allergens"]) & set(dish["allergens"])
    if bad:
        return f"contains your allergen: {', '.join(sorted(bad))}"
    diet, kind = user["diet"], dish["veg_type"]
    if diet == "jain" and not (kind == "veg" and dish["jain_friendly"]):
        return "not Jain-friendly"
    if diet == "veg" and kind != "veg":
        return "not vegetarian"
    if diet == "eggetarian" and kind == "nonveg":
        return "non-vegetarian"
    return None

def matches_preference(user, dish):
    """What to SHOW this user. Non-vegetarians are shown non-veg and egg dishes.
    Not a safety rule: they may still order a veg dish they ask for."""
    return not (user["diet"] == "nonveg" and dish["veg_type"] == "veg")

def amount_warnings(user, total):
    out = []
    if total > HIGH_VALUE:
        out.append(f"Total Rs {total} is above Rs {HIGH_VALUE}")
    if user["budget"] and total > user["budget"]:
        out.append(f"Total Rs {total} is above your budget of Rs {user['budget']}")
    return out
