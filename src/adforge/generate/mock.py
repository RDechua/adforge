"""MockGenerator: the GPU generator's interface, with template ads and no GPU or network.

Tests and the demo use it. A fixed share of its ads break a rule on purpose (a long
headline, an invented discount, a guarantee), so the demo exercises the rule checks.
"""

import hashlib
import json
import re
import time

from adforge.generate.prompt import CTAS


def _field(brief: str, name: str) -> str:
    match = re.search(rf"^{name}: (.*)$", brief, flags=re.MULTILINE)
    return match.group(1).strip() if match else ""


def _features(brief: str) -> list[str]:
    block = brief.split("KEY FEATURES:", 1)[-1].split("CUSTOMER RATING:", 1)[0]
    return [line[2:].strip() for line in block.splitlines() if line.startswith("- ")]


def _bucket(*parts: object) -> int:
    return int(hashlib.md5("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def template_ad(brief: str, variant: int, flaw_every: int = 12, salt: str = "") -> dict:
    title = _field(brief, "PRODUCT").split(",")[0]
    features = _features(brief) or ["Simple to use"]
    bucket = _bucket(title, variant, salt)
    words = title.split()
    headline = " ".join(words[1:4]) if len(words) > 1 else title
    feature = features[variant % len(features)]
    description = f"{feature}. {_field(brief, 'BRAND')} quality for everyday use."
    ad = {"headline": headline[:30], "description": description[:90], "cta": CTAS[bucket % len(CTAS)]}

    flaw = bucket % flaw_every
    if flaw == 0:
        ad["headline"] = f"{title}, now even better than ever"
    elif flaw == 1:
        ad["description"] = f"{feature}. Save 25% when you order today."
    elif flaw == 2:
        ad["description"] = f"{feature}. Results guaranteed or your money back."
    return ad


class MockGenerator:
    """flaw_every sets how often an ad breaks a rule, so two mock models differ in quality."""

    device_name = "mock"

    def __init__(self, flaw_every: int = 12, salt: str = ""):
        self.flaw_every = flaw_every
        self.salt = salt

    def generate(self, batch: list[dict], sampling: dict) -> dict:
        """batch: [{"request_id", "messages"}]. Returns the same shape as the GPU generator."""
        start = time.perf_counter()
        outputs = []
        for item in batch:
            brief = item["messages"][-1]["content"].removeprefix("PRODUCT BRIEF:\n")
            variants = []
            for v in range(sampling["n"]):
                text = json.dumps(template_ad(brief, v, self.flaw_every, self.salt))
                variants.append({"text": text, "output_tokens": len(text) // 4, "finish_reason": "stop"})
            prompt_tokens = sum(len(m["content"]) for m in item["messages"]) // 4
            outputs.append({"request_id": item["request_id"], "prompt_tokens": prompt_tokens, "variants": variants})
        return {
            "outputs": outputs,
            "gen_seconds": time.perf_counter() - start,
            "device_name": self.device_name,
            "telemetry": {},
        }
