"""SEC-026 (#651 follow-up): the last whole-row writers. Tenant suspension and
tenant-wide MFA change only their own field on the current tenant row, and an
accepted invite inserts its membership only if none exists and its session
version is above every version used before (ADR-0047 N2)."""

from dataclasses import replace

import pytest
from identity import Channel, IdentityError, InMemoryRepository
from identity.models import Membership, TenantState, TenantStatus


def code(fn):
    with pytest.raises(IdentityError) as exc:
        fn()
    return exc.value.code


class TenantRace(InMemoryRepository):
    """Runs `tenant_hook(row)` once, right after the next get_tenant read returns."""

    tenant_hook = None

    def get_tenant(self, tenant_id):
        row = super().get_tenant(tenant_id)
        hook, self.tenant_hook = self.tenant_hook, None
        if hook and row is not None:
            hook(row)
        return row


def racing(w):
    w.repo.__class__ = TenantRace
    return w.repo


def arm_after_step_up(w, hook):
    """Arm the hook only once the caller checks have passed, so it fires on the
    writer's own read of the tenant row, not on an authorisation read."""
    def step_up(*binding):  # stands in for a clean ticket redeem (SEC-026 F2)
        w.repo.tenant_hook = hook
    w.idn.step_up_redeemer = step_up


def test_tenant_mfa_change_keeps_a_concurrent_suspension(w):
    repo = racing(w)
    arm_after_step_up(w, lambda row: InMemoryRepository.put_tenant(
        repo, replace(row, status=TenantStatus.SUSPENDED)))
    w.idn.set_tenant_mfa_for_all(w.claims("p-owner"), "t-a", True)
    t = repo.get_tenant("t-a")
    assert t.status is TenantStatus.SUSPENDED  # never reopened by a stale row
    assert t.mfa_for_all is True


def test_tenant_suspension_keeps_a_concurrent_mfa_change(w):
    repo = racing(w)
    repo.tenant_hook = lambda row: InMemoryRepository.put_tenant(
        repo, replace(row, mfa_for_all=True))
    w.idn.suspend_tenant("t-a")
    t = repo.get_tenant("t-a")
    assert t.status is TenantStatus.SUSPENDED
    assert t.mfa_for_all is True


def test_tenant_suspension_still_ends_every_session(w):
    before = w.repo.get_membership("p-owner", "t-a").session_version
    w.idn.suspend_tenant("t-a")
    assert w.repo.get_membership("p-owner", "t-a").session_version == before + 1


def test_tenant_mfa_change_for_a_missing_tenant_is_refused(w):
    owner = w.claims("p-owner")
    w.idn.step_up_redeemer = lambda *binding: None
    w.idn.caller_roles = lambda caller, tenant_id: w.resolver.roles[("t-a", "p-owner")]
    del w.repo._tenants["t-a"]
    assert code(lambda: w.idn.set_tenant_mfa_for_all(owner, "t-a", True)) == "IDN-011"


def test_suspending_a_missing_tenant_is_refused(w):
    assert code(lambda: w.idn.suspend_tenant("t-none")) == "IDN-011"


def test_tenant_field_write_names_only_tenant_fields(w):
    assert code(lambda: w.repo.set_tenant_fields("t-a", name="t-b")) == "IDN-051"
    assert code(lambda: w.repo.set_tenant_fields("t-a")) == "IDN-051"


def test_tenant_field_write_gives_up_after_bounded_retries(w):
    repo = racing(w)

    def always(row):
        InMemoryRepository.put_tenant(repo, replace(row, mfa_for_all=not row.mfa_for_all))
        repo.tenant_hook = always
    repo.tenant_hook = always
    assert code(lambda: w.idn.suspend_tenant("t-a")) == "IDN-075"
    repo.tenant_hook = None
    assert repo.get_tenant("t-a").status is TenantStatus.ACTIVE


# -- invite acceptance: insert only if absent, above the high-water mark ---------

def invite(w):
    return w.invites.create(w.claims("p-owner"), "t-a", Channel("email", "new@example.test"))


def assert_spent(w, secret):
    """A refused insert leaves the invite used (fail closed): a second try is IDN-031."""
    from identity.invites import secret_hash
    assert w.repo.get_invite(secret_hash(secret)).used_at is not None
    w.repo.mark_invite_used = InMemoryRepository.mark_invite_used.__get__(w.repo)
    assert code(lambda: w.invites.accept(secret, "p-new")) == "IDN-031"


def hook_after_burn(w, fn):
    real = w.repo.mark_invite_used

    def burn(h, at):
        ok = real(h, at)
        fn()
        return ok
    w.repo.mark_invite_used = burn


def test_accept_never_overwrites_a_membership_created_meanwhile(w):
    secret = invite(w)
    rival = Membership("p-new", "t-a", invited_by="p-other", session_version=7)
    hook_after_burn(w, lambda: InMemoryRepository.put_membership(w.repo, rival))
    assert code(lambda: w.invites.accept(secret, "p-new")) == "IDN-034"
    assert w.repo.get_membership("p-new", "t-a") == rival
    assert_spent(w, secret)


def test_accept_never_reuses_a_session_version_used_meanwhile(w):
    """A membership created and removed between the version read and the insert
    raised the high-water mark; reusing its version would revive its tokens."""
    secret = invite(w)

    def created_and_removed():
        InMemoryRepository.put_membership(
            w.repo, Membership("p-new", "t-a", session_version=1))
        assert w.repo.remove_membership_recording_version("p-new", "t-a")
    hook_after_burn(w, created_and_removed)
    assert code(lambda: w.invites.accept(secret, "p-new")) == "IDN-034"
    assert w.repo.get_membership("p-new", "t-a") is None
    assert_spent(w, secret)


def test_accept_still_creates_the_membership(w):
    secret = invite(w)
    m = w.invites.accept(secret, "p-new")
    assert w.repo.get_membership("p-new", "t-a") == m
    assert m.session_version == 1


def test_insert_membership_refuses_an_existing_row_or_a_used_version(w):
    repo = w.repo
    assert repo.insert_membership(Membership("p-owner", "t-a", session_version=99)) is False
    repo.raise_session_high_water("p-x", "t-a", 3)
    assert repo.insert_membership(Membership("p-x", "t-a", session_version=3)) is False
    assert repo.insert_membership(Membership("p-x", "t-a", session_version=4)) is True
    assert repo.get_membership("p-x", "t-a").session_version == 4


# -- review of #673: closed tenants, value types ---------------------------------
@pytest.mark.parametrize("closed", [TenantStatus.DELETED, TenantStatus.EXPORTED])
def test_suspending_a_closed_tenant_is_refused_and_leaves_it_closed(w, closed):
    InMemoryRepository.put_tenant(w.repo, replace(w.repo.get_tenant("t-a"), status=closed))
    assert code(lambda: w.idn.suspend_tenant("t-a")) == "IDN-011"
    assert w.repo.get_tenant("t-a").status is closed


@pytest.mark.parametrize("closed", [TenantStatus.DELETED, TenantStatus.EXPORTED])
def test_a_tenant_closed_during_the_suspension_write_stays_closed(w, closed):
    """Decided on the row read inside the retry loop: a close landing between the
    first read and the write is seen on the retry and refused."""
    repo = racing(w)
    repo.tenant_hook = lambda row: InMemoryRepository.put_tenant(
        repo, replace(row, status=closed))
    assert code(lambda: w.idn.suspend_tenant("t-a")) == "IDN-011"
    assert repo.get_tenant("t-a").status is closed


@pytest.mark.parametrize("fields", [{"status": "suspended"}, {"status": "active"},
                                    {"mfa_for_all": 1}, {"mfa_for_all": "yes"},
                                    {"mfa_for_all": None}])
def test_tenant_field_write_refuses_a_wrong_value_type(w, fields):
    assert code(lambda: w.repo.set_tenant_fields("t-a", **fields)) == "IDN-051"
    assert w.repo.get_tenant("t-a") == TenantState("t-a")


@pytest.mark.parametrize("version", [True, 1.5, "2", 0, -1, None])
def test_insert_membership_refuses_a_malformed_version(w, version):
    m = Membership("p-x", "t-a", session_version=version)
    assert w.repo.insert_membership(m) is False
    assert w.repo.get_membership("p-x", "t-a") is None
