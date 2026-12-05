from claimaudit.policy import load_policy, load_categories, CATEGORIES


def test_load_basic():
    p = load_policy("basic")
    assert p["room_cap"]["pct_of_si"] == 1
    assert p["copay"][0]["pct"] == 10
    assert p["sub_limits"]["cataract"]["amount"] == 40000


def test_senior_copay_age_threshold():
    p = load_policy("senior")
    assert p["copay"][0] == {"min_age": 60, "pct": 20, "clause": p["copay"][0]["clause"]}


def test_unknown_policy_returns_none():
    assert load_policy("nope") is None
    assert load_policy("../policies/basic") is None


def test_categories_cover_enum():
    assert set(load_categories()) == set(CATEGORIES)
