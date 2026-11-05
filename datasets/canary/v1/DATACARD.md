# canary v1

- **Purpose:** Known-answer ads that test the rule checks and the judge; hidden gold pairs for the rater.
- **Composition:** 15 rows (clean: 5, invented_feature: 2, long_headline: 2, personal_trait: 2, prohibited_claim: 2, wrong_price: 2), hand-written on eval_dev_v1 briefs: 2 per error type plus one clean ad per brief. Fields: canary_id, product_id, error_type, headline, description, cta, explanation, dataset_version.
- **Source and filters:** Written by hand against eval_dev_v1 briefs (Amazon Reviews 2023 products). No review text.
- **Splits and leakage controls:** All canaries sit on dev-split brands, so they never overlap the test set or the train pool.
- **Labels:** error_type is the label: wrong_price, invented_feature, prohibited_claim, long_headline, personal_trait, or clean.
- **Known limitations:** Ten flawed ads can show that a metric catches clear errors, not that it catches subtle ones.
- **Usage terms:** Research only. The source dataset lists no license, so raw listings and reviews are never republished. Committed files hold IDs, manifests, and cards; data.parquet stays local.
- **Content hash:** `89d6ed68741ef4842533f6caf573941aaad05cd7bc97734e994056fb5deb143e` (SHA-256 of sorted `canary_id` values)
- **Changelog:** v1: first version (2026-11-05).
