"""SEC-026 (ADR-0047 F2): a support-grant approval spends a single-use step-up
ticket bound to this session, the action `support.approve`, the grant id and the
digest of the stored grant. Everything else is refused, against the real MfaService."""

import dataclasses
import hashlib
from types import SimpleNamespace

import pytest

from identity import GrantStatus, IdentityError, SupportGrantService
from identity.models import SupportGrant
from identity.support import APPROVE_ACTION, support_grant_digest

SCOPE = frozenset({"read:invoices"})


def code(fn):
    with pytest.raises(IdentityError) as exc:
        fn()
    return exc.value.code


@pytest.fixture
def s(w):
    w.enable_step_up()
    return w


def request(w, reason="Customer ticket 12"):
    return w.support.request(w.staff_claims(), "t-a", reason, SCOPE, 3600)


def test_approve_with_bound_ticket(s):
    gid = request(s)
    owner = s.claims("p-owner")
    g = s.support.approve(owner, gid, s.ticket(owner, gid))
    assert g.status is GrantStatus.APPROVED and g.approved_by == "p-owner"


def test_approve_without_ticket_refused(s):
    gid = request(s)
    owner = s.claims("p-owner")
    for bad in (None, "", 7, "x" * 5000, "not-a-ticket"):
        assert code(lambda: s.support.approve(owner, gid, bad)) == "IDN-065"
    assert s.repo.get_grant(gid).status is GrantStatus.PENDING


def test_fresh_sign_in_alone_no_longer_approves(s):
    gid = request(s)
    owner = s.claims("p-owner")  # MFA sign-in a moment ago: the old time window would pass
    assert code(lambda: s.support.approve(owner, gid)) == "IDN-065"


def test_replayed_ticket_refused(s):
    gid = request(s)
    owner = s.claims("p-owner")
    t = s.ticket(owner, gid)
    s.support.approve(owner, gid, t)
    gid2 = request(s)
    assert code(lambda: s.support.approve(owner, gid2, t)) == "IDN-065"
    assert s.repo.get_grant(gid2).status is GrantStatus.PENDING


def test_ticket_for_another_action_refused(s):
    gid = request(s)
    owner = s.claims("p-owner")
    t = s.ticket(owner, gid, action="support.revoke")
    assert code(lambda: s.support.approve(owner, gid, t)) == "IDN-065"
    assert s.repo.get_grant(gid).status is GrantStatus.PENDING


def test_ticket_for_another_grant_refused(s):
    gid_a, gid_b = request(s), request(s, reason="Other ticket")
    owner = s.claims("p-owner")
    t = s.ticket(owner, gid_a)
    assert code(lambda: s.support.approve(owner, gid_b, t)) == "IDN-065"
    assert code(lambda: s.support.approve(owner, gid_a, t)) == "IDN-065"  # burned by the mismatch


def test_ticket_with_wrong_digest_refused(s):
    gid = request(s)
    owner = s.claims("p-owner")
    t = s.ticket(owner, gid, digest="0" * 64)
    assert code(lambda: s.support.approve(owner, gid, t)) == "IDN-065"
    assert code(lambda: s.support.approve(owner, gid, t)) == "IDN-065"  # burned by the mismatch


def test_ticket_minted_for_other_payload_refused(s):
    """The owner saw one grant; the stored grant differs (wider scope) when approving."""
    gid = request(s)
    owner = s.claims("p-owner")
    t = s.ticket(owner, gid)
    g = s.repo.get_grant(gid)
    s.repo.put_grant(dataclasses.replace(g, scope=frozenset({"read:invoices", "write:bank"})))
    assert code(lambda: s.support.approve(owner, gid, t)) == "IDN-065"
    assert s.repo.get_grant(gid).status is GrantStatus.PENDING


def test_ticket_from_another_session_refused(s):
    gid = request(s)
    t = s.ticket(s.claims("p-owner"), gid)
    other_session = s.claims("p-owner")
    assert code(lambda: s.support.approve(other_session, gid, t)) == "IDN-065"


def test_expired_ticket_refused(s):
    gid = request(s)
    owner = s.claims("p-owner")
    t = s.ticket(owner, gid)
    s.clock.advance(s.mfa.svc.cfg.step_up_grant_ttl)
    assert code(lambda: s.support.approve(owner, gid, t)) == "IDN-065"


def test_role_checked_before_ticket_spent(s):
    """A caller refused on role never reaches the redeem, so the owner's ticket survives."""
    gid = request(s)
    owner = s.claims("p-owner")
    t = s.ticket(owner, gid)
    clerk = s.claims("p-clerk", mfa=False)
    assert code(lambda: s.support.approve(clerk, gid, t)) == "IDN-040"
    assert s.support.approve(owner, gid, t).status is GrantStatus.APPROVED


def test_empty_session_id_never_binds(s):
    """Verified claims cannot carry a blank session id; the guards in step_up_for and
    redeem_step_up refuse one anyway (defence in depth), before any ticket work."""
    owner = s.claims("p-owner")
    assert code(lambda: dataclasses.replace(owner, session_id="")) == "IDN-006"
    stand_in = SimpleNamespace(realm=owner.realm, subject=owner.subject, tenant=owner.tenant,
                               kind=owner.kind, session_id="")
    svc = s.mfa.svc
    assert code(lambda: svc.step_up_for(stand_in, "000000", APPROVE_ACTION, "g-1",
                                        "0" * 64)) == "IDN-065"
    taken = []
    svc._caller = lambda claims: (claims.realm, claims.subject)
    svc.factors.take_step_up = lambda h: taken.append(h)
    assert code(lambda: svc.redeem_step_up(stand_in, "t" * 64, APPROVE_ACTION, "g-1",
                                           "0" * 64)) == "IDN-065"
    assert taken == []  # refused before the ticket store is touched


def test_grant_and_redeem_audit_name_the_grant(s):
    """Audit detail is capped at 200 characters; `support.approve` plus a 22-character
    grant id fits, so both events name the grant."""
    gid = request(s)
    owner = s.claims("p-owner")
    s.support.approve(owner, gid, s.ticket(owner, gid))
    for action in ("mfa.step_up_grant", "mfa.step_up_redeem"):
        ev = [e for e in s.audit.events() if e.action == action][-1]
        assert ev.decision == "allow" and ev.detail == f"{APPROVE_ACTION} {gid}"


def test_redeemer_result_other_than_none_refused(s):
    """Only a redeemer that returns None (and does not raise) lets the approval through."""
    gid = request(s)
    owner = s.claims("p-owner")
    for result in (False, True, 0, "ok"):
        svc = SupportGrantService(s.idn, step_up=lambda *a, r=result: r)
        assert code(lambda: svc.approve(owner, gid, "t")) == "IDN-064"
    assert s.repo.get_grant(gid).status is GrantStatus.PENDING


def test_no_redeemer_fails_closed(s):
    gid = request(s)
    owner = s.claims("p-owner")
    t = s.ticket(owner, gid)
    bare = SupportGrantService(s.idn)
    assert code(lambda: bare.approve(owner, gid, t)) == "IDN-064"
    assert s.repo.get_grant(gid).status is GrantStatus.PENDING


def test_digest_is_stable_and_covers_the_payload(s):
    g = s.repo.get_grant(request(s))
    d = support_grant_digest(g)
    assert len(d) == 64 and d == support_grant_digest(dataclasses.replace(g))
    for change in ({"reason": "other"}, {"scope": frozenset({"x"})}, {"duration": 60},
                   {"staff_id": "s-9"}, {"tenant_id": "t-b"}, {"requested_at": 1},
                   {"grant_id": "g-other"}):
        assert support_grant_digest(dataclasses.replace(g, **change)) != d
    assert APPROVE_ACTION == "support.approve"


def test_digest_fixed_vector():
    """Clients must reproduce this exactly: compact JSON, unescaped UTF-8, scope sorted by
    code point. The expected hex was computed outside Python from the bytes below."""
    reason = "تذكرة العميل\u200f 12"
    g = SupportGrant("g-1", "s-1", "t-a", reason,
                     frozenset({"read:invoices", "blueprint.migrate"}), 1000, 3600)
    canonical = ('["support.grant/v1","g-1","s-1","t-a","' + reason
                 + '",["blueprint.migrate","read:invoices"],1000,3600]')
    assert hashlib.sha256(canonical.encode("utf-8")).hexdigest() == support_grant_digest(g)
    assert support_grant_digest(g) == (
        "2c233b7ed365828061fc580a3bfeed422c8688d924ba0be69ef00b336ea1a792")


def test_arabic_reason_with_direction_marks_accepted(s):
    """Ordinary Arabic typing: a right-to-left mark (U+200F), a zero-width non-joiner
    (U+200C), a non-breaking space and a trailing newline. Stored stripped, approvable."""
    reason = "طلب دعم\u200f للعميل\u200cرقم\u00a012\n"
    gid = request(s, reason=reason)
    g = s.repo.get_grant(gid)
    assert g.reason == reason.strip()
    owner = s.claims("p-owner")
    assert s.support.approve(owner, gid, s.ticket(owner, gid)).status is GrantStatus.APPROVED


def test_unencodable_or_unprintable_reason_refused(s):
    """The digest must always be computable at approve, and what the approver reads must
    be what was typed: a lone surrogate, a control character inside the text or a bidi
    override, embedding or isolate character is refused at request (IDN-043)."""
    staff = s.staff_claims()
    for reason in ("\ud800", "ok \udfff", "line\nbreak", "bell\x07", "x\x7f",
                   *(f"pay {chr(c)} 12" for c in range(0x202A, 0x202F)),
                   *(f"ok {chr(c)}x" for c in range(0x2066, 0x206A))):
        assert code(lambda: s.support.request(staff, "t-a", reason, SCOPE, 3600)) == "IDN-043"
    assert s.support.request(staff, "t-a", " " + "x" * 500 + "\n", SCOPE, 60)  # length after strip


def test_scope_items_are_plain_permission_ids(s):
    staff = s.staff_claims()
    for item in ("read\ud800", "read:\u202einvoices", "read invoices", "read\n", "قراءة",
                 "", "x" * 129, ".read"):
        assert code(lambda: s.support.request(staff, "t-a", "ok", frozenset({item}),
                                              3600)) == "IDN-043"
    for item in ("read", "read:invoices", "blueprint.migrate", "team_reviewer", "a-b"):
        assert s.support.request(staff, "t-a", "ok", frozenset({item}), 60)


# each bad character sits inside the text, so strip() cannot remove it first
@pytest.mark.parametrize("bad", [
    0xE0000, 0xE0001, 0xE0020, 0xE0041, 0xE007F,  # tag block (unassigned and Cf)
    0x200B, 0x2060, 0xFEFF, 0x00AD, 0x180E,  # zero-width and other format characters
    0x2028, 0x2029, 0x0085,  # line and paragraph separators, next line
    0x3000, 0x2003, 0x205F, 0x1680,  # separators other than the plain and no-break space
    0xE000, 0xF8FF, 0xF0000, 0x10FFFD,  # private use
    0x0378, 0xFFFF, 0x10FFFF,  # unassigned and noncharacters
    0x3164, 0x115F, 0x1160, 0xFFA0, 0x034F, 0x17B4, 0x17B5, 0x180B, 0x180F,  # fillers
    0xFE0F, 0xE0100, 0x16FE4,  # variation selectors and other invisible marks
    0x2800, 0xFFFC, 0x13441, 0x13442, 0x1D159,  # blank glyphs
])
def test_invisible_format_separator_private_unassigned_refused(s, bad):
    reason = f"pay {chr(bad)}invoice 12"
    assert code(lambda: request(s, reason=reason)) == "IDN-043"


@pytest.mark.parametrize("reason", ["\u200f", "\u200c\u200e", "\u061c\u200d",
                                    "\u064b", "\u200f\u00a0\u200e", "\u0651\u064e",
                                    "\u2800" * 20, "\u0338ok 12", "\u200f\u0301ok 12",
                                    "\u200e\u0301ok 12", "\u200d\u0301ok 12",
                                    "\u0301\u0637\u0644\u0628 12"])
def test_reason_needs_visible_text(s, reason):
    """Only marks or blanks, or a leading mark that would join the text before it."""
    assert code(lambda: request(s, reason=reason)) == "IDN-043"


AR = "\u0637\u0644\u0628"  # an Arabic word


@pytest.mark.parametrize("reason", [
    AR + "\u200c" + AR + " 12", AR + "\u200d" + AR + " 12", "\u200eRef 12 " + AR,
    AR + "\u200f 12", "\u061c" + AR + " 12", "\u0645\u064f\u062d\u064e\u0645\u0651\u064e\u062f " + AR,
    "Ticket\u00a012 for client", "Case #12: VAT \u20ac5",
])
def test_visible_reason_with_arabic_marks_and_spaces_accepted(s, reason):
    gid = request(s, reason=reason)
    g = s.repo.get_grant(gid)
    assert g.reason == reason
    owner = s.claims("p-owner")
    assert s.support.approve(owner, gid, s.ticket(owner, gid)).status is GrantStatus.APPROVED
