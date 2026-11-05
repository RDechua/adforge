{{ config(materialized='incremental', unique_key=['ad_id', 'metric_name', 'metric_version']) }}

-- ad_id is a generation_id or, for canaries, a canary_id.
select
    ad_id,
    ad_source,
    metric_name,
    metric_version,
    value_num,
    value_bool,
    details_json,
    git_sha
from {{ source('results', 'raw_rule_metrics') }}
