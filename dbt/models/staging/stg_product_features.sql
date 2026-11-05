-- One row per non-empty feature bullet, HTML stripped, cut at 160 characters on a word boundary.
with source as (
    select
        product_id,
        unnest(features_raw) as feature_raw,
        generate_subscripts(features_raw, 1) as feature_idx
    from {{ ref('stg_products') }}
),

cleaned as (
    select
        product_id,
        feature_idx,
        trim(regexp_replace(regexp_replace(feature_raw, '<[^>]+>', ' ', 'g'), '\s+', ' ', 'g')) as feature
    from source
)

select
    product_id,
    feature_idx,
    case
        when length(feature) <= 160 then feature
        else rtrim(regexp_extract(left(feature, 161), '^(.*)\s', 1), ' ,;:-')
    end as feature
from cleaned
where feature <> ''
