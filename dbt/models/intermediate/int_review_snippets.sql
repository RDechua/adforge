-- The two best short quotes per product: verified, positive, voted helpful, 40-200 characters.
with candidates as (
    select
        product_id,
        review_id,
        replace(review_text, '"', '''') as snippet_text,
        helpful_vote,
        reviewed_at
    from {{ ref('stg_reviews') }}
    where
        verified_purchase
        and rating >= 4
        and helpful_vote >= 1
        and length(review_text) between 40 and 200
)

select
    product_id,
    review_id,
    snippet_text,
    row_number() over (
        partition by product_id
        order by helpful_vote desc, reviewed_at desc, review_id asc
    ) as snippet_rank
from candidates
qualify snippet_rank <= 2
