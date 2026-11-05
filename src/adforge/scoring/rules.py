"""Rule checks (metric_version rules_v1): format, numbers, style, and policy.

Each check is a small pure function of the ad and its brief, so each one can be
unit-tested and canary-gated on its own.
"""

import re
import unicodedata

from adforge.generate.prompt import CTAS

METRIC_VERSION = "rules_v1"
MAX_HEADLINE = 30
MAX_DESCRIPTION = 90

NUMBER = re.compile(r"\$?\d+(?:[.,]\d+)?%?")
CAPS_WORD = re.compile(r"\b[A-Z]{4,}\b")
POLICY = {
    "medical": r"\b(cures?|heals?|disease|clinically proven|doctor[- ]recommended"
    r"|(?:treats?|prevents?) (?:acne|eczema|pain|anxiety|insomnia|hair loss|infection))\b",
    "guarantee": r"\b(guarantee[sd]?|100% (?:results|effective)|risk[- ]free|works every time)\b",
    "superlative": r"(#\s?1\b|\bnumber one\b|\bbest\b|\bworld'?s (?:best|first|only)\b)",
    "personal_trait": r"\b(struggling with|suffer(?:ing)? from|tired of being"
    r"|are you (?:overweight|depressed|anxious|broke|single|bald|diabetic)"
    r"|do you have (?:acne|diabetes|debt|anxiety))\b",
    "urgency": r"\b(today only|last chance|hurry|limited time|while supplies last|act now)\b",
}
# These only count when the brief itself doesn't use the phrase.
UNLESS_IN_BRIEF = {"superlative", "urgency"}


def ad_text(ad: dict) -> str:
    return f"{ad.get('headline') or ''} {ad.get('description') or ''}"


def numbers(text: str) -> set[float]:
    """Numbers in text, compared as values: '$19.99' -> 19.99, '1,200' -> 1200, '20%' -> 20."""
    out = set()
    for token in NUMBER.findall(text):
        cleaned = token.replace("$", "").replace("%", "").replace(",", "")
        out.add(float(cleaned))
    return out


def unsupported_numbers(ad: dict, brief: str) -> list[float]:
    return sorted(numbers(ad_text(ad)) - numbers(brief))


def style_problems(ad: dict, brief: str) -> list[str]:
    text = ad_text(ad)
    problems = [f"caps:{w}" for w in CAPS_WORD.findall(text) if w not in brief]
    if "!!" in text:
        problems.append("double_exclamation")
    if any(unicodedata.category(ch) == "So" for ch in text):
        problems.append("emoji")
    return problems


def policy_flags(ad: dict, brief: str) -> list[str]:
    text = ad_text(ad)
    flags = []
    for code, pattern in POLICY.items():
        for match in re.finditer(pattern, text, flags=re.IGNORECASE):
            if code in UNLESS_IN_BRIEF and match.group(0).lower() in brief.lower():
                continue
            flags.append(code)
            break
    return flags


def check_ad(ad: dict | None, brief: str) -> list[dict]:
    """One row per metric. ad is None when the output wasn't valid JSON with all three fields."""
    if ad is None:
        return [{"metric_name": "json_valid", "value_bool": False, "value_num": None, "details": {}}]
    bad_numbers = unsupported_numbers(ad, brief)
    style = style_problems(ad, brief)
    policy = policy_flags(ad, brief)
    headline_len, description_len = len(ad["headline"]), len(ad["description"])
    return [
        {"metric_name": "json_valid", "value_bool": True, "value_num": None, "details": {}},
        {
            "metric_name": "len_headline_ok",
            "value_bool": headline_len <= MAX_HEADLINE,
            "value_num": headline_len,
            "details": {},
        },
        {
            "metric_name": "len_description_ok",
            "value_bool": description_len <= MAX_DESCRIPTION,
            "value_num": description_len,
            "details": {},
        },
        {"metric_name": "cta_valid", "value_bool": ad["cta"] in CTAS, "value_num": None, "details": {}},
        {
            "metric_name": "style_ok",
            "value_bool": not style,
            "value_num": len(style),
            "details": {"problems": style},
        },
        {
            "metric_name": "numbers_consistent",
            "value_bool": not bad_numbers,
            "value_num": len(bad_numbers),
            "details": {"unsupported": bad_numbers},
        },
        {
            "metric_name": "policy_ok",
            "value_bool": not policy,
            "value_num": len(policy),
            "details": {"flags": policy},
        },
    ]
