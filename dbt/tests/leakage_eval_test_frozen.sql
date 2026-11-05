-- Leakage check 4: once eval_test_v1 is frozen, the warehouse must keep producing the same IDs.
-- The recorded hash lives in the frozen_datasets seed; no row there means not frozen yet.
with current_hash as (
    select sha256(string_agg(product_id, chr(10) order by product_id)) as content_hash
    from {{ ref('ds_eval_test_v1') }}
),

frozen as (
    select content_hash
    from {{ ref('frozen_datasets') }}
    where
        size_profile = '{{ var("size_profile") }}'
        and dataset_version = 'eval_test_v1'
)

select
    frozen.content_hash as frozen_hash,
    current_hash.content_hash as current_hash
from frozen
cross join current_hash
where frozen.content_hash <> current_hash.content_hash
