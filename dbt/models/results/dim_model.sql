-- One row per model checkpoint that has run.
select
    model_key as model_id,
    hf_repo,
    revision,
    family,
    params_b,
    license,
    dtype
from {{ ref('stg_runs') }}
qualify row_number() over (partition by model_key order by started_at desc) = 1
