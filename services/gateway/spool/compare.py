"""PLT-028 slice 1: section 4.7 snapshot comparison as a pure function.

Used by recovery step 5 (`store.py`) and by PLT-032 before each acknowledgement, which is not built.
Any case the table does not cover is a mismatch (fail closed).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hmac
from typing import Mapping

from .constants import CHAIN_ZERO


@dataclass(frozen=True)
class LocalSnapshot:
    """`local_snapshot` (6.2): the local anchor, head, and the chain of every retained row."""

    pruned_through: int
    pruned_chain: bytes
    head_seq: int
    head_chain: bytes
    chain_at: Mapping[int, bytes] = field(default_factory=dict)
    prune_receipt_version: int = 0


@dataclass(frozen=True)
class StoreCheckpoint:
    """The store checkpoint for `(instance, stream)`: watermark and head. Step 5 requires the last two fields and
    refuses a checkpoint of another instance or stream; `compare_snapshot` does not look at them."""

    wm_seq: int
    wm_chain: bytes
    head_seq: int
    head_chain: bytes
    instance_id: str | None = None
    stream: str | None = None


def _eq(a: bytes | None, b: bytes | None) -> bool:
    return a is not None and b is not None and hmac.compare_digest(a, b)


def _local_chain(local: LocalSnapshot, seq: int) -> bytes | None:
    if seq == local.pruned_through:
        return local.pruned_chain
    if local.pruned_through < seq <= local.head_seq:
        return local.chain_at.get(seq)
    return None


def compare_snapshot(local: LocalSnapshot, store: StoreCheckpoint | None) -> tuple[bool, str]:
    """Return (True, "ok") or (False, reason). Watermark and head rows are independent; both must pass."""
    if store is None:
        if local.pruned_through == 0 and _eq(local.pruned_chain, CHAIN_ZERO):
            return True, "ok"
        return False, "store_absent_but_local_pruned"

    if store.wm_seq < 0 or store.head_seq < store.wm_seq:
        return False, "store_checkpoint_malformed"

    # Watermark rows.
    if local.pruned_through > store.wm_seq:
        return False, "local_pruned_beyond_watermark"
    if local.pruned_through == store.wm_seq:
        if not _eq(local.pruned_chain, store.wm_chain):
            return False, "watermark_chain_differs_at_anchor"
    else:
        if not _eq(_local_chain(local, store.wm_seq), store.wm_chain):
            return False, "watermark_chain_differs"

    # Head rows.
    if store.head_seq > local.head_seq:
        return False, "store_head_beyond_local_head"
    if store.head_seq == local.pruned_through:
        if not _eq(local.pruned_chain, store.head_chain):
            return False, "head_chain_differs_at_anchor"
    elif local.pruned_through < store.head_seq <= local.head_seq:
        if not _eq(_local_chain(local, store.head_seq), store.head_chain):
            return False, "head_chain_differs"
    else:
        return False, "store_head_below_local_anchor"
    return True, "ok"
