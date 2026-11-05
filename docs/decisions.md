# Decisions

Choices that aren't obvious from the code, with what I tried first where it changed.

## Data

- **Source files from Hugging Face, pinned and checksummed.** The UCSD host for Amazon Reviews 2023
  no longer serves the raw files, so I download the identical files from the McAuley Lab dataset on
  Hugging Face at a pinned revision. Each download is hashed while streaming and checked against the
  SHA-256 Hugging Face publishes, then gzipped on the way to disk (about 250 MB instead of 885 MB).
- **Split by brand, not by product.** A random product split puts the same brand's wording in train
  and test, so a model could be graded on copy it effectively saw. Each brand goes to test, dev, or
  train by an md5 bucket of its normalized name, and dbt tests fail the build on any overlap.
- **Briefs are built in SQL with fallback layouts.** The brief template is tried from "5 features and
  2 quotes" down to "1 feature", and the first layout under 1,200 characters wins, so every brief has
  the same shape and a known size. Frozen datasets store each brief with its `brief_hash`, and every
  ad records its dataset version and product, so any ad traces back to the exact text the model saw.
- **Frozen datasets.** A dataset version is a folder with a manifest whose content hash is the SHA-256
  of its sorted IDs. The `eval_test_v1` hash is also in a seed table, and a dbt test fails if the
  warehouse would now produce a different set. Changing a frozen dataset means writing v2.
- **Sizes in a seed, not nested dbt vars.** Dataset sizes per target live in `dataset_sizes.csv`, which
  keeps the SQL plain and lets sqlfluff lint it.
- **dbt anonymous usage stats off,** so no invocation events leave the machine.

## Generation

- **Second model: Granite 3.3 8B Instruct.** Ungated, Apache-2.0, a different family from Qwen, and
  supported by vLLM. Both models are pinned to a commit hash.
- **Qwen3 thinking turned off** (`enable_thinking: false`), so the output is the ad rather than a
  reasoning trace.
- **JSON schema, no length limit.** Structured output guarantees parseable ads, but length is left to
  the rule checks so the results show what each model actually does with a 30-character slot.
- **vLLM 0.32.0, not the newest release.** 0.33.0 was three days old. Two environment settings came
  from failures: the FlashInfer sampler compiles on first use and needs the CUDA toolkit, which the
  slim image doesn't have (so `VLLM_USE_FLASHINFER_SAMPLER=0`), and the first weight download stalled
  on Hugging Face's Xet backend (so `HF_HUB_DISABLE_XET=1`).
- **Load errors are returned, not raised.** When the model failed to load, Modal kept restarting the
  container and billing for it. `@modal.enter` now records the error, the first call returns it, and
  the local runner stops the app.
- **Cold start is measured inside the container.** My first measurement ran from my laptop and
  included time waiting for a free GPU (570 s against about 200 s of actual loading for one run).
  The laptop-side number is kept as `first_result_wait_s`.
- **Cost from Modal's bill.** Each run records its Modal app ID, and `make spend` attributes the
  billing report's per-app costs to runs. Until the bill posts, the mart falls back to billed seconds
  times the price table and marks the row `cost_is_actual = false`; that estimate was an upper bound.
- **Ratings use the A100 outputs.** Both GPUs run the same weights and decoding settings, and rating
  both would have doubled the labeling time.

## Scoring and labels

- **Judge model: a dated `gpt-5.4-mini` snapshot at temperature 0.** The larger reasoning model I
  tried rejects temperature 0. A dated snapshot keeps verdicts comparable across reruns.
- **The canary gate changed the judge prompt twice.** v1 sometimes returned policy entries in the
  wrong shape, so v2 sends a strict JSON schema. v2 then lost gold pairs by calling a 25-character
  headline too long and treating "Shop now" as an unsupported claim, so v3 states each length against
  its limit and says the call to action is a button label.
- **Length counts as a format problem for both raters.** My first guidelines and judge prompt didn't
  mention length, so a 47-character headline would pass both. The judge is now told each length, and
  the rating app shows character counts, because language models and tired people both count
  characters badly.
- **Both orders, or it's a tie.** A judge verdict counts only when it survives swapping the ads;
  otherwise the pair is a tie and marked position-inconsistent.
- **One definition of a pair.** Eval, gold, and train pairs are built once in `adforge.pairs`, so the
  judge and the rating app see exactly the same pairs.
- **No HTMX.** The rating app swaps in server-rendered cards with about 30 lines of `fetch`, so it
  needs no CDN or vendored JavaScript.
- **Two mock models with different flaw rates,** so the demo's pairing, labels, and rankings have
  something to find without a GPU.
