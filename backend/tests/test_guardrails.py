from commerce.errors import CommerceError
from commerce.guardrails import (
    blocked_reason,
    check_dish,
    diet_ok,
    normalize_allergens,
    spoken_restrictions,
    stricter,
)


def test_spoken_restrictions():
    assert spoken_restrictions("no peanuts, I am vegetarian") == ("veg", {"peanut"})
    assert spoken_restrictions("allergic to cashews and milk") == (None, {"tree_nut", "dairy"})
    assert spoken_restrictions("jain food, gluten free") == (None, {"gluten"})
    assert spoken_restrictions("egg fried rice please") == (None, set())
    assert spoken_restrictions("chicken biryani and veg raita") == (None, set())


def test_hinglish_restrictions():
    assert spoken_restrictions("moongfali se allergy hai") == (None, {"peanut"})
    assert spoken_restrictions("bina doodh aur anda ke") == (None, {"dairy", "egg"})
    assert spoken_restrictions("kaju mat daalna, main veg hoon") == ("veg", {"tree_nut"})
    assert spoken_restrictions("paneer do kar do") == (None, set())


def test_peanut_is_blocked():
    dish = {"allergens": ["peanut"], "veg_type": "veg", "jain_friendly": True}
    reason = blocked_reason(dish, "veg", normalize_allergens(["peanut"]))
    assert reason is not None
    assert reason[0] == "ALLERGEN_BLOCKED"
    try:
        check_dish(dish, "veg", {"peanut"})
    except CommerceError as exc:
        assert exc.code == "ALLERGEN_BLOCKED"
    else:
        raise AssertionError("peanut dish was allowed")


def test_nuts_blocks_tree_nut():
    allergens = normalize_allergens(["nuts"])
    assert "tree_nut" in allergens
    assert "peanut" in allergens
    dish = {"allergens": ["tree_nut"], "veg_type": "veg", "jain_friendly": True}
    assert blocked_reason(dish, "veg", allergens)[0] == "ALLERGEN_BLOCKED"


def test_missing_allergen_data_fails_closed():
    dish = {"allergens": None, "veg_type": "veg", "jain_friendly": True}
    reason = blocked_reason(dish, "nonveg", set())
    assert reason is not None
    assert reason[0] == "ALLERGEN_BLOCKED"


def test_diet_matrix():
    assert diet_ok("veg", "veg", False)
    assert not diet_ok("veg", "egg", True)
    assert not diet_ok("veg", "nonveg", True)

    assert diet_ok("eggetarian", "veg", False)
    assert diet_ok("eggetarian", "egg", False)
    assert not diet_ok("eggetarian", "nonveg", True)

    assert diet_ok("nonveg", "veg", False)
    assert diet_ok("nonveg", "egg", False)
    assert diet_ok("nonveg", "nonveg", False)

    assert diet_ok("jain", "veg", True)
    assert not diet_ok("jain", "veg", False)
    assert not diet_ok("jain", "egg", True)
    assert not diet_ok("jain", "nonveg", True)
    assert not diet_ok("unknown", "veg", True)


def test_non_jain_veg_blocked_for_jain():
    dish = {"allergens": [], "veg_type": "veg", "jain_friendly": False}
    reason = blocked_reason(dish, "jain", set())
    assert reason is not None
    assert reason[0] == "DIET_BLOCKED"


def test_stricter_only_tightens():
    assert stricter("veg", "nonveg") == "veg"
    assert stricter("nonveg", "veg") == "veg"
    assert stricter("eggetarian", "veg") == "veg"
    assert stricter(None, "jain") == "jain"
    assert stricter("veg", None) == "veg"
    assert stricter(None, None) is None


def test_allowed_dish_passes():
    dish = {"allergens": ["gluten"], "veg_type": "veg", "jain_friendly": True}
    assert blocked_reason(dish, "veg", {"peanut"}) is None
    check_dish(dish, "veg", {"peanut"})
