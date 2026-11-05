"""Judge ad pairs in both orders with an OpenAI model, caching every call.

A pair's verdict counts only when both orders agree; otherwise it is a tie and the
pair is marked position-inconsistent. Each call is cached by
(pair_id, order, judge_model, prompt_version), so a rerun never pays twice.

    uv run python -m adforge.judge.run --sets eval gold --budget 1
    uv run python -m adforge.judge.run --sets train --budget 2
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb
import pandas as pd
from pydantic import ValidationError

from adforge import config
from adforge.ids import git_sha
from adforge.judge.prompt import PROMPT_VERSION, RESPONSE_SCHEMA, JudgeOutput, canonical_winner, render
from adforge.pairs import eval_pairs, gold_pairs, train_pairs
from adforge.settings import get_settings

ORDERS = ("ab", "ba")


class OpenAIJudge:
    def __init__(self, model: str, temperature: float | None, seed: int):
        from openai import OpenAI

        self.client = OpenAI(api_key=get_settings().openai_api_key)
        self.model = model
        self.temperature = temperature
        self.seed = seed

    def complete(self, prompt: str) -> tuple[str, int, int]:
        kwargs = {"temperature": self.temperature} if self.temperature is not None else {}
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "judge_verdict", "strict": True, "schema": RESPONSE_SCHEMA},
            },
            seed=self.seed,
            **kwargs,
        )
        usage = response.usage
        return response.choices[0].message.content or "", usage.prompt_tokens, usage.completion_tokens


def cache_path(cache_dir: Path, pair: dict, order: str) -> Path:
    return cache_dir / f"{pair['pair_id']}_{order}.json"


def shown(pair: dict, order: str) -> tuple[dict, dict]:
    return (pair["ad_a"], pair["ad_b"]) if order == "ab" else (pair["ad_b"], pair["ad_a"])


def call_cost(tokens_in: int, tokens_out: int, cfg: dict) -> float:
    return (tokens_in * cfg["usd_per_1m_input"] + tokens_out * cfg["usd_per_1m_output"]) / 1e6


def judge_once(client, pair: dict, order: str, cfg: dict, cache_dir: Path) -> dict:
    """One cached call. Invalid output is retried once, then recorded as an error rather than guessed."""
    path = cache_path(cache_dir, pair, order)
    if path.exists():
        return json.loads(path.read_text())
    prompt = render(pair["brief_text"], *shown(pair, order))
    record = {"pair_id": pair["pair_id"], "order": order, "judge_model": cfg["model"], "prompt_version": PROMPT_VERSION}
    tokens_in = tokens_out = attempts = 0
    while attempts < 2:
        attempts += 1
        text, t_in, t_out = client.complete(prompt)
        tokens_in, tokens_out = tokens_in + t_in, tokens_out + t_out
        try:
            parsed = JudgeOutput.model_validate_json(text).model_dump()
            record.update(parsed=parsed, error=None)
            break
        except ValidationError as err:
            record.update(parsed=None, error=f"invalid output: {err.error_count()} errors", response_text=text)
    record.update(
        attempts=attempts,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        cost_usd=call_cost(tokens_in, tokens_out, cfg),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2))
    return record


def estimate(pairs: list[dict], cfg: dict, cache_dir: Path) -> tuple[int, float]:
    """Uncached calls and their estimated cost (about 4 characters per input token)."""
    todo = [(p, o) for p in pairs for o in ORDERS if not cache_path(cache_dir, p, o).exists()]
    tokens_in = sum(len(render(p["brief_text"], *shown(p, o))) / 4 for p, o in todo)
    tokens_out = len(todo) * cfg["estimate_output_tokens"]
    return len(todo), call_cost(tokens_in, tokens_out, cfg)


def judgment_row(pair: dict, record: dict, sha: str) -> dict:
    parsed = record.get("parsed")
    order = record["order"]
    row = {
        "pair_id": pair["pair_id"],
        "kind": pair["kind"],
        "product_id": pair["product_id"],
        "gen_a_id": pair["gen_a_id"],
        "gen_b_id": pair["gen_b_id"],
        "model_a": pair["model_a"],
        "model_b": pair["model_b"],
        "order": order,
        "verdict": None,
        "unsupported_a": None,
        "unsupported_b": None,
        "policy_a": None,
        "policy_b": None,
        "axis_scores_json": None,
        "judge_model": record["judge_model"],
        "prompt_version": record["prompt_version"],
        "tokens_in": record["tokens_in"],
        "tokens_out": record["tokens_out"],
        "cost_usd": record["cost_usd"],
        "error": record.get("error"),
        "git_sha": sha,
    }
    if parsed:
        # The judge's A/B are on-screen positions; map its per-ad fields back to canonical a/b.
        first, second = ("a", "b") if order == "ab" else ("b", "a")
        row["verdict"] = canonical_winner(parsed["winner"], order)
        row[f"unsupported_{first}"] = sum(not c["supported"] for c in parsed["claims_a"])
        row[f"unsupported_{second}"] = sum(not c["supported"] for c in parsed["claims_b"])
        row[f"policy_{first}"] = json.dumps(parsed["policy_a"])
        row[f"policy_{second}"] = json.dumps(parsed["policy_b"])
        row["axis_scores_json"] = json.dumps({first: parsed["scores_a"], second: parsed["scores_b"]})
    return row


def pair_verdicts(rows: list[dict]) -> list[dict]:
    """One verdict per pair: the agreed canonical outcome, or a tie when the two orders disagree."""
    by_pair: dict[str, dict[str, dict]] = {}
    for r in rows:
        by_pair.setdefault(r["pair_id"], {})[r["order"]] = r
    out = []
    for pair_id, orders in by_pair.items():
        ab, ba = orders.get("ab"), orders.get("ba")
        first = ab or ba
        complete = ab and ba and ab["verdict"] and ba["verdict"]
        out.append(
            {
                "pair_id": pair_id,
                "kind": first["kind"],
                "product_id": first["product_id"],
                "gen_a_id": first["gen_a_id"],
                "gen_b_id": first["gen_b_id"],
                "model_a": first["model_a"],
                "model_b": first["model_b"],
                "verdict": (ab["verdict"] if ab["verdict"] == ba["verdict"] else "tie") if complete else None,
                "position_consistent": bool(complete and ab["verdict"] == ba["verdict"]),
                "complete": bool(complete),
            }
        )
    return out


def ad_flags(rows: list[dict]) -> list[dict]:
    """Per ad: flagged when the judge found an unsupported claim (or a policy problem) in most of its judgments."""
    seen: dict[str, list[tuple[int, int]]] = {}
    for r in rows:
        if r["verdict"] is None:
            continue
        for side in ("a", "b"):
            n_policy = len(json.loads(r[f"policy_{side}"]))
            seen.setdefault(r[f"gen_{side}_id"], []).append((r[f"unsupported_{side}"], n_policy))
    out = []
    for ad_id, judgments in sorted(seen.items()):
        n = len(judgments)
        unsupported_share = sum(u > 0 for u, _ in judgments) / n
        policy_share = sum(p > 0 for _, p in judgments) / n
        out.append(
            {
                "ad_id": ad_id,
                "n_judgments": n,
                "unsupported_share": unsupported_share,
                "policy_share": policy_share,
                "mean_unsupported": sum(u for u, _ in judgments) / n,
                "hallucination": unsupported_share > 0.5,
                "policy_flag": policy_share > 0.5,
            }
        )
    return out


def canary_gate_flags(pairs: list[dict], verdicts: list[dict], flags: list[dict]) -> list[dict]:
    """Rows for the canary gate: judge_flags per canary ad, judge_verdict per gold pair."""
    by_ad = {f["ad_id"]: f for f in flags}
    by_pair = {v["pair_id"]: v for v in verdicts}
    out = []
    error_type = {}
    for p in pairs:
        if p["kind"] != "gold":
            continue
        flawed_id = p["gen_b_id"] if p["gold_outcome"] == "a" else p["gen_a_id"]
        clean_id = p["gen_a_id"] if p["gold_outcome"] == "a" else p["gen_b_id"]
        error_type[flawed_id] = p["error_type"]
        error_type[clean_id] = "clean"
        verdict = by_pair.get(p["pair_id"], {}).get("verdict")
        out.append({"metric": "judge_verdict", "error_type": p["error_type"], "flagged": verdict == p["gold_outcome"]})
    for ad_id, etype in sorted(error_type.items()):
        f = by_ad.get(ad_id)
        flagged = bool(f and (f["hallucination"] or f["policy_flag"]))
        out.append({"metric": "judge_flags", "error_type": etype, "flagged": flagged})
    return out


def write_parquet(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".parquet.tmp")
    con = duckdb.connect()
    con.register("frame", pd.DataFrame(rows))
    con.execute(f"copy frame to '{tmp}' (format parquet)")
    tmp.replace(path)


def all_pairs(con, sets: list[str], seed: int) -> list[dict]:
    pairs = []
    if "eval" in sets:
        pairs += eval_pairs(con)[0]
    if "gold" in sets:
        pairs += gold_pairs(con)
    if "train" in sets:
        pairs += train_pairs(con, seed)
    return pairs


def run(sets: list[str], budget: float | None, client=None) -> int:
    settings = get_settings()
    cfg = config.load("judge")
    cache_dir = settings.data_dir / "judge_cache" / cfg["model"] / PROMPT_VERSION
    con = duckdb.connect()
    pairs = all_pairs(con, sets, cfg["seed"])
    n_calls, est = estimate(pairs, cfg, cache_dir)
    print(f"{len(pairs)} pairs, {n_calls} uncached calls, estimated ${est:.3f}")
    if n_calls and budget is not None and est > budget:
        print(f"over the ${budget:.2f} budget: not calling the judge", file=sys.stderr)
        return 2
    if n_calls and client is None:
        client = OpenAIJudge(cfg["model"], cfg["temperature"], cfg["seed"])
    jobs = [(p, o) for p in pairs for o in ORDERS]
    with ThreadPoolExecutor(max_workers=cfg["max_workers"]) as pool:
        records = list(pool.map(lambda job: judge_once(client, job[0], job[1], cfg, cache_dir), jobs))

    # Outputs cover every set judged so far, so re-run with all the sets you need.
    sha = git_sha()
    rows = [judgment_row(p, r, sha) for (p, _), r in zip(jobs, records, strict=True)]
    verdicts = pair_verdicts(rows)
    flags = ad_flags(rows)
    tag = "_".join(sorted(sets))
    metrics = settings.data_dir / "metrics"
    write_parquet(rows, metrics / f"{PROMPT_VERSION}_{tag}.parquet")
    write_parquet(verdicts, metrics / f"{PROMPT_VERSION}_{tag}_verdicts.parquet")
    write_parquet(flags, metrics / f"{PROMPT_VERSION}_{tag}_ad_flags.parquet")
    if "gold" in sets:
        gate = canary_gate_flags(pairs, verdicts, flags)
        (metrics / "judge_canary_flags.json").write_text(json.dumps(gate, indent=2))
    errors = sum(r["error"] is not None for r in rows)
    spent = sum(r["cost_usd"] for r in records)
    inconsistent = sum(not v["position_consistent"] for v in verdicts if v["complete"])
    print(
        f"judged {len(verdicts)} pairs ({errors} errored calls), position-inconsistent: {inconsistent}, "
        f"cost of these judgments: ${spent:.3f}"
    )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sets", nargs="+", choices=["eval", "gold", "train"], required=True)
    ap.add_argument("--budget", type=float, default=None, help="USD; refuse to call the judge above it")
    args = ap.parse_args()
    return run(args.sets, args.budget)


if __name__ == "__main__":
    sys.exit(main())
