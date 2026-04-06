from rapidfuzz import process, fuzz

import json

from backend.services.fuzzy_service import match_name, resolve_bill


def _top_score(query: str, choices: list[str]) -> int:
    res = process.extract(query, choices, scorer=fuzz.token_sort_ratio, limit=1)
    return int(res[0][1]) if res else 0


def test_auto_accept_above_threshold():
    choices = ["Sri Murugan Trading Co.", "Other Supplier"]
    query = "Sri Murugan Trading Co."
    score = _top_score(query, choices)

    res = match_name(query, choices, auto_threshold=score, show_threshold=max(0, score - 10))
    assert res.is_auto is True
    assert res.matched_name == query
    assert res.is_ambiguous is False
    assert res.is_new is False


def test_show_candidates_mid_score():
    choices = ["Sri Murugan Trading Co.", "Sri Murugan Trader", "Murugan Trading"]
    query = "Sri Murugan Trdg Co"
    score = _top_score(query, choices)

    show_threshold = max(0, score - 1)
    auto_threshold = min(100, score + 1)  # ensure score < auto_threshold

    res = match_name(query, choices, auto_threshold=auto_threshold, show_threshold=show_threshold)
    assert res.is_auto is False
    assert res.is_ambiguous is True
    assert res.is_new is False
    assert len(res.candidates) == 3


def test_new_entry_low_score():
    choices = ["Sri Murugan Trading Co.", "Other Supplier", "Random Vendor"]
    query = "Completely Different"
    score = _top_score(query, choices)

    show_threshold = min(100, score + 1)  # ensure score < show_threshold
    auto_threshold = 100

    res = match_name(query, choices, auto_threshold=auto_threshold, show_threshold=show_threshold)
    assert res.is_auto is False
    assert res.is_ambiguous is False
    assert res.is_new is True


def test_special_characters_in_name_no_crash():
    choices = ["Sri And Sons", "Something Else"]
    query = "Sri & Sons"

    res = match_name(query, choices, auto_threshold=92, show_threshold=72)
    assert res.score >= 0
    assert res.query == query


def test_resolve_bill_is_json_serializable():
    extracted = {
        "supplier_name": "Acme",
        "items": [{"name": "Soap", "quantity": 1, "rate": 10}],
    }
    master = {
        "ledgers": [{"name": "Acme Ltd"}],
        "stock_items": [{"name": "Lux Soap"}],
    }
    out = resolve_bill(extracted, master, auto_threshold=92, show_threshold=72)
    json.dumps(out)
    assert isinstance(out["supplier"]["match"], dict)
    assert isinstance(out["items"][0]["match"], dict)

