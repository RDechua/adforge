"""Secrets and paths.

Secrets come from the environment or a git-ignored .env file. Paths depend on the
target: "full" works on real data under data/, "fixture" works on the synthetic
fixture and writes only under build/demo/, so a demo run can never touch real outputs.
"""

from functools import cached_property
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = REPO_ROOT / "configs"
FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    adforge_target: Literal["full", "fixture"] = "full"
    openai_api_key: str | None = None
    wandb_api_key: str | None = None
    hf_token: str | None = None

    @property
    def is_fixture(self) -> bool:
        return self.adforge_target == "fixture"

    @cached_property
    def out_root(self) -> Path:
        """Root for everything a run writes: the repo itself, or build/demo for the fixture."""
        return REPO_ROOT / "build" / "demo" if self.is_fixture else REPO_ROOT

    @property
    def data_dir(self) -> Path:
        return self.out_root / "data"

    @property
    def warehouse_path(self) -> Path:
        return self.data_dir / "warehouse.duckdb"

    @property
    def datasets_dir(self) -> Path:
        return self.out_root / "datasets"

    @property
    def runs_dir(self) -> Path:
        return self.data_dir / "runs"

    @property
    def reports_dir(self) -> Path:
        return self.out_root / "reports"

    @property
    def exports_dir(self) -> Path:
        return self.out_root / "exports"


def get_settings() -> Settings:
    return Settings()
