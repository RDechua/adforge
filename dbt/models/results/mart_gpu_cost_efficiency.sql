-- Throughput and cost per run, priced at the rate valid when the run started.
-- All-in cost uses billed seconds (cold start included); steady state uses generation seconds only.
with priced as (
    select
        r.*,
        p.usd_per_sec + r.cpu_cores * p.cpu_usd_per_core_sec + r.mem_gib * p.mem_usd_per_gib_sec
            as usd_per_sec_all_in
    from {{ ref('fct_run') }} as r
    inner join {{ ref('dim_gpu_price_period') }} as p
        on
            r.gpu = p.gpu
            and r.started_at >= p.valid_from
            and (p.valid_to is null or r.started_at < p.valid_to)
    where r.status = 'success'
)

select
    run_id,
    model_id,
    gpu,
    device_name_verified,
    dataset_version,
    n_generations,
    output_tokens,
    output_tok_per_s,
    cold_start_s,
    gen_seconds,
    billed_seconds,
    usd_per_sec_all_in * 3600 as usd_per_hour_all_in,
    billed_seconds * usd_per_sec_all_in as cost_usd_all_in,
    gen_seconds * usd_per_sec_all_in as cost_usd_steady,
    1000 * billed_seconds * usd_per_sec_all_in / n_generations as usd_per_1k_ads_all_in,
    1000 * gen_seconds * usd_per_sec_all_in / n_generations as usd_per_1k_ads_steady
from priced
