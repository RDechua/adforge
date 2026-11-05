"""The ad pairs that get judged and rated, defined once so the judge and the rating app see the same pairs.

Every pair is stored in canonical order: gen_a_id < gen_b_id. "a" and "b" outcomes
always refer to that order, never to where an ad was shown.
"""

import json
import random

import duckdb

from adforge import config
from adforge.datasets.export import dataset_dir
from adforge.generate.prompt import parse_ad
from adforge.ids import md5_id
from adforge.settings import get_settings

TRAIN_PAIRS_PER_PRODUCT = 2


def as_ad(raw_text: str) -> dict:
    """The parsed ad; invalid output is shown as-is so it can lose on its merits."""
    return parse_ad(raw_text) or {"headline": raw_text[:120], "description": "", "cta": ""}


def make_pair(kind: str, product_id: str, brief: str, x: tuple, y: tuple, **extra) -> dict:
    """x and y are (ad_id, model_id, ad dict); the pair is put in canonical order."""
    (a_id, a_model, a_ad), (b_id, b_model, b_ad) = sorted([x, y], key=lambda t: t[0])
    return {
        "pair_id": md5_id(a_id, b_id)[:16],
        "kind": kind,
        "product_id": product_id,
        "brief_text": brief,
        "gen_a_id": a_id,
        "gen_b_id": b_id,
        "model_a": a_model,
        "model_b": b_model,
        "ad_a": a_ad,
        "ad_b": b_ad,
        **extra,
    }


def successful_runs() -> list[dict]:
    runs = [json.loads(p.read_text()) for p in sorted(get_settings().runs_dir.glob("*/run.json"))]
    return [r for r in runs if r["status"] == "success"]


def pick_runs(models: list[str], gpus: list[str], dataset: str) -> tuple[str, dict[str, str]]:
    """The first GPU in gpus with a successful run of dataset for every model."""
    runs = successful_runs()
    for gpu in gpus:
        found = {r["model_key"]: r["run_id"] for r in runs if r["gpu"] == gpu and r["dataset_version"] == dataset}
        if all(m in found for m in models):
            return gpu, {m: found[m] for m in models}
    raise SystemExit(f"no GPU in {gpus} has successful {dataset} runs for all of {models}")


def briefs(con: duckdb.DuckDBPyConnection, dataset: str) -> dict[str, str]:
    path = dataset_dir(get_settings(), dataset) / "data.parquet"
    return dict(con.execute(f"select product_id, brief_text from read_parquet('{path}')").fetchall())


def generations(con: duckdb.DuckDBPyConnection, run_ids: list[str]) -> list[tuple]:
    """(product_id, model_key, variant_idx, generation_id, raw_text) for the given runs."""
    return con.execute(
        f"""
        select product_id, model_key, variant_idx, generation_id, raw_text
        from read_parquet('{get_settings().runs_dir}/*/batch_*.parquet', union_by_name = true)
        where run_id in (select unnest(?))
        order by product_id, model_key, variant_idx
        """,
        [run_ids],
    ).fetchall()


def model_profile() -> str:
    return "fixture" if get_settings().is_fixture else "full"


def eval_pairs(con: duckdb.DuckDBPyConnection) -> tuple[list[dict], dict]:
    """Model A variant 0 vs model B variant 0 for every eval product."""
    cfg = config.load("labeling")
    gpu, run_ids = pick_runs(cfg["models"][model_profile()], cfg["gpu_preference"], cfg["eval_dataset"])
    brief_by_product = briefs(con, cfg["eval_dataset"])
    first = {}
    for product_id, model_key, variant_idx, generation_id, raw_text in generations(con, list(run_ids.values())):
        if variant_idx == 0:
            first.setdefault(product_id, []).append((generation_id, model_key, as_ad(raw_text)))
    pairs = [make_pair("eval", p, brief_by_product[p], *first[p]) for p in sorted(brief_by_product)]
    return pairs, {"eval_gpu": gpu, "eval_runs": run_ids}


def gold_pairs(con: duckdb.DuckDBPyConnection) -> list[dict]:
    """Each flawed canary against the clean canary for the same brief; gold_outcome names the clean one."""
    settings = get_settings()
    rows = con.execute(
        f"""
        select canary_id, product_id, error_type, headline, description, cta
        from read_parquet('{dataset_dir(settings, "canary_v1") / "data.parquet"}')
        order by canary_id
        """
    ).fetchall()
    brief_by_product = briefs(con, "eval_dev_v1")
    clean = {r[1]: r for r in rows if r[2] == "clean"}
    pairs = []
    for canary_id, product_id, error_type, headline, description, cta in rows:
        if error_type == "clean":
            continue
        c = clean[product_id]
        flawed = (canary_id, "canary", {"headline": headline, "description": description, "cta": cta})
        good = (c[0], "canary", {"headline": c[3], "description": c[4], "cta": c[5]})
        pair = make_pair("gold", product_id, brief_by_product[product_id], flawed, good, error_type=error_type)
        pair["gold_outcome"] = "a" if pair["gen_a_id"] == c[0] else "b"
        pairs.append(pair)
    return pairs


def train_pairs(con: duckdb.DuckDBPyConnection, seed: int) -> list[dict]:
    """Two random distinct pairs per train-pool product, from all ads both models made for it on L4."""
    cfg = config.load("labeling")
    gpu = "mock" if get_settings().is_fixture else "L4"
    _, run_ids = pick_runs(cfg["models"][model_profile()], [gpu], "train_pool_v1")
    brief_by_product = briefs(con, "train_pool_v1")
    ads: dict[str, list[tuple]] = {}
    for product_id, model_key, _, generation_id, raw_text in generations(con, list(run_ids.values())):
        ads.setdefault(product_id, []).append((generation_id, model_key, as_ad(raw_text)))
    rng = random.Random(seed)
    pairs = []
    for product_id in sorted(brief_by_product):
        options = [(x, y) for i, x in enumerate(ads[product_id]) for y in ads[product_id][i + 1 :]]
        for x, y in rng.sample(options, TRAIN_PAIRS_PER_PRODUCT):
            pairs.append(make_pair("train", product_id, brief_by_product[product_id], x, y))
    return pairs
