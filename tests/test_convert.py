import duckdb
import pytest

from adforge import config
from adforge.ingest.convert import QuarantineError, convert_category
from adforge.settings import FIXTURE_DIR


def test_convert_fixture_quarantines_bad_rows(tmp_path):
    results = convert_category(
        "All_Beauty",
        FIXTURE_DIR / "meta_All_Beauty.jsonl",
        FIXTURE_DIR / "All_Beauty.jsonl",
        tmp_path / "parquet",
        tmp_path / "quarantine",
        config.load("pipeline")["ingest"],
    )
    reviews = next(r for r in results if r.kind == "reviews")
    assert reviews.rows_quarantined == 2
    assert reviews.rows_out == reviews.rows_validated - 2
    con = duckdb.connect()
    reasons = sorted(
        r[0]
        for r in con.execute(
            f"select reason from read_parquet('{tmp_path}/quarantine/reviews/*/*.parquet')"
        ).fetchall()
    )
    assert reasons == ["helpful_vote: greater_than_or_equal_to(0)", "rating: in_range(1, 5)"]
    texts = [r[0] for r in con.execute(f"select text from read_parquet('{reviews.parquet_path}')").fetchall()]
    assert not any("@example.com" in t or "555-123-4567" in t or "https://" in t for t in texts)
    assert not list(tmp_path.rglob("*.tmp"))


def test_convert_fails_above_quarantine_threshold(tmp_path):
    cfg = dict(config.load("pipeline")["ingest"], max_quarantine_share=0.001)
    with pytest.raises(QuarantineError):
        convert_category(
            "All_Beauty",
            FIXTURE_DIR / "meta_All_Beauty.jsonl",
            FIXTURE_DIR / "All_Beauty.jsonl",
            tmp_path / "parquet",
            tmp_path / "quarantine",
            cfg,
        )
    assert not (tmp_path / "parquet" / "reviews").exists()
