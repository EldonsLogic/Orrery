"""The people, open invites and roles of one company, as the control plane holds them (ADR-0159).

The caller's verified token decides everything: the company is the one the token names, and the right is asked from
that company's role store on each read. Nothing comes from the request. The answer is whole or it is a refusal: a
person or an invite that cannot be read is never left out in silence."""
import logging
import re
import unicodedata
from contextlib import contextmanager

from identity import IdentityError
from identity.audit import ALLOW, DENY
from identity.invites import CHANNEL_KINDS
from identity.models import Invite, MembershipStatus, Realm
from identity.policy import is_company_owner_or_admin, resolve_roles
from identity.reason import _INVISIBLE  # signs outside _HIDDEN that show as nothing; one list with the support reasons

log = logging.getLogger("members")
# contracts/member-routes.json `limits`; a longer list is refused and never cut
MAX_MEMBERS, MAX_INVITES, MAX_ROLES, MAX_NAME, MAX_ADDRESS = 1000, 1000, 200, 200, 320
MAX_HELD = MAX_PLACES = 1000  # roles of one person, places of one role
ROLE_ID = re.compile(r"[a-z][a-z0-9_]{1,63}")  # contracts/blueprint.schema.json $defs/id
_STATUS = {MembershipStatus.ACTIVE: "active", MembershipStatus.SUSPENDED: "suspended"}
_HIDDEN = frozenset({"Cc", "Cf", "Cs", "Co", "Cn"})  # control, direction, surrogate, private use, unassigned


class MembersError(Exception):
    """`code` is one of the refusals of contracts/member-routes.json; the screen has the words. `part` is for our log."""

    def __init__(self, code: str, part: str = ""):
        self.code, self.part = code, part
        super().__init__(code)


def _check(ok, code="MBR-002") -> None:
    if not ok:
        raise MembersError(code)


@contextmanager
def _part(name):
    """Says which part could not be read, for our log only: never a name, an address or the message of the error."""
    try:
        yield
    except Exception as e:
        inner = e.part if isinstance(e, MembersError) else ""
        raise MembersError("MBR-002", inner or f"{name}: {type(e).__name__}") from None


def _text(value, limit, mark="") -> str | None:
    """Text a person typed, without signs that hide or reorder it and with single spaces; or with `mark` in the place
    of each such sign and each space. A longer one ends in an ellipsis. None when nothing is left."""
    _check(isinstance(value, str))

    def shown(c):
        if c.isspace():
            return mark or " "
        return mark if c in _INVISIBLE or unicodedata.category(c) in _HIDDEN else c
    text = " ".join("".join(map(shown, value)).split())
    return (text if len(text) <= limit else text[:limit - 1].rstrip() + "…") or None


def _labels(labels) -> dict:
    out = {lang: _text(labels[lang], MAX_NAME) for lang in ("ar", "en")}
    _check(all(out.values()))
    return out


class MemberDirectory:
    def __init__(self, *, identity, invites, blueprint):
        """`identity` is the IdentityService, whose `roles` is the company's role store. `invites(tenant_id)` answers
        the open `Invite`s of that tenant, at most MAX_INVITES + 1 of them (ADR-0159, "What the stores must do"): that
        one more says that the list is too long; `blueprint(tenant_id)` the Blueprint that is applied there now."""
        self.idn, self.invites, self.blueprint = identity, invites, blueprint

    def read(self, claims) -> dict:
        """The answer of `GET /v1/members`. Only an owner or an admin of the whole company gets it."""
        with self._logged("member.list") as who:
            tenant = self._manager(claims, who)
            with _part("people"):
                members, refs = self._members(tenant, claims.subject)
            with _part("invites"):
                invites = self._open_invites(tenant, refs)
            with _part("roles"):
                roles = self._roles(tenant)
            return {"members": members, "invites": invites, "roles": roles, "canChangeRoles": False}

    def change_role(self, claims) -> None:
        """Refuses for everybody. A role is written by one service only, which does not exist (ADR-0060 items 6 and
        15): the role store of SEC-024 (ADR-0087, not built). In front of it belong the two-person approval of
        ADR-0060 item 6 and the step-up, last-owner and log rules of ADR-0118 (`check_role_grant` and
        `check_role_removal`, SEC-026); behind it the sync of ERP-008."""
        with self._logged("member.role_change") as who:
            self._manager(claims, who)
            raise MembersError("MBR-003")

    # --- who is asking -------------------------------------------------------------------------------------------
    def _manager(self, claims, who) -> str:
        """The company of a live human sign-in with a second factor whose holder is an owner or admin there now, by a role
        for the whole company: an admin of one branch does not see the people of the others."""
        try:
            self.idn.require_human(claims)
            _check(claims.realm is Realm.CUSTOMER, "denied")
            who.update(subject=claims.subject, tenant=claims.tenant)
            _check(claims.mfa_satisfied is True, "denied")
            roles = self.idn.caller_roles(claims, claims.tenant)
        except IdentityError as e:
            # IDN-012: the role store did not answer, which signing in again would not cure
            raise MembersError("MBR-002" if e.code == "IDN-012" else "denied", "roles of the reader") from None
        _check(is_company_owner_or_admin(roles), "MBR-001")
        return claims.tenant

    @contextmanager
    def _logged(self, action):
        """One entry per call, written before anything is returned. Without it there is no answer. The person and the
        company are named only once the token is verified, so nobody writes into another company's log."""
        who = {"subject": None, "tenant": None}
        try:
            yield who
        except Exception as e:
            code = e.code if isinstance(e, MembersError) else "MBR-002"
            if code == "MBR-002":
                # the part and the type only: a message can hold a name
                part = e.part if isinstance(e, MembersError) else ""
                log.error("members: %s failed (%s)", action, part or type(e).__name__)
            try:
                self._record(action, DENY, code, who)
            except Exception as failed:  # a refusal stays a refusal
                log.error("members: a refused %s is not in the audit log (%s)", action, type(failed).__name__)
            raise MembersError(code) from None
        try:
            self._record(action, ALLOW, "OK", who)
        except Exception:
            raise MembersError("MBR-002") from None

    def _record(self, action, decision, code, who) -> None:
        self.idn.audit.record(at=self.idn.now(), action=action, decision=decision, code=code,
                              realm=Realm.CUSTOMER.value, **who)

    # --- what is true --------------------------------------------------------------------------------------------
    def _members(self, tenant, me) -> tuple:
        """The list, and the reference of each person in it. `ref` means something in this answer only."""
        rows = []
        for m in self._all(self.idn.repo.memberships_for_tenant, tenant, MAX_MEMBERS):
            person = self.idn.repo.get_person(m.person_id)
            name = None if person is None else _text(person.display_name, MAX_NAME)
            # the same test as at sign-in: without an active account nobody gets in, whatever the membership says
            status = _STATUS[m.status] if person is not None and person.active is True else "closed"
            with _part("roles of a person"):
                roles = [r.name for r in resolve_roles(self.idn.roles, tenant, m.person_id)]
                _check(len(roles) <= MAX_HELD and all(isinstance(r, str) and ROLE_ID.fullmatch(r) for r in roles))
            rows.append((name, m.person_id, {"name": name, "roleIds": roles, "status": status, "self": m.person_id == me}))
        rows.sort(key=lambda r: (r[0] is None, (r[0] or "").casefold(), r[1]))
        refs = {pid: f"m{n}" for n, (_, pid, _) in enumerate(rows, 1)}
        return [{"ref": refs[pid], **shown} for _, pid, shown in rows], refs

    def _open_invites(self, tenant, refs) -> list:
        """Invites that still let someone in, by the rule of `InviteService.accept`: not used, withdrawn or ended, and
        the one who sent it is still in the company."""
        now, out = self.idn.now(), []
        # counted before the ended ones go: a full answer of the store may be cut, so it is refused
        for i in self._all(self.invites, tenant, MAX_INVITES):
            _check(isinstance(i, Invite) and i.channel.kind in CHANNEL_KINDS)
            if i.expires_at > now and self.idn.repo.invite_refused(i) is None:
                # a hidden sign or a space makes it another address, so it is shown as U+FFFD and not left out
                out.append({"kind": i.channel.kind, "address": _text(i.channel.address, MAX_ADDRESS, "\ufffd"),
                            "expiresAt": i.expires_at, "invitedBy": refs.get(i.created_by)})
        return sorted(out, key=lambda i: (i["expiresAt"], i["address"] or ""))

    def _all(self, ask, tenant, limit) -> tuple:
        rows = tuple(ask(tenant))
        _check(len(rows) <= limit and all(r.tenant_id == tenant for r in rows))
        return rows

    def _roles(self, tenant) -> list:
        plan = self.blueprint(tenant)
        _check(0 < len(plan["roles"]) <= MAX_ROLES)
        with _part("places"):
            places = {p["id"]: _labels(p["labels"]) for p in plan["locations"]}
            _check(all(len(r["scope"].get("values", ())) <= MAX_PLACES for r in plan["roles"]))
            at = [[places[v] for v in r["scope"].get("values", ())] for r in plan["roles"]]
        return [{"id": r["id"], "labels": _labels(r["labels"]), "function": r["function"],
                 "scope": {"type": r["scope"]["type"], "places": there},
                 "isAdmin": r.get("isAdmin") is True} for r, there in zip(plan["roles"], at)]
