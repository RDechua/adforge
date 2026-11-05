"""Collect every readout number into one dict, the source of results.json and the README.

Each section returns None (or an empty list) when its inputs don't exist yet, so the
report runs on the fixture and at any stage of a real run.
"""

import csv
import json
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from adforge import config
from adforge.analysis.bradley_terry import rank
from adforge.ids import git_sha
from adforge.judge.prompt import PROMPT_VERSION
from adforge.labeling.agreement import krippendorff_nominal
from adforge.report.stats import cohen_kappa, win_rate
from adforge.settings import Settings

RULES = ["json_valid", "len_headline_ok", "len_description_ok", "cta_valid", "style_ok"]


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def read_parquet(con: duckdb.DuckDBPyConnection, path: Path) -> list[dict]:
    return con.execute(f"select * from read_parquet('{path}')").df().to_dict("records") if path.exists() else []


def table(con: duckdb.DuckDBPyConnection, name: str) -> list[dict]:
    exists = con.execute("select count(*) from information_schema.tables where table_name = ?", [name]).fetchone()[0]
    return con.execute(f"select * from {name}").df().to_dict("records") if exists else []


def models_under_test(settings: Settings) -> list[str]:
    return config.load("labeling")["models"]["fixture" if settings.is_fixture else "full"]


def gpu_cells(con: duckdb.DuckDBPyConnection, eval_dataset: str) -> list[dict]:
    rows = [r for r in table(con, "mart_gpu_cost_efficiency") if r["dataset_version"] == eval_dataset]
    return [
        {
            "model": r["model_id"],
            "gpu": r["gpu"],
            "device": r["device_name_verified"],
            "n_ads": int(r["n_generations"]),
            "tok_per_s": round(r["output_tok_per_s"], 1),
            "cold_start_s": round(r["cold_start_s"], 1),
            "usd_per_1k_all_in": round(r["usd_per_1k_ads_all_in"], 4),
            "usd_per_1k_steady": round(r["usd_per_1k_ads_steady"], 4),
            "cost_is_actual": bool(r["cost_is_actual"]),
        }
        for r in sorted(rows, key=lambda r: (r["model_id"], r["gpu"]))
    ]


def rates(con: duckdb.DuckDBPyConnection, models: list[str], eval_dataset: str, ad_flags: list[dict]) -> list[dict]:
    """Per model on the eval set: format pass rate and rule policy rate over all its eval ads,
    plus judge hallucination and policy rates over the ads the judge saw."""
    metrics = table(con, "fct_auto_metric")
    generations = {g["generation_id"]: g for g in table(con, "fct_generation") if g["dataset_version"] == eval_dataset}
    by_ad: dict[str, dict[str, bool]] = {}
    for m in metrics:
        if m["ad_id"] in generations:
            by_ad.setdefault(m["ad_id"], {})[m["metric_name"]] = bool(m["value_bool"])
    judged = {f["ad_id"]: f for f in ad_flags}
    out = []
    for model in models:
        ads = [a for a, g in generations.items() if g["model_id"] == model and a in by_ad]
        if not ads:
            continue
        format_ok = [all(by_ad[a].get(r, False) for r in RULES) for a in ads]
        headline_ok = [by_ad[a].get("len_headline_ok", False) for a in ads]
        description_ok = [by_ad[a].get("len_description_ok", False) for a in ads]
        rule_policy = [not by_ad[a].get("policy_ok", True) for a in ads]
        numbers_bad = [not by_ad[a].get("numbers_consistent", True) for a in ads]
        seen = [judged[a] for a in ads if a in judged]
        out.append(
            {
                "model": model,
                "n_ads": len(ads),
                "format_ok": round(sum(format_ok) / len(ads), 4),
                "headline_ok": round(sum(headline_ok) / len(ads), 4),
                "description_ok": round(sum(description_ok) / len(ads), 4),
                "policy_rules": round(sum(rule_policy) / len(ads), 4),
                "unsupported_numbers": round(sum(numbers_bad) / len(ads), 4),
                "n_judged": len(seen),
                "hallucination": round(sum(f["hallucination"] for f in seen) / len(seen), 4) if seen else None,
                "policy_judge": round(sum(f["policy_flag"] for f in seen) / len(seen), 4) if seen else None,
            }
        )
    return out


def leaderboard(verdicts: list[dict]) -> tuple[list[dict], dict | None]:
    rows = [
        (v["product_id"], v["model_a"], v["model_b"], v["outcome"]) for v in verdicts if v["model_a"] != v["model_b"]
    ]
    if not rows:
        return [], None
    result = rank(rows, bootstrap=1000, prior=1.0, seed=0)
    return result["models"], result


def rater(labels: list[dict], repeats: list[dict]) -> dict | None:
    pass1 = [r for r in labels if r["operator_id"] == "pass1"]
    if not pass1:
        return None
    gold = [r for r in pass1 if r["is_gold"] in ("1", "True", "true")]
    sides = [r["side"] for r in labels if r["side"] in ("left", "right")]
    units: dict[str, list[str]] = {}
    for r in repeats:
        units.setdefault(r["item_id"], []).append(r["outcome"])
    alpha, n_items = krippendorff_nominal(units)
    pairs = [v for v in units.values() if len(v) == 2]
    durations = sorted(int(r["duration_ms"]) for r in labels)
    return {
        "labels": len(labels),
        "pass1_labels": len(pass1),
        "gold_n": len(gold),
        "gold_accuracy": round(sum(r["gold_correct"] == "1" for r in gold) / len(gold), 4) if gold else None,
        "self_alpha": round(alpha, 4) if alpha is not None else None,
        "self_agreement": round(sum(a == b for a, b in pairs) / len(pairs), 4) if pairs else None,
        "repeat_items": n_items,
        "left_share": round(sides.count("left") / len(sides), 4) if sides else None,
        "median_seconds": round(durations[len(durations) // 2] / 1000, 1) if durations else None,
    }


def judge_vs_human(human: list[dict], judge: list[dict]) -> dict | None:
    """Agreement on the eval pairs both rated, plus the judge's position inconsistency on every pair it judged."""
    complete = [j for j in judge if j["complete"]]
    if not complete:
        return None
    by_pair = {(j["gen_a_id"], j["gen_b_id"]): j for j in complete}
    matched = [(h["outcome"], by_pair[(h["gen_a_id"], h["gen_b_id"])]) for h in human
               if (h["gen_a_id"], h["gen_b_id"]) in by_pair]  # fmt: skip
    kappa = cohen_kappa([h for h, _ in matched], [j["verdict"] for _, j in matched]) if matched else None
    matrix: dict[str, dict[str, int]] = {}
    for h, j in matched:
        matrix.setdefault(h, {})[j["verdict"]] = matrix.get(h, {}).get(j["verdict"], 0) + 1
    # Pairs where both picked a winner, and judge ties split by cause (a real tie vs the two orders disagreeing).
    decisive = [(h, j["verdict"]) for h, j in matched if h != "tie" and j["verdict"] != "tie"]
    judge_ties = [j for _, j in matched if j["verdict"] == "tie"]
    return {
        "n_pairs": len(matched),
        "agreement": round(sum(h == j["verdict"] for h, j in matched) / len(matched), 4) if matched else None,
        "kappa": round(kappa, 4) if kappa is not None else None,
        "n_decisive": len(decisive),
        "decisive_agreement": round(sum(h == j for h, j in decisive) / len(decisive), 4) if decisive else None,
        "judge_ties": len(judge_ties),
        "judge_ties_from_order_flip": sum(not j["position_consistent"] for j in judge_ties),
        "n_judged_pairs": len(complete),
        "position_inconsistency": round(sum(not j["position_consistent"] for j in complete) / len(complete), 4),
        "matrix": matrix,
    }


def rules_vs_human(con: duckdb.DuckDBPyConnection, human: list[dict], min_n: int = 5) -> list[dict]:
    """For each rule: human win share of eval ads that pass it vs ads that fail it."""
    by_ad: dict[str, dict[str, bool]] = {}
    for m in table(con, "fct_auto_metric"):
        by_ad.setdefault(m["ad_id"], {})[m["metric_name"]] = bool(m["value_bool"])
    outcomes = []
    for h in human:
        score_a = {"a": 1.0, "b": 0.0, "tie": 0.5}[h["outcome"]]
        outcomes += [(h["gen_a_id"], score_a), (h["gen_b_id"], 1.0 - score_a)]
    out = []
    for rule in [*RULES, "numbers_consistent", "policy_ok"]:
        passing = [s for ad, s in outcomes if by_ad.get(ad, {}).get(rule) is True]
        failing = [s for ad, s in outcomes if by_ad.get(ad, {}).get(rule) is False]
        if len(passing) >= min_n and len(failing) >= min_n:
            out.append(
                {
                    "rule": rule,
                    "n_pass": len(passing),
                    "n_fail": len(failing),
                    "win_share_pass": round(sum(passing) / len(passing), 4),
                    "win_share_fail": round(sum(failing) / len(failing), 4),
                }
            )
    return out


def data_summary(con: duckdb.DuckDBPyConnection) -> dict | None:
    """Eligibility funnel and dataset sizes, so the README never types a count by hand."""
    if not table(con, "dim_product"):
        return None
    funnel = con.execute(
        """
        select
            count(*),
            sum(has_english_title::int),
            sum((has_english_title and is_allowed_type)::int),
            sum((has_english_title and is_allowed_type and has_min_features)::int),
            sum((has_english_title and is_allowed_type and has_min_features and has_price)::int),
            sum((has_english_title and is_allowed_type and has_min_features and has_price and has_min_ratings)::int),
            sum((has_english_title and is_allowed_type and has_min_features and has_price and has_min_ratings
                 and has_brand)::int),
            sum((has_english_title and is_allowed_type and has_min_features and has_price and has_min_ratings
                 and has_brand and brief_length_ok)::int),
            sum(is_eligible::int)
        from int_product_eligibility
        """
    ).fetchall()[0]
    steps = ["products", "english_title", "allowed_type", "min_features", "price", "min_ratings", "brand",
             "brief_length", "eligible"]  # fmt: skip
    datasets = {d["dataset_version"]: int(d["row_count"]) for d in table(con, "dim_dataset_version")}
    ads = con.execute("select dataset_version, count(*) from fct_generation group by 1 order by 1").fetchall()
    reviews = con.execute("select count(*) from stg_reviews").fetchall()[0][0]
    return {
        "funnel": dict(zip(steps, map(int, funnel), strict=True)),
        "reviews_kept": int(reviews),
        "datasets": datasets,
        "ads": {d: int(n) for d, n in ads},
    }


def judge_spend(settings: Settings) -> float:
    cache = settings.data_dir / "judge_cache"
    return (
        round(sum(json.loads(p.read_text())["cost_usd"] for p in cache.rglob("*.json")), 4) if cache.exists() else 0.0
    )


def gpu_spend(spend_path: Path) -> dict:
    """Modal bill: total, the part attributed to generation runs, and overhead (weight downloads, smoke tests)."""
    if not spend_path.exists():
        return {"gpu": None, "gpu_runs": None, "gpu_overhead": None}
    report = json.loads(spend_path.read_text())
    overhead = report["by_run"].get("overhead", 0.0)
    return {"gpu": report["total_usd"], "gpu_runs": round(report["total_usd"] - overhead, 4), "gpu_overhead": overhead}


def build(settings: Settings) -> dict:
    cfg = config.load("labeling")
    eval_dataset = cfg["eval_dataset"]
    con = duckdb.connect(str(settings.warehouse_path), read_only=True)
    metrics = settings.data_dir / "metrics"
    human = read_csv(settings.exports_dir / "human_verdicts.csv")
    labels = read_csv(settings.exports_dir / "labels.csv")
    repeats = read_csv(settings.exports_dir / "labels_repeats.csv")
    for h in human:  # attach generation ids so judge and human verdicts can be matched
        item = next((r for r in labels if r["item_id"] == h["item_id"]), None)
        h["gen_a_id"], h["gen_b_id"] = (item["gen_a_id"], item["gen_b_id"]) if item else (None, None)
    judge = read_parquet(con, metrics / f"{PROMPT_VERSION}_eval_gold_verdicts.parquet")
    judge_eval = [j for j in judge if j["kind"] == "eval"]
    ad_flags = read_parquet(con, metrics / f"{PROMPT_VERSION}_eval_gold_ad_flags.parquet")
    board, bt_full = leaderboard(human)
    models = models_under_test(settings)
    gate_path = settings.reports_dir / "canary_gate.json"
    spend_path = settings.reports_dir / "spend_gpu.json"
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_sha": git_sha(),
        "dataset_versions": {d["dataset_version"]: d["content_hash"] for d in table(con, "dim_dataset_version")},
        "leaderboard": board,
        "head_to_head": [win_rate(human, m) for m in models] if human else [],
        "judge_head_to_head": [
            win_rate([dict(j, outcome=j["verdict"]) for j in judge_eval if j["complete"]], m) for m in models
        ]
        if judge_eval
        else [],  # fmt: skip
        "gpu_cells": gpu_cells(con, eval_dataset),
        "rates": rates(con, models, eval_dataset, ad_flags),
        "judge_vs_human": judge_vs_human(human, judge),
        "rules_vs_human": rules_vs_human(con, human),
        "rater": rater(labels, repeats),
        "data": data_summary(con),
        "canary_gate": json.loads(gate_path.read_text()) if gate_path.exists() else [],
        "spend_usd": gpu_spend(spend_path) | {"judge": judge_spend(settings)},
        "bt_detail": bt_full,
    }
