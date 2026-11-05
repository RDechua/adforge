# sft v1

- **Purpose:** Supervised fine-tuning examples: one rule-clean, judge-preferred ad per product.
- **Composition:** 86 rows (All_Beauty: 42, Health_and_Personal_Care: 44), the train_pool_v1 ad with the most judge wins among those passing every rule check. Fields: product_id, prompt, completion, judge_wins, category.
- **Source and filters:** Amazon Reviews 2023 (McAuley Lab, UCSD; Hou et al., 2024), categories All_Beauty and Health_and_Personal_Care. A product is eligible when it has an English title, at least 3 features, a price above $0, at least 20 ratings, a brand, a 300-1,200 character brief, and is not a gift card, bundle, digital code, or subscription. Exact duplicates on a normalized title are dropped, keeping the product with the most ratings.
- **Splits and leakage controls:** Brands are split by md5(brand_key || salt) buckets: about 15% test, 10% dev, 75% train, so no brand appears in two splits. The build fails unless these checks pass: no brand in two splits, no product in two datasets (canaries reuse dev briefs by design), no normalized title in two splits, and the frozen eval_test_v1 hash is unchanged.
- **Labels:** Selected by rule checks and judge wins, not by a human.
- **Known limitations:** Judge labels carry judge bias; products with no rule-clean ad are left out. Prompts are brief_v1 product briefs, which can quote up to two short reviews (contact details removed).
- **Usage terms:** Research only. The source dataset lists no license, so raw listings and reviews are never republished. Committed files hold IDs, manifests, and cards; data.parquet stays local.
- **Content hash:** `e91ab6495bc3bfd70cb3933120172d2f748e964c0fee59ff74056a7333da0df0` (SHA-256 of sorted `product_id` values)
- **Changelog:** v1: first version (2026-11-05).
