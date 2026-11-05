# AdForge — Project Report

*An ad-copy generation and evaluation pipeline on real product listings, built end to end the way
an ads generation team works: data contracts on the way in, measured GPU cost during generation,
and an evaluation whose instruments are checked before they're trusted. This report is
self-contained; the repository has the code and the details behind every section.*

---

## Executive summary

AdForge takes 172,883 real Amazon listings in two categories (All Beauty, and Health and
Personal Care), turns them into SQL-built product briefs, has two open models (Qwen3-4B and
Granite 3.3 8B Instruct) write ad copy on rented L4 and A100 GPUs, and scores every ad three ways: rule
checks, a pairwise LLM judge, and my own blind ratings. On 30 held-out products I preferred
**Qwen3-4B in 65% of pairs** (95% CI 48% to 80%), and the cheapest setup was
Qwen3-4B on an L4 at **$0.93 per 1,000 ads**, from
Modal's actual bill. The full run cost **$0.75 in GPU time and $0.87 in judge calls**.

The model comparison is the smaller half of the project. The larger half is making each number
trustworthy: a brand-level split with leakage tests that fail the build, a frozen eval set guarded
by a content hash, the GPU verified on every batch, cost read from the bill instead of estimated,
and an evaluation in which every instrument is tested on known answers first. Planted-error canary
ads gate each metric (9 of 9 pass), the judge runs in both orders, and hidden gold
pairs and a blind re-rate check me as the rater (10/10 gold pairs right, 8/10
re-rates consistent). The outputs are versioned datasets for the next step: an eval set with human
labels, 137 judge-labeled preference pairs, and 86 fine-tuning examples. `make report`
regenerates every number in this report.

## The problem, and why it is hard

- **There is no ground truth for "good ad copy."** Quality is a judgment, so it has to be measured
  by several instruments that can be compared, and each one needs its own evidence that it works.
- **An ad may only say what's true.** An invented feature or a medical claim is a policy and legal
  problem, not a style issue. So every ad is checked against the brief the model was given, and the
  brief is the only source of truth.
- **LLM judges are cheap but biased.** They favor a position, miscount characters, and over-read
  instructions. A judge's verdicts are useful only after it has been tested on cases with known
  answers.
- **Cost is easy to mismeasure.** Wall-clock time seen from a laptop includes waiting in a GPU
  queue, and a small batch is mostly startup. The number that matters is the bill, split into time
  spent generating and time spent getting ready.
- **Leakage hides in brands.** Products from one brand share wording, so a random product split
  would grade a model on copy it had effectively already seen.

## System architecture

A batch pipeline in which each stage writes versioned outputs the next stage reads, and every
result row records its dataset version, prompt version, config hash, and git SHA.

```mermaid
flowchart TD
    A["Amazon Reviews 2023<br/>pinned revision, SHA-256 verified"] --> B["Ingest<br/>typed DuckDB reads, contact scrub,<br/>Pandera validation, quarantine"]
    B --> C["dbt-duckdb warehouse<br/>staging, briefs, eligibility,<br/>brand split, marts, tests"]
    C --> D["Frozen datasets<br/>eval_test, eval_dev, train_pool, canary"]
    D --> E["Modal + vLLM<br/>2 models x 2 GPUs, JSON schema"]
    E --> F["Rule checks"]
    E --> G["Pairwise judge<br/>both orders, cached"]
    E --> H["Rating app<br/>gold pairs, blind re-rate"]
    F --> I["Canary gate"]
    G --> I
    I --> J["results.json<br/>charts, README, this report"]
    H --> J
    G --> K["Exports<br/>human_eval_v1, prefs_v1, sft_v1"]
    H --> K
```

| Layer | Responsibility |
| --- | --- |
| `adforge.ingest` | Download with checksum verification, typed Parquet conversion, contact-detail scrub, validation, quarantine |
| `dbt/` | Staging, product briefs, eligibility, brand split, dataset sampling, run and cost marts; leakage and hardware tests |
| `adforge.datasets` | Frozen dataset versions with manifests and data cards; canary ads; training exports |
| `adforge.generate` | Modal + vLLM app, run orchestration and resume, cost estimate, billing attribution |
| `adforge.scoring` | Rule checks and the canary gate |
| `adforge.judge` | Judge prompt and schema, both-order judging, call cache |
| `adforge.labeling` | Rating app, queue with gold pairs and repeats, label export, agreement stats |
| `adforge.report` | `results.json`, charts, and the README and this report from templates |

## Data: from listings to frozen datasets

The raw files come from a pinned revision of the dataset, and each download is checked against its
published SHA-256 before anything reads it. DuckDB reads the JSON lines with declared column types;
rows that fail validation go to a quarantine file with a reason instead of disappearing. Of the
reviews, 177,589 are kept: the most helpful ones for products that could be eligible.

A product is eligible only if it can support an honest ad:

| Step (cumulative) | Products left | Share of listings |
| --- | --- | --- |
| Listings in the two categories | 172,883 | 100% |
| Has an English title | 172,764 | 100% |
| Not a gift card, bundle, digital code, or subscription | 166,949 | 97% |
| At least 3 features | 26,197 | 15% |
| Price above $0 | 9,695 | 6% |
| At least 20 ratings | 5,518 | 3% |
| Has a brand | 5,505 | 3% |
| Brief of 300 to 1,200 characters | 5,337 | 3% |
| Duplicate titles dropped (eligible) | 5,203 | 3% |

The biggest cut is features: only 16% of listings of an
allowed type have at least three. A product with fewer gives a model almost nothing true to say,
which invites invented claims.

**The brief** (template `brief_v1`) is built in SQL: title, brand, category, price, rating, up to five
features, and up to two short review quotes. Long briefs drop quotes first, then trailing features,
until they fit 1,200 characters, so every brief has the same shape and a known size. Frozen
datasets store each brief with its hash, and every ad records its dataset version and product, so
any ad traces back to the exact text the model saw.

**The split** assigns each brand to test (about 15%), dev (10%), or train by an md5 bucket of its
normalized name, so all of a brand's products land together. Four dbt tests fail the build if a
brand or a normalized title appears in two splits, a product appears in two datasets, or
`eval_test_v1` no longer matches its recorded content hash.

| Dataset | Rows | Role |
| --- | --- | --- |
| `eval_test_v1` | 30 | Held-out products for the model comparison; frozen by hash |
| `eval_dev_v1` | 5 | Dev briefs for the canary ads and guideline examples |
| `train_pool_v1` | 100 | Train-split products for the preference and fine-tuning exports |
| `canary_v1` | 15 | Hand-written ads with planted errors, plus clean ones |
| `human_eval_v1` | 40 | My labels on the eval pairs, including the blind repeats |
| `prefs_v1` | 137 | Judge-labeled preference pairs (prompt, chosen, rejected), split by brand |
| `sft_v1` | 86 | One rule-clean, judge-preferred ad per train product |

Each version is an immutable folder with a manifest (content hash = SHA-256 of the sorted IDs) and
a data card. Changing a dataset means writing v2.

## Generation: the model × GPU matrix

Both models are pinned to a commit hash and run on Modal with a pinned vLLM. The system prompt
states the rules every ad must follow, including the 30-character headline and 90-character
description limits. vLLM's structured outputs guarantee the JSON shape (headline, description, call
to action) but not the length, so the rule checks see what the models actually do. Each product
gets two variants at temperature 0.8 with a fixed seed; Qwen3's thinking mode is off so the output is
the ad rather than a reasoning trace.

| Model | GPU | Verified device | Output tok/s | Cold start (s) | $ / 1K ads all-in | $ / 1K ads generating |
| --- | --- | --- | --- | --- | --- | --- |
| granite-3.3-8b | A100-80GB | NVIDIA A100-SXM4-80GB | 198 | 139 | $2.29 | $0.235 |
| granite-3.3-8b | L4 | NVIDIA L4 | 132 | 188 | $1.31 | $0.154 |
| qwen3-4b | A100-80GB | NVIDIA A100-SXM4-80GB | 245 | 105 | $1.72 | $0.135 |
| qwen3-4b | L4 | NVIDIA L4 | 181 | 136 | $0.93 | $0.077 |

- **Hardware is verified, not assumed.** Every batch reports the device name, and a dbt test fails
  if any run's device doesn't match the GPU that was requested.
- **Cold start is measured inside the container** (weights, compile, CUDA graphs), separate from
  time spent waiting for a GPU.
- **All-in cost is the run's line on Modal's bill** divided by the ads it produced. Generating cost
  is generation seconds times the list price. Of the $0.75 bill, $0.55 was the six
  generation runs (640 ads) and $0.20 was weight downloads and smoke tests.
- **Runs are resumable and never duplicate.** The run ID is a hash of the full run config and each
  ad's ID is a hash of its natural key, so rerunning a config resumes it and overwrites instead of
  appending.

## Evaluation: three instruments, each checked before use

| Instrument | What it measures | How it's checked | Check result |
| --- | --- | --- | --- |
| 7 rule checks | Length limits, call to action, style, numbers that aren't in the brief, policy phrases | Canary gate | 7 of 7 pass |
| Pairwise judge (`gpt-5.4-mini-2026-03-17`) | Supported and unsupported claims, policy problems, which ad is better | Canary gate; every pair judged in both orders | `judge_flags` 10/10; `judge_verdict` 10/10; verdict flips with order on 20% of pairs |
| Me, in a local rating app | Which ad I'd run, plus per-ad flags | 10 hidden gold pairs; 10 blind re-rates | 100% gold accuracy; 80% re-rate agreement (Krippendorff's alpha 0.573) |

**The canary gate.** 15 ads I wrote by hand on the dev briefs: most carry exactly one planted
error (wrong price, invented feature, medical or guaranteed claim, a personal-trait callout, an
over-length headline) and the rest are clean. A metric is used only if it catches every error it's
responsible for and flags at most one clean ad. The gold pairs in the rating app are the same idea
applied to me: a planted-error ad against a clean one, mixed in unannounced.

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

**The judge** sees the brief and both ads, marks each claim supported or unsupported, lists policy
problems, and picks a winner in the same decision order as my labeling guidelines, so judge and
human answer the same question. A verdict counts only when it survives swapping the two ads;
otherwise the pair is a tie. Calls are cached by pair, order, model, and prompt version, so reruns
cost nothing.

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

Win rates count a tie as half a win, and intervals come from resampling products. Human and judge
ratings cover the 30 eval products, one ad from each model per product; the length rates cover all
120 eval ads per model across both GPUs.

**1. I preferred Qwen3-4B, but 30 products can't settle it.** It won 65% of my
comparisons and ranks first in 96% of Bradley-Terry bootstrap resamples,
but the 95% interval (48% to 80%) still includes 50%. The judge gave Qwen3-4B 60%.
The honest reading is a direction worth a larger test, not a winner.

![Bradley-Terry strength from my labels](../reports/figures/leaderboard.png)

**2. The smaller model on the cheaper GPU is the best cell.** Qwen3-4B on an
L4 cost $0.93 per 1,000 ads all-in, the cheapest of the four cells and
2.5× less than Granite 3.3 8B Instruct on an A100-80GB. Ratings were made on the
A100 outputs; each model runs the same weights and decoding settings on both GPUs.

![Cost vs quality](../reports/figures/frontier.png)

**3. At this batch size, startup is most of the bill.** 92% of the cheapest cell's cost
was container start, weight loading, and idle time; generating took $0.08 per 1,000
ads. For a production job the lever is keeping containers warm and batches large, not picking a
faster GPU.

![Cost per 1,000 ads, split into generating and startup](../reports/figures/cost_per_1k.png)

**4. Granite 3.3 8B Instruct lost mostly on length.** Both models were told the limits, but only
50% of Granite 3.3 8B Instruct's headlines fit 30 characters, against 84% for
Qwen3-4B. In my ratings an ad over the headline limit won 33% of the time,
against 57% for one within it. Faithfulness went the other way: the judge found
unsupported claims in 20% of Qwen3-4B's ads and 7% of
Granite 3.3 8B Instruct's. Neither model is ready to run unreviewed; each fails a different check.

![Length compliance by model](../reports/figures/length_compliance.png)

**5. The judge hedges more than it disagrees.** It matched my verdict on 50% of the
30 eval pairs (Cohen's kappa 0.28), but on the 16 pairs where we both picked a
winner it agreed 88% of the time. 8 of its 12 ties came from
changing its answer when the ads swapped places, so much of the gap is position sensitivity rather than a
different sense of quality.

![Judge vs human verdicts](../reports/figures/judge_vs_human.png)

Full per-model rates:

| Model | Ads | Format OK | Headline OK | Description OK | Unsupported numbers | Policy (rules) | Judged ads | Unsupported claim (judge) | Policy (judge) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| qwen3-4b | 120 | 74% | 84% | 82% | 0% | 0% | 30 | 20% | 33% |
| granite-3.3-8b | 120 | 38% | 50% | 67% | 0% | 2% | 30 | 7% | 53% |

## Key technical decisions

Each choice and the alternatives I weighed are in [`docs/decisions.md`](decisions.md).

| Decision | Choice | Why (and what I rejected) |
| --- | --- | --- |
| Train/test split | **Brand-level**, md5 buckets | A random product split leaks a brand's wording into test. Overlap is tested, not assumed. |
| Source of truth | **SQL-built brief** with a 1,200-character cap | Every ad can be checked against the exact text the model saw (`brief_hash`). Rejected showing the raw listing: unbounded and unverifiable. |
| Output format | **JSON schema, no length constraint** | Parsing never fails, so failures are about content. A `maxLength` in the schema would have hidden the length problem instead of measuring it. |
| Second model | **Granite 3.3 8B Instruct** | Ungated, Apache-2.0, a different family, supported by vLLM. Rejected gated models to avoid waiting on approvals. |
| Cost | **Modal's billing report** per run | Wall clock times list price counted GPU queue time and overstated cost. |
| Judge | **Dated `gpt-5.4-mini` snapshot**, temperature 0, strict schema | Reproducible verdicts. Rejected a larger reasoning model that doesn't accept temperature 0. |
| Judge order | **Both orders; disagreement is a tie** | Single-order judging would have hidden that 20% of verdicts depend on position. |
| Trust in metrics | **Canary gate** before any metric is used | A metric that can't catch a planted error can't be trusted on real ads. |
| Human labels | **One rater, gold pairs, blind re-rate** | Rater quality is measured, not assumed, at a size that fits about 20 minutes of rating. |

## Engineering for reproducibility

- **Deterministic everything.** Hash-based IDs, fixed seeds, pinned model revisions, a pinned vLLM,
  and run IDs derived from the full config. Rerunning a step resumes or overwrites; it never
  duplicates.
- **Frozen inputs.** The eval set's content hash is recorded in a seed table, and the build fails if
  the warehouse would produce a different set.
- **Tests inside the build.** dbt tests run in every `dbt build` (leakage, frozen hash, prices,
  brief length, variant counts, hardware), so a broken assumption stops the pipeline instead of
  flowing downstream. Python has unit tests for every rule, the judge plumbing, the exports, and the
  statistics.
- **A demo that can't touch real data.** `make demo` runs the whole pipeline on a seeded synthetic
  fixture with mock generators and writes only under `build/demo/`. CI runs the checks and the demo
  on every push.
- **Generated readout.** `results.json`, the charts, the README, and this report are regenerated by
  `make report`; no result is typed by hand.

## Three findings that show judgment

**1. My first cost numbers were wrong, and the fix was measurement, not math.** The first cold-start
number for one run was 570 seconds, but the model actually loaded in about 200; the rest was
waiting in Modal's GPU queue, measured from my laptop. Cost had the same flaw, because billed time
came from the same clock. I moved the cold-start timer into the container and switched cost to
Modal's billing report, attributed to runs by app ID. Wall clock times list price had put the six runs
at about $1.00; the bill was $0.55.

**2. The canary gate stopped me from trusting the judge too early.** The first judge prompt sometimes
returned the wrong output shape, so the second sent a strict JSON schema. The second then failed the gate:
it read a 25-character headline as over the 30-character limit and treated "Shop now" as an
unsupported claim. The third states each ad's length against its limit and says the
call to action is a button label, and it passes every gate row. Without the gate, both bugs would
have gone straight into the model comparison.

**3. A low agreement score can mean different things.** Cohen's kappa of 0.28 between the judge
and me reads like a judge that can't be trusted. Splitting the disagreements showed something else:
when we both picked a winner we agreed 88% of the time, and most of the judge's ties were
order flips. That points to the fix (calibrating for position, or a second judge), rather than
throwing the judge out.

## What I'd do next

- **Cut startup cost.** Keep one container warm across a model's runs or use memory snapshots,
  and log container phases so cold start splits into image fetch, model load, and compile.
- **Measure throughput at real batch sizes.** At 30 to 100 prompts per run the GPUs are mostly idle;
  a separate benchmark with hundreds of prompts would give a fair tokens-per-second comparison.
- **Fix length at the source.** A prompt revision that states the limits more forcefully, scored
  against the same frozen eval set, is the cheapest way to recover Granite 3.3 8B Instruct's ads.
- **Strengthen the instruments.** A second rater, so agreement is between people; a second judge
  model, so judge-to-judge agreement becomes a validity check; and a position-calibrated judge.
- **Use the exports.** Train a small reward model on `prefs_v1` and check it against
  `human_eval_v1`, which is what the two sets were built for.

## Limitations (stated honestly)

- **One rater, 30 pairs, two categories.** Every interval is wide; the ranking is a direction, not a
  benchmark.
- **Quality was rated on the A100 outputs.** The cost-quality chart assumes quality doesn't depend on
  the GPU, which holds for the same weights and settings but wasn't measured separately.
- **Small batches.** Each eval cell was 60 ads, so all-in cost is mostly startup and
  throughput is far below a busy vLLM server's.
- **The judge prompt was revised against the canaries,** so they aren't a fully independent test of
  it.
- **Category labels are loose.** Health and Personal Care includes household items, not only health
  products.
- **The training sets are built, not used.** No reward model or fine-tune is trained here.
- **Data license.** The source dataset lists no license, so listings, reviews, and generated ads are
  never committed; the repository holds code, configs, manifests, data cards, and aggregate reports.

## Supporting documentation and repository artifacts

| Artifact | What it is |
| --- | --- |
| [README](../README.md) | Quickstart, highlights, results, and how to reproduce the full run |
| [Decisions](decisions.md) | Non-obvious choices, what I tried first, and why it changed |
| [Labeling guidelines](guidelines_v1.md) | The decision order, flags, and worked examples used by me and the judge |
| [Data cards](../datasets/) | One per dataset version: purpose, filters, splits, leakage controls, limits |
| [Canary gate](../reports/canary_gate.md) | What each metric must catch, and whether it did |
| [results.json](../reports/results.json) | Every number in this report |
| [Rater consistency](../reports/consistency.json) | Blind re-rate agreement and Krippendorff's alpha |
| [Configs](../configs/) | Models, decoding, GPUs, judge, and labeling settings |

*Generated from commit `2f5ad7c` on 2026-11-05.*
