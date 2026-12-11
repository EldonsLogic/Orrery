"""ERP-034: hand each tenant owner the periodic self-approved review report (Q-41, Q-563).

Read-only over the action-policy journal: it builds `self_approved_report` for the last full week and passes it
to a delivery port. The engine has no owner channel yet, so the scheduled entry point refuses to run (a failed
job, never a silent success) until a reviewed delivery is listed in `_REVIEWED_DELIVERIES` and configured.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
from typing import Callable, Iterable, Protocol

from .action_policy_store import ActionAudit, ActionPolicyStore, valid_instant

_LOGGER = logging.getLogger(__name__)
_REVIEW_DAYS = 7
# Reviewed delivery entry points (dotted paths) a site may configure. Empty until an owner channel exists and is
# reviewed; a test fake is never listed here.
_REVIEWED_DELIVERIES: frozenset[str] = frozenset()


@dataclass(frozen=True)
class SelfApprovalReview:
    """One tenant's self-approved allows with since <= time < until, as stored audit snapshots (no payloads)."""

    tenant_id: str
    since: datetime
    until: datetime
    records: tuple[ActionAudit, ...]


class ReviewDelivery(Protocol):
    """Port to the tenant owner.

    The adapter finds the owner from trusted tenant role data (never from the review), ignores a second
    delivery of the same (tenant_id, since, until), and returns True only once the review is accepted.
    """

    def deliver(self, review: SelfApprovalReview) -> bool: ...


class ReviewDeliveryError(RuntimeError):
    """A tenant's review was not built or not accepted; every other tenant was still attempted."""


def review_window(now: datetime) -> tuple[datetime, datetime]:
    """The last full week before `now`, Sunday 00:00 UTC to Sunday 00:00 UTC, so every run in a week agrees."""
    if not valid_instant(now):
        raise ValueError("Review window needs an aware instant")
    day = now.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    until = day - timedelta(days=(day.weekday() + 1) % 7)
    return until - timedelta(days=_REVIEW_DAYS), until


def deliver_reviews(store_path: str | Path, tenants: Iterable[str], delivery: ReviewDelivery,
                    clock: Callable[[], datetime]) -> tuple[SelfApprovalReview, ...]:
    """Build and deliver one review per tenant for the last window; raise if any tenant's review failed.

    `tenants` comes from trusted provisioning, never from a request. A missing, empty, foreign or not-yet-migrated
    journal raises instead of reporting a false "nothing self-approved"; the journal is opened read-only, so the
    job never creates, migrates or writes it.
    """
    if isinstance(tenants, str):
        raise TypeError("tenants must be a collection of tenant ids")
    tenants = tuple(sorted(set(tenants)))
    if not tenants:
        raise ValueError("Review needs at least one tenant")
    if not Path(store_path).is_file():
        raise FileNotFoundError("Action-policy journal not found; no review built")
    store = ActionPolicyStore.open_read_only(store_path)
    since, until = review_window(clock())
    delivered, failed = [], []
    for tenant_id in tenants:
        try:
            review = SelfApprovalReview(tenant_id, since, until, store.self_approved_report(tenant_id, since, until))
            if delivery.deliver(review) is not True:
                raise RuntimeError("Delivery did not acknowledge the review")
        except Exception:
            _LOGGER.exception("Self-approval review for tenant %r was not delivered", tenant_id)
            failed.append(tenant_id)
        else:
            delivered.append(review)
    if failed:
        raise ReviewDeliveryError(f"Self-approval review not delivered for tenants {failed!r}")
    return tuple(delivered)


def deliver_scheduled_reviews() -> int:
    """Weekly scheduler entry: this site's tenant only, taken from provisioning config like the event stream.

    No `action_policy_store` configured: the site keeps no approval journal, so there is nothing to review.
    A configured journal with no reviewed delivery, a missing journal or a failed delivery raises.
    """
    import frappe

    from ..adapter.record_events import _site_tenant

    if getattr(frappe.local, "request", None) is not None:
        raise RuntimeError("Self-approval review requires a background job")
    store_path = frappe.conf.get("action_policy_store")
    if store_path is None:
        return 0
    delivery_path = frappe.conf.get("self_approval_review_delivery")
    if not isinstance(delivery_path, str) or delivery_path not in _REVIEWED_DELIVERIES:
        raise RuntimeError("self_approval_review_delivery is not a reviewed delivery; owner review not delivered")
    if not isinstance(store_path, str):
        raise RuntimeError("action_policy_store must be a path")
    tenant_id = _site_tenant(frappe)
    delivery = frappe.get_attr(delivery_path)()
    return len(deliver_reviews(store_path, (tenant_id,), delivery, lambda: datetime.now(timezone.utc)))
