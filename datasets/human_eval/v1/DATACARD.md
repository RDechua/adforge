# human_eval v1

- **Purpose:** Human pairwise labels on eval_test_v1 for checking models and the judge.
- **Composition:** 40 rows (All_Beauty: 19, Health_and_Personal_Care: 21), one rater's pass-1 labels plus blind pass-2 repeats of 10 pairs. Fields: item_id, product_id, gen_a_id, gen_b_id, model_a, model_b, pass, repeat_of, outcome, flag_unsupported_a, flag_unsupported_b, flag_policy_a, flag_policy_b, guideline_version, category.
- **Source and filters:** Amazon Reviews 2023 (McAuley Lab, UCSD; Hou et al., 2024), categories All_Beauty and Health_and_Personal_Care. A product is eligible when it has an English title, at least 3 features, a price above $0, at least 20 ratings, a brand, a 300-1,200 character brief, and is not a gift card, bundle, digital code, or subscription. Exact duplicates on a normalized title are dropped, keeping the product with the most ratings.
- **Splits and leakage controls:** Brands are split by md5(brand_key || salt) buckets: about 15% test, 10% dev, 75% train, so no brand appears in two splits. The build fails unless these checks pass: no brand in two splits, no product in two datasets (canaries reuse dev briefs by design), no normalized title in two splits, and the frozen eval_test_v1 hash is unchanged.
- **Labels:** One rater, guidelines v1, canonical outcomes (a, b, tie relative to sorted generation IDs). Gold pairs are excluded; self-consistency is in reports/consistency.json.
- **Known limitations:** A single rater and 30 pairs: a demonstration, not a benchmark.
- **Usage terms:** Research only. The source dataset lists no license, so raw listings and reviews are never republished. Committed files hold IDs, manifests, and cards; data.parquet stays local.
- **Content hash:** `45f26e4d533f7f634063b53091c3c884657934ccd079b672f0aec7433c802c79` (SHA-256 of sorted `item_id || '|' || pass` values)
- **Changelog:** v1: first version (2026-11-05).
