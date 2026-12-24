"""PLT-028 slice 2b-3: what path S (TX12) does outside its transaction (gateway-audit-spool.md 2.3, sections 3, 5.1 and
5.2 step 1): the two buckets and the check of `R_s` before the writer lock, the source digest, and the contract of the
caller: the refusal is always sent with its own code, and one that is not recorded is counted once and paged.
"""
from __future__ import annotations

from collections import OrderedDict
import hashlib
import hmac
import ipaddress
import time
from typing import Any, Callable, Mapping

from . import rows
from .constants import (
    KEY_ID_MAX_BYTES, MALFORMED_PLACEHOLDER, RECORD_UNITS, RECOVERY_SEQ_BOUND, ROUTE_FIELDS, SECURITY_FILE_BURST,
    SECURITY_FILE_INTERVAL_NS, SECURITY_RESERVE_UNITS, SECURITY_SOURCE_BURST, SECURITY_SOURCE_INTERVAL_NS,
    SECURITY_SOURCE_TABLE, SOURCE_MAC_TAG, STATE_KEY_MISSING, STATE_SERVING,
    UNRECORDED_PAGE_NS, USAGE_TOTAL,
)
from .crypto import lp
from .errors import AdmissionRefused, BodyTooLarge, RecordRefused, SpoolFull, SpoolNotServing

_now_ns = time.monotonic_ns


class SecurityBuckets:
    """The token buckets of section 3, called with the buffer mutex held. Each is kept as the time at which it is full
    again, in integer nanoseconds, so a token is back exactly one interval later."""

    def __init__(self) -> None:
        self._file = 0
        self._sources: OrderedDict[str, int] = OrderedDict()  # least recently used first

    def refusal(self, source: str, now: int) -> str | None:
        """Takes one token from both buckets, or none and returns the reason."""
        full_at = max(self._sources.pop(source, now), now)
        self._sources[source] = full_at
        if len(self._sources) > SECURITY_SOURCE_TABLE:
            self._sources.popitem(last=False)  # only resets that source's fairness
        if full_at - now > (SECURITY_SOURCE_BURST - 1) * SECURITY_SOURCE_INTERVAL_NS:
            return "source_rate"
        file_full_at = max(self._file, now)
        if file_full_at - now > (SECURITY_FILE_BURST - 1) * SECURITY_FILE_INTERVAL_NS:
            return "file_rate"
        self._sources[source] = full_at + SECURITY_SOURCE_INTERVAL_NS
        self._file = file_full_at + SECURITY_FILE_INTERVAL_NS
        return None


def peer_group(peer: Any) -> str:
    """The peer address, IPv6 by /64. An IPv4 address mapped into IPv6 counts as itself, or all of them would share one
    /64. Anything unreadable is one shared source: a record is never refused for it."""
    try:
        address = ipaddress.ip_address(peer if isinstance(peer, str) else "")
    except ValueError:
        return "unknown"
    if address.version == 6:
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.IPv6Address(int(address) >> 64 << 64)) + "/64"
    return str(address)


class SecurityRefusals:
    """Mixed into `SpoolFile`."""

    def record_security_refusal(self, audit_id: str, tenant_id: str, code: str, fields: Mapping[str, Any],
                                send: Callable[[str], Any], *, peer: str | None = None) -> bool:
        """Section 3: record the refusal with TX12, then `send(code)`: after `COMMIT`, or at once if nothing can be
        written. `send` gets the request's own code in every case, never 503 or 429, and is called exactly once.

        False: not recorded; counted once for the platform aggregate, and `security_refusal_unrecorded` pages at most
        once per minute for this file. Either way a read that `begin_read` holds for this id and tenant is over. An
        error in the counting itself is raised, but only after `send` and the page.
        """
        try:
            self.write_security_refusal(audit_id, tenant_id, code, fields, peer=peer)
        except Exception as exc:  # noqa: BLE001 - whatever happened to the record, the refusal goes out
            try:
                if not getattr(exc, "counted", False):
                    source = self._security_source(tenant_id, fields, peer)
                    with self._ledger.mutex:
                        self._ledger.count(
                            _counted_tenant(tenant_id), "S", _unrecorded_reason(exc, self.state), source)
            finally:
                try:
                    self._end_refused_read(audit_id, tenant_id)
                    send(code)
                finally:  # a requester who hangs up cannot suppress the page
                    self._page_unrecorded(exc)
            return False
        send(code)
        return True

    def _end_refused_read(self, audit_id: Any, tenant_id: Any) -> None:
        """Fix round 1, H1: the request is refused, so a read that `begin_read` holds for it is over, written or not
        (TX12's commit has already ended it). Never raises over the refusal."""
        try:
            with self._ledger.mutex:
                self._ledger.end_read(audit_id, tenant_id)
        except Exception:  # noqa: BLE001 - an unhashable id holds no read
            pass

    def _page_unrecorded(self, exc: Exception) -> None:
        now = _now_ns()
        with self._ledger.mutex:
            if self._unrecorded_paged_at is not None and now - self._unrecorded_paged_at < UNRECORDED_PAGE_NS:
                return
            self._unrecorded_paged_at = now
        self._page("security_refusal_unrecorded", f"{self.stream}: {_unrecorded_reason(exc, self.state)}")

    def _reserve_security(self, tenant_id: str, source: str) -> None:
        """5.2 step 1, under the buffer mutex only: both buckets, then `sec + 1 <= R_s` on the mirror, whose unit is
        taken here, so requests waiting for the writer lock count too. Over any of them the request never queues."""
        ledger = self._ledger
        with ledger.mutex:
            if self.state != STATE_SERVING:
                raise SpoolNotServing(f"{self.stream} spool is {self.state}")
            reason = self._buckets.refusal(source, _now_ns())
            if reason is None and ledger.units[(USAGE_TOTAL, "security")] + RECORD_UNITS \
                    > SECURITY_RESERVE_UNITS[self.stream]:
                reason = "file_limit"
            if reason is not None:
                ledger.count(tenant_id, "S", reason, source)
                raise AdmissionRefused("S", reason)
            ledger.add_units(tenant_id, "security", RECORD_UNITS)

    def _fit_security_record(self, record: dict[str, Any], audit_id: str, tenant_id: str) -> None:
        """The requester picks some of the route fields (`method`, for one). Text that cannot be written becomes the
        #825 M2 placeholder, the longest first, until the body fits: nothing is cut short (1) and the refusal is still
        recorded. What no placeholder can fix raises, and `record_security_refusal` counts it."""
        spool_fields = self._spool_fields(
            RECOVERY_SEQ_BOUND, "k" * KEY_ID_MAX_BYTES, "outcome", audit_id, tenant_id, "security")
        while True:
            try:
                self._encode(dict(record, **spool_fields))
                return
            except (BodyTooLarge, RecordRefused):
                texts = [n for n in ROUTE_FIELDS
                         if isinstance(record.get(n), str) and record[n] != MALFORMED_PLACEHOLDER]
                if not texts:
                    raise
                record[max(texts, key=lambda n: _text_size(record[n]))] = MALFORMED_PLACEHOLDER

    def _release_security(self, tenant_id: str) -> None:
        with self._ledger.mutex:
            self._ledger.add_units(tenant_id, "security", -RECORD_UNITS)

    def _security_source(self, tenant_id: Any, fields: Any, peer: Any) -> str:
        """Who a refusal counts against: `(tenant_id, token_id)`, or the peer in `preauth`. Only this keyed digest is
        kept or written. Provisional (Q-634): the spec names no key for it; `K_mac` with its own tag is used."""
        if self._source_key is None:  # `key_missing`, or a file that never opened
            return "unknown"
        if self.stream == "preauth":
            parts = ("peer", peer_group(peer))
        else:
            token = fields.get("token_id") if isinstance(fields, Mapping) else None
            try:
                parts = ("token", str(tenant_id), str(token))
            except Exception:  # noqa: BLE001 - `str()` of a huge integer raises; the refusal still has to be counted
                return "unknown"
        message = b"".join(lp(part.encode("utf-8", "replace")) for part in (SOURCE_MAC_TAG, *parts))
        return hmac.new(self._source_key, message, hashlib.sha256).hexdigest()


def _counted_tenant(tenant_id: Any) -> str:
    """The tenant goes into the body of the platform aggregate: text that fails its check could make that body too
    large, and then no S count would ever be written. It counts under '' instead."""
    try:
        rows.check_tenant_id(tenant_id, allow_empty=True)
    except RecordRefused:
        return ""
    return tenant_id


def _text_size(text: str) -> tuple[bool, int]:
    """Text that is not valid UTF-8 (a lone surrogate) sorts above any length."""
    data = text.encode("utf-8", "surrogatepass")
    return data != text.encode("utf-8", "replace"), len(data)


def _unrecorded_reason(exc: Exception, state: str) -> str:
    """A closed set: the reason goes into an aggregate body, so it never carries an exception's text."""
    if isinstance(exc, AdmissionRefused):
        return exc.reason
    if isinstance(exc, SpoolNotServing):
        return "key_missing" if state == STATE_KEY_MISSING else "not_serving"
    if isinstance(exc, SpoolFull):
        return "guard" if exc.counted else "disk_full"
    return "record_refused" if isinstance(exc, (RecordRefused, BodyTooLarge)) else "write_error"
