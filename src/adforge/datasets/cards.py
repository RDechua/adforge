"""DATACARD.md text for each dataset version."""

SOURCE = (
    "Amazon Reviews 2023 (McAuley Lab, UCSD; Hou et al., 2024), categories All_Beauty and "
    "Health_and_Personal_Care. A product is eligible when it has an English title, at least 3 features, "
    "a price above $0, at least 20 ratings, a brand, a 300-1,200 character brief, and is not a gift card, "
    "bundle, digital code, or subscription. Exact duplicates on a normalized title are dropped, keeping "
    "the product with the most ratings."
)
SPLITS = (
    "Brands are split by md5(brand_key || salt) buckets: about 15% test, 10% dev, 75% train, so no brand "
    "appears in two splits. The build fails unless these checks pass: no brand in two splits, no product "
    "in two datasets (canaries reuse dev briefs by design), no normalized title in two splits, and the "
    "frozen eval_test_v1 hash is unchanged."
)
LIMITS = (
    "English only; US prices at crawl time; two categories, so results may not carry over to others; "
    "small samples, so every estimate has a wide interval."
)
USAGE = (
    "Research only. The source dataset lists no license, so raw listings and reviews are never "
    "republished. Committed files hold IDs, manifests, and cards; data.parquet stays local."
)

SPECS = {
    "eval_test_v1": {
        "purpose": "Held-out products for comparing models and for human ratings. Frozen before labeling.",
        "drawn_from": "eligible products from test-split brands, sampled per category",
        "fields": "product_id, category, brand_key, split, title, price_usd, brief_text, brief_hash, "
        "brief_template_version, dataset_version",
        "labels": "None in this table. Human labels are exported separately as human_eval_v1.",
    },
    "eval_dev_v1": {
        "purpose": "Development products for prompt checks, guideline examples, and canary hosts.",
        "drawn_from": "eligible products from dev-split brands, sampled per category",
        "fields": "same as eval_test_v1",
        "labels": "None.",
    },
    "train_pool_v1": {
        "purpose": "Products whose generated ads become the preference and SFT exports.",
        "drawn_from": "eligible products from train-split brands, sampled per category",
        "fields": "same as eval_test_v1",
        "labels": "None in this table. Judge labels are exported as prefs_v1.",
    },
}


def render_card(dataset_version: str, manifest: dict, spec: dict | None = None) -> str:
    spec = spec or SPECS[dataset_version]
    strata = ", ".join(f"{k}: {v}" for k, v in manifest["rows_per_stratum"].items())
    salt = f" Sample salt: `{manifest['salt']}`." if manifest.get("salt") else ""
    return f"""# {manifest["name"]} v{manifest["version"]}

- **Purpose:** {spec["purpose"]}
- **Composition:** {manifest["row_count"]} rows ({strata}), {spec["drawn_from"]}. Fields: {spec["fields"]}.
- **Source and filters:** {spec.get("source", SOURCE)}
- **Splits and leakage controls:** {spec.get("splits", SPLITS)}{salt}
- **Labels:** {spec["labels"]}
- **Known limitations:** {spec.get("limits", LIMITS)}
- **Usage terms:** {USAGE}
- **Content hash:** `{manifest["content_hash"]}` (SHA-256 of sorted `{manifest["id_column"]}` values)
- **Changelog:** v{manifest["version"]}: first version ({manifest["created_at"][:10]}).
"""
