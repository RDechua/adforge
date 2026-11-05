"""Modal app that generates ads with vLLM on a pinned GPU.

vLLM, torch, and pynvml exist only in this image, so they are imported inside the
functions. The GPU is chosen per run with Generator.with_options(gpu=...).
Weights are downloaded into a Volume by a separate CPU function first, so no timed
section ever includes a download.
"""

import json
import threading
import time
import traceback

import modal

VLLM_VERSION = "0.32.0"
CACHE = "/cache"

app = modal.App("adforge-gen")
hf_cache = modal.Volume.from_name("adforge-hf-cache", create_if_missing=True)
image = (
    modal.Image.debian_slim(python_version="3.12")
    .uv_pip_install(f"vllm=={VLLM_VERSION}", "nvidia-ml-py")
    .env(
        {
            "HF_HOME": f"{CACHE}/hf",
            "HF_HUB_DISABLE_TELEMETRY": "1",
            # Plain HTTP downloads resume partial files; the Xet backend stalled on a large shard.
            "HF_HUB_DISABLE_XET": "1",
            "VLLM_NO_USAGE_STATS": "1",
            # FlashInfer's sampler compiles a kernel on first use, which needs the CUDA toolkit
            # this slim image doesn't have; vLLM falls back to its PyTorch sampler.
            "VLLM_USE_FLASHINFER_SAMPLER": "0",
        }
    )
    .add_local_python_source("adforge")
)


@app.function(image=image, volumes={CACHE: hf_cache}, cpu=2, memory=4096, timeout=3600)
def download_weights(hf_repo: str, revision: str) -> str:
    from huggingface_hub import snapshot_download

    path = snapshot_download(hf_repo, revision=revision, ignore_patterns=["*.pth", "original/*"])
    hf_cache.commit()
    return path


class GpuSampler:
    """Samples GPU utilization, memory, and power once per second in a background thread."""

    def __init__(self, interval: float = 1.0):
        self.interval = interval
        self.samples: list[tuple[float, float, float]] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        import pynvml

        pynvml.nvmlInit()
        handle = pynvml.nvmlDeviceGetHandleByIndex(0)
        while not self._stop.is_set():
            util = pynvml.nvmlDeviceGetUtilizationRates(handle).gpu
            mem_gib = pynvml.nvmlDeviceGetMemoryInfo(handle).used / 2**30
            power_w = pynvml.nvmlDeviceGetPowerUsage(handle) / 1000
            self.samples.append((util, mem_gib, power_w))
            self._stop.wait(self.interval)
        pynvml.nvmlShutdown()

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        self._thread.join()

    def summary(self) -> dict:
        if not self.samples:
            return {}
        util, mem, power = zip(*self.samples, strict=True)
        return {
            "n_samples": len(self.samples),
            "gpu_util_mean": sum(util) / len(util),
            "gpu_util_max": max(util),
            "mem_used_gib_mean": sum(mem) / len(mem),
            "mem_used_gib_max": max(mem),
            "power_w_mean": sum(power) / len(power),
            "power_w_max": max(power),
        }


@app.cls(image=image, gpu="L4", cpu=4, memory=32768, timeout=3600, scaledown_window=2, volumes={CACHE: hf_cache})
class Generator:
    hf_repo: str = modal.parameter()
    revision: str = modal.parameter()
    engine_json: str = modal.parameter()
    chat_kwargs_json: str = modal.parameter(default="{}")

    @modal.enter()
    def load(self) -> None:
        # A failure here is returned to the caller by generate() instead of raised: a container
        # that fails during startup gets retried by Modal, and each retry is billed GPU time.
        self.load_error = None
        self.device_name = "unknown"
        try:
            self._load()
        except Exception:
            self.load_error = traceback.format_exc()

    def _load(self) -> None:
        import torch
        import vllm

        start = time.perf_counter()
        engine = json.loads(self.engine_json)
        self.chat_kwargs = json.loads(self.chat_kwargs_json)
        self.device_name = torch.cuda.get_device_name(0)
        self.vllm_version = vllm.__version__
        self.llm = vllm.LLM(
            model=self.hf_repo,
            revision=self.revision,
            dtype=engine["dtype"],
            max_model_len=engine["max_model_len"],
            seed=engine["seed"],
        )
        self.load_seconds = time.perf_counter() - start
        # One tiny request so graph capture and kernel warm-up stay out of measured throughput.
        warmup = [[{"role": "user", "content": "Say hello."}]]
        self.llm.chat(warmup, vllm.SamplingParams(max_tokens=8), use_tqdm=False, chat_template_kwargs=self.chat_kwargs)
        self.ready_seconds = time.perf_counter() - start

    @modal.method()
    def generate(self, batch: list[dict], sampling: dict) -> dict:
        if self.load_error:
            return {"error": self.load_error, "device_name": self.device_name}
        from vllm import SamplingParams
        from vllm.sampling_params import StructuredOutputsParams

        from adforge.generate.prompt import AD_SCHEMA

        params = SamplingParams(
            n=sampling["n"],
            temperature=sampling["temperature"],
            top_p=sampling["top_p"],
            max_tokens=sampling["max_tokens"],
            seed=sampling["seed"],
            structured_outputs=StructuredOutputsParams(json=AD_SCHEMA),
        )
        conversations = [item["messages"] for item in batch]
        with GpuSampler() as sampler:
            start = time.perf_counter()
            results = self.llm.chat(conversations, params, use_tqdm=False, chat_template_kwargs=self.chat_kwargs)
            gen_seconds = time.perf_counter() - start
        outputs = []
        for item, result in zip(batch, results, strict=True):
            outputs.append(
                {
                    "request_id": item["request_id"],
                    "prompt_tokens": len(result.prompt_token_ids),
                    "variants": [
                        {"text": c.text, "output_tokens": len(c.token_ids), "finish_reason": c.finish_reason}
                        for c in result.outputs
                    ],
                }
            )
        return {
            "outputs": outputs,
            "gen_seconds": gen_seconds,
            "device_name": self.device_name,
            "load_seconds": self.load_seconds,
            "ready_seconds": self.ready_seconds,
            "vllm_version": self.vllm_version,
            "telemetry": sampler.summary(),
        }
