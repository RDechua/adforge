"""Land raw files and convert them to Parquet, writing one manifest per run.

uv run python -m adforge.ingest                       # real data (downloads)
ADFORGE_TARGET=fixture uv run python -m adforge.ingest  # synthetic fixture
"""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

from adforge import config
from adforge.ids import git_sha, md5_id
from adforge.ingest.convert import convert_category
from adforge.ingest.download import copy_local, download, sha256_file
from adforge.settings import FIXTURE_DIR, Settings, get_settings


def previous_hashes(manifest_dir: Path) -> dict[str, str]:
    """raw path -> sha256 from every earlier manifest, used to skip repeat downloads."""
    known = {}
    for path in sorted(manifest_dir.glob("*/manifest.json")):
        for entry in json.loads(path.read_text())["files"]:
            known[entry["raw_path"]] = entry["sha256"]
    return known


def land(settings: Settings, category: str, kind: str, known: dict[str, str]) -> tuple[str, Path, str]:
    src = config.load("pipeline")["source"]
    filename = src["meta_file" if kind == "meta" else "reviews_file"].format(category=category)
    raw_dir = settings.data_dir / "raw" / "amazon2023" / kind / f"category={category}"
    if settings.is_fixture:
        local = FIXTURE_DIR / Path(filename).name.removesuffix(".gz")
        dest = raw_dir / local.name
        return str(local.relative_to(FIXTURE_DIR.parents[1])), dest, copy_local(local, dest)

    url = f"{src['base_url']}/{filename}"
    dest = raw_dir / Path(filename).name
    rel = str(dest.relative_to(settings.out_root))
    if dest.exists() and known.get(rel) == sha256_file(dest):
        print(f"  {dest.name}: unchanged, skipping download")
        return url, dest, known[rel]
    print(f"  downloading {url}")
    return url, dest, download(url, dest)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--categories", nargs="*", default=None)
    args = ap.parse_args()

    settings = get_settings()
    cfg = config.load("pipeline")
    ingest_cfg = cfg["ingest"]
    categories = args.categories or cfg["categories"]
    manifest_dir = settings.data_dir / "ingest"
    known = previous_hashes(manifest_dir)
    started_at = datetime.now(UTC).isoformat(timespec="seconds")

    files = []
    for category in categories:  # one category at a time keeps memory flat on full data
        print(f"{category}:")
        landed = {kind: land(settings, category, kind, known) for kind in ("meta", "reviews")}
        results = convert_category(
            category,
            landed["meta"][1],
            landed["reviews"][1],
            settings.data_dir / "parquet",
            settings.data_dir / "quarantine",
            ingest_cfg,
        )
        for result in results:
            source, raw_path, sha = landed[result.kind]
            files.append(
                {
                    "category": category,
                    "kind": result.kind,
                    "source_uri": source,
                    "raw_path": str(raw_path.relative_to(settings.out_root)),
                    "bytes": raw_path.stat().st_size,
                    "sha256": sha,
                    "rows_in": result.rows_in,
                    "rows_validated": result.rows_validated,
                    "rows_quarantined": result.rows_quarantined,
                    "rows_out": result.rows_out,
                    "parquet_path": str(result.parquet_path.relative_to(settings.out_root)),
                }
            )
            print(
                f"  {result.kind}: {result.rows_in} in, {result.rows_validated} validated, "
                f"{result.rows_quarantined} quarantined, {result.rows_out} out"
            )

    run_id = md5_id(ingest_cfg["schema_version"], *sorted(f["sha256"] for f in files))[:12]
    manifest = {
        "ingest_run_id": run_id,
        "schema_version": ingest_cfg["schema_version"],
        "git_sha": git_sha(),
        "started_at": started_at,
        "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "files": files,
    }
    out = manifest_dir / run_id / "manifest.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=2))
    print(f"manifest: {out.relative_to(settings.out_root)}")


if __name__ == "__main__":
    main()
