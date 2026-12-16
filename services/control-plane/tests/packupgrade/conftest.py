import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # services/control-plane
sys.path.insert(0, str(Path(__file__).resolve().parent))  # pu_support

import pytest


@pytest.fixture(autouse=True)
def _scaled_soak(request, monkeypatch):
    """Most tests run on an hours scale; they use a 1 h canary and a 30 min gap. `real_soak` tests use the real
    ADR-0093 section 2.1 values (24 h and 72 h)."""
    if request.node.get_closest_marker("real_soak"):
        return
    from packupgrade import scheduler
    monkeypatch.setattr(scheduler, "MIN_CANARY_SECONDS", 3600)
    monkeypatch.setattr(scheduler, "MIN_CANARY_GAP_SECONDS", 1800)


def pytest_configure(config):
    config.addinivalue_line("markers", "real_soak: run with the real ADR-0093 soak values")
