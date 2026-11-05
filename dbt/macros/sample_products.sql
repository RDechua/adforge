{#
  Stratified, reproducible sample of eligible products from one split.
  Order within each category is md5(product_id || salt), so the sample never
  depends on load order, and per-category sizes come from the dataset_sizes seed.
#}
{% macro sample_products(split, dataset_version) %}
with sizes as (
    select
        category,
        n_products
    from {{ ref('dataset_sizes') }}
    where
        size_profile = '{{ var("size_profile") }}'
        and dataset_version = '{{ dataset_version }}'
)

select
    p.product_id,
    p.category,
    p.brand_key,
    p.split,
    p.title,
    p.price_usd,
    p.brief_text,
    p.brief_hash,
    p.brief_template_version,
    '{{ dataset_version }}' as dataset_version
from {{ ref('dim_product') }} as p
inner join sizes as s on p.category = s.category
where p.is_eligible and p.split = '{{ split }}'
qualify row_number() over (
    partition by p.category
    order by md5(p.product_id || '{{ var("sample_salt") }}')
) <= s.n_products
{% endmacro %}
