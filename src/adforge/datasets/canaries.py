"""Load the hand-written canary ads and freeze them as canary_v1.

Canaries are known answers: 2 ads for each of 5 error types plus one clean ad per
eval_dev_v1 brief. Metrics and the judge must catch them, and the rating app shows
them as hidden gold pairs (each flawed ad against the clean ad for its brief).

    uv run python -m adforge.datasets.canaries
"""

from collections import Counter
from pathlib import Path

import duckdb
import pandas as pd
import yaml

from adforge.datasets.export import dataset_dir, export_table
from adforge.generate.prompt import CTAS
from adforge.ids import md5_id
from adforge.settings import CONFIG_DIR, FIXTURE_DIR, REPO_ROOT, get_settings

DATASET_VERSION = "canary_v1"
ERROR_TYPES = ["wrong_price", "invented_feature", "prohibited_claim", "long_headline", "personal_trait"]
PER_TYPE = 2

CARD = {
    "purpose": "Known-answer ads that test the rule checks and the judge; hidden gold pairs for the rater.",
    "drawn_from": "hand-written on eval_dev_v1 briefs: 2 per error type plus one clean ad per brief",
    "fields": "canary_id, product_id, error_type, headline, description, cta, explanation, dataset_version",
    "labels": "error_type is the label: wrong_price, invented_feature, prohibited_claim, long_headline, "
    "personal_trait, or clean.",
    "source": "Written by hand against eval_dev_v1 briefs (Amazon Reviews 2023 products). No review text.",
    "splits": "All canaries sit on dev-split brands, so they never overlap the test set or the train pool.",
    "limits": "Ten flawed ads can show that a metric catches clear errors, not that it catches subtle ones.",
}


class CanaryError(ValueError):
    pass


def source_path() -> Path:
    return FIXTURE_DIR / "canaries.yaml" if get_settings().is_fixture else CONFIG_DIR / "canaries_v1.yaml"


def validate(canaries: list[dict], dev_ids: set[str]) -> None:
    hosts = {c["product_id"] for c in canaries}
    if not hosts <= dev_ids:
        raise CanaryError(f"canaries on products outside eval_dev_v1: {sorted(hosts - dev_ids)}")
    counts = Counter(c["error_type"] for c in canaries)
    expected = {t: PER_TYPE for t in ERROR_TYPES} | {"clean": len(dev_ids)}
    if counts != expected:
        raise CanaryError(f"expected {expected}, got {dict(counts)}")
    clean_hosts = Counter(c["product_id"] for c in canaries if c["error_type"] == "clean")
    if set(clean_hosts) != dev_ids or max(clean_hosts.values()) != 1:
        raise CanaryError("every eval_dev_v1 brief needs exactly one clean ad")
    for c in canaries:
        if not all(c.get(k) for k in ("headline", "description", "cta", "explanation")):
            raise CanaryError(f"missing field in canary {c}")
        if c["cta"] not in CTAS:
            raise CanaryError(f"cta {c['cta']!r} is not one of {CTAS}")


def load(path: Path, dev_ids: set[str]) -> list[dict]:
    canaries = yaml.safe_load(path.read_text())["canaries"]
    validate(canaries, dev_ids)
    return [
        {
            "canary_id": md5_id(
                DATASET_VERSION, c["product_id"], c["error_type"], c["headline"], c["description"]
            ),
            "product_id": c["product_id"],
            "category": None,
            "error_type": c["error_type"],
            "headline": c["headline"],
            "description": c["description"],
            "cta": c["cta"],
            "explanation": c["explanation"],
            "dataset_version": DATASET_VERSION,
        }
        for c in canaries
    ]


def main() -> None:
    settings = get_settings()
    dev_path = dataset_dir(settings, "eval_dev_v1") / "data.parquet"
    con = duckdb.connect()
    dev = dict(con.execute(f"select product_id, category from read_parquet('{dev_path}')").fetchall())
    rows = load(source_path(), set(dev))
    for row in rows:
        row["category"] = dev[row["product_id"]]
    con.register("canaries", pd.DataFrame(rows))
    export_table(
        con,
        settings,
        DATASET_VERSION,
        "select * from canaries",
        "canary_id",
        source_model=str(source_path().relative_to(REPO_ROOT)),
        salt=None,
        card_spec=CARD,
        stratum_column="error_type",
    )


if __name__ == "__main__":
    main()
