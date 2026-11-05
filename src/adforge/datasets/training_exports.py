"""Training-set exports built from the judge and human labels (no model is trained here).

- prefs_v1: judge-labeled preference pairs on train_pool_v1. A pair is kept only when both
  judge orders agreed on a winner; ties and position-inconsistent pairs are dropped.
- sft_v1: per train product, the best ad that passes every rule check (most judge wins, then shorter).
- human_eval_v1: pass-1 human labels on eval_test_v1, with the pass-2 repeats marked separately.

    uv run python -m adforge.datasets.training_exports
"""

import json

import duckdb
import pandas as pd

from adforge import config
from adforge.datasets.export import dataset_dir, export_table
from adforge.judge.prompt import PROMPT_VERSION
from adforge.labeling.db import connect
from adforge.pairs import train_pairs
from adforge.scoring.rules import METRIC_VERSION
from adforge.settings import get_settings

PREFS_DEV_SALT = "prefs_v1"
PROMPT_NOTE = "Prompts are brief_v1 product briefs, which can quote up to two short reviews (contact details removed)."

CARDS = {
    "prefs_v1": {
        "purpose": "Preference pairs (prompt, chosen, rejected) for reward modeling or DPO.",
        "drawn_from": "judge verdicts on two random ad pairs per train_pool_v1 product, both orders agreeing",
        "fields": "pair_id, product_id, brand_key, prompt, chosen, rejected, source, judge_model, "
        "judge_prompt_version, split, category",
        "labels": "Pairwise judge verdicts, judged in both orders; a pair is kept only when the orders agree.",
        "limits": "Judge labels carry judge bias. " + PROMPT_NOTE,
    },
    "sft_v1": {
        "purpose": "Supervised fine-tuning examples: one rule-clean, judge-preferred ad per product.",
        "drawn_from": "the train_pool_v1 ad with the most judge wins among those passing every rule check",
        "fields": "product_id, prompt, completion, judge_wins, category",
        "labels": "Selected by rule checks and judge wins, not by a human.",
        "limits": "Judge labels carry judge bias; products with no rule-clean ad are left out. " + PROMPT_NOTE,
    },
    "human_eval_v1": {
        "purpose": "Human pairwise labels on eval_test_v1 for checking models and the judge.",
        "drawn_from": "one rater's pass-1 labels plus blind pass-2 repeats of 10 pairs",
        "fields": "item_id, product_id, gen_a_id, gen_b_id, model_a, model_b, pass, repeat_of, outcome, "
        "flag_unsupported_a, flag_unsupported_b, flag_policy_a, flag_policy_b, guideline_version, category",
        "labels": "One rater, guidelines v1, canonical outcomes (a, b, tie relative to sorted generation IDs). "
        "Gold pairs are excluded; self-consistency is in reports/consistency.json.",
        "limits": "A single rater and 30 pairs: a demonstration, not a benchmark.",
    },
}


def ad_json(ad: dict) -> str:
    return json.dumps({k: ad[k] for k in ("headline", "description", "cta")})


def judge_frames(con: duckdb.DuckDBPyConnection) -> tuple[list[dict], dict[str, dict]]:
    """Train pairs (with ads) and their verdicts by pair_id."""
    settings = get_settings()
    cfg = config.load("judge")
    pairs = train_pairs(con, cfg["seed"])
    verdict_path = settings.data_dir / "metrics" / f"judge_{PROMPT_VERSION}_train_verdicts.parquet"
    rows = con.execute(f"select * from read_parquet('{verdict_path}')").df().to_dict("records")
    return pairs, {r["pair_id"]: r for r in rows}


def prefs_rows(pairs: list[dict], verdicts: dict[str, dict], brands: dict[str, tuple[str, str]], judge_model: str):
    out = []
    for p in pairs:
        v = verdicts.get(p["pair_id"])
        if not v or not v["position_consistent"] or v["verdict"] not in ("a", "b"):
            continue
        chosen, rejected = (p["ad_a"], p["ad_b"]) if v["verdict"] == "a" else (p["ad_b"], p["ad_a"])
        brand_key, category = brands[p["product_id"]]
        out.append(
            {
                "pair_id": p["pair_id"],
                "product_id": p["product_id"],
                "brand_key": brand_key,
                "category": category,
                "prompt": p["brief_text"],
                "chosen": ad_json(chosen),
                "rejected": ad_json(rejected),
                "source": "judge",
                "judge_model": judge_model,
                "judge_prompt_version": PROMPT_VERSION,
            }
        )
    return out


def sft_rows(pairs: list[dict], verdicts: dict[str, dict], rule_clean: set[str], categories: dict[str, str]):
    wins: dict[str, float] = {}
    ads: dict[str, list[tuple[str, dict]]] = {}
    for p in pairs:
        for side in ("a", "b"):
            ad_id = p[f"gen_{side}_id"]
            ads.setdefault(p["product_id"], [])
            if ad_id not in {a for a, _ in ads[p["product_id"]]}:
                ads[p["product_id"]].append((ad_id, p[f"ad_{side}"]))
            wins.setdefault(ad_id, 0.0)
        v = verdicts.get(p["pair_id"])
        if v and v["position_consistent"] and v["verdict"] in ("a", "b"):
            wins[p[f"gen_{v['verdict']}_id"]] += 1
    out = []
    brief = {p["product_id"]: p["brief_text"] for p in pairs}
    for product_id in sorted(ads):
        clean = [(ad_id, ad) for ad_id, ad in ads[product_id] if ad_id in rule_clean]
        if not clean:
            continue
        ad_id, ad = min(clean, key=lambda t: (-wins[t[0]], len(t[1]["headline"]) + len(t[1]["description"]), t[0]))
        out.append(
            {
                "product_id": product_id,
                "generation_id": ad_id,
                "category": categories[product_id],
                "prompt": brief[product_id],
                "completion": ad_json(ad),
                "judge_wins": wins[ad_id],
            }
        )
    return out


def human_rows(labels_db) -> list[dict]:
    rows = labels_db.execute(
        """
        select i.item_id, i.product_id, i.gen_a_id, i.gen_b_id, i.model_a, i.model_b, l.pass, i.repeat_of,
               l.outcome, l.flag_unsupported_a, l.flag_unsupported_b, l.flag_policy_a, l.flag_policy_b,
               l.guideline_version
        from labels l join items i using (item_id)
        where i.kind in ('eval', 'repeat')
        order by l.label_id
        """
    ).fetchall()
    return [dict(r) for r in rows]


def main() -> None:
    settings = get_settings()
    con = duckdb.connect()
    judge_model = config.load("judge")["model"]
    train_path = dataset_dir(settings, "train_pool_v1") / "data.parquet"
    eval_path = dataset_dir(settings, "eval_test_v1") / "data.parquet"
    products = con.execute(
        f"select product_id, brand_key, category from read_parquet(['{train_path}', '{eval_path}'])"
    ).fetchall()
    brands = {p: (b, c) for p, b, c in products}
    categories = {p: c for p, _, c in products}

    pairs, verdicts = judge_frames(con)
    prefs = prefs_rows(pairs, verdicts, brands, judge_model)
    # A tenth of brands go to dev, by md5 bucket, so no brand is in both splits of the export.
    for row in prefs:
        bucket = duckdb.sql(f"select substr(md5('{row['brand_key']}{PREFS_DEV_SALT}'), 1, 2)").fetchone()[0]
        row["split"] = "dev" if bucket < "1a" else "train"
    metrics_path = settings.data_dir / "metrics" / f"{METRIC_VERSION}.parquet"
    rule_clean = {
        r[0]
        for r in con.execute(
            f"select ad_id from read_parquet('{metrics_path}') group by ad_id having bool_and(value_bool)"
        ).fetchall()
    }
    sft = sft_rows(pairs, verdicts, rule_clean, categories)

    labels_db = connect(settings.data_dir / "labels.sqlite")
    human = human_rows(labels_db)
    for row in human:
        row["category"] = categories[row["product_id"]]

    for name, rows, id_column in (
        ("prefs_v1", prefs, "pair_id"),
        ("sft_v1", sft, "product_id"),
        ("human_eval_v1", human, "item_id || '|' || pass"),
    ):
        if not rows:
            print(f"{name}: no rows yet, skipped")
            continue
        con.register("export_rows", pd.DataFrame(rows))
        export_table(
            con,
            settings,
            name,
            "select * from export_rows",
            id_column,
            source_model="adforge.datasets.training_exports",
            salt=PREFS_DEV_SALT if name == "prefs_v1" else None,
            card_spec=CARDS[name],
        )
        con.unregister("export_rows")


if __name__ == "__main__":
    main()
