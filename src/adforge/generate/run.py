"""Generate ads for one (model, GPU) cell over a frozen dataset.

Resumable: run_id comes from the config, every batch is written as soon as it
finishes, and finished batches are skipped on a rerun. Each invocation is a
session with its own cold start and billed time, appended to sessions.jsonl.

    uv run python -m adforge.generate.run --model mock --gpu mock --dataset eval_test_v1
    uv run python -m adforge.generate.run --model qwen3-4b --gpu L4 --dataset eval_test_v1 --budget 3
"""

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pandas as pd

from adforge import config
from adforge.datasets.export import dataset_dir
from adforge.generate import estimate_cost
from adforge.generate.mock import MockGenerator
from adforge.generate.prompt import PROMPT_VERSION, build_messages, parse_ad
from adforge.ids import config_hash, git_sha, md5_id
from adforge.settings import get_settings

# What torch.cuda.get_device_name() must contain for each requested GPU.
EXPECTED_DEVICE = {
    "L4": ["L4"],
    "A100-80GB": ["A100", "80GB"],
    "A100-40GB": ["A100", "40GB"],
    "mock": ["mock"],
}


class HardwareMismatchError(RuntimeError):
    pass


def load_dataset(dataset_version: str) -> tuple[dict, list[dict]]:
    folder = dataset_dir(get_settings(), dataset_version)
    manifest = json.loads((folder / "manifest.json").read_text())
    rows = (
        duckdb.connect()
        .execute(f"select product_id, brief_text from read_parquet('{folder / 'data.parquet'}') order by 1")
        .fetchall()
    )
    return manifest, [{"product_id": p, "brief_text": b} for p, b in rows]


def build_run_config(cfg: dict, model_key: str, gpu: str, manifest: dict) -> dict:
    model = cfg["models"][model_key]
    return {
        "model_key": model_key,
        "hf_repo": model["hf_repo"],
        "revision": model["revision"],
        "chat_template_kwargs": model.get("chat_template_kwargs", {}),
        "gpu": gpu,
        "dataset_version": manifest["dataset_version"],
        "dataset_hash": manifest["content_hash"],
        "prompt_version": PROMPT_VERSION,
        "decoding": cfg["decoding"],
        "engine": cfg["engine"],
        "resources": cfg["resources"],
        "vllm_version": cfg.get("vllm_version"),
        "batch_size": cfg["batch_size"],
    }


def make_run_id(run_config: dict) -> str:
    return md5_id(
        config_hash(run_config),
        run_config["model_key"],
        run_config["gpu"],
        run_config["dataset_version"],
        run_config["decoding"]["name"],
    )[:12]


def check_device(gpu: str, device_name: str) -> None:
    if not all(part in device_name for part in EXPECTED_DEVICE[gpu]):
        raise HardwareMismatchError(f"requested {gpu}, but the container reports {device_name!r}")


def generation_rows(result: dict, run_id: str, batch_id: int, run_config: dict, sha: str) -> list[dict]:
    rows = []
    created_at = datetime.now(UTC).isoformat(timespec="seconds")
    for out in result["outputs"]:
        for variant_idx, variant in enumerate(out["variants"]):
            ad = parse_ad(variant["text"])
            rows.append(
                {
                    "generation_id": md5_id(run_id, out["request_id"], variant_idx),
                    "run_id": run_id,
                    "batch_id": batch_id,
                    "product_id": out["request_id"],
                    "variant_idx": variant_idx,
                    "model_key": run_config["model_key"],
                    "gpu": run_config["gpu"],
                    "raw_text": variant["text"],
                    "headline": ad["headline"] if ad else None,
                    "description": ad["description"] if ad else None,
                    "cta": ad["cta"] if ad else None,
                    "json_valid": ad is not None,
                    "prompt_tokens": out["prompt_tokens"],
                    "output_tokens": variant["output_tokens"],
                    "finish_reason": variant["finish_reason"],
                    "dataset_version": run_config["dataset_version"],
                    "prompt_version": run_config["prompt_version"],
                    "config_hash": config_hash(run_config),
                    "git_sha": sha,
                    "created_at": created_at,
                }
            )
    return rows


def write_parquet(rows: list[dict], path: Path) -> None:
    tmp = path.with_suffix(".parquet.tmp")
    con = duckdb.connect()
    con.register("frame", pd.DataFrame(rows))
    con.execute(f"copy frame to '{tmp}' (format parquet)")
    con.close()
    tmp.replace(path)


def open_backend(run_config: dict, model: dict):
    if model["family"] == "mock":
        return MockGenerator(model["flaw_every"], salt=run_config["model_key"])
    from adforge.generate.modal_runner import ModalBackend

    return ModalBackend(run_config)


TELEMETRY_FIELDS = [
    "gpu_util_mean",
    "gpu_util_max",
    "mem_used_gib_mean",
    "mem_used_gib_max",
    "power_w_mean",
    "power_w_max",
]


def combine_telemetry(batches: list[dict]) -> dict:
    """Sample-weighted means and overall maxima across batches; None when nothing was sampled."""
    sampled = [b["telemetry"] for b in batches if b.get("telemetry")]
    total = sum(t["n_samples"] for t in sampled)
    out = {}
    for field in TELEMETRY_FIELDS:
        if not total:
            out[field] = None
        elif field.endswith("_max"):
            out[field] = max(t[field] for t in sampled)
        else:
            out[field] = sum(t[field] * t["n_samples"] for t in sampled) / total
    return out


def summarize(run_dir: Path, run_config: dict, model: dict, run_id: str, n_batches: int, status: str) -> dict:
    """run.json: flat fields only, so the warehouse can read every run with one declared schema."""
    batches = [json.loads(p.read_text()) for p in sorted(run_dir.glob("batch_*.json"))]
    sessions = [json.loads(line) for line in (run_dir / "sessions.jsonl").read_text().splitlines() if line]
    run_json = run_dir / "run.json"
    previous = json.loads(run_json.read_text()) if run_json.exists() else {}
    devices = sorted({b["device_name"] for b in batches})
    first = sessions[0] if sessions else {}
    return {
        "run_id": run_id,
        "status": status if len(batches) == n_batches else "partial",
        "config_hash": config_hash(run_config),
        "git_sha": sessions[-1]["git_sha"] if sessions else git_sha(),
        "model_key": run_config["model_key"],
        "hf_repo": run_config["hf_repo"],
        "revision": run_config["revision"],
        "family": model["family"],
        "params_b": model["params_b"],
        "license": model["license"],
        "dtype": run_config["engine"]["dtype"],
        "gpu": run_config["gpu"],
        "device_name_verified": devices[0] if len(devices) == 1 else ",".join(devices),
        "vllm_version": batches[0].get("vllm_version") if batches else None,
        "dataset_version": run_config["dataset_version"],
        "prompt_version": run_config["prompt_version"],
        "decoding": run_config["decoding"]["name"],
        "k_variants": run_config["decoding"]["n"],
        "cpu_cores": run_config["resources"]["cpu"],
        "mem_gib": run_config["resources"]["memory_mib"] / 1024,
        "started_at": first.get("started_at"),
        "finished_at": sessions[-1]["finished_at"] if sessions else None,
        # Container-side model load (weights, compile, CUDA graphs): excludes GPU queue time and image pull.
        "cold_start_s": batches[0].get("load_seconds") if batches else None,
        # Local time from the first call to its result minus generation: includes waiting for a GPU.
        "first_result_wait_s": first.get("cold_start_s"),
        "n_sessions": len(sessions),
        "billed_seconds": sum(s["billed_seconds"] for s in sessions),
        "modal_app_ids": [s["modal_app_id"] for s in sessions if s.get("modal_app_id")],
        "actual_cost_usd": previous.get("actual_cost_usd"),
        "gen_seconds": sum(b["gen_seconds"] for b in batches),
        "n_batches": len(batches),
        "n_generations": sum(b["n_generations"] for b in batches),
        "prompt_tokens": sum(b["prompt_tokens"] for b in batches),
        "output_tokens": sum(b["output_tokens"] for b in batches),
        **combine_telemetry(batches),
    }


def run(model_key: str, gpu: str, dataset_version: str, budget: float | None, tok_per_s: float | None) -> int:
    settings = get_settings()
    cfg = config.load("experiments")
    manifest, rows = load_dataset(dataset_version)
    run_config = build_run_config(cfg, model_key, gpu, manifest)
    model = cfg["models"][model_key]
    run_id = make_run_id(run_config)
    run_dir = settings.runs_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    size = cfg["batch_size"]
    batches = [rows[i : i + size] for i in range(0, len(rows), size)]
    pending = [i for i in range(len(batches)) if not (run_dir / f"batch_{i}.parquet").exists()]
    print(f"run {run_id}: {model_key} on {gpu}, {dataset_version}, {len(pending)}/{len(batches)} batches to do")
    if not pending:
        summary = summarize(run_dir, run_config, model, run_id, len(batches), "success")
        (run_dir / "run.json").write_text(json.dumps(summary, indent=2))
        return 0

    if gpu != "mock":
        n_requests = sum(len(batches[i]) for i in pending) * cfg["decoding"]["n"]
        estimate = estimate_cost.estimate(gpu, n_requests, tok_per_s=tok_per_s)
        print(
            f"estimate: ~${estimate['est_cost_usd']:.2f} for {n_requests} ads ({estimate['est_billed_s']:.0f}s billed)"
        )
        if budget is not None and estimate["est_cost_usd"] > budget:
            print(f"over the ${budget:.2f} budget: not launching", file=sys.stderr)
            return 2

    sampling = cfg["decoding"]
    sha = git_sha()
    started_at = datetime.now(UTC).isoformat(timespec="seconds")
    session_start = time.perf_counter()
    cold_start_s = None
    backend = open_backend(run_config, model)
    try:
        for i in pending:
            batch = [{"request_id": r["product_id"], "messages": build_messages(r["brief_text"])} for r in batches[i]]
            call_start = time.perf_counter()
            result = backend.generate(batch, sampling)
            check_device(gpu, result["device_name"])
            if cold_start_s is None:
                cold_start_s = max(0.0, time.perf_counter() - call_start - result["gen_seconds"])
            out_rows = generation_rows(result, run_id, i, run_config, sha)
            write_parquet(out_rows, run_dir / f"batch_{i}.parquet")
            stats = {
                "batch_id": i,
                "device_name": result["device_name"],
                "gen_seconds": result["gen_seconds"],
                "n_generations": len(out_rows),
                "prompt_tokens": sum(o["prompt_tokens"] for o in result["outputs"]),
                "output_tokens": sum(r["output_tokens"] for r in out_rows),
                "telemetry": result.get("telemetry", {}),
                "load_seconds": result.get("load_seconds"),
                "vllm_version": result.get("vllm_version"),
            }
            (run_dir / f"batch_{i}.json").write_text(json.dumps(stats, indent=2))
            print(f"  batch {i}: {len(out_rows)} ads, {stats['output_tokens']} tokens in {stats['gen_seconds']:.1f}s")
    finally:
        close = getattr(backend, "close", None)
        if close:
            close()
        wall = time.perf_counter() - session_start
        session = {
            "started_at": started_at,
            "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "cold_start_s": cold_start_s,
            "wall_seconds": wall,
            # Upper bound: Modal bills container uptime, which this wall clock contains, plus idle scaledown.
            "billed_seconds": 0.0 if gpu == "mock" else wall + cfg["resources"]["scaledown_window_s"],
            "modal_app_id": getattr(backend, "app_id", None),
            "git_sha": sha,
        }
        with (run_dir / "sessions.jsonl").open("a") as f:
            f.write(json.dumps(session) + "\n")

    summary = summarize(run_dir, run_config, model, run_id, len(batches), "success")
    (run_dir / "run.json").write_text(json.dumps(summary, indent=2))
    print(f"run {run_id}: {summary['status']}, {summary['n_generations']} ads")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", required=True)
    ap.add_argument("--gpu", required=True)
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--budget", type=float, default=None, help="USD; refuse to launch above it")
    ap.add_argument("--tok-per-s", type=float, default=None, help="measured throughput for the estimate")
    args = ap.parse_args()
    return run(args.model, args.gpu, args.dataset, args.budget, args.tok_per_s)


if __name__ == "__main__":
    sys.exit(main())
