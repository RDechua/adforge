-- One row per review. Contact details were scrubbed at ingestion; user IDs were never loaded.
with source as (
    select * from {{ source('amazon2023', 'raw_reviews') }}
),

cleaned as (
    select
        md5(parent_asin || '|' || cast(timestamp as varchar) || '|' || coalesce(text, '')) as review_id,
        parent_asin as product_id,
        category,
        rating,
        trim(regexp_replace(regexp_replace(title, '<[^>]+>', ' ', 'g'), '\s+', ' ', 'g')) as review_title,
        trim(regexp_replace(regexp_replace(text, '<[^>]+>', ' ', 'g'), '\s+', ' ', 'g')) as review_text,
        helpful_vote,
        verified_purchase,
        epoch_ms(timestamp) as reviewed_at
    from source
)

select *
from cleaned
qualify row_number() over (partition by review_id order by helpful_vote desc) = 1
