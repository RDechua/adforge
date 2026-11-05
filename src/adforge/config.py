"""Load YAML configs from configs/."""

from functools import cache

import yaml

from adforge.settings import CONFIG_DIR, REPO_ROOT


@cache
def load(name: str) -> dict:
    return yaml.safe_load((CONFIG_DIR / f"{name}.yaml").read_text())


@cache
def dbt_vars() -> dict:
    """The vars block of dbt_project.yml, so Python records the same salts dbt used."""
    project = yaml.safe_load((REPO_ROOT / "dbt" / "dbt_project.yml").read_text())
    return project["vars"]
