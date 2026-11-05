"""Local side of the Modal app: start it, call the GPU class, and download weights.

uv run python -m adforge.generate.modal_runner download --model qwen3-4b
"""

import argparse
import json

import modal

from adforge import config
from adforge.generate.estimate_cost import PRICES, load_price
from adforge.generate.modal_app import Generator, app, download_weights


class ModalBackend:
    """Runs the Generator class on the run's GPU for the lifetime of this object."""

    def __init__(self, run_config: dict):
        modal_gpu = load_price(PRICES, run_config["gpu"])["modal_string"]
        resources = run_config["resources"]
        self._output = modal.enable_output()
        self._output.__enter__()
        self._run = app.run()
        self._run.__enter__()
        self.app_id = app.app_id
        cls = Generator.with_options(
            gpu=modal_gpu,
            cpu=resources["cpu"],
            memory=resources["memory_mib"],
            scaledown_window=resources["scaledown_window_s"],
        )
        engine = dict(run_config["engine"], seed=run_config["decoding"]["seed"])
        self._generator = cls(
            hf_repo=run_config["hf_repo"],
            revision=run_config["revision"],
            engine_json=json.dumps(engine, sort_keys=True),
            chat_kwargs_json=json.dumps(run_config["chat_template_kwargs"], sort_keys=True),
        )

    def generate(self, batch: list[dict], sampling: dict) -> dict:
        result = self._generator.generate.remote(batch, sampling)
        if "error" in result:
            raise RuntimeError(f"model failed to load on {result['device_name']}:\n{result['error']}")
        return result

    def close(self) -> None:
        self._run.__exit__(None, None, None)
        self._output.__exit__(None, None, None)


def download(model_key: str) -> None:
    model = config.load("experiments")["models"][model_key]
    with modal.enable_output(), app.run():
        path = download_weights.remote(model["hf_repo"], model["revision"])
    print(f"{model_key}: weights cached at {path}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    dl = sub.add_parser("download", help="cache a model's weights in the Modal Volume (CPU only)")
    dl.add_argument("--model", required=True)
    args = ap.parse_args()
    if args.command == "download":
        download(args.model)


if __name__ == "__main__":
    main()
