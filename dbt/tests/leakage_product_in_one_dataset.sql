-- Leakage check 2: no product appears in two sampled datasets.
-- Canaries reuse eval_dev_v1 briefs by design and are not part of this union.
with all_datasets as (
    select
        product_id,
        dataset_version
    from {{ ref('ds_eval_test_v1') }}
    union all
    select
        product_id,
        dataset_version
    from {{ ref('ds_eval_dev_v1') }}
    union all
    select
        product_id,
        dataset_version
    from {{ ref('ds_train_pool_v1') }}
)

select
    product_id,
    count(*) as n_datasets
from all_datasets
group by product_id
having count(*) > 1
