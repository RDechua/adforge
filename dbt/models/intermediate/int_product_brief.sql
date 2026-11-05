-- The product brief (template brief_v1): the only facts an ad may use.
-- Long briefs drop review snippets first, then trailing features, until they fit the cap.
with products as (
    select
        product_id,
        title,
        coalesce(brand, store) as brand_display,
        replace(category, '_', ' ') as category_label,
        price_usd,
        avg_rating,
        rating_count
    from {{ ref('stg_products') }}
),

features as (
    select
        product_id,
        feature,
        row_number() over (partition by product_id order by feature_idx) as feature_rank
    from {{ ref('stg_product_features') }}
),

-- Tried in priority order; the first one that fits the cap wins.
layouts as (
    select
        layout_options.layout_priority,
        layout_options.max_features,
        layout_options.max_snippets
    from (
        values (1, 5, 2), (2, 5, 1), (3, 5, 0), (4, 4, 0), (5, 3, 0), (6, 2, 0), (7, 1, 0)
    ) as layout_options (layout_priority, max_features, max_snippets)
),

feature_blocks as (
    select
        p.product_id,
        l.layout_priority,
        string_agg('- ' || f.feature, chr(10) order by f.feature_rank) as feature_lines
    from products as p
    cross join layouts as l
    left join features as f
        on p.product_id = f.product_id and l.max_features >= f.feature_rank
    group by p.product_id, l.layout_priority
),

snippet_blocks as (
    select
        p.product_id,
        l.layout_priority,
        string_agg('- "' || s.snippet_text || '"', chr(10) order by s.snippet_rank) as snippet_lines
    from products as p
    cross join layouts as l
    left join {{ ref('int_review_snippets') }} as s
        on p.product_id = s.product_id and l.max_snippets >= s.snippet_rank
    group by p.product_id, l.layout_priority
),

candidates as (
    select
        p.product_id,
        fb.layout_priority,
        'PRODUCT: ' || p.title || chr(10)
        || 'BRAND: ' || coalesce(p.brand_display, 'unknown') || chr(10)
        || 'CATEGORY: ' || p.category_label || chr(10)
        || 'PRICE: ' || coalesce('$' || cast(p.price_usd as varchar), 'unknown') || chr(10)
        || 'KEY FEATURES:' || coalesce(chr(10) || fb.feature_lines, '') || chr(10)
        || 'CUSTOMER RATING: ' || coalesce(printf('%.1f', p.avg_rating), '?') || '/5 from '
        || coalesce(cast(p.rating_count as varchar), '0') || ' ratings'
        || coalesce(chr(10) || 'WHAT CUSTOMERS SAY:' || chr(10) || sb.snippet_lines, '') as brief_text
    from products as p
    inner join feature_blocks as fb on p.product_id = fb.product_id
    inner join snippet_blocks as sb
        on fb.product_id = sb.product_id and fb.layout_priority = sb.layout_priority
)

select
    product_id,
    brief_text,
    md5(brief_text) as brief_hash,
    '{{ var("brief_template_version") }}' as brief_template_version,
    layout_priority as brief_layout
from candidates
qualify row_number() over (
    partition by product_id
    order by length(brief_text) > {{ var('brief_max_chars') }}, layout_priority
) = 1
