"""BPL-047 (Q-53, Q-77): `change_engine` is the one adapter id. The fake reports it and every sample artifact and
example Blueprint names it, so the engine's own name never appears in an artifact (ADR-0016)."""
import json
from pathlib import Path

import pytest

from adapter import fake
from adapter.contract import CONTRACTS
from adapter import testkit as t
from compiler.artifact import content_hash

CANONICAL = "change_engine"
SAMPLES = sorted((CONTRACTS / "examples").glob("compiled-artifact-*.json"))


def test_fake_reports_the_canonical_id():
    assert fake.ADAPTER_ID == CANONICAL and t.ENGINE_TARGET["adapter"] == CANONICAL


def test_there_are_sample_artifacts():
    assert SAMPLES


@pytest.mark.parametrize("path", SAMPLES, ids=lambda p: p.name)
def test_sample_artifacts_use_the_canonical_id_and_stay_sealed(path):
    a = json.loads(path.read_text(encoding="utf-8"))
    for art in (a, a["inverse"]):
        assert art["engineTarget"]["adapter"] == CANONICAL
        assert art["integrity"]["contentHash"] == content_hash(art)
        assert art["artifactId"] == "art_" + art["integrity"]["contentHash"][7:39]


def test_example_blueprint_uses_the_canonical_id():
    bp = json.loads((CONTRACTS / "examples" / "blueprint-trading-minimal.json").read_text(encoding="utf-8"))
    assert bp["meta"]["engineTarget"]["adapter"] == CANONICAL


def test_capabilities_reports_it(h):
    assert h.call("capabilities", t.ctx("platform"), {})["result"]["adapterId"] == CANONICAL
