"""Import of the sibling validator, with the same path fallback as the compiler."""
from __future__ import annotations

import sys
from pathlib import Path

BLUEPRINT_DIR = Path(__file__).resolve().parents[1]
try:
    import validator  # type: ignore  # noqa: F401
except ImportError:
    sys.path.insert(0, str(BLUEPRINT_DIR))
from validator import Report, validate  # type: ignore  # noqa: E402
from validator.schema_step import run_schema  # type: ignore  # noqa: E402
from validator.versions import (VersionRefused, check_version, current_version, known_versions,  # type: ignore  # noqa: E402
                                parse_version, schema_of)

__all__ = ["Report", "validate", "run_schema", "VersionRefused", "check_version", "current_version", "known_versions",
           "parse_version", "schema_of"]
