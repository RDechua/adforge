"""Generation prompt gen_v1 and the ad output contract."""

import json

PROMPT_VERSION = "gen_v1"
CTAS = ["Shop now", "Learn more", "Get yours", "Order now"]

SYSTEM = """You write short ads for online product listings.
Rules:
- Use only facts stated in the PRODUCT BRIEF. Never invent features, numbers, awards, or results.
- headline: at most 30 characters. description: at most 90 characters.
- cta: one of "Shop now", "Learn more", "Get yours", "Order now".
- No medical or cure claims, no guarantees, no "#1" or "best" unless the brief says so.
- Never call out the reader's personal traits (for example "Struggling with acne?").
- Plain, friendly tone. No emoji, no ALL CAPS.
Return JSON only: {"headline": "...", "description": "...", "cta": "..."}"""

# Structured outputs guarantee this shape; they do not enforce lengths, which the rule checks score.
AD_SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string"},
        "description": {"type": "string"},
        "cta": {"type": "string", "enum": CTAS},
    },
    "required": ["headline", "description", "cta"],
    "additionalProperties": False,
}


def build_messages(brief_text: str) -> list[dict]:
    return [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"PRODUCT BRIEF:\n{brief_text}"},
    ]


def parse_ad(text: str) -> dict | None:
    """The ad as a dict, or None when the text isn't a JSON object with all three string fields."""
    try:
        ad = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(ad, dict):
        return None
    if not all(isinstance(ad.get(key), str) for key in ("headline", "description", "cta")):
        return None
    return {key: ad[key] for key in ("headline", "description", "cta")}
