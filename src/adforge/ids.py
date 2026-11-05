"""Deterministic IDs and run metadata, so reruns never duplicate rows."""

import hashlib
import json
import subprocess

from adforge.settings import REPO_ROOT


def md5_id(*parts: object) -> str:
    """md5 of the natural key. Parts are joined with '|' so ('1', '23') and ('12', '3') differ."""
    return hashlib.md5("|".join(str(p) for p in parts).encode()).hexdigest()


def config_hash(config: dict) -> str:
    """Hash of a config dict that ignores key order."""
    return hashlib.md5(json.dumps(config, sort_keys=True, default=str).encode()).hexdigest()


def git_sha() -> str:
    """Current commit, with a -dirty suffix when tracked files have uncommitted changes."""
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return f"{sha}-dirty" if dirty else sha
