-- Brand-level split, so a brand's voice never leaks from train into eval.
-- md5 is stable across DuckDB versions; two lowercase hex characters sort in numeric order,
-- so comparing the strings is an exact bucket test.
with brands as (
    select distinct brand_key
    from {{ ref('stg_products') }}
    where brand_key is not null and brand_key <> ''
),

hashed as (
    select
        brand_key,
        substr(md5(brand_key || '{{ var("split_salt") }}'), 1, 2) as bucket
    from brands
)

select
    brand_key,
    bucket,
    case
        when bucket < '26' then 'test'  -- 38/256, about 15%
        when bucket < '40' then 'dev'  -- 26/256, about 10%
        else 'train'
    end as split
from hashed
