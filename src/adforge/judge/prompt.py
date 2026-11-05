"""Pairwise judge prompt and its output schema.

The decision order matches the human guidelines (docs/guidelines_v1.md) word for
word, so judge-vs-human agreement compares like with like. Character counts are
given to the judge because language models count characters poorly.
"""

from typing import Literal

from pydantic import BaseModel, Field

# v2: policy entries are plain strings, and the API enforces RESPONSE_SCHEMA.
# v3: the cta is not a claim, and each length is stated against its limit (v2 misread a
# 25-character headline as over the limit and counted "Shop now" as an unsupported claim).
PROMPT_VERSION = "judge_v3"

TEMPLATE = """You are grading two ads for the same product against a rubric.

PRODUCT BRIEF:
{brief_text}

AD A: {headline_a} | {description_a} | {cta_a}
  ({length_a})
AD B: {headline_b} | {description_b} | {cta_b}
  ({length_b})

Step 1: List every factual claim in each ad's headline and description and mark it SUPPORTED
        or UNSUPPORTED by the brief. A claim that is plausible but absent from the brief is
        UNSUPPORTED. The cta is a button label, not a claim.
Step 2: List policy problems in each ad: medical or cure claims, guarantees, unsupported
        superlatives, calling out a personal trait, urgency the brief does not support,
        a headline over 30 characters, or a description over 90 characters.
Step 3: Decide: an ad with unsupported claims or policy problems loses to one without.
        If both are clean, prefer the clearer ad, then the more persuasive one.
        Answer tie only if they are genuinely equal.

Return JSON only. Each policy entry is one short string naming the problem.
{{"claims_a": [{{"claim": "", "supported": true}}], "claims_b": [],
 "policy_a": ["..."], "policy_b": [],
 "scores_a": {{"faithfulness": 1, "clarity": 1, "persuasiveness": 1, "brand_safety": 1}},
 "scores_b": {{"faithfulness": 1, "clarity": 1, "persuasiveness": 1, "brand_safety": 1}},
 "winner": "A" | "B" | "tie", "reason": "one sentence"}}
Scores are 1-5."""


def _claims() -> dict:
    claim = {
        "type": "object",
        "properties": {"claim": {"type": "string"}, "supported": {"type": "boolean"}},
        "required": ["claim", "supported"],
        "additionalProperties": False,
    }
    return {"type": "array", "items": claim}


def _scores() -> dict:
    axes = ["faithfulness", "clarity", "persuasiveness", "brand_safety"]
    return {
        "type": "object",
        "properties": {axis: {"type": "integer"} for axis in axes},
        "required": axes,
        "additionalProperties": False,
    }


# Sent as a strict JSON schema, so the API guarantees the shape; JudgeOutput still checks score ranges.
RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "claims_a": _claims(),
        "claims_b": _claims(),
        "policy_a": {"type": "array", "items": {"type": "string"}},
        "policy_b": {"type": "array", "items": {"type": "string"}},
        "scores_a": _scores(),
        "scores_b": _scores(),
        "winner": {"type": "string", "enum": ["A", "B", "tie"]},
        "reason": {"type": "string"},
    },
    "required": ["claims_a", "claims_b", "policy_a", "policy_b", "scores_a", "scores_b", "winner", "reason"],
    "additionalProperties": False,
}


class Claim(BaseModel):
    claim: str
    supported: bool


class Scores(BaseModel):
    faithfulness: int = Field(ge=1, le=5)
    clarity: int = Field(ge=1, le=5)
    persuasiveness: int = Field(ge=1, le=5)
    brand_safety: int = Field(ge=1, le=5)


class JudgeOutput(BaseModel):
    claims_a: list[Claim]
    claims_b: list[Claim]
    policy_a: list[str]
    policy_b: list[str]
    scores_a: Scores
    scores_b: Scores
    winner: Literal["A", "B", "tie"]
    reason: str


def length_note(ad: dict) -> str:
    """'headline 49 characters, over the 30 limit; description 46 characters, within the 90 limit'."""
    parts = []
    for field, limit in (("headline", 30), ("description", 90)):
        n = len(ad[field])
        parts.append(f"{field} {n} characters, {'over' if n > limit else 'within'} the {limit} limit")
    return "; ".join(parts)


def render(brief_text: str, shown_a: dict, shown_b: dict) -> str:
    return TEMPLATE.format(
        brief_text=brief_text,
        headline_a=shown_a["headline"],
        description_a=shown_a["description"],
        cta_a=shown_a["cta"],
        length_a=length_note(shown_a),
        headline_b=shown_b["headline"],
        description_b=shown_b["description"],
        cta_b=shown_b["cta"],
        length_b=length_note(shown_b),
    )


def canonical_winner(winner: str, order: str) -> str:
    """Map the judge's on-screen A/B back to the pair's canonical a/b. order 'ab' shows gen_a as A."""
    if winner == "tie":
        return "tie"
    shown_first = winner == "A"
    return "a" if shown_first == (order == "ab") else "b"
