import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
OPERATE = HERE.parents[1]
for p in (HERE, OPERATE):
    sys.path.insert(0, str(p))


@pytest.fixture(autouse=True)
def limits_without_a_clock(monkeypatch):
    """No test waits for a limit or depends on the speed of the machine; one test puts the real clock back."""
    from channel_helpers import LimitEvent
    monkeypatch.setattr("channels.service.Event", LimitEvent)
    monkeypatch.setattr("channels.people.PEOPLE_SECONDS", 120)
