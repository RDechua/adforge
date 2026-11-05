import json

import pytest

from adforge.generate.mock import MockGenerator
from adforge.generate.prompt import CTAS, build_messages, parse_ad
from adforge.generate.run import HardwareMismatchError, check_device, generation_rows, make_run_id

BRIEF = """PRODUCT: Lumora Hydrating Face Serum, 1 fl oz
BRAND: Lumora
CATEGORY: All Beauty
PRICE: $19.99
KEY FEATURES:
- Hyaluronic acid
- Fragrance free
CUSTOMER RATING: 4.4/5 from 210 ratings"""
SAMPLING = {"n": 2, "temperature": 0.8, "top_p": 0.95, "max_tokens": 120, "seed": 1234}


def test_mock_generator_matches_interface_and_is_deterministic():
    batch = [{"request_id": "p1", "messages": build_messages(BRIEF)}]
    first = MockGenerator().generate(batch, SAMPLING)
    second = MockGenerator().generate(batch, SAMPLING)
    assert [o["variants"] for o in first["outputs"]] == [o["variants"] for o in second["outputs"]]
    assert set(first) >= {"outputs", "gen_seconds", "device_name"}
    (out,) = first["outputs"]
    assert out["request_id"] == "p1" and len(out["variants"]) == 2
    for variant in out["variants"]:
        ad = parse_ad(variant["text"])
        assert ad is not None and ad["cta"] in CTAS


@pytest.mark.parametrize(
    ("text", "ok"),
    [
        ('{"headline": "a", "description": "b", "cta": "Shop now"}', True),
        ('{"headline": "a", "description": "b"}', False),
        ("not json", False),
        ('["a"]', False),
        ('{"headline": 1, "description": "b", "cta": "Shop now"}', False),
    ],
)
def test_parse_ad(text, ok):
    assert (parse_ad(text) is not None) is ok


def test_run_id_depends_on_config():
    base = {"model_key": "m", "gpu": "L4", "dataset_version": "d_v1", "decoding": {"name": "k2", "seed": 1}}
    changed = json.loads(json.dumps(base))
    changed["decoding"]["seed"] = 2
    assert make_run_id(base) == make_run_id(json.loads(json.dumps(base)))
    assert make_run_id(base) != make_run_id(changed)


def test_check_device():
    check_device("A100-80GB", "NVIDIA A100-SXM4-80GB")
    check_device("L4", "NVIDIA L4")
    with pytest.raises(HardwareMismatchError):
        check_device("A100-80GB", "NVIDIA A100-SXM4-40GB")
    with pytest.raises(HardwareMismatchError):
        check_device("L4", "NVIDIA A10G")


def test_generation_rows_record_versions():
    result = MockGenerator().generate([{"request_id": "p1", "messages": build_messages(BRIEF)}], SAMPLING)
    run_config = {
        "model_key": "mock",
        "gpu": "mock",
        "dataset_version": "eval_test_v1",
        "prompt_version": "gen_v1",
    }
    rows = generation_rows(result, "run1", 0, run_config, "abc123")
    assert len({r["generation_id"] for r in rows}) == 2
    for row in rows:
        assert row["dataset_version"] == "eval_test_v1" and row["prompt_version"] == "gen_v1"
        assert row["git_sha"] == "abc123" and row["config_hash"]
