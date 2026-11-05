"""Report which secrets are set, without ever printing their values."""

import sys

from adforge.settings import get_settings

KEYS = [
    ("OPENAI_API_KEY", "openai_api_key", True, "pairwise judge"),
    ("WANDB_API_KEY", "wandb_api_key", False, "run tracking; W&B runs offline without it"),
    ("HF_TOKEN", "hf_token", False, "not needed for ungated models"),
]


def main() -> int:
    settings = get_settings()
    missing_required = False
    for name, attr, required, purpose in KEYS:
        is_set = bool(getattr(settings, attr))
        status = "set" if is_set else "missing"
        kind = "required" if required else "optional"
        print(f"{name:<16} {status:<8} ({kind}: {purpose})")
        missing_required |= required and not is_set
    return 1 if missing_required else 0


if __name__ == "__main__":
    sys.exit(main())
