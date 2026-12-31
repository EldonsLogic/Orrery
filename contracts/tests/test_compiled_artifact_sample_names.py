"""The three samples from before certification levels (artifact schema 0.1.0) carry their version in the name, like the later ones
(ERP-046, ADR-0106 point 7). Tests of the engine adapter still read the names without a version. Until they read the new ones
the old files stay, byte for byte the same; once the old files are gone, this test has nothing left to compare and goes too."""
import json
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
NAMES = ("add-field", "add-workflow-state", "remove-field")


@pytest.mark.parametrize("name", NAMES)
def test_the_old_name_is_a_copy_of_the_named_version(name):
    new, old = EXAMPLES / f"compiled-artifact-v0-1-{name}.json", EXAMPLES / f"compiled-artifact-{name}.json"
    assert json.loads(new.read_text(encoding="utf-8"))["artifactSchema"] == "0.1.0"
    assert not old.exists() or old.read_bytes() == new.read_bytes()
