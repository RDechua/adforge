select
    product_id,
    length(brief_text) as brief_chars
from {{ ref('dim_product') }}
where is_eligible and length(brief_text) > {{ var('brief_max_chars') }}
