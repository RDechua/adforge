import gzip
import hashlib
import threading
from functools import partial
from http.server import HTTPServer, SimpleHTTPRequestHandler

import pytest

from adforge.ingest.download import ChecksumError, check_free_space, download


@pytest.fixture
def served(tmp_path):
    root = tmp_path / "www"
    root.mkdir()
    body = b'{"parent_asin": "X1"}\n' * 1000
    (root / "file.jsonl").write_bytes(body)
    handler = partial(SimpleHTTPRequestHandler, directory=str(root))
    handler.log_message = lambda *args: None
    server = HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/file.jsonl", body
    server.shutdown()


def test_gzip_on_landing_keeps_published_hash(served, tmp_path):
    url, body = served
    dest = tmp_path / "out" / "file.jsonl.gz"
    sha = download(url, dest, gzip_output=True, expected_sha256=hashlib.sha256(body).hexdigest())
    assert sha == hashlib.sha256(body).hexdigest()
    assert gzip.decompress(dest.read_bytes()) == body
    assert not list(dest.parent.glob("*.part"))


def test_checksum_mismatch_leaves_nothing(served, tmp_path):
    url, _ = served
    dest = tmp_path / "out" / "file.jsonl.gz"
    with pytest.raises(ChecksumError):
        download(url, dest, gzip_output=True, expected_sha256="0" * 64)
    assert not dest.exists() and not list(dest.parent.glob("*"))


def test_free_space_check(tmp_path):
    check_free_space(tmp_path, 0)
    with pytest.raises(OSError):
        check_free_space(tmp_path, 1e9)
