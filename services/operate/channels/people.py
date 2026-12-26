"""The `People` port on the platform's identity service (OPR-015, design section 5). Nothing here takes a tenant, a user
or a role from a request: a session is the identity service's own verified claims object, checked again on every use."""
from __future__ import annotations

from concurrent.futures import Future
from contextvars import copy_context
from threading import Condition, Thread
from time import monotonic

from .errors import PersonRefused
from .models import Person

# Placeholders: how long the channel waits for an answer about a person, and how many questions may be open at once, in
# all and about one company.
PEOPLE_SECONDS, MAX_QUESTIONS, MAX_TENANT_QUESTIONS = 2, 50, 10
_NOT_A_MEMBER = frozenset({"IDN-009", "IDN-010", "IDN-011"})  # no active membership, person disabled, company closed


def _names(roles) -> frozenset[str]:
    names = frozenset(r.name for r in roles)
    if not all(type(name) is str and name for name in names):
        raise ValueError("roles")
    return names


class IdentityPeople:
    def __init__(self, identity, check_live, resolve_roles) -> None:
        """Control-plane's `IdentityService`, `identity.tokens.check_live` and `identity.policy.resolve_roles`, which
        refuses an answer that is no list of roles. `roles` and `repo` below are the service's own parts: it has no
        public question for the roles of an absent person or for a membership that is gone."""
        self._identity, self._check_live, self._resolve_roles = identity, check_live, resolve_roles

    def whose(self, claims):
        try:
            claims = self._check_live(claims, self._identity.now())  # verified by its signature, and not past its time
            if claims.realm != "customer":
                raise ValueError("realm")
        except Exception:
            raise PersonRefused("signed_out") from None
        return claims.tenant, claims.subject

    def member(self, tenant_id, user_id):
        try:
            version = self._identity.active_membership(user_id, tenant_id).session_version
        except Exception as e:
            if getattr(e, "code", None) in _NOT_A_MEMBER:
                return None
            raise  # the answer is not known: the caller refuses
        return Person(tenant_id, user_id, version, _names(self._resolve_roles(self._identity.roles, tenant_id, user_id)))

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
    """Another `People` with a time limit. Each question runs on its own thread and keeps its place until it returns; one
    that is not answered in time raises, so the caller refuses. Without a free place, of its company or of all, it waits
    for one within the same limit, and not at all when the questions that hold them are overdue. So threads do not
    collect, and a company whose questions hang stops itself and no other. `whose` is no question and takes no place."""

    def __init__(self, people) -> None:
        self._people, self._change, self._open = people, Condition(), {}  # answer -> (company, when it is overdue)

    def whose(self, claims):
        return self._people.whose(claims)

    def member(self, tenant_id, user_id):
        return self._ask(tenant_id, lambda: self._people.member(tenant_id, user_id))

    def has_left(self, tenant_id, user_id):
        return self._ask(tenant_id, lambda: self._people.has_left(tenant_id, user_id))

    def signed_in(self, claims, *, fresh=False):
        return self._ask(self.whose(claims)[0], lambda: self._people.signed_in(claims, fresh=fresh))

    def _ask(self, tenant_id, question):
        end, answer, context = monotonic() + PEOPLE_SECONDS, Future(), copy_context()
        with self._change:
            while holders := self._in_the_way(tenant_id):
                if max(holders) <= monotonic() or not self._change.wait(end - monotonic()):
                    raise TimeoutError("too many open questions")
            self._open[answer] = tenant_id, end

        def run():
            got = error = None
            try:
                got = context.run(question)
            except BaseException as e:
                error = e
            self._done(answer)  # before the answer: the caller's next question finds the place free
            answer.set_result(got) if error is None else answer.set_exception(error)

        try:
            Thread(target=run, name="channel-people", daemon=True).start()
        except BaseException:
            self._done(answer)
            raise
        return answer.result(max(0, end - monotonic()))

    def _in_the_way(self, tenant_id) -> list[float]:
        """When the questions are overdue that hold every place this company may use; empty while one is free."""
        mine, everybody = [e for t, e in self._open.values() if t == tenant_id], [e for _, e in self._open.values()]
        if len(mine) >= MAX_TENANT_QUESTIONS:
            return mine
        return everybody if len(everybody) >= MAX_QUESTIONS else []

    def _done(self, answer) -> None:
        with self._change:
            del self._open[answer]
            self._change.notify_all()
