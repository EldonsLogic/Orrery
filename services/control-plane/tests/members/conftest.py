import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # services/control-plane
sys.path.insert(0, str(Path(__file__).resolve().parent))  # members_support

from members_support import World  # noqa: E402


@pytest.fixture
def w():
    return World()
