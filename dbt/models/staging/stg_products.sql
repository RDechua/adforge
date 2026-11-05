-- One row per product (parent_asin). Variants share a parent, and metadata is keyed by parent.
with source as (
    select * from {{ source('amazon2023', 'raw_meta') }}
),

renamed as (
    select
        parent_asin as product_id,
        category,
        trim(regexp_replace(title, '<[^>]+>', '', 'g')) as title,
        nullif(trim(json_extract_string(details, '$.Brand')), '') as brand,
        nullif(trim(store), '') as store,
        try_cast(nullif(trim(price), 'None') as decimal(10, 2)) as price_usd,
        average_rating as avg_rating,
        rating_number as rating_count,
        trim(regexp_replace(array_to_string(description, ' '), '<[^>]+>', ' ', 'g')) as description_text,
        features as features_raw
    from source
    where parent_asin is not null
)

select
    product_id,
    category,
    title,
    brand,
    store,
    lower(trim(coalesce(brand, store))) as brand_key,
    price_usd,
    avg_rating,
    rating_count,
    description_text,
    features_raw
from renamed
qualify row_number() over (
    partition by product_id
    order by rating_count desc nulls last, title asc
) = 1
