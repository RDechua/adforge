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
    "rates": [
        {
            "model": "m1",
            "n_ads": 120,
            "format_ok": 0.9,
            "unsupported_numbers": 0.05,
            "policy_rules": 0.02,
            "n_judged": 30,
            "hallucination": 0.1,
            "policy_judge": 0.03,
        }
    ],  # fmt: skip
    "judge_vs_human": {
        "n_pairs": 30,
        "agreement": 0.7,
        "kappa": 0.45,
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
            "pass": True,
        }
    ],  # fmt: skip
    "spend_usd": {"gpu": 1.23, "judge": 0.4},
}


def test_figures_render(tmp_path):
    models = ["m1", "m2"]
    assert figures.frontier(RESULTS, models, tmp_path / "f.png").stat().st_size > 1000
    assert figures.leaderboard(RESULTS, models, tmp_path / "l.png").exists()
    assert figures.cost_per_cell(RESULTS, models, tmp_path / "c.png").exists()
    assert figures.judge_vs_human(RESULTS["judge_vs_human"]["matrix"], tmp_path / "j.png").exists()
    assert figures.frontier(dict(RESULTS, head_to_head=[]), models, tmp_path / "x.png") is None


def test_readme_section_is_replaced(tmp_path):
    path = tmp_path / "README.md"
    path.write_text(f"# T\n\nintro\n\n{readme.START}\nold numbers\n{readme.END}\n\nfooter\n")
    readme.update(path, RESULTS)
    text = path.read_text()
    assert "old numbers" not in text and "intro" in text and "footer" in text
    assert "| m1 | 30 | 60% | 45% to 75% |" in text
    assert "agreement 70% on 30 eval pairs" in text


def test_win_rate_and_kappa():
    verdicts = [
        {"product_id": "p1", "model_a": "m1", "model_b": "m2", "outcome": "a"},
        {"product_id": "p2", "model_a": "m2", "model_b": "m1", "outcome": "a"},
        {"product_id": "p3", "model_a": "m1", "model_b": "m2", "outcome": "tie"},
    ]
    assert win_rate(verdicts, "m1")["win_rate"] == 0.5
    assert cohen_kappa(["a", "b", "a"], ["a", "b", "a"]) == 1.0
    assert cohen_kappa(["a", "a"], ["a", "a"]) is None
