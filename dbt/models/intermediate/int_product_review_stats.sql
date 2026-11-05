-- Review counts over the ingested reviews (the most helpful reviews per product, not all of them).
select
    product_id,
    count(*) as n_reviews,
    avg(rating) as avg_review_rating,
    avg(case when verified_purchase then 1.0 else 0.0 end) as verified_share
from {{ ref('stg_reviews') }}
group by product_id
