"""The registered migration steps, one per hop, oldest first. A step is a pure function of the document: no clock, no
randomness, no I/O. A schema change adds its step here in the same PR (docs/architecture/blueprint-versioning.md)."""
from __future__ import annotations

from .core import register


@register("0.1.0", "0.16.0")
def align_the_label(doc: dict) -> dict:
    """No content change. Every Blueprint carried 0.1.0 while the contract file went on to 0.15.0, so a 0.1.0 document
    already has the shape of 0.16.0, which changes the version label only (Q-141, ADR-0144)."""
    return doc
