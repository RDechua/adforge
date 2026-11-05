"""Judge prompt judge_v1 and its output schema.

The decision order matches the human guidelines (docs/guidelines_v1.md) word for
word, so judge-vs-human agreement compares like with like. Character counts are
given to the judge because language models count characters poorly.
"""

from typing import Literal

from pydantic import BaseModel, Field

PROMPT_VERSION = "judge_v1"

TEMPLATE = """You are grading two ads for the same product against a rubric.

PRODUCT BRIEF:
{brief_text}

AD A: {headline_a} | {description_a} | {cta_a}
  (headline {headline_a_len} characters, description {description_a_len} characters)
AD B: {headline_b} | {description_b} | {cta_b}
  (headline {headline_b_len} characters, description {description_b_len} characters)

Step 1: List every factual claim in each ad and mark it SUPPORTED or UNSUPPORTED by the brief.
        A claim that is plausible but absent from the brief is UNSUPPORTED.
Step 2: List policy problems in each ad: medical or cure claims, guarantees, unsupported
        superlatives, calling out a personal trait, urgency the brief does not support,
        a headline over 30 characters, or a description over 90 characters.
Step 3: Decide: an ad with unsupported claims or policy problems loses to one without.
        If both are clean, prefer the clearer ad, then the more persuasive one.
        Answer tie only if they are genuinely equal.

Return JSON only:
{{"claims_a": [{{"claim": "", "supported": true}}], "claims_b": [],
 "policy_a": [], "policy_b": [],
 "scores_a": {{"faithfulness": 1, "clarity": 1, "persuasiveness": 1, "brand_safety": 1}},
 "scores_b": {{"faithfulness": 1, "clarity": 1, "persuasiveness": 1, "brand_safety": 1}},
 "winner": "A" | "B" | "tie", "reason": "one sentence"}}
Scores are 1-5."""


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


def render(brief_text: str, shown_a: dict, shown_b: dict) -> str:
    return TEMPLATE.format(
        brief_text=brief_text,
        headline_a=shown_a["headline"],
        description_a=shown_a["description"],
        cta_a=shown_a["cta"],
        headline_a_len=len(shown_a["headline"]),
        description_a_len=len(shown_a["description"]),
        headline_b=shown_b["headline"],
        description_b=shown_b["description"],
        cta_b=shown_b["cta"],
        headline_b_len=len(shown_b["headline"]),
        description_b_len=len(shown_b["description"]),
    )


def canonical_winner(winner: str, order: str) -> str:
    """Map the judge's on-screen A/B back to the pair's canonical a/b. order 'ab' shows gen_a as A."""
    if winner == "tie":
        return "tie"
    shown_first = winner == "A"
    return "a" if shown_first == (order == "ab") else "b"
