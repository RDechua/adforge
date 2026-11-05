-- GPU prices with the period each one applied, so past runs keep the price they were billed at.
select
    gpu,
    modal_string,
    vram_gb,
    usd_per_sec,
    cpu_usd_per_core_sec,
    mem_usd_per_gib_sec,
    valid_from,
    lead(valid_from) over (partition by gpu order by valid_from) as valid_to,
    source
from {{ ref('dim_gpu_price') }}
