select
    product_id,
    price_usd
from {{ ref('dim_product') }}
where is_eligible and not coalesce(price_usd > 0, false)
