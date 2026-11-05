{{ config(materialized='incremental', unique_key='generation_id') }}

select
    generation_id,
    run_id,
    product_id,
    variant_idx,
    model_key as model_id,
    gpu,
    headline,
    description,
    cta,
    raw_text,
    json_valid,
    prompt_tokens,
    output_tokens,
    finish_reason,
    dataset_version,
    prompt_version,
    config_hash,
    git_sha
from {{ source('results', 'raw_generations') }}
