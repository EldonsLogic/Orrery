"""In-memory fakes for tests only. Never import from production code."""
from __future__ import annotations

import copy

from packpublish.canon import canonical, semver


class FakeUpgradeStore:
    def __init__(self):
        self.schedules, self.requests, self.fail_put, self.on_put, self.puts = {}, {}, False, None, 0
        self.fail_request_puts, self.fail_open = False, False

    def open_schedule(self, country):
        if self.fail_open:
            raise OSError("store down")
        return next((i for i, s in self.schedules.items()
                     if s["countryCode"] == country and s["state"] in ("scheduled", "held", "rolling_back")), None)

    def get_schedule(self, schedule_id):
        s = self.schedules.get(schedule_id)
        return None if s is None else copy.deepcopy(s)

    def get_request(self, request_id):
        r = self.requests.get(request_id)
        return None if r is None else (r[0], copy.deepcopy(r[1]))

    def put_schedule(self, schedule_id, expected_seq, schedule, request_id, fingerprint, result):
        if self.on_put:  # tests: something else commits just before this write
            hook, self.on_put = self.on_put, None
            hook()
        cur = self.schedules.get(schedule_id)
        if self.fail_put or (self.fail_request_puts and request_id is not None) or (cur["seq"] if cur else 0) != expected_seq or request_id in self.requests:
            raise RuntimeError("conflict")
        if schedule["state"] in ("scheduled", "held", "rolling_back") and any(
                i != schedule_id and s["countryCode"] == schedule["countryCode"]
                and s["state"] in ("scheduled", "held", "rolling_back") for i, s in self.schedules.items()):
            raise RuntimeError("another open schedule")  # one open schedule per market, inside the same write
        self.schedules[schedule_id] = copy.deepcopy(schedule)
        self.puts += 1
        if request_id is not None:
            self.requests[request_id] = (fingerprint, copy.deepcopy(result))


class FakeIndexSource:
    def __init__(self, indexes: dict):
        self.indexes, self.boom = indexes, False

    def latest_index(self, country):
        if self.boom:
            raise OSError("store down")
        i = self.indexes.get(country)
        return None if i is None else canonical(i)


class FakeRegistry:
    def __init__(self, rows: list):
        self.rows, self.lie = rows, {}  # lie: {tenantId: fields} returned over the stored row (tests only)

    def cohort_rows(self, country, cohort):
        out = [copy.deepcopy(r) for r in self.rows if r["countryCode"] == country and r["cohort"] == cohort]
        return [{**r, **self.lie.get(r["tenantId"], {})} for r in out]


class FakeStepUps:
    """Step-ups the identity service verified: ref -> (subject, authTime)."""

    def __init__(self):
        self.refs, self.boom, self.used, self.issued = {}, False, {}, {}

    def add(self, ref, subject, auth_time, statement=None):
        """`statement`: the digest bound into the challenge when the step-up was issued (the real verifier always
        has one); None models the older first-use binding."""
        self.refs[ref] = (subject, auth_time)
        if statement is not None:
            self.issued[ref] = statement

    def verify(self, ref, subject):
        if self.boom:
            raise OSError("identity down")
        hit = self.refs.get(ref)
        return hit[1] if hit is not None and hit[0] == subject else None

    def consume(self, ref, subject, statement):
        """Single use: the first statement a verified step-up is used for is the only one it can ever approve
        (the same statement again, a retry, is fine)."""
        if self.boom:
            raise OSError("identity down")
        hit = self.refs.get(ref)
        if hit is None or hit[0] != subject:
            return False
        if ref in self.issued and self.issued[ref] != statement:
            return False  # the step-up approves only the statement it was issued for, and stays unspent
        if ref in self.used:
            return self.used[ref] == statement
        self.used[ref] = statement
        return True


class FakePinMover:
    """Like the real mover: `check_upgrade` refuses a target below the current pin, `rollback` refuses a version in
    `disallowed` (withdrawn or below the floor) and a pin that is not on `expected_version`."""

    def __init__(self, pins: dict):
        self.pins, self.fail, self.boom, self.boom_after = dict(pins), set(), False, set()
        self.calls, self.done, self.moves_applied, self.seq, self.disallowed = [], {}, 0, {}, set()

    def current_version(self, tenant_id, country):
        return self.pins.get(tenant_id)

    def _run(self, request_id, tenant_id, op, version, expected=None, **extra):
        self.calls.append({"op": op, "requestId": request_id, "tenantId": tenant_id, "expected": expected, **extra})
        if self.boom:
            raise OSError("registry down")
        if request_id in self.done:
            return copy.deepcopy(self.done[request_id])
        if tenant_id in self.fail:
            return {"status": "refused"}
        prev = self.pins.get(tenant_id)
        if expected is not None and prev not in (expected, version):
            return {"status": "refused"}  # a newer move is never undone
        if op == "upgrade" and prev is not None and semver(prev) > semver(version):
            return {"status": "refused"}  # never a downgrade
        if op == "rollback" and version in self.disallowed:
            return {"status": "refused"}  # withdrawn or below the floor
        if prev == version:
            out = {"status": "current", "fromVersion": prev, "pinSeq": self.seq.get(tenant_id, 1), "auditId": "audit:x"}
        else:
            self.pins[tenant_id] = version
            self.seq[tenant_id] = self.seq.get(tenant_id, 1) + 1
            self.moves_applied += 1
            out = {"status": "moved", "fromVersion": prev, "pinSeq": self.seq[tenant_id],
                   "auditId": "audit:pin-" + request_id[-12:]}
        self.done[request_id] = out
        if tenant_id in self.boom_after:  # the pin moved but the answer is lost
            self.boom_after.discard(tenant_id)
            raise TimeoutError("lost answer")
        return copy.deepcopy(out)

    def check_upgrade(self, request_id, *, tenant_id, country, target_version, content_digest, publish_id,
                      schedule_ref, actor, approval):
        return self._run(request_id, tenant_id, "upgrade", target_version, scheduleRef=schedule_ref,
                         approval=copy.deepcopy(approval),
                         country=country, contentDigest=content_digest, publishId=publish_id, actor=actor)

    def rollback(self, request_id, *, tenant_id, country, to_version, expected_version, schedule_ref, approval, actor):
        return self._run(request_id, tenant_id, "rollback", to_version, expected=expected_version,
                         scheduleRef=schedule_ref,
                         country=country, approval=copy.deepcopy(approval), actor=actor)
