"""The `People` port on the platform's identity service (OPR-015, design section 5). Nothing here takes a tenant, a user
or a role from a request: a session is the identity service's own verified claims object, checked again on every use."""
from __future__ import annotations

from concurrent.futures import Future
from contextvars import copy_context
from threading import BoundedSemaphore, Thread

from .errors import PersonRefused
from .models import Person

# Placeholders: how long the channel waits for an answer about a person, and how many questions may be open at once.
PEOPLE_SECONDS, MAX_QUESTIONS = 2, 50
_NOT_A_MEMBER = frozenset({"IDN-009", "IDN-010", "IDN-011"})  # no active membership, person disabled, company closed


def _names(roles) -> frozenset[str]:
    names = frozenset(r.name for r in roles)
    if not all(type(name) is str and name for name in names):
        raise ValueError("roles")
    return names


class IdentityPeople:
    def __init__(self, identity) -> None:  # control-plane `identity.IdentityService`
        self._identity = identity

    def member(self, tenant_id, user_id):
        try:
            version = self._identity.active_membership(user_id, tenant_id).session_version
        except Exception as e:
            if getattr(e, "code", None) in _NOT_A_MEMBER:
                return None
            raise  # the answer is not known: the caller refuses
        return Person(tenant_id, user_id, version, _names(self._identity.roles.roles_for(tenant_id, user_id)))

    def has_left(self, tenant_id, user_id):
        return self._identity.repo.get_membership(user_id, tenant_id) is None  # a paused membership keeps its row

    def signed_in(self, claims, *, fresh=False):
        try:
            roles = self._identity.caller_roles(claims, claims.tenant)  # live, an active member, the same version
            person = Person(claims.tenant, claims.subject, claims.session_version, _names(roles))
        except Exception:
            raise PersonRefused("signed_out") from None
        if fresh:
            try:
                self._identity.require_step_up(claims)
            except Exception:
                raise PersonRefused("confirm_identity") from None
        return person


class BoundedPeople:
    """Another `People` with a time limit. Each question runs on its own thread; one that is not answered in time raises,
    so the caller refuses. It keeps its place until it returns, and without a free place the next one raises at once: an
    identity service that hangs stops the channel and does not collect threads."""

    def __init__(self, people) -> None:
        self._people, self._places = people, BoundedSemaphore(MAX_QUESTIONS)

    def member(self, tenant_id, user_id):
        return self._ask(lambda: self._people.member(tenant_id, user_id))

    def has_left(self, tenant_id, user_id):
        return self._ask(lambda: self._people.has_left(tenant_id, user_id))

    def signed_in(self, claims, *, fresh=False):
        return self._ask(lambda: self._people.signed_in(claims, fresh=fresh))

    def _ask(self, question):
        if not self._places.acquire(blocking=False):
            raise TimeoutError("too many open questions")
        answer, context = Future(), copy_context()

        def run():
            got = error = None
            try:
                got = context.run(question)
            except BaseException as e:
                error = e
            self._places.release()  # before the answer: the caller's next question finds the place free
            answer.set_result(got) if error is None else answer.set_exception(error)

        try:
            Thread(target=run, name="channel-people", daemon=True).start()
        except BaseException:
            self._places.release()
            raise
        return answer.result(PEOPLE_SECONDS)
