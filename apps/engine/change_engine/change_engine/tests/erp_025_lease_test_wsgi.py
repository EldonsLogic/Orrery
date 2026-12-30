"""Test only (ERP-025 slice 7b part 2): the headless engine entry with a one-slot test lease store put in.

The real-engine test starts its own gunicorn on this module, so the method's success path runs on the engine image
while production keeps `LEASE_STORE` at None and answers `other` (ADR-0145 3.3). Never served outside tests.
"""
from __future__ import annotations

import threading

from change_engine.api import act_as_hook


class OneSlotLeases:
    """One render at a time per process; a slot is given back on release. Not 7c's store: no expiry, no host cap."""

    def __init__(self) -> None:
        self._lock, self._busy = threading.Lock(), False

    def acquire(self, site: str):
        with self._lock:
            if self._busy:
                return None
            self._busy = True
            return site

    def release(self, lease) -> None:
        with self._lock:
            self._busy = False


act_as_hook.LEASE_STORE = OneSlotLeases()

from change_engine.wsgi import application  # noqa: E402  (served through the request screen, as in production)

__all__ = ["application"]
