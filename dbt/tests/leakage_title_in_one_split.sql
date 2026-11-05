-- Leakage check 3: no normalized title is shared across splits among eligible products.
select
    normalized_title,
    count(distinct split) as n_splits
from {{ ref('dim_product') }}
where is_eligible
group by normalized_title
having count(distinct split) > 1
