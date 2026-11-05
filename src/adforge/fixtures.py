"""Seeded synthetic fixture in the Amazon Reviews 2023 raw schema.

All text is generated from small word lists, so the fixture contains no real
listings or reviews. It includes the edge cases the pipeline must handle: price
"None" or null, missing Brand, empty or short features, HTML in a description,
contact details inside reviews, invalid review rows, near-duplicate titles,
excluded product types, and a non-English title.

    uv run python -m adforge.fixtures            # rewrite tests/fixtures/
"""

import argparse
import json
import random
from pathlib import Path

from adforge.settings import FIXTURE_DIR

SEED = 20231105
PRODUCTS_PER_CATEGORY = 120
BRANDS_PER_CATEGORY = 40

CATEGORIES = {
    "All_Beauty": {
        "main_category": "All Beauty",
        "path": ["Beauty & Personal Care", "Skin Care"],
        "types": {
            "Hydrating Face Serum": [
                "hyaluronic acid",
                "light gel texture",
                "fragrance free",
                "for daily use",
            ],
            "Matte Lip Tint": ["long wearing color", "non sticky finish", "six shades", "vegan formula"],
            "Argan Hair Oil": [
                "cold pressed argan oil",
                "adds shine",
                "for dry ends",
                "glass dropper bottle",
            ],
            "Gel Nail Polish": ["chip resistant", "cures under LED lamp", "high gloss", "twelve colors"],
            "Body Scrub": [
                "sea salt and sugar",
                "coconut oil base",
                "for elbows and knees",
                "resealable jar",
            ],
            "Volumizing Mascara": ["curved brush", "smudge resistant", "buildable volume", "jet black"],
            "Facial Mist": ["rose water", "fine spray nozzle", "travel size", "alcohol free"],
            "Hand Cream": ["shea butter", "non greasy", "quick absorbing", "unscented"],
        },
        "sizes": ["1 fl oz", "2 fl oz", "8 oz", "3.4 oz", "2 pack"],
    },
    "Health_and_Personal_Care": {
        "main_category": "Health & Personal Care",
        "path": ["Health & Household", "Health Care"],
        "types": {
            "Digital Thermometer": [
                "reads in 10 seconds",
                "fever alarm",
                "memory of last reading",
                "flexible tip",
            ],
            "Vitamin D3 Gummies": ["1000 IU per gummy", "orange flavor", "gelatin free", "60 count bottle"],
            "Electric Toothbrush": [
                "two minute timer",
                "three brushing modes",
                "USB charging",
                "two brush heads",
            ],
            "Knee Support Brace": [
                "adjustable straps",
                "breathable fabric",
                "fits left or right knee",
                "sizes S to XL",
            ],
            "Reusable Ice Pack": [
                "stays flexible when frozen",
                "soft cover",
                "microwave safe",
                "leak proof seal",
            ],
            "Pill Organizer": ["seven day layout", "AM and PM rows", "snap lids", "BPA free plastic"],
            "Foot Massage Roller": ["textured surface", "hardwood rollers", "compact size", "non slip base"],
            "Heating Pad": [
                "three heat settings",
                "auto shut off",
                "machine washable cover",
                "nine foot cord",
            ],
        },
        "sizes": ["60 count", "1 pack", "2 pack", "large", "120 count"],
    },
}

SYLLABLES = [
    "lu",
    "mo",
    "ra",
    "ve",
    "lis",
    "kin",
    "dra",
    "so",
    "na",
    "te",
    "ori",
    "ba",
    "zel",
    "fi",
    "no",
    "qua",
]
REVIEW_OPENERS = ["I have used this", "We bought this", "Picked up this", "Ordered this", "Tried this"]
REVIEW_PRAISE = ["works well", "does what it says", "feels good quality", "arrived quickly", "is easy to use"]
REVIEW_COMPLAINTS = ["broke after a month", "was smaller than expected", "did not suit me", "stopped working"]
EXTRA_FEATURE_LONG = (
    "designed for everyday use at home or while traveling, with a compact shape that fits in a bag, "
    "a sturdy build that holds up to regular use, and simple care instructions printed on the box"
)


def brand_names(rng: random.Random, n: int) -> list[str]:
    names: set[str] = set()
    while len(names) < n:
        word = "".join(rng.choice(SYLLABLES) for _ in range(rng.randint(2, 3)))
        names.add(word.capitalize())
    return sorted(names)


def make_product(rng: random.Random, category: str, index: int, brand: str) -> dict:
    spec = CATEGORIES[category]
    ptype = rng.choice(sorted(spec["types"]))
    size = rng.choice(spec["sizes"])
    features = [f.capitalize() for f in rng.sample(spec["types"][ptype], k=rng.randint(3, 4))]
    if rng.random() < 0.3:
        features.append(f"{brand} quality checked")
    price = f"{rng.randint(5, 49)}.{rng.choice(['49', '95', '99'])}"
    return {
        "main_category": spec["main_category"],
        "title": f"{brand} {ptype}, {size}",
        "average_rating": round(rng.uniform(3.2, 4.9), 1),
        "rating_number": int(rng.lognormvariate(4.5, 1.2)) + 1,
        "features": features,
        "description": [f"The {brand} {ptype.lower()} comes in a {size} size."],
        "price": price,
        "images": [],
        "videos": [],
        "store": f"{brand} Store",
        "categories": spec["path"] + [ptype],
        "details": {"Brand": brand, "Item Form": rng.choice(["Liquid", "Solid", "Device", "Cream"])},
        "parent_asin": f"FX{category[:2].upper()}{index:05d}",
        "bought_together": None,
    }


def apply_edge_cases(rng: random.Random, products: list[dict]) -> None:
    """Overwrite a few products with the cases the pipeline has to handle."""
    products[0]["price"] = "None"
    products[1]["price"] = None
    products[2]["details"].pop("Brand")
    products[3]["features"] = []
    products[4]["features"] = products[4]["features"][:2]
    products[5]["description"] = ["<p>Gentle <b>daily</b> formula.<br>Made in small batches.</p>"]
    products[6]["title"] = products[6]["title"].split(",")[0] + " Gift Card"
    products[7]["title"] = "Bundle of 3 " + products[7]["title"]
    products[8]["title"] = "保湿クリーム ハンドケア 50g"
    products[9]["rating_number"] = 7
    products[10]["features"].append(EXTRA_FEATURE_LONG)
    # Near-duplicate of product 11: same title apart from size and punctuation, fewer ratings.
    dup = json.loads(json.dumps(products[11]))
    dup["parent_asin"] = products[11]["parent_asin"] + "D"
    dup["title"] = products[11]["title"].split(",")[0] + " - 16 oz"
    dup["rating_number"] = max(1, products[11]["rating_number"] // 2)
    products.append(dup)


def make_reviews(rng: random.Random, product: dict, n: int) -> list[dict]:
    ptype = product["categories"][-1].lower()
    reviews = []
    for _ in range(n):
        rating = float(rng.choices([1, 2, 3, 4, 5], weights=[1, 1, 2, 4, 6])[0])
        if rating >= 4:
            text = (
                f"{rng.choice(REVIEW_OPENERS)} {ptype} for {rng.randint(2, 12)} weeks and it "
                f"{rng.choice(REVIEW_PRAISE)}. {product['features'][0] if product['features'] else 'It'} "
                "is a nice touch."
            )
        else:
            text = f"{rng.choice(REVIEW_OPENERS)} {ptype} but it {rng.choice(REVIEW_COMPLAINTS)}."
        reviews.append(
            {
                "rating": rating,
                "title": rng.choice(["Good value", "Works for me", "Not for me", "Nice", "Okay"]),
                "text": text,
                "images": [],
                "asin": product["parent_asin"] + "V",
                "parent_asin": product["parent_asin"],
                "user_id": f"FAKEUSER{rng.randint(0, 99999):05d}",
                "timestamp": rng.randint(1_546_300_800_000, 1_693_526_400_000),
                "helpful_vote": rng.choice([0, 0, 1, 2, 3, 5, 8, 13]),
                "verified_purchase": rng.random() < 0.85,
            }
        )
    return reviews


def apply_review_edge_cases(reviews: list[dict]) -> None:
    """Edit the first five reviews of one product that passes the review pre-filter."""
    reviews[0]["text"] += " Questions? Write to test.user@example.com anytime."
    reviews[1]["text"] += " Call me at 555-123-4567 if you want details."
    reviews[2]["text"] += " Full photos at https://example.com/my-review today."
    reviews[3]["rating"] = 6.0  # out of range: must be quarantined
    reviews[4]["helpful_vote"] = -1  # negative: must be quarantined


def build(seed: int = SEED) -> dict[str, tuple[list[dict], list[dict]]]:
    rng = random.Random(seed)
    out = {}
    for category in CATEGORIES:
        brands = brand_names(rng, BRANDS_PER_CATEGORY)
        products = [make_product(rng, category, i, rng.choice(brands)) for i in range(PRODUCTS_PER_CATEGORY)]
        apply_edge_cases(rng, products)
        host = products[12]
        host["rating_number"] = max(host["rating_number"], 50)
        host_reviews = make_reviews(rng, host, 6)
        apply_review_edge_cases(host_reviews)
        reviews = [r for p in products if p is not host for r in make_reviews(rng, p, rng.randint(3, 6))]
        reviews = host_reviews + reviews
        out[category] = (products, reviews)
    return out


def write(out_dir: Path, seed: int = SEED) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for category, (products, reviews) in build(seed).items():
        for name, rows in ((f"meta_{category}.jsonl", products), (f"{category}.jsonl", reviews)):
            path = out_dir / name
            path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
            written.append(path)
    return written


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=FIXTURE_DIR)
    args = ap.parse_args()
    for path in write(args.out):
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
