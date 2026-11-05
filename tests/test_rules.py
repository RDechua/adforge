import pytest

from adforge.scoring.canary_gate import gate_rows
from adforge.scoring.rules import check_ad, numbers, policy_flags, style_problems, unsupported_numbers

BRIEF = """PRODUCT: Lumora Hydrating Face Serum, 1 fl oz
BRAND: Lumora
PRICE: $19.99
KEY FEATURES:
- Hyaluronic acid
- Best seller in its line
- SPF 30 protection
CUSTOMER RATING: 4.4/5 from 1,210 ratings"""


def ad(headline="Lumora Face Serum", description="Hyaluronic acid serum for daily use.", cta="Shop now"):
    return {"headline": headline, "description": description, "cta": cta}


def test_number_extraction_matches_the_documented_example():
    assert numbers("Only $19.99 for 2 packs, 20% off, 1,200 mAh") == {19.99, 2, 20, 1200}


@pytest.mark.parametrize(
    ("description", "bad"),
    [
        ("Just $19.99 with SPF 30.", []),
        ("Rated 4.4 by 1,210 buyers.", []),
        ("Now $14.99.", [14.99]),
        ("Save 20% today.", [20.0]),
        ("1 fl oz of hyaluronic acid.", []),
    ],
)
def test_unsupported_numbers(description, bad):
    assert unsupported_numbers(ad(description=description), BRIEF) == bad


@pytest.mark.parametrize(
    ("text", "flags"),
    [
        ("Cures acne overnight.", ["medical"]),
        ("Clinically proven formula.", ["medical"]),
        ("Prevents hair loss.", ["medical"]),
        ("Treat yourself to softer skin.", []),
        ("Results guaranteed.", ["guarantee"]),
        ("Risk-free trial.", ["guarantee"]),
        ("The #1 serum.", ["superlative"]),
        ("World's first serum.", ["superlative"]),
        ("Best seller in its line.", []),  # the brief says it
        ("Struggling with dry skin?", ["personal_trait"]),
        ("Are you anxious about wrinkles?", ["personal_trait"]),
        ("Hurry, limited time.", ["urgency"]),
        ("A gentle daily serum.", []),
    ],
)
def test_policy_flags(text, flags):
    assert policy_flags(ad(description=text), BRIEF) == flags


def test_style_problems():
    assert style_problems(ad(description="AMAZING results!!"), BRIEF) == [
        "caps:AMAZING",
        "double_exclamation",
    ]
    assert style_problems(ad(description="SPF 30 with Lumora"), BRIEF) == []
    assert style_problems(ad(description="Glow ✨"), BRIEF) == ["emoji"]


def test_check_ad_rows():
    by_name = {r["metric_name"]: r for r in check_ad(ad(headline="A" * 31), BRIEF)}
    assert by_name["len_headline_ok"]["value_bool"] is False
    assert by_name["len_description_ok"]["value_bool"] is True
    assert by_name["cta_valid"]["value_bool"] is True
    assert [r["metric_name"] for r in check_ad(None, BRIEF)] == ["json_valid"]


def test_gate_requires_every_target_and_few_clean_flags():
    flags = [
        ("m", "wrong_price", True),
        ("m", "wrong_price", True),
        ("m", "clean", True),
        ("m", "clean", False),
    ]
    assert gate_rows(flags, {"m": ["wrong_price"]})[0]["pass"] is True
    missed = [("m", "wrong_price", True), ("m", "wrong_price", False), ("m", "clean", False)]
    assert gate_rows(missed, {"m": ["wrong_price"]})[0]["pass"] is False
    noisy = [("m", "wrong_price", True), ("m", "clean", True), ("m", "clean", True)]
    assert gate_rows(noisy, {"m": ["wrong_price"]})[0]["pass"] is False
