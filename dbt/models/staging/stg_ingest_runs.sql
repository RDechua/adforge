-- One row per file per ingest run, from the run manifests.
with runs as (
    select
        ingest_run_id,
        schema_version,
        git_sha,
        -- expands each file entry into one column per field
        unnest(files, recursive := true),  -- noqa: AL03
        cast(started_at as timestamp) as started_at,
        cast(finished_at as timestamp) as finished_at
    from {{ source('amazon2023', 'raw_ingest_runs') }}
)

select
    ingest_run_id,
    schema_version,
    git_sha,
    started_at,
    finished_at,
    category,
    kind,
    source_uri,
    raw_path,
    bytes,
    sha256,
    rows_in,
    rows_validated,
    rows_quarantined,
    rows_out
from runs
