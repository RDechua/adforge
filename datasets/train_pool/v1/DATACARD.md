# train_pool v1

- **Purpose:** Products whose generated ads become the preference and SFT exports.
- **Composition:** 100 rows (All_Beauty: 50, Health_and_Personal_Care: 50), eligible products from train-split brands, sampled per category. Fields: same as eval_test_v1.
- **Source and filters:** Amazon Reviews 2023 (McAuley Lab, UCSD; Hou et al., 2024), categories All_Beauty and Health_and_Personal_Care. A product is eligible when it has an English title, at least 3 features, a price above $0, at least 20 ratings, a brand, a 300-1,200 character brief, and is not a gift card, bundle, digital code, or subscription. Exact duplicates on a normalized title are dropped, keeping the product with the most ratings.
- **Splits and leakage controls:** Brands are split by md5(brand_key || salt) buckets: about 15% test, 10% dev, 75% train, so no brand appears in two splits. The build fails unless these checks pass: no brand in two splits, no product in two datasets (canaries reuse dev briefs by design), no normalized title in two splits, and the frozen eval_test_v1 hash is unchanged. Sample salt: `adforge-sample-v1`.
- **Labels:** None in this table. Judge labels are exported as prefs_v1.
- **Known limitations:** English only; US prices at crawl time; two categories, so results may not carry over to others; small samples, so every estimate has a wide interval.
- **Usage terms:** Research only. The source dataset lists no license, so raw listings and reviews are never republished. Committed files hold IDs, manifests, and cards; data.parquet stays local.
- **Content hash:** `8e70e10c8f6b9bf3aa9b6ba4991b3de3e42fa0721c44919c292713dd2a36abfc` (SHA-256 of sorted `product_id` values)
- **Changelog:** v1: first version (2026-11-05).
