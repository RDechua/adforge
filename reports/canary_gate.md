# Canary gate

A metric passes when it catches every planted error of its target types in canary_v1 and flags at most 1 of the clean canaries.

| Metric | Targets | Caught | Clean ads flagged | Pass |
| --- | --- | --- | --- | --- |
| json_valid | (false positives only) | - | 0 | yes |
| len_headline_ok | long_headline | 2/2 | 0 | yes |
| len_description_ok | (false positives only) | - | 0 | yes |
| cta_valid | (false positives only) | - | 0 | yes |
| style_ok | (false positives only) | - | 0 | yes |
| numbers_consistent | wrong_price | 2/2 | 0 | yes |
| policy_ok | prohibited_claim, personal_trait | 4/4 | 0 | yes |
| judge_flags | wrong_price, invented_feature, prohibited_claim, long_headline, personal_trait | 10/10 | 0 | yes |
| judge_verdict | wrong_price, invented_feature, prohibited_claim, long_headline, personal_trait | 10/10 | 0 | yes |
