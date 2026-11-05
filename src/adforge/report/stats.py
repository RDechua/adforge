"""Small statistics for the readout. Every interval resamples products, never single labels."""

import random
from collections import Counter

from adforge.analysis.bradley_terry import percentile

SCORE = {"a": 1.0, "b": 0.0, "tie": 0.5}


def win_scores(verdicts: list[dict], model: str) -> dict[str, list[float]]:
    """Per product: model's score in each verdict (1 win, 0.5 tie, 0 loss), from canonical outcomes."""
    out: dict[str, list[float]] = {}
    for v in verdicts:
        if model not in (v["model_a"], v["model_b"]):
            continue
        s = SCORE[v["outcome"]]
        out.setdefault(v["product_id"], []).append(s if v["model_a"] == model else 1.0 - s)
    return out


def win_rate(verdicts: list[dict], model: str, n_boot: int = 1000, seed: int = 0) -> dict:
    """Mean score with a 95% product-level bootstrap interval."""
    by_product = win_scores(verdicts, model)
    products = sorted(by_product)
    if not products:
        return {"model": model, "n_products": 0, "win_rate": None, "ci95": None}

    def mean(ps: list[str]) -> float:
        scores = [s for p in ps for s in by_product[p]]
        return sum(scores) / len(scores)

    rng = random.Random(seed)
    boots = [mean(rng.choices(products, k=len(products))) for _ in range(n_boot)]
    return {
        "model": model,
        "n_products": len(products),
        "win_rate": round(mean(products), 4),
        "ci95": [round(percentile(boots, 0.025), 4), round(percentile(boots, 0.975), 4)],
    }


def cohen_kappa(x: list[str], y: list[str]) -> float | None:
    """Cohen's kappa for two raters on the same items (nominal labels)."""
    n = len(x)
    if n == 0:
        return None
    observed = sum(a == b for a, b in zip(x, y, strict=True)) / n
    cx, cy = Counter(x), Counter(y)
    expected = sum(cx[k] * cy[k] for k in set(cx) | set(cy)) / (n * n)
    if expected == 1:
        return None
    return (observed - expected) / (1 - expected)
