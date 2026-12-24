import re

from .errors import CommerceError

HIGH_VALUE = 2000
RANK = {"nonveg": 0, "eggetarian": 1, "veg": 2, "jain": 3}
ALIASES = {"peanuts": ["peanut"], "groundnut": ["peanut"], "groundnuts": ["peanut"],
           "nut": ["peanut", "tree_nut"], "nuts": ["peanut", "tree_nut"],
           "tree nut": ["tree_nut"], "tree nuts": ["tree_nut"], "cashew": ["tree_nut"],
           "almond": ["tree_nut"], "milk": ["dairy"], "lactose": ["dairy"], "eggs": ["egg"],
           "wheat": ["gluten"], "soya": ["soy"], "prawn": ["shellfish"], "seafood": ["shellfish"],
           "moongfali": ["peanut"], "mungfali": ["peanut"], "doodh": ["dairy"], "dudh": ["dairy"],
           "anda": ["egg"], "ande": ["egg"], "kaju": ["tree_nut"], "badam": ["tree_nut"],
           "gehun": ["gluten"], "gehu": ["gluten"], "jheenga": ["shellfish"]}

def normalize_allergens(values) -> set[str]:
    out = set()
    for v in values or []:
        key = v.strip().lower()
        out.update(ALIASES.get(key, [key.replace(" ", "_")]))
    out.discard("")
    return out

_FOOD = (r"(?:tree[ -]?nuts?|peanuts?|groundnuts?|nuts?|cashews?|almonds?|dairy|milk|lactose|"
         r"eggs?|gluten|wheat|soya?|shellfish|prawns?|seafood|sesame|mustard|fish|"
         r"moongfali|mungfali|doodh|dudh|anda|ande|kaju|badam|gehun|gehu|jheenga)\b")
_LIST = rf"{_FOOD}(?:(?:\s*,\s*(?:and\s+|or\s+)?|\s+(?:and|or|aur|ya)\s+){_FOOD})*"
_AVOID = re.compile(rf"\b(?:allergic to|allergy to|no|without|avoid|bina)\s+({_LIST})")
# Hinglish puts the food first: "peanut nahi", "doodh se allergy", "dairy ke bina".
_AVOID_HI = re.compile(
    rf"\b({_LIST})\s+(?:ke\s+bina|(?:bilkul\s+)?(?:nahi|nahin|nhi|mat)\b|se\s+allergy)"
)
_DIET_HI = re.compile(
    r"\b(?:(?:main|mai|mein|hum)\s+(?:pure\s+|shuddh\s+)?(vegetarian|veg|jain)\s+(?:hoon|hun|hu|hain)"
    r"|sirf\s+(veg|jain))\b"
)
_FREE = re.compile(rf"\b({_FOOD})[ -](?:free|allergy)\b")
_DIET = re.compile(r"\b(?:(?:i am|i'm|im)\s+(?:a\s+)?(?:strict\s+|pure\s+)?|only\s+)"
                   r"(vegetarian|veg|jain|eggetarian)\b")

def spoken_restrictions(message: str) -> tuple[str | None, set[str]]:
    """(diet, allergens) stated in a chat message. Can only tighten the profile."""
    text = message.lower().replace("’", "'")
    names = []
    for found in _AVOID.findall(text) + _FREE.findall(text) + _AVOID_HI.findall(text):
        for name in re.findall(_FOOD, found):
            name = name.replace("-", " ").replace("treenut", "tree nut")
            if name not in ALIASES and name.endswith("s"):
                name = name[:-1]
            names.append(name)
    diet = None
    diets = _DIET.findall(text) + [a or b for a, b in _DIET_HI.findall(text)]
    for found in diets:
        diet = stricter(diet, "veg" if found == "vegetarian" else found)
    return diet, normalize_allergens(names)

def diet_ok(diet: str, veg_type: str, jain_friendly: bool) -> bool:
    if diet == "nonveg":
        return True
    if diet == "eggetarian":
        return veg_type in ("veg", "egg")
    if diet == "veg":
        return veg_type == "veg"
    if diet == "jain":
        return veg_type == "veg" and jain_friendly is True
    return False

def stricter(a: str | None, b: str | None) -> str | None:
    found = [d for d in (a, b) if d]
    return max(found, key=RANK.__getitem__) if found else None

def blocked_reason(dish: dict, diet: str, allergens: set[str], extra_diet: str | None = None):
    """(code, message) if the dish is not allowed, else None."""
    if dish.get("allergens") is None:
        return "ALLERGEN_BLOCKED", "Allergen information is missing."
    hit = allergens & set(dish["allergens"])
    if hit:
        return "ALLERGEN_BLOCKED", "Contains " + ", ".join(sorted(hit)) + "."
    for d in (diet, extra_diet):
        if d and not diet_ok(d, dish.get("veg_type"), dish.get("jain_friendly")):
            return "DIET_BLOCKED", f"Not allowed on a {d} diet."
    return None

def check_dish(dish, diet, allergens, extra_diet=None) -> None:
    reason = blocked_reason(dish, diet, allergens, extra_diet)
    if reason:
        raise CommerceError(*reason)
