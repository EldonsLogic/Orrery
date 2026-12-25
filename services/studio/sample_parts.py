"""Which parts of a plan are only samples: one rule for every page of the demo that names parts (WEB-062)."""
from __future__ import annotations

import json

from . import _paths as P

LIBRARY = P.BLUEPRINT_DIR / "library"


def sample_parts(blueprint: dict) -> list:
    """The ids of the plan's parts whose manifest does not stand in our component library. A manifest has no field for it and its
    name is not asked, so a part is marked until it is in the library."""
    ours = {json.loads(f.read_text(encoding="utf-8"))["id"] for f in LIBRARY.rglob("*.json")}
    return [c["id"] for c in blueprint["components"] if c["id"] not in ours]
