"""Freeze sampled datasets as versioned folders: data.parquet, manifest.json, DATACARD.md.

A version is immutable. If the warehouse would now produce different IDs for a
version that already has a manifest, the export fails and the fix is a new version.
On a fresh checkout (manifest committed, data.parquet git-ignored) the data is
rebuilt from the warehouse, and the content hash proves it is the same set.

    uv run python -m adforge.datasets.export
"""

import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from adforge.config import dbt_vars
from adforge.datasets.cards import render_card
from adforge.ids import git_sha
from adforge.settings import Settings, get_settings

SAMPLED = ["eval_test_v1", "eval_dev_v1", "train_pool_v1"]


class DatasetChangedError(RuntimeError):
    pass


def split_version(dataset_version: str) -> tuple[str, int]:
    match = re.fullmatch(r"(.+)_v(\d+)", dataset_version)
    if not match:
        raise ValueError(f"dataset name must end in _v<N>: {dataset_version}")
    return match.group(1), int(match.group(2))


def content_hash(ids: list[str]) -> str:
    """SHA-256 of the sorted IDs joined by newlines."""
    return hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest()


def dataset_dir(settings: Settings, dataset_version: str) -> Path:
    name, version = split_version(dataset_version)
    return settings.datasets_dir / name / f"v{version}"


def export_table(
    con: duckdb.DuckDBPyConnection,
    settings: Settings,
    dataset_version: str,
    query: str,
    id_column: str,
    source_model: str,
    salt: str | None,
    card_spec: dict | None = None,
    stratum_column: str = "category",
) -> dict:
    folder = dataset_dir(settings, dataset_version)
    data_path = folder / "data.parquet"
    manifest_path = folder / "manifest.json"
    ids = [row[0] for row in con.execute(f"select {id_column} from ({query})").fetchall()]
    new_hash = content_hash(ids)

    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text())
        if manifest["content_hash"] != new_hash:
            raise DatasetChangedError(
                f"{dataset_version} is frozen with hash {manifest['content_hash'][:12]}, but the warehouse "
                f"now gives {new_hash[:12]}. Create a new version instead of changing this one."
            )
        if not data_path.exists():
            folder.mkdir(parents=True, exist_ok=True)
            con.execute(f"copy ({query} order by {id_column}) to '{data_path}' (format parquet)")
            print(f"{dataset_version}: restored data.parquet (hash matches the frozen manifest)")
        else:
            print(f"{dataset_version}: frozen, unchanged ({len(ids)} rows)")
        return manifest

    folder.mkdir(parents=True, exist_ok=True)
    con.execute(f"copy ({query} order by {id_column}) to '{data_path}' (format parquet)")
    strata = con.execute(f"select {stratum_column}, count(*) from ({query}) group by 1 order by 1").fetchall()
    name, version = split_version(dataset_version)
    manifest = {
        "name": name,
        "version": version,
        "dataset_version": dataset_version,
        "row_count": len(ids),
        "stratum_column": stratum_column,
        "rows_per_stratum": dict(strata),
        "id_column": id_column,
        "content_hash": new_hash,
        "source_model": source_model,
        "salt": salt,
        "git_sha": git_sha(),
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    (folder / "DATACARD.md").write_text(render_card(dataset_version, manifest, card_spec))
    print(f"{dataset_version}: wrote {len(ids)} rows, hash {new_hash[:12]}")
    return manifest


def main() -> None:
    settings = get_settings()
    salt = dbt_vars()["sample_salt"]
    con = duckdb.connect(str(settings.warehouse_path))
    for dataset_version in SAMPLED:
        model = f"ds_{dataset_version}"
        export_table(con, settings, dataset_version, f"select * from {model}", "product_id", model, salt)
    con.close()


if __name__ == "__main__":
    main()
