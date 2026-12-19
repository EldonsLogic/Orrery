"""SEC-026: `redeem_step_up` refuses a ticket that is not 64 lowercase hex characters (the only shape `step_up_for`
mints) with IDN-065, before the grant store is asked. A well-formed ticket for the grant still redeems afterwards."""

import hashlib

import pytest

from identity import IdentityError
from identity.support import support_grant_digest

SCOPE = frozenset({"read:invoices"})


@pytest.fixture
def s(w):
    w.enable_step_up()
    return w


def minted(s):
    gid = s.support.request(s.staff_claims(), "t-a", "Customer ticket 12", SCOPE, 3600)
    owner = s.claims("p-owner")
    return gid, owner, s.ticket(owner, gid)


def redeem(s, claims, ticket, gid):
    return s.mfa.svc.redeem_step_up(claims, ticket, "support.approve", gid, support_grant_digest(s.repo.get_grant(gid)))


@pytest.mark.parametrize("bad", [
    lambda t: t.upper(),            # uppercase hex
    lambda t: t[:-1],               # 63 characters
    lambda t: t + "0",              # 65 characters
    lambda t: t[:-1] + "g",         # one non-hex character
    lambda t: " " + t[1:],          # whitespace
    lambda t: t[:-1] + "\u0660",    # an Arabic-Indic digit
    lambda t: "-" + t[1:],
])
def test_malformed_ticket_is_refused_before_the_store(s, bad):
    gid, owner, ticket = minted(s)
    asked = []
    real = s.mfa.factors.take_step_up
    s.mfa.factors.take_step_up = lambda h: asked.append(h) or real(h)
    with pytest.raises(IdentityError) as e:
        redeem(s, owner, bad(ticket), gid)
    assert e.value.code == "IDN-065" and asked == []
    s.mfa.factors.take_step_up = real
    assert redeem(s, owner, ticket, gid) is None  # the real grant was not touched


def test_well_formed_ticket_still_reaches_the_store(s):
    gid, owner, ticket = minted(s)
    asked = []
    real = s.mfa.factors.take_step_up
    s.mfa.factors.take_step_up = lambda h: asked.append(h) or real(h)
    assert redeem(s, owner, ticket, gid) is None
    assert asked == [hashlib.sha256(ticket.encode()).hexdigest()]
