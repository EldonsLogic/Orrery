"""The "Test phone" of the online judge demo (WEB-062, ADR-0141): the owner's code, shown to the signed-in judge.

`TestPhone` is the demo identity of ADR-0133 (the real identity and MFA services with test-only parts) that enrols itself
in memory. The checks do not change: one fresh code per decision, each code once, a lock after repeated wrong codes.
Showing the code means this proves nothing about who approves; the screen says so. Made-up data only."""
from __future__ import annotations

import base64

from .demo_identity import DemoIdentity, IdentityError

from identity.mfa import totp  # noqa: E402  (demo_identity put the control plane on the path)


class TestPhone(DemoIdentity):
    __test__ = False  # not a pytest class

    def __init__(self, tenant: str, subject: str, *, clock=None):
        super().__init__(tenant, subject, clock=clock)
        start = self.begin_enrolment()
        self._key = base64.b32decode(start.secret + "=" * (-len(start.secret) % 8))
        for attempt in (0, 1):  # the last step's code, so the code now on the phone is still unused
            try:
                self.confirm_enrolment(totp.hotp(self._key, totp.counter_at(self._clock()) - 1))
                break
            except IdentityError:  # the 30 second step turned in between
                if attempt:
                    raise

    def code(self) -> dict:
        """The code the phone shows now, or None once it was used, and the seconds until the next one."""
        now = self._clock()
        step = totp.counter_at(now)
        used = self.factors.get_factor(self._factor).last_counter >= step
        return {"code": None if used else totp.hotp(self._key, step), "seconds": totp.PERIOD - now % totp.PERIOD}
