# eval_test v1

- **Purpose:** Held-out products for comparing models and for human ratings. Frozen before labeling.
- **Composition:** 30 rows (All_Beauty: 15, Health_and_Personal_Care: 15), eligible products from test-split brands, sampled per category. Fields: product_id, category, brand_key, split, title, price_usd, brief_text, brief_hash, brief_template_version, dataset_version.
- **Source and filters:** Amazon Reviews 2023 (McAuley Lab, UCSD; Hou et al., 2024), categories All_Beauty and Health_and_Personal_Care. A product is eligible when it has an English title, at least 3 features, a price above $0, at least 20 ratings, a brand, a 300-1,200 character brief, and is not a gift card, bundle, digital code, or subscription. Exact duplicates on a normalized title are dropped, keeping the product with the most ratings.
- **Splits and leakage controls:** Brands are split by md5(brand_key || salt) buckets: about 15% test, 10% dev, 75% train, so no brand appears in two splits. The build fails unless these checks pass: no brand in two splits, no product in two datasets (canaries reuse dev briefs by design), no normalized title in two splits, and the frozen eval_test_v1 hash is unchanged. Sample salt: `adforge-sample-v1`.
- **Labels:** None in this table. Human labels are exported separately as human_eval_v1.
- **Known limitations:** English only; US prices at crawl time; two categories, so results may not carry over to others; small samples, so every estimate has a wide interval.
- **Usage terms:** Research only. The source dataset lists no license, so raw listings and reviews are never republished. Committed files hold IDs, manifests, and cards; data.parquet stays local.
- **Content hash:** `cc67c22799b0879259d6fe34378f98c19af334c6e80cfc55c7d5ef71ae01d02f` (SHA-256 of sorted `product_id` values)
- **Changelog:** v1: first version (2026-11-05).
