import pytest
import yaml

from adforge.datasets.canaries import CanaryError, load
from adforge.settings import FIXTURE_DIR

DEV = {"FXAL00057", "FXAL00074", "FXAL00112", "FXHE00044", "FXHE00066"}


def test_fixture_canaries_validate():
    rows = load(FIXTURE_DIR / "canaries.yaml", DEV)
    assert len(rows) == 15 and len({r["canary_id"] for r in rows}) == 15


def test_canaries_must_sit_on_dev_briefs(tmp_path):
    with pytest.raises(CanaryError):
        load(FIXTURE_DIR / "canaries.yaml", DEV - {"FXAL00057"})


def test_canary_counts_are_enforced(tmp_path):
    data = yaml.safe_load((FIXTURE_DIR / "canaries.yaml").read_text())
    data["canaries"] = data["canaries"][:-1]
    path = tmp_path / "c.yaml"
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(CanaryError):
        load(path, DEV)
