import pytest


@pytest.fixture(autouse=True)
def fixture_target(monkeypatch):
    """Tests never touch real data: they run with the fixture target."""
    monkeypatch.setenv("ADFORGE_TARGET", "fixture")
