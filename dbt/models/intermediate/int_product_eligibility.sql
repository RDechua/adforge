-- One boolean per eligibility rule, so the funnel can be reported rule by rule.
-- Duplicates (same normalized title) are resolved among products that pass every other rule,
-- keeping the one with the most ratings.
with feature_counts as (
    select
        product_id,
        count(*) as n_features
    from {{ ref('stg_product_features') }}
    group by product_id
),

products as (
    select
        p.product_id,
        p.title,
        p.brand_key,
        p.price_usd,
        p.rating_count,
        b.brief_text,
        coalesce(f.n_features, 0) as n_features,
        length(regexp_replace(p.title, '[^A-Za-z]', '', 'g')) as ascii_letters,
        length(regexp_replace(p.title, '[^\p{L}]', '', 'g')) as all_letters,
        trim(regexp_replace(
            regexp_replace(
                regexp_replace(
                    lower(p.title),
                    '\b\d+(\.\d+)?\s*(fl\.?\s*oz|oz|ounces?|ml|l|g|grams?|kg|mg|lbs?|count|ct|pack|pk|pcs|pieces)\b',
                    ' ',
                    'g'
                ),
                '[^a-z0-9 ]',
                ' ',
                'g'
            ),
            '\s+',
            ' ',
            'g'
        )) as normalized_title
    from {{ ref('stg_products') }} as p
    left join {{ ref('int_product_brief') }} as b on p.product_id = b.product_id
    left join feature_counts as f on p.product_id = f.product_id
),

rules as (
    select
        product_id,
        normalized_title,
        rating_count,
        coalesce(nullif(title, '') is not null and ascii_letters >= 0.9 * all_letters and all_letters > 0, false)
            as has_english_title,
        n_features >= {{ var('min_features') }} as has_min_features,
        coalesce(price_usd > 0, false) as has_price,
        coalesce(rating_count >= {{ var('min_rating_count') }}, false) as has_min_ratings,
        coalesce(brand_key <> '', false) as has_brand,
        coalesce(length(brief_text) between {{ var('brief_min_chars') }} and {{ var('brief_max_chars') }}, false)
            as brief_length_ok,
        not regexp_matches(
            lower(title), '\b(gift ?cards?|e-?gift|bundles?|digital (code|download)|download code|subscriptions?)\b'
        ) as is_allowed_type
    from products
),

passing as (
    select
        *,
        has_english_title and has_min_features and has_price and has_min_ratings
        and has_brand and brief_length_ok and is_allowed_type as passes_rules
    from rules
)

select
    product_id,
    normalized_title,
    has_english_title,
    has_min_features,
    has_price,
    has_min_ratings,
    has_brand,
    brief_length_ok,
    is_allowed_type,
    coalesce(
        passes_rules and row_number() over (
            partition by passes_rules, normalized_title
            order by rating_count desc, product_id asc
        ) > 1,
        false
    ) as is_duplicate,
    passes_rules and not coalesce(
        row_number() over (
            partition by passes_rules, normalized_title
            order by rating_count desc, product_id asc
        ) > 1,
        false
    ) as is_eligible
from passing
