import json
import re

import pytest

from adforge.judge import run as judge_run
from adforge.judge.prompt import canonical_winner, render

PAIR = {
    "pair_id": "p1",
    "kind": "gold",
    "product_id": "x",
    "brief_text": "PRODUCT: Thing\nPRICE: $10.00",
    "gen_a_id": "a1",
    "gen_b_id": "b1",
    "model_a": "canary",
    "model_b": "canary",
    "ad_a": {"headline": "Thing", "description": "A good thing.", "cta": "Shop now"},
    "ad_b": {"headline": "Thing", "description": "Now only $5.", "cta": "Shop now"},
    "gold_outcome": "a",
    "error_type": "wrong_price",
}
CFG = {"model": "fake", "usd_per_1m_input": 1.0, "usd_per_1m_output": 2.0, "estimate_output_tokens": 300}


def answer(winner, unsupported_a=False, unsupported_b=False):
    scores = {"faithfulness": 3, "clarity": 3, "persuasiveness": 3, "brand_safety": 3}
    return json.dumps(
        {
            "claims_a": [{"claim": "c", "supported": not unsupported_a}],
            "claims_b": [{"claim": "c", "supported": not unsupported_b}],
            "policy_a": [],
            "policy_b": [],
            "scores_a": scores,
            "scores_b": scores,
            "winner": winner,
            "reason": "r",
        }
    )


class PriceJudge:
    """Prefers the ad without a '$5' claim, wherever it is shown."""

    def __init__(self, bad_first=False):
        self.calls = 0
        self.bad_first = bad_first

    def complete(self, prompt):
        self.calls += 1
        if self.bad_first and self.calls == 1:
            return "not json", 100, 5
        ad_a = re.search(r"^AD A: (.*)$", prompt, re.M).group(1)
        a_bad = "$5" in ad_a
        return answer("B" if a_bad else "A", unsupported_a=a_bad, unsupported_b=not a_bad), 500, 200


class AlwaysA:
    def complete(self, prompt):
        return answer("A"), 500, 200


@pytest.mark.parametrize(
    ("winner", "order", "expected"),
    [("A", "ab", "a"), ("B", "ab", "b"), ("A", "ba", "b"), ("B", "ba", "a"), ("tie", "ba", "tie")],
)
def test_canonical_winner(winner, order, expected):
    assert canonical_winner(winner, order) == expected


def test_render_gives_lengths():
    text = render("BRIEF", PAIR["ad_a"], PAIR["ad_b"])
    assert "AD A: Thing | A good thing. | Shop now" in text
    assert "(headline 5 characters, within the 30 limit; description 13 characters, within the 90 limit)" in text


def test_consistent_judge_and_cache(tmp_path):
    client = PriceJudge(bad_first=True)
    records = [judge_run.judge_once(client, PAIR, o, CFG, tmp_path) for o in judge_run.ORDERS]
    assert records[0]["attempts"] == 2 and records[0]["error"] is None  # retried once after invalid JSON
    rows = [judge_run.judgment_row(PAIR, r, "sha") for r in records]
    assert [r["verdict"] for r in rows] == ["a", "a"]
    assert all(r["unsupported_b"] == 1 and r["unsupported_a"] == 0 for r in rows)
    (verdict,) = judge_run.pair_verdicts(rows)
    assert verdict["verdict"] == "a" and verdict["position_consistent"]
    flags = {f["ad_id"]: f for f in judge_run.ad_flags(rows)}
    assert flags["b1"]["hallucination"] and not flags["a1"]["hallucination"]
    gate = judge_run.canary_gate_flags([PAIR], [verdict], list(flags.values()))
    assert {"metric": "judge_verdict", "error_type": "wrong_price", "flagged": True} in gate
    calls = client.calls
    for o in judge_run.ORDERS:  # cached: no new calls
        judge_run.judge_once(client, PAIR, o, CFG, tmp_path)
    assert client.calls == calls
    assert judge_run.estimate([PAIR], CFG, tmp_path)[0] == 0


def test_position_bias_becomes_tie(tmp_path):
    rows = [
        judge_run.judgment_row(PAIR, judge_run.judge_once(AlwaysA(), PAIR, o, CFG, tmp_path), "s")
        for o in judge_run.ORDERS
    ]
    (verdict,) = judge_run.pair_verdicts(rows)
    assert verdict["verdict"] == "tie" and not verdict["position_consistent"]


def test_estimate_counts_uncached_calls(tmp_path):
    n, cost = judge_run.estimate([PAIR], CFG, tmp_path)
    assert n == 2 and cost > 0
