"""OPR-025: the reference backend passes the backend contract (any database adapter must pass it too)."""
import pytest

from search.memory import InMemoryBackend

from backend_conformance import CASES


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.__name__)
def test_memory_backend_meets_contract(case):
    case(InMemoryBackend)
