-- Share of each model's ads that pass each rule check, per dataset.
select
    g.model_id,
    g.dataset_version,
    m.metric_name,
    m.metric_version,
    count(*) as n_ads,
    avg(case when m.value_bool then 1.0 else 0.0 end) as pass_rate
from {{ ref('fct_auto_metric') }} as m
inner join {{ ref('fct_generation') }} as g on m.ad_id = g.generation_id
group by g.model_id, g.dataset_version, m.metric_name, m.metric_version
