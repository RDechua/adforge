-- Leakage check 1: no brand appears in two splits.
select
    brand_key,
    count(distinct split) as n_splits
from {{ ref('dim_product') }}
where split is not null
group by brand_key
having count(distinct split) > 1
