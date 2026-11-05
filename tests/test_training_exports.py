import json

from adforge.datasets.training_exports import prefs_rows, sft_rows


def ad(text):
    return {"headline": text, "description": "d", "cta": "Shop now"}


PAIRS = [
    {"pair_id": "x1", "product_id": "p1", "brief_text": "B1", "gen_a_id": "g1", "gen_b_id": "g2",
     "ad_a": ad("one"), "ad_b": ad("two")},
    {"pair_id": "x2", "product_id": "p1", "brief_text": "B1", "gen_a_id": "g1", "gen_b_id": "g3",
     "ad_a": ad("one"), "ad_b": ad("three, longer")},
    {"pair_id": "x3", "product_id": "p2", "brief_text": "B2", "gen_a_id": "g4", "gen_b_id": "g5",
     "ad_a": ad("four"), "ad_b": ad("five")},
]  # fmt: skip
VERDICTS = {
    "x1": {"verdict": "b", "position_consistent": True},
    "x2": {"verdict": "tie", "position_consistent": False},
    "x3": {"verdict": "a", "position_consistent": True},
}
BRANDS = {"p1": ("brand1", "All_Beauty"), "p2": ("brand2", "All_Beauty")}


def test_prefs_keep_only_agreed_non_ties():
    rows = prefs_rows(PAIRS, VERDICTS, BRANDS, "judge-x")
    assert [r["pair_id"] for r in rows] == ["x1", "x3"]
    assert json.loads(rows[0]["chosen"])["headline"] == "two"
    assert json.loads(rows[0]["rejected"])["headline"] == "one"
    assert rows[0]["prompt"] == "B1" and rows[0]["source"] == "judge"


def test_sft_picks_rule_clean_ad_with_most_wins():
    rows = sft_rows(PAIRS, VERDICTS, rule_clean={"g1", "g2", "g3", "g5"}, categories={"p1": "c", "p2": "c"})
    by_product = {r["product_id"]: r for r in rows}
    assert by_product["p1"]["generation_id"] == "g2"  # one win
    assert by_product["p2"]["generation_id"] == "g5"  # g4 won but fails a rule check
    rows = sft_rows(PAIRS, VERDICTS, rule_clean={"g1", "g3"}, categories={"p1": "c", "p2": "c"})
    assert [r["generation_id"] for r in rows] == ["g1"]  # tie on wins: shorter ad; p2 has no clean ad
