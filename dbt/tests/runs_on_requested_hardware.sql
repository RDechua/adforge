-- The device each GPU run reported must be the GPU that was requested.
select
    run_id,
    gpu,
    device_name_verified
from {{ ref('fct_run') }}
where
    gpu <> 'mock'
    and not (
        (gpu = 'L4' and device_name_verified like '%L4%')
        or (gpu = 'A100-80GB' and device_name_verified like '%A100%80GB%')
        or (gpu = 'A100-40GB' and device_name_verified like '%A100%40GB%')
    )
