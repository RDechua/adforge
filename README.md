# AdForge — Ad Copy Generation and Evaluation on Real Product Listings

An end-to-end pipeline that writes ad copy with open LLMs and measures whether it's any good.
172,883 Amazon product listings become SQL-built product briefs, two open models
write ads on rented GPUs, and every ad is scored by rule checks, a pairwise LLM judge, and my own
blind ratings. On 30 held-out products I preferred **Qwen3-4B** in
**65%** of pairs (95% CI 48% to 80%), and it
was also the cheapest setup at **$0.93 per 1,000 ads** on an
L4, from Modal's actual bill. The scored ads become versioned eval,
preference, and fine-tuning datasets, each with a data card.

## Why this project exists

Getting a model to write an ad takes one API call. Knowing whether the ads are any good, what they
cost, and whether the data behind the evaluation is clean is most of the work on an ads generation
team, and it's the part most demos skip. I built AdForge to do that part end to end at a small
scale: data contracts and leakage checks on the way in, pinned hardware and measured cost during
generation, and an evaluation where every instrument is checked before it's trusted (planted-error
ads for the metrics, order swaps for the judge, hidden gold pairs and a blind re-rate for me).

## Highlights

- **Data layer:** a dbt-duckdb warehouse (staging → intermediate → marts → datasets) turns
  172,883 listings into 5,203 eligible product briefs. Brands are split
  by hash, so no brand appears in two splits, and the build fails on any leakage or if the frozen
  eval set changes.
- **Generation:** 2 models × 2 GPUs on Modal with vLLM: pinned model revisions,
  JSON-schema output, the GPU name verified on every batch, resumable batches, and cost taken from
  Modal's billing report rather than estimated.
- **Scoring:** 7 rule checks plus a pairwise judge (`gpt-5.4-mini-2026-03-17`) run in both
  orders with a strict output schema and a call cache. A canary gate of 15 hand-written
  ads with planted errors decides whether a metric can be used at all; 9 of
  9 metrics pass.
- **Human labels:** a small local rating app (FastAPI, SQLite) with hidden gold pairs and a blind
  re-rate. I got 100% of the gold pairs right and matched my own earlier verdict on
  80% of re-rated pairs.
- **Datasets:** `eval_test_v1`, `human_eval_v1`, `prefs_v1` (137 judge-labeled preference
  pairs), and `sft_v1` (86 examples), each with a manifest, a content hash, and a data card.
- **Reproducible readout:** `make report` regenerates `results.json`, every chart, and every number
  in this README.

## Quickstart

Requirements: [uv](https://docs.astral.sh/uv/).

```sh
make setup   # install dependencies
make check   # ruff, sqlfluff, pytest
make demo    # the whole pipeline on a synthetic fixture
```

`make demo` runs ingest, the dbt build and its tests, dataset freezing, generation with a mock
model, rule checks, the canary gate, and the report on a seeded synthetic fixture. It needs no GPU,
network, or API keys, and writes only under `build/demo/`. The results below come from the full
run; see [Reproducing the full run](#reproducing-the-full-run).

## Document index

| Doc | What's in it |
| --- | --- |
| [**Project report**](docs/PROJECT_REPORT.md) | **Start here**: the whole project in one document, with the reasoning behind each choice |
| [Labeling guidelines](docs/guidelines_v1.md) | The decision order, flags, and worked examples I rated by; the judge prompt follows the same order |
| [Decisions](docs/decisions.md) | Non-obvious choices, what I tried first, and why it changed |
| [Data cards](datasets/) | One per dataset version: purpose, filters, splits, leakage controls, limits |
| [Canary gate](reports/canary_gate.md) | What each metric must catch, and whether it did |
| [results.json](reports/results.json) | Every number in this README |
| [Rater consistency](reports/consistency.json) | Blind re-rate agreement and Krippendorff's alpha |
| [Configs](configs/) | Models, decoding, GPUs, judge, and labeling settings |

## Results

|  | Qwen3-4B | Granite 3.3 8B Instruct |
| --- | --- | --- |
| Human win rate (95% CI) | **65%** (48% to 80%) | **35%** (20% to 52%) |
| Judge win rate (95% CI) | 60% (48% to 73%) | 40% (27% to 52%) |
| Ranked first in bootstrap resamples | 96% | 4% |
| Headline within 30 characters | 84% | 50% |
| Description within 90 characters | 82% | 67% |
| Unsupported claim (judge) | 20% | 7% |
| Policy or format problem (judge) | 33% | 53% |
| Cost per 1,000 ads on L4, all-in | $0.93 | $1.31 |

Win rates count a tie as half a win; intervals come from resampling products. Human and judge
ratings cover the 30 eval products, one ad from each model per product; the length rates
cover all 120 eval ads per model across both GPUs.

**1. I preferred Qwen3-4B, but 30 products can't settle it.** It won
65% of my comparisons (95% CI 48% to 80%) and ranks first in
96% of Bradley-Terry bootstrap resamples, but the
interval still includes 50%.

![Bradley-Terry strength from my labels](reports/figures/leaderboard.png)

**2. The smaller model on the cheaper GPU is the best cell.** Qwen3-4B on an
L4 cost $0.93 per 1,000 ads all-in, the cheapest of the
four cells and 2.5× less than
Granite 3.3 8B Instruct on an A100-80GB. Ratings were made on the A100 outputs; each model
runs with the same weights and decoding settings on both GPUs.

![Cost vs quality](reports/figures/frontier.png)

**3. At this batch size, startup is most of the bill.** 92% of the cheapest
cell's cost was container start, weight loading, and idle time; generating took
$0.08 per 1,000 ads, which is closer to what a long-running job would pay.

![Cost per 1,000 ads, split into generating and startup](reports/figures/cost_per_1k.png)

**4. Granite 3.3 8B Instruct lost mostly on length.** Only 50% of its headlines fit the
30-character slot, against 84% for Qwen3-4B, and in my ratings an ad over the
headline limit won 33% of the time, against
57% for one within it. Faithfulness went the other way: the judge
found unsupported claims in 20% of Qwen3-4B's ads and
7% of Granite 3.3 8B Instruct's.

![Length compliance by model](reports/figures/length_compliance.png)

**5. The judge hedges more than it disagrees.** It matched my verdict on 50% of
the 30 eval pairs (Cohen's kappa 0.28), but on the 16 pairs
where we both picked a winner it agreed 88% of the time.
8 of its 12 ties came from changing its answer when the two
ads swapped places.

![Judge vs human verdicts](reports/figures/judge_vs_human.png)

### Detailed numbers

**Throughput and cost on the eval set**

| Model | GPU | Verified device | Output tok/s | Cold start (s) | $ / 1K ads all-in | $ / 1K ads generating |
| --- | --- | --- | --- | --- | --- | --- |
| granite-3.3-8b | A100-80GB | NVIDIA A100-SXM4-80GB | 198 | 139 | $2.29 | $0.235 |
| granite-3.3-8b | L4 | NVIDIA L4 | 132 | 188 | $1.31 | $0.154 |
| qwen3-4b | A100-80GB | NVIDIA A100-SXM4-80GB | 245 | 105 | $1.72 | $0.135 |
| qwen3-4b | L4 | NVIDIA L4 | 181 | 136 | $0.93 | $0.077 |

**Ad quality rates on the eval set**

| Model | Ads | Format OK | Headline OK | Description OK | Unsupported numbers | Policy (rules) | Judged ads | Unsupported claim (judge) | Policy (judge) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| qwen3-4b | 120 | 74% | 84% | 82% | 0% | 0% | 30 | 20% | 33% |
| granite-3.3-8b | 120 | 38% | 50% | 67% | 0% | 2% | 30 | 7% | 53% |

**Judge vs human:** agreement 50% on 30 eval pairs, Cohen's kappa 0.28; 88% on the 16 pairs where both picked a winner. The judge changed its verdict when the ads swapped places on 20% of 40 judged pairs.

**Rater quality:** 50 labels; gold accuracy 100% on 10 hidden gold pairs; blind re-rate agreement 80% (Krippendorff's alpha 0.573) on 10 repeats; left-side share 41%; median 19.8 s per pair.

**Canary gate** (each metric must catch its planted errors and flag at most 1 clean ad)

| Metric | Targets | Caught | Clean flagged | Pass |
| --- | --- | --- | --- | --- |
| json_valid | false positives only | - | 0 | yes |
| len_headline_ok | long_headline | 2/2 | 0 | yes |
| len_description_ok | false positives only | - | 0 | yes |
| cta_valid | false positives only | - | 0 | yes |
| style_ok | false positives only | - | 0 | yes |
| numbers_consistent | wrong_price | 2/2 | 0 | yes |
| policy_ok | prohibited_claim, personal_trait | 4/4 | 0 | yes |
| judge_flags | wrong_price, invented_feature, prohibited_claim, long_headline, personal_trait | 10/10 | 0 | yes |
| judge_verdict | wrong_price, invented_feature, prohibited_claim, long_headline, personal_trait | 10/10 | 0 | yes |

**Spend:** GPU $0.75, judge $0.87. Generated from commit `2f5ad7c`.

## How it works

```
Amazon Reviews 2023: 2 categories, pinned revision, checksums verified
  │  DuckDB typed reads, contact details scrubbed, Pandera validation, bad rows quarantined
  ▼
dbt-duckdb warehouse
  │  staging → intermediate (review stats, quotes, briefs, brand split, eligibility) → marts
  │  tests: leakage across splits, frozen eval hash, prices, brief length
  ▼
Frozen datasets: eval_test_v1 (30), eval_dev_v1 (5), train_pool_v1 (100), canary_v1 (15)
  ▼
Modal + vLLM: 2 models × 2 GPUs, 2 ads per product, JSON-schema output
  ▼
Scoring: rule checks · pairwise judge in both orders · canary gate
  ▼
Rating app: blind pairs, hidden gold pairs, blind re-rate
  ▼
results.json → charts and this README    exports: human_eval_v1, prefs_v1, sft_v1
```

**Briefs.** Each product's brief is built in SQL from its title, brand, price, features, and up to
two short review quotes, using the richest layout that fits 1,200 characters. The brief is the only
source of truth: an ad that says something the brief doesn't is an unsupported claim, even if it's
true in real life.

**Splits and leakage.** Every brand is hashed into test (about 15%), dev (10%), or train, so all of a
brand's products land together and no model is graded on a brand it saw in training. dbt tests fail
the build if a brand or normalized title appears in two splits, a product appears in two datasets,
or `eval_test_v1` no longer matches its recorded hash.

**Generation.** One Modal class loads a pinned model revision with vLLM; the GPU is chosen per run.
Every batch reports its device name, and a run stops if it isn't the GPU that was requested. Output
is constrained to a JSON schema (headline, description, call to action) but not to a length, so the
rule checks see what the models actually do. The run ID is a hash of the full config, so rerunning a
config resumes it instead of duplicating it. Cold start is measured inside the container, and
all-in cost is the run's line on Modal's bill.

**Judging.** The judge sees the brief and both ads, marks each claim supported or not, lists policy
problems, and picks a winner in the same decision order as my guidelines. Every pair is judged in
both orders, and a win counts only when the two orders agree; otherwise it's a tie. Calls are cached
by pair, order, model, and prompt version, so a rerun costs nothing.

**Canary gate.** 15 ads I wrote by hand on dev briefs: most have exactly one planted error
(wrong price, invented feature, medical or guaranteed claim, a personal-trait callout, a long
headline), and the rest are clean. A metric is used only if it catches every error it's responsible
for and flags at most one clean ad. The gate failed the first two versions of the judge prompt (bad
output shapes, then misread lengths) before any real verdict was used.

**Human labels.** I rated 30 eval pairs and 10 hidden gold pairs (a canary ad
against a clean one) in a local app, then re-rated 10 of the eval pairs blind. Sides are
randomized, and the app shows each ad's character counts, since the length limits are part of the
guidelines.

**Exports.** `prefs_v1` keeps the train-pool pairs where both judge orders agreed on a winner, split
into train and dev by brand. `sft_v1` keeps one rule-clean, most-preferred ad per product.
`human_eval_v1` holds my labels. Each is an immutable version folder with a manifest and a data
card; the data files stay local.

## Limitations

- **One rater, 30 pairs, two categories.** Every interval is wide; the ranking is a direction,
  not a benchmark.
- **Quality was rated on the A100 outputs.** The L4 cells run the same weights with the same decoding
  settings, so the cost-quality chart assumes quality doesn't depend on the GPU. The rule rates
  cover both GPUs.
- **Small batches.** Each eval cell was 60 ads, so all-in cost is mostly startup, and
  throughput is far below what a busy vLLM server reaches.
- **One judge, one prompt.** The judge prompt was revised against the canary set, so the canaries
  aren't a fully independent test of it, and its verdict flipped with the ad order on
  20% of pairs.
- **Category labels are loose.** Health_and_Personal_Care includes household items, not only health
  products.
- **Training sets are built, not used.** No reward model or fine-tune is trained here.
- **Data license.** The source dataset lists no license, so listings, reviews, and generated ads are
  never committed; the repo holds code, configs, manifests, data cards, and aggregate reports.

## Reproducing the full run

Requirements: uv, a Modal account (`modal setup`), and an OpenAI API key in `.env` (names in
`.env.example`). This run cost $0.75 in GPU time and $0.87 in judge calls.

```sh
make setup check-env
make ingest build datasets        # download and verify, convert, dbt build with tests, freeze datasets
make download-weights             # cache model weights in a Modal Volume (CPU only)
for m in qwen3-4b granite-3.3-8b; do
  for g in L4 A100-80GB; do
    uv run python -m adforge.generate.run --model $m --gpu $g --dataset eval_test_v1 --budget 3
  done
  uv run python -m adforge.generate.run --model $m --gpu L4 --dataset train_pool_v1 --budget 3
done
make score load-runs
uv run python -m adforge.judge.run --sets eval gold --budget 1
uv run python -m adforge.judge.run --sets train --budget 2
make gate label-queue
make label-app                    # rate at http://localhost:8000
make export-labels
uv run python -m adforge.datasets.training_exports
make spend load-runs report       # actual Modal bill, then results.json, charts, README
```

Each generation run prints a cost estimate and refuses to start above `--budget`; the judge does the
same.

## Author

**Rubeno Dechua** — Data Science, University of San Francisco (2025).
