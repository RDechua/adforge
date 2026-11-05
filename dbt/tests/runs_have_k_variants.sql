-- Every product in a successful run's dataset has exactly k_variants ads from that run.
with dataset_products as (
    select
        product_id,
        dataset_version
    from {{ ref('ds_eval_test_v1') }}
    union all
    select
        product_id,
        dataset_version
    from {{ ref('ds_train_pool_v1') }}
),

expected as (
    select
        r.run_id,
        r.k_variants,
        d.product_id
    from {{ ref('fct_run') }} as r
    inner join dataset_products as d on r.dataset_version = d.dataset_version
    where r.status = 'success'
),

actual as (
    select
        run_id,
        product_id,
        count(*) as n_ads
    from {{ ref('fct_generation') }}
    group by run_id, product_id
)

select
    e.run_id,
    e.product_id,
    e.k_variants,
    coalesce(a.n_ads, 0) as n_ads
from expected as e
left join actual as a on e.run_id = a.run_id and e.product_id = a.product_id
where coalesce(a.n_ads, 0) <> e.k_variants
