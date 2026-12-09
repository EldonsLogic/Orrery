"""Engine selection hook. STUDIO_ENGINE=fake (default) uses the in-memory fake adapter (BPL-025). STUDIO_ENGINE=module:factory
names a zero-argument factory returning an AdapterHarness (services/blueprint/adapter/README.md, contract section 15.1), so
the real adapter (BPL-012) can be plugged in later. Anything that cannot be imported or built refuses to start."""
from __future__ import annotations

import importlib
import os
import re
from dataclasses import dataclass
from typing import Callable

from . import _paths  # noqa: F401  (import path setup)
from adapter.harness import (AdapterHarness, EngineLoaded, FakeHarness, refuse_engine_module,  # type: ignore  # noqa: E402
                             refuse_loaded_engine)

ENV_VAR = "STUDIO_ENGINE"
_SPEC = re.compile(r"[A-Za-z_][A-Za-z0-9_.]*:[A-Za-z_][A-Za-z0-9_]*")
# The fake declares the 'attachment' value type unsupported (services/blueprint/tests/compiler/test_cmp_props.py, round trip).
FAKE_UNSUPPORTED_FIELD_TYPES = ("attachment",)
_LOADED = "the engine adapter loaded an engine module in-process, which is refused"


class EngineUnavailable(RuntimeError):
    """The configured engine cannot be used; the server must not start."""


@dataclass(frozen=True)
class Engine:
    kind: str                                  # "fake" or "plugged"
    factory: Callable[[], AdapterHarness]
    unsupported_field_types: tuple

    def new_harness(self) -> AdapterHarness:
        try:
            refuse_loaded_engine()
            h = self.factory()
            refuse_loaded_engine()  # the factory may load the engine (lbl #523)
        except EngineLoaded:
            raise EngineUnavailable(_LOADED) from None
        if not isinstance(h, AdapterHarness):
            raise EngineUnavailable("the engine factory did not return an AdapterHarness")
        return h

    def badge(self) -> dict:
        """What the UI shows. Never the engine's own name (ADR-0016)."""
        return {"kind": self.kind, "labelKey": "engine." + self.kind}


def load_engine(spec: str | None = None) -> Engine:
    spec = (os.environ.get(ENV_VAR, "") if spec is None else spec).strip() or "fake"
    if spec == "fake":
        return Engine("fake", FakeHarness, FAKE_UNSUPPORTED_FIELD_TYPES)
    if not _SPEC.fullmatch(spec):
        raise EngineUnavailable(f"{ENV_VAR} must be 'fake' or 'module:factory'")
    try:
        module, name = refuse_engine_module(spec)
    except ValueError:
        raise EngineUnavailable(f"{ENV_VAR} must name an adapter module as 'module:factory'") from None
    try:
        imported = importlib.import_module(module)  # engine-import-check: validated-loader module:factory spec checked by _SPEC and refuse_engine_module
        refuse_loaded_engine()
        factory = getattr(imported, name)
    except EngineLoaded:
        raise EngineUnavailable(f"{ENV_VAR}={spec} loaded an engine module in-process, which is refused") from None
    except Exception as exc:  # noqa: BLE001  (any failure at adapter import, ValueError and RuntimeError too)
        raise EngineUnavailable(f"{ENV_VAR}={spec} cannot be imported ({type(exc).__name__})") from None
    if not callable(factory):
        raise EngineUnavailable(f"{ENV_VAR}={spec} is not callable")
    engine = Engine("plugged", factory, ())
    try:
        engine.new_harness()
    except EngineUnavailable:
        raise
    except Exception as exc:  # noqa: BLE001  (any failure to build the adapter refuses to start)
        raise EngineUnavailable(f"{ENV_VAR}={spec} could not be built ({type(exc).__name__})") from None
    return engine
