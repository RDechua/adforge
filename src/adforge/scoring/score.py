"""Apply the rule checks to every generated ad and every canary.

Writes data/metrics/rules_v1.parquet, one row per (ad, metric). The file is
rebuilt from the run files each time, so rescoring never duplicates rows.

    uv run python -m adforge.scoring.score
"""

import json

import duckdb
import pandas as pd

from adforge.datasets.export import dataset_dir
from adforge.generate.prompt import parse_ad
from adforge.ids import git_sha
from adforge.scoring.rules import METRIC_VERSION, check_ad
from adforge.settings import get_settings


def briefs(con: duckdb.DuckDBPyConnection, dataset_versions: list[str]) -> dict[tuple[str, str], str]:
    settings = get_settings()
    out = {}
    for version in dataset_versions:
        path = dataset_dir(settings, version) / "data.parquet"
        for product_id, brief in con.execute(
            f"select product_id, brief_text from read_parquet('{path}')"
        ).fetchall():
            out[(version, product_id)] = brief
    return out


def load_ads(con: duckdb.DuckDBPyConnection) -> list[dict]:
    settings = get_settings()
    ads = []
    if list(settings.runs_dir.glob("*/batch_*.parquet")):
        rows = con.execute(
            f"select generation_id, product_id, dataset_version, raw_text "
            f"from read_parquet('{settings.runs_dir}/*/batch_*.parquet', union_by_name = true)"
        ).fetchall()
        ads += [
            {"ad_id": g, "ad_source": "generation", "product_id": p, "dataset_version": d, "ad": parse_ad(t)}
            for g, p, d, t in rows
        ]
    canary_path = dataset_dir(settings, "canary_v1") / "data.parquet"
    if canary_path.exists():
        rows = con.execute(
            f"select canary_id, product_id, headline, description, cta from read_parquet('{canary_path}')"
        ).fetchall()
        ads += [
            {
                "ad_id": c,
                "ad_source": "canary",
                "product_id": p,
                "dataset_version": "eval_dev_v1",
                "ad": {"headline": h, "description": d, "cta": cta},
            }
            for c, p, h, d, cta in rows
        ]
    return ads


def main() -> None:
    settings = get_settings()
    con = duckdb.connect()
    ads = load_ads(con)
    brief_by_key = briefs(con, sorted({a["dataset_version"] for a in ads}))
    sha = git_sha()
    rows = []
    for a in ads:
        brief = brief_by_key[(a["dataset_version"], a["product_id"])]
        for m in check_ad(a["ad"], brief):
            rows.append(
                {
                    "ad_id": a["ad_id"],
                    "ad_source": a["ad_source"],
                    "metric_name": m["metric_name"],
                    "metric_version": METRIC_VERSION,
                    "value_bool": m["value_bool"],
                    "value_num": m["value_num"],
                    "details_json": json.dumps(m["details"]),
                    "git_sha": sha,
                }
            )
    out = settings.data_dir / "metrics" / f"{METRIC_VERSION}.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".parquet.tmp")
    con.register("metric_rows", pd.DataFrame(rows))
    con.execute(f"copy (select * from metric_rows order by ad_id, metric_name) to '{tmp}' (format parquet)")
    tmp.replace(out)
    n_ads = len({r["ad_id"] for r in rows})
    print(f"scored {n_ads} ads ({len(rows)} metric rows) -> {out.relative_to(settings.out_root)}")


if __name__ == "__main__":
    main()
