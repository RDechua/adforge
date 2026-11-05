import duckdb
import pytest

from adforge.datasets.export import DatasetChangedError, content_hash, export_table, split_version
from adforge.settings import Settings


def test_split_version():
    assert split_version("eval_test_v1") == ("eval_test", 1)
    with pytest.raises(ValueError):
        split_version("eval_test")


def test_content_hash_ignores_order():
    assert content_hash(["b", "a"]) == content_hash(["a", "b"])


def test_frozen_version_cannot_change(tmp_path, monkeypatch):
    settings = Settings(adforge_target="fixture")
    monkeypatch.setattr(Settings, "datasets_dir", property(lambda self: tmp_path))
    con = duckdb.connect()
    con.execute(
        "create table t as select * "
        "from (values ('p1', 'All_Beauty'), ('p2', 'All_Beauty')) v(product_id, category)"
    )
    spec = {"purpose": "test", "drawn_from": "a table", "fields": "product_id, category", "labels": "None."}
    first = export_table(con, settings, "toy_v1", "select * from t", "product_id", "t", "salt", spec)
    assert first["row_count"] == 2
    assert (tmp_path / "toy" / "v1" / "data.parquet").exists()
    assert "Purpose:** test" in (tmp_path / "toy" / "v1" / "DATACARD.md").read_text()
    again = export_table(con, settings, "toy_v1", "select * from t", "product_id", "t", "salt", spec)
    assert again["content_hash"] == first["content_hash"]
    con.execute("insert into t values ('p3', 'All_Beauty')")
    with pytest.raises(DatasetChangedError):
        export_table(con, settings, "toy_v1", "select * from t", "product_id", "t", "salt", spec)
