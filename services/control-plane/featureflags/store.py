"""Flag store port and an in-memory implementation for tests. A real store must
make `commit` one atomic compare-and-set that writes state and audit together."""

import dataclasses
import hashlib
import hmac
import json
import threading
from collections import deque

from .errors import FlagError
from .model import AuditRecord, FlagState, KillState, Proposal, TenantAuditView, valid_id

GENESIS = "0" * 64
MAX_DENIALS = 1000
GAP_PREFIX = "[anchor gap] "  # sealed into an engage recorded while the anchor was down
MAX_PROPOSALS = 100
MAX_PER_PROPOSER = 10
MAX_RELEASE_PROPOSALS = 5  # reserved, so incident recovery never competes with spam
MAX_RELEASE_PER_PROPOSER = 2  # so one role holder cannot fill the reserved bucket
RELEASE_KINDS = frozenset({"release_platform_kill", "release_kill_flag", "release_kill_tenant"})
# Sealed records that change no state: shown to staff, never in a tenant's view.
EVENT_ACTIONS = frozenset({"kill.release.refused", "kill.release.proposed", "kill.release.withdrawn"})
_BODY = [f for f in AuditRecord.__dataclass_fields__ if f != "seal"]


class AuditSealer:
    """Keyed MAC over each audit record. A key is required (fail closed without
    one); the key id is stored in every record so keys can rotate. Key custody
    belongs to the platform audit store / KMS (Q-454)."""

    def __init__(self, keys: dict, current: str):
        if (not isinstance(keys, dict) or current not in keys
                or not all(isinstance(k, str) and k and isinstance(v, (bytes, bytearray))
                           and len(v) >= 32 for k, v in keys.items())):
            raise FlagError("FLG-050")
        self._keys = {k: bytes(v) for k, v in keys.items()}
        self.current = current

    def has(self, key_id) -> bool:
        return key_id in self._keys

    def seal(self, key_id, body: dict) -> str:
        key = self._keys.get(key_id)
        if key is None:
            raise FlagError("FLG-050")
        return hmac.new(key, json.dumps(body, sort_keys=True).encode(), hashlib.sha256).hexdigest()


class InMemoryAnchor:
    """Length and head seal of the audit log, kept apart from the log so that
    truncation or a rewrite shows. In production this lives in the platform audit
    store, not next to the flag store."""

    def __init__(self):
        self.length, self.head = 0, GENESIS

    def set(self, length, head):
        self.length, self.head = length, head


class InMemoryFlagStore:
    def __init__(self, sealer, anchor=None):
        if not isinstance(sealer, AuditSealer):
            raise FlagError("FLG-050")
        self._sealer = sealer
        self._anchor = anchor if anchor is not None else InMemoryAnchor()
        self._lock = threading.Lock()
        self._flags: dict = {}
        self._kill = KillState()
        self._version = 0
        self._audit: list = []
        self._denials: deque = deque(maxlen=MAX_DENIALS)
        self._pins: dict = {}
        self._proposals: dict = {}
        self._once: set = set()  # sealed-event keys already written
        self._gap_seq = None  # first record not yet anchored (engage during an anchor outage)
        self._ahead = None  # (length, head) of a refused write the anchor may hold
        self.fail = False  # tests: simulate an outage

    def _check(self):
        if self.fail:
            raise FlagError("FLG-050")

    def version(self) -> int:
        self._check()
        return self._version

    def get_flag(self, key) -> FlagState:
        self._check()
        return self._flags.get(key, FlagState())

    def kill_state(self) -> KillState:
        self._check()
        return self._kill

    # --- audit ---------------------------------------------------------
    def _chain_ok(self):
        """Every record is sealed and linked to the one before it (anchor not consulted)."""
        prev = GENESIS
        for i, r in enumerate(self._audit):
            if not isinstance(r, AuditRecord) or r.seq != i + 1 or r.prev_seal != prev:
                return False
            body = {f: getattr(r, f) for f in _BODY}
            try:
                if not hmac.compare_digest(r.seal, self._sealer.seal(r.key_id, body)):
                    return False
            except Exception:
                return False  # a key in the log is gone: cannot verify
            prev = r.seal
        return True

    def _settle(self):
        """Under the lock: undo our own anchor entry for a refused write whose anchor
        write took but could not be read back. Only that exact entry, and only when the
        log up to it verifies; anything else stays a disagreement (reconcile procedure).
        A record in the log with the same seal does not stop the undo: a refused record is
        never appended, so one found there was copied in (Eldon's delta review of 498, D2).
        A retry that took has already cleared `_ahead` on its successful anchor write."""
        if self._ahead is None:
            return
        length, head = self._ahead
        if len(self._audit) < length - 1 or not self._chain_ok():
            return
        before = self._seal_at(length - 1)
        if self._anchor_holds(length - 1, before):
            self._ahead = None
        elif self._anchor_holds(length, head):
            try:
                self._anchor.set(length - 1, before)
            except Exception:
                pass
            if self._anchor_holds(length - 1, before):
                self._ahead = None

    def _verified(self):
        self._settle()
        if not self._chain_ok() or self._anchor_state() == "bad":
            raise FlagError("FLG-050")

    def _last_at(self):
        """Time of the newest record, or 0 when there is none or it is not an int (a
        tampered `at` must never refuse an engage)."""
        at = getattr(self._audit[-1], "at", 0) if self._audit else 0
        return at if type(at) is int else 0

    def _seal_at(self, k):
        """Seal of the first k records (GENESIS for 0); None for an entry that is not a record."""
        return getattr(self._audit[k - 1], "seal", None) if k > 0 else GENESIS

    def _anchor_state(self):
        """'ok': the anchor holds the log's length and head. 'gap': a known engage gap,
        and the anchor holds exactly the log up to the record before it. 'bad': any other
        disagreement (truncation, rewrite, a half-taken write)."""
        head = self._seal_at(len(self._audit))
        if self._anchor_holds(len(self._audit), head):
            return "ok"
        g = self._gap_seq
        if g is not None and 1 <= g <= len(self._audit):
            # the anchor may hold any genuine prefix of the log at or after the record
            # before the gap (an earlier write that took and could not be read back)
            for k in range(g - 1, len(self._audit)):
                if self._anchor_holds(k, self._seal_at(k)):
                    return "gap"
        return "bad"  # an anchor that cannot be read counts as a disagreement

    def _close_gap(self, strict=True):
        """Under the lock: anchor the log up to its head after an outage. True when the
        anchor now agrees; the gap is kept while the anchor cannot be written. The whole
        chain is verified first, so a record changed during the gap is never anchored
        (partner fix-check of 498, N2). With `strict`, a log the anchor cannot accept
        (bad chain or anchor state) raises FLG-050; otherwise it returns False."""
        if self._gap_seq is None:
            return True
        state = self._anchor_state()
        if state == "ok":  # an earlier write took and then raised: nothing left to anchor
            self._gap_seq = None
            return True
        if state == "bad" or not self._chain_ok():
            if strict:
                raise FlagError("FLG-050")
            return False
        head = (len(self._audit), self._seal_at(len(self._audit)))
        try:
            self._anchor.set(*head)
        except Exception:
            if not self._anchor_holds(*head):
                return False
        self._gap_seq = None
        return True

    def anchor_gap(self):
        """Sequence number of the first record not yet anchored, or None."""
        with self._lock:
            return self._gap_seq

    def commit(self, expected_version, *, flag_key=None, flag_state=None, kill=None, entry) -> AuditRecord:
        """Apply the new state and append the audit record, or do neither."""
        with self._lock:
            self._check()
            self._settle()
            if expected_version != self._version:
                raise FlagError("FLG-040")
            # an engage never waits on the anchor (GOV-089, partner decision 2026-12-06);
            # every other change, a release included, first needs the anchor to agree
            engage = str(entry.get("action", "")).startswith("kill.engage.")
            # an engage never raises here, whatever the anchor or log state (N1, N3): the
            # kill switch stays reachable and the record is kept locally, marked
            gap_open = self._gap_seq is not None and not self._close_gap(strict=not engage)
            prev = self._seal_at(len(self._audit))
            state = self._anchor_state()
            if not engage:
                if state == "bad" or gap_open:
                    raise FlagError("FLG-050")  # log and anchor disagree: refuse to extend
                if any(not self._sealer.has(r.key_id) for r in self._audit):
                    raise FlagError("FLG-050")  # a key in the log is gone: refuse to write blind
            # the anchor is written only when it agrees with the log right now; during a gap
            # or a disagreement the engage is recorded locally and never touches the anchor
            write_anchor = state == "ok" and not gap_open
            at = max(entry["at"], self._last_at())  # never goes back
            if engage and not write_anchor:
                # gap marker, sealed into the record: an engage with no anchor entry. The
                # gap opens here if none is open; it only ever validates when the anchor
                # holds exactly the log before this record, so it cannot hide a disagreement
                entry = dict(entry, reason=GAP_PREFIX + str(entry.get("reason", "")))
                if self._gap_seq is None:
                    self._gap_seq = len(self._audit) + 1
            body = dict(entry, at=at, seq=len(self._audit) + 1, prev_seal=prev,
                        key_id=self._sealer.current)
            body.setdefault("approved_by", None)
            body.setdefault("step_ups", ())
            seal = self._sealer.seal(self._sealer.current, body)
            record = AuditRecord(seal=seal, **body)
            # build the new kill value before the anchor write, so nothing between the anchor write
            # and the append can raise and leave the anchor ahead of the log
            new_kill = dataclasses.replace(kill, epoch=self._kill.epoch + 1) if kill is not None else None
            # the anchor takes the record first, so a failed write leaves nothing to undo
            # and no reader ever sees the new state before the log and anchor agree
            if engage:
                if write_anchor:
                    try:
                        self._anchor.set(len(self._audit) + 1, seal)
                        self._ahead = None  # the anchor now holds this record, not a stale entry
                    except Exception:
                        if self._anchor_holds(len(self._audit) + 1, seal):
                            self._ahead = None
                        else:
                            # outage: record locally, anchor on recovery (never refuse an engage)
                            self._gap_seq = len(self._audit) + 1
                            if self._anchor_holds(len(self._audit), prev):
                                # the anchor provably did not take it: seal in the gap marker
                                body = dict(body, reason=GAP_PREFIX + str(body.get("reason", "")))
                                seal = self._sealer.seal(self._sealer.current, body)
                                record = AuditRecord(seal=seal, **body)
                            # otherwise the anchor may hold this seal: keep the record as sealed,
                            # so recovery finds either the gap or the record itself
            else:
                self._anchor_write(len(self._audit) + 1, seal)
            if flag_state is not None:
                self._flags[flag_key] = flag_state
            if new_kill is not None:
                self._kill = new_kill
            self._audit.append(record)
            self._version += 1
            return record

    def _anchor_holds(self, length, head):
        """Read the anchor back: True only when it holds exactly (length, head)."""
        try:
            return (self._anchor.length, self._anchor.head) == (length, head)
        except Exception:
            return False

    def _anchor_write(self, length, head):
        """Write the anchor under the lock before anything is applied. An error that
        is an `Exception` refuses the change (FLG-050), unless reading the anchor back
        shows it took exactly this record: then the write succeeded and the change goes
        ahead (partner Medium 3 on 498). Any other error (an interrupt, a shutdown)
        propagates unchanged."""
        try:
            self._anchor.set(length, head)
        except Exception:
            if not self._anchor_holds(length, head):
                # the anchor may still hold this refused record if it cannot be read
                # back: remember it, so it is undone once the anchor answers (_settle)
                self._ahead = (length, head)
                self._settle()
                raise FlagError("FLG-050") from None
        self._ahead = None  # the write took: the anchor holds this record, not a stale entry

    def record_event(self, entry, once_key=None):
        """Append a sealed record that changes no state and does not move the
        version (a refused release, a release proposal), so it can never void an
        in-flight approval. Fails closed like `commit`. With `once_key`, only the
        first call per key writes (returns None for the rest), so a loop of
        refusals cannot grow the chain."""
        if entry.get("action") not in EVENT_ACTIONS:
            raise FlagError("FLG-050")
        with self._lock:
            self._check()
            if once_key is not None and once_key in self._once:
                return None
            self._settle()
            if self._gap_seq is not None and not self._close_gap():
                raise FlagError("FLG-050")
            prev = self._seal_at(len(self._audit))
            if self._anchor_state() != "ok":
                raise FlagError("FLG-050")
            if any(not self._sealer.has(r.key_id) for r in self._audit):
                raise FlagError("FLG-050")
            at = max(entry["at"], self._last_at())
            body = dict(entry, at=at, seq=len(self._audit) + 1, prev_seal=prev,
                        key_id=self._sealer.current)
            body.setdefault("approved_by", None)
            body.setdefault("step_ups", ())
            record = AuditRecord(seal=self._sealer.seal(self._sealer.current, body), **body)
            self._anchor_write(len(self._audit) + 1, record.seal)
            self._audit.append(record)
            if once_key is not None:
                self._once.add(once_key)
            return record

    def audit(self) -> list:
        """Whole log for staff. Verifies the chain and anchor first; fails closed."""
        with self._lock:
            self._verified()  # the chain first: a changed gap record is never anchored (N2)
            self._close_gap()  # best effort: anchor an engage recorded during an outage
            return list(self._audit)

    def audit_for_tenant(self, tenant_id) -> list:
        """A tenant sees only changes scoped to it, redacted; never platform-wide
        records, staff ids or free-text reasons."""
        if not valid_id(tenant_id):
            raise FlagError("FLG-003")
        with self._lock:
            self._verified()
            return [TenantAuditView(r.seq, r.at, r.action, r.flag_key, r.old, r.new)
                    for r in self._audit if r.tenant_id == tenant_id and r.action not in EVENT_ACTIONS]

    def verify_chain(self) -> bool:
        try:
            with self._lock:
                self._verified()
            return True
        except FlagError:
            return False

    # --- denials, proposals --------------------------------------------
    def note_denial(self, entry: dict) -> None:
        self._denials.append(entry)

    def denials(self) -> list:
        return list(self._denials)

    def _room(self, kind, proposer, now) -> None:
        """FLG-003 when the quota for this kind and proposer is full. Under the lock."""
        epoch = self._kill.epoch  # a kill change voids every release proposal: drop them
        self._proposals = {k: v for k, v in self._proposals.items() if v.expires_at > now
                           and not (v.kind in RELEASE_KINDS and (v.bound is None or v.bound[1] != epoch))}
        # every two-person kill release (platform, tenant, restricted flag) has its own slots
        same = [q for q in self._proposals.values() if (q.kind in RELEASE_KINDS) is (kind in RELEASE_KINDS)]
        top, each = ((MAX_RELEASE_PROPOSALS, MAX_RELEASE_PER_PROPOSER) if kind in RELEASE_KINDS
                     else (MAX_PROPOSALS, MAX_PER_PROPOSER))
        if len(same) >= top or sum(q.proposer == proposer for q in same) >= each:
            raise FlagError("FLG-003", "quota")

    def check_room(self, kind, proposer, now: int) -> None:
        """Asked before the proposer's ticket is spent; `put_proposal` counts again."""
        with self._lock:
            self._check()
            self._room(kind, proposer, now)

    def put_proposal(self, p: Proposal, now: int) -> None:
        with self._lock:
            self._check()
            self._room(p.kind, p.proposer, now)
            self._proposals[p.proposal_id] = p

    def take_proposal(self, proposal_id, now: int, not_by=None, same_human=None, pay=None):
        """Single use: the proposal is removed whether or not the caller then
        succeeds, so an approval can never be replayed. An expired proposal is removed
        and is None for every caller. `same_human(proposal)` (PLT-047) is required and
        asked before removal: True raises FLG-012 (`same_person`); an error, a bad
        value or a missing check raises FLG-012 (`link_lookup`); a `FlagError` goes out
        unchanged. Either way the proposal stays live, so an account of the proposer's own
        person can neither approve nor burn it. `pay(proposal)` (SEC-026) then spends the
        approver's step-up ticket for it, last before removal: if it raises, the error goes
        out unchanged and the proposal stays live. Both are asked without the lock, so a slow
        identity service never delays a kill. The proposal is then removed only if the row is
        still the one read; otherwise this is None and the ticket stays spent (fail closed).
        A real store does the same: no transaction is open while it asks, and the removal is
        a compare-and-set on the whole row it read, `bound` included."""
        with self._lock:
            self._check()
            p = self._proposals.get(proposal_id) if isinstance(proposal_id, str) else None
            if p is None or p.proposer == not_by:
                return None  # the proposer cannot burn their own proposal either
            if p.expires_at <= now:
                del self._proposals[proposal_id]
                return None
        try:
            same = same_human(p) if callable(same_human) else None
        except FlagError:
            raise
        except Exception:
            same = None
        if same is not False:
            raise FlagError("FLG-012", "same_person" if same is True else "link_lookup")
        if pay is not None:
            pay(p)
        with self._lock:
            self._check()
            if self._proposals.get(proposal_id) is not p:
                return None
            del self._proposals[proposal_id]
            return p

    def discard_proposal(self, proposal_id, by=None):
        """Withdraw a proposal whatever the store's state. It only removes an
        entry, so it needs no outage check; used when the sealed record that must
        accompany a proposal could not be written, and with `by` when that person takes
        back their own open kill release. Returns the row removed, or None."""
        with self._lock:
            p = self._proposals.get(proposal_id)
            if by is not None and (p is None or p.proposer != by or p.kind not in RELEASE_KINDS):
                return None
            return self._proposals.pop(proposal_id, None)

    # --- pinned flag categories (sealed config) -------------------------
    def _pin_seal(self, key_id, flag_key, category):
        return self._sealer.seal(key_id, {"pin": flag_key, "category": category})

    def pin_categories(self, items: dict) -> None:
        """Record each flag's category, sealed. A restricted flag can never be
        pinned back to a non-restricted category by a code change, and a `money`
        flag can never be moved out of `money` at all (its kill needs two people
        to release, GOV-089). Checked for every item before any is written."""
        from .model import RESTRICTED_CATEGORIES
        with self._lock:
            self._check()
            for key, category in items.items():
                pinned = self._pinned(key)
                if pinned is not None and (
                        (pinned in RESTRICTED_CATEGORIES and category not in RESTRICTED_CATEGORIES)
                        or (pinned == "money" and category != "money")):
                    raise FlagError("FLG-001")
            for key, category in items.items():
                pinned = self._pinned(key)
                if pinned != category:
                    kid = self._sealer.current
                    self._pins[key] = (category, kid, self._pin_seal(kid, key, category))

    def _pinned(self, key):
        rec = self._pins.get(key)
        if rec is None:
            return None
        category, kid, seal = rec
        if not self._sealer.has(kid) or not hmac.compare_digest(seal, self._pin_seal(kid, key, category)):
            raise FlagError("FLG-050")
        return category

    def pinned_category(self, key):
        with self._lock:
            self._check()
            return self._pinned(key)
