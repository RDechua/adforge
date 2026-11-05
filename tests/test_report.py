import pytest

from adforge.report import figures, readme
from adforge.report.stats import cohen_kappa, win_rate

RESULTS = {
    "git_sha": "abcdef1234",
    "leaderboard": [
        {"model": "m1", "log_strength": 0.3, "ci95": [-0.1, 0.7], "win_prob_vs_avg": 0.57, "p_rank1": 0.8},
        {"model": "m2", "log_strength": -0.3, "ci95": [-0.7, 0.1], "win_prob_vs_avg": 0.43, "p_rank1": 0.2},
    ],
    "head_to_head": [
        {"model": "m1", "n_products": 30, "win_rate": 0.6, "ci95": [0.45, 0.75]},
        {"model": "m2", "n_products": 30, "win_rate": 0.4, "ci95": [0.25, 0.55]},
    ],
    "gpu_cells": [
        {
            "model": m,
            "gpu": g,
            "device": "NVIDIA " + g,
            "n_ads": 60,
            "tok_per_s": t,
            "cold_start_s": 200.0,
            "usd_per_1k_all_in": c,
            "usd_per_1k_steady": c / 10,
        }
        for m, g, t, c in [
            ("m1", "L4", 400, 1.2),
            ("m1", "A100-80GB", 900, 2.5),
            ("m2", "L4", 250, 1.6),
            ("m2", "A100-80GB", 700, 3.1),
        ]
    ],  # fmt: skip
    "judge_head_to_head": [
        {"model": "m1", "n_products": 30, "win_rate": 0.55, "ci95": [0.4, 0.7]},
        {"model": "m2", "n_products": 30, "win_rate": 0.45, "ci95": [0.3, 0.6]},
    ],
    "rates": [
        {
            "model": m,
            "n_ads": 120,
            "format_ok": ok,
            "headline_ok": ok,
            "description_ok": 0.8,
            "unsupported_numbers": 0.05,
            "policy_rules": 0.02,
            "n_judged": 30,
            "hallucination": 0.1,
            "policy_judge": 0.03,
        }
        for m, ok in [("m1", 0.9), ("m2", 0.6)]
    ],  # fmt: skip
    "rules_vs_human": [
        {"rule": "len_headline_ok", "n_pass": 40, "n_fail": 20, "win_share_pass": 0.6, "win_share_fail": 0.3}
    ],
    "data": {
        "funnel": {
            "products": 1000,
            "english_title": 990,
            "allowed_type": 950,
            "min_features": 300,
            "price": 200,
            "min_ratings": 150,
            "brand": 140,
            "brief_length": 120,
            "eligible": 100,
        },
        "reviews_kept": 5000,
        "ads": {"eval_test_v1": 240, "train_pool_v1": 400},
        "datasets": {
            "eval_test_v1": 30,
            "eval_dev_v1": 5,
            "train_pool_v1": 100,
            "canary_v1": 15,
            "prefs_v1": 50,
            "sft_v1": 40,
            "human_eval_v1": 40,
        },
    },  # fmt: skip
    "judge_vs_human": {
        "n_pairs": 30,
        "agreement": 0.7,
        "kappa": 0.45,
        "n_decisive": 21,
        "decisive_agreement": 0.9,
        "judge_ties": 3,
        "judge_ties_from_order_flip": 2,
        "n_judged_pairs": 240,
        "position_inconsistency": 0.15,
        "matrix": {"a": {"a": 10, "b": 2}, "b": {"b": 9, "tie": 3}},
    },  # fmt: skip
    "rater": {
        "labels": 50,
        "gold_n": 10,
        "gold_accuracy": 0.9,
        "self_alpha": 0.6,
        "self_agreement": 0.8,
        "repeat_items": 10,
        "left_share": 0.52,
        "median_seconds": 14.0,
    },  # fmt: skip
    "canary_gate": [
        {
            "metric": "policy_ok",
            "targets": ["prohibited_claim"],
            "caught": 2,
            "targeted": 2,
            "clean_flagged": 0,
            "n_canaries": 15,
            "pass": True,
        }
    ],  # fmt: skip
    "spend_usd": {"gpu": 1.23, "gpu_runs": 1.0, "gpu_overhead": 0.23, "judge": 0.4},
    "generated_at": "2026-11-05T12:00:00+00:00",
}


def test_figures_render(tmp_path):
    models = ["m1", "m2"]
    assert figures.frontier(RESULTS, models, tmp_path / "f.png").stat().st_size > 1000
    assert figures.leaderboard(RESULTS, models, tmp_path / "l.png").exists()
    assert figures.cost_per_cell(RESULTS, models, tmp_path / "c.png").exists()
    assert figures.judge_vs_human(RESULTS["judge_vs_human"]["matrix"], tmp_path / "j.png").exists()
    assert figures.frontier(dict(RESULTS, head_to_head=[]), models, tmp_path / "x.png") is None


def test_readme_renders_every_number_from_results(tmp_path):
    path = tmp_path / "README.md"
    readme.write(path, RESULTS)
    text = path.read_text()
    assert "I preferred **m1** in\n**60%** of pairs (95% CI 45% to 75%), and it\nwas also the cheapest" in text
    assert "| Human win rate (95% CI) | **60%** (45% to 75%) | **40%** (25% to 55%) |" in text
    assert "agreement 70% on 30 eval pairs" in text
    assert "it agreed 90% of the time" in text
    assert "{{" not in text and "{%" not in text


def test_project_report_renders(tmp_path):
    path = tmp_path / "PROJECT_REPORT.md"
    readme.write(path, RESULTS, readme.DOCUMENTS["docs/PROJECT_REPORT.md"])
    text = path.read_text()
    assert "| At least 3 features | 300 | 30% |" in text
    assert "$1.00 was the six\n  generation runs (640 ads)" in text
    assert "{{" not in text and "{%" not in text


def test_readme_fails_on_a_missing_field(tmp_path):
    broken = {k: v for k, v in RESULTS.items() if k != "data"}
    with pytest.raises(Exception, match="data"):
        readme.write(tmp_path / "README.md", broken)


def test_win_rate_and_kappa():
    verdicts = [
        {"product_id": "p1", "model_a": "m1", "model_b": "m2", "outcome": "a"},
        {"product_id": "p2", "model_a": "m2", "model_b": "m1", "outcome": "a"},
        {"product_id": "p3", "model_a": "m1", "model_b": "m2", "outcome": "tie"},
    ]
    assert win_rate(verdicts, "m1")["win_rate"] == 0.5
    assert cohen_kappa(["a", "b", "a"], ["a", "b", "a"]) == 1.0
    assert cohen_kappa(["a", "a"], ["a", "a"]) is None
