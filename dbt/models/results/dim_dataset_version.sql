select
    dataset_version,
    name,
    version,
    row_count,
    id_column,
    content_hash,
    source_model,
    salt,
    git_sha,
    cast(replace(created_at, '+00:00', '') as timestamp) as created_at
from {{ source('results', 'raw_dataset_manifests') }}
