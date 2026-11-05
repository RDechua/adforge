"""Download raw files with retries, streaming to disk and hashing as they arrive."""

import gzip
import hashlib
import shutil
from pathlib import Path

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

CHUNK = 1 << 20


class ChecksumError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def check_free_space(folder: Path, min_free_gb: float) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    free_gb = shutil.disk_usage(folder).free / 1e9
    if free_gb < min_free_gb:
        raise OSError(f"only {free_gb:.1f} GB free under {folder}; need at least {min_free_gb} GB")


@retry(
    retry=retry_if_exception_type(httpx.TransportError),
    stop=stop_after_attempt(5),
    wait=wait_exponential(multiplier=2, max=60),
    reraise=True,
)
def download(url: str, dest: Path, gzip_output: bool = False, expected_sha256: str | None = None) -> str:
    """Stream url to dest via a temp file and return the sha256 of the bytes as served.

    With gzip_output, the bytes are compressed on the way to disk; the hash is still of
    the original bytes, so it can be checked against the publisher's checksum.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    digest = hashlib.sha256()
    with httpx.stream("GET", url, follow_redirects=True, timeout=httpx.Timeout(60.0)) as resp:
        resp.raise_for_status()
        with tmp.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) if gzip_output else raw as out:
            for chunk in resp.iter_bytes(CHUNK):
                out.write(chunk)
                digest.update(chunk)
    sha = digest.hexdigest()
    if expected_sha256 and sha != expected_sha256:
        tmp.unlink()
        raise ChecksumError(f"{url}: sha256 {sha[:12]} does not match the published {expected_sha256[:12]}")
    tmp.replace(dest)
    return sha


def copy_local(src: Path, dest: Path) -> str:
    """Land a local file (the fixture) the same way a download would."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)
    return sha256_file(dest)
