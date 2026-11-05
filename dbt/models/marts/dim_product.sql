select
    p.product_id,
    p.category,
    p.brand_key,
    coalesce(p.brand, p.store) as brand,
    p.title,
    p.price_usd,
    p.avg_rating,
    p.rating_count,
    e.normalized_title,
    e.is_eligible,
    s.split,
    b.brief_text,
    b.brief_hash,
    b.brief_template_version,
    coalesce(r.n_reviews, 0) as n_reviews
from {{ ref('stg_products') }} as p
inner join {{ ref('int_product_eligibility') }} as e on p.product_id = e.product_id
left join {{ ref('int_brand_split') }} as s on p.brand_key = s.brand_key
left join {{ ref('int_product_brief') }} as b on p.product_id = b.product_id
left join {{ ref('int_product_review_stats') }} as r on p.product_id = r.product_id
