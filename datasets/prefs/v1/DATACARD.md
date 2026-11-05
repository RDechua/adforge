# prefs v1

- **Purpose:** Preference pairs (prompt, chosen, rejected) for reward modeling or DPO.
- **Composition:** 137 rows (All_Beauty: 72, Health_and_Personal_Care: 65), judge verdicts on two random ad pairs per train_pool_v1 product, both orders agreeing. Fields: pair_id, product_id, brand_key, prompt, chosen, rejected, source, judge_model, judge_prompt_version, split, category.
- **Source and filters:** Amazon Reviews 2023 (McAuley Lab, UCSD; Hou et al., 2024), categories All_Beauty and Health_and_Personal_Care. A product is eligible when it has an English title, at least 3 features, a price above $0, at least 20 ratings, a brand, a 300-1,200 character brief, and is not a gift card, bundle, digital code, or subscription. Exact duplicates on a normalized title are dropped, keeping the product with the most ratings.
- **Splits and leakage controls:** Brands are split by md5(brand_key || salt) buckets: about 15% test, 10% dev, 75% train, so no brand appears in two splits. The build fails unless these checks pass: no brand in two splits, no product in two datasets (canaries reuse dev briefs by design), no normalized title in two splits, and the frozen eval_test_v1 hash is unchanged. Sample salt: `prefs_v1`.
- **Labels:** Pairwise judge verdicts, judged in both orders; a pair is kept only when the orders agree.
- **Known limitations:** Judge labels carry judge bias. Prompts are brief_v1 product briefs, which can quote up to two short reviews (contact details removed).
- **Usage terms:** Research only. The source dataset lists no license, so raw listings and reviews are never republished. Committed files hold IDs, manifests, and cards; data.parquet stays local.
- **Content hash:** `649a7b19d71f2a85d4b9e49568e2f9052d183f697b5e9e4763bc16855a5eb5eb` (SHA-256 of sorted `pair_id` values)
- **Changelog:** v1: first version (2026-11-05).
