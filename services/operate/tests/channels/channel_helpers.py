import threading
import time

from fakes import (FakeAdapter, FakePeople, MemoryBindingStore, MemoryBudgetStore, MemoryClaimStore,
                   MemoryConsentStore, MemoryInboxStore, MemoryOptInStore, MemorySendGuards, MemoryTenantSettings,
                   XorBox)

from channels import AddressVault, ChannelConfig, ChannelService, Notification

DOMAIN = "app.example.test"
LINK_ID = "Abc123_-Abc123_-Abc123"
PUSH_HOST = "push.example.test"
PASSED = 1  # a stored send limit (seconds) that has run out as soon as `LimitEvent` waits; with any other it waits


class LimitEvent(threading.Event):
    def wait(self, timeout=None):
        return self.is_set() if timeout == PASSED else super().wait(120)


def wait_until(true, seconds=60):
    """For another thread to get somewhere: a generous end, reached only when the code is wrong."""
    end = time.monotonic() + seconds
    while not true() and time.monotonic() < end:
        time.sleep(0.005)
    return true()


def default_address(channel, user="u1"):
    return f"https://{PUSH_HOST}/send/push-addr-{user}" if channel == "push" else f"+96650000000{user[-1]}"


class Rig:
    def __init__(self, whatsapp=False, cleared=True, push=True, budget=100, tenants=("t1",), catalog_dir=None, **kw):
        self.push, self.wa = FakeAdapter("push"), FakeAdapter("whatsapp")
        self.consent, self.bindings = MemoryConsentStore(), MemoryBindingStore()
        self.settings = MemoryTenantSettings(whatsapp_cleared=set(tenants) if cleared else set(), push_tenants=set(tenants))
        self.audit_log, self.now = [], [1000.0]
        self.budget = MemoryBudgetStore({t: budget for t in tenants})
        self.people = FakePeople((t, f"u{i}") for t in tenants for i in range(1, 9))
        self.claims = MemoryClaimStore()
        self.guards = MemorySendGuards({PUSH_HOST})
        self.alerts = []
        clock = lambda: self.now[0]  # noqa: E731
        self.inbox_store = MemoryInboxStore(clock)
        self.store = MemoryOptInStore(self.consent, self.bindings, self.inbox_store, AddressVault(XorBox(), b"k" * 32), clock)
        args = dict(
            config=ChannelConfig(platform_domain=DOMAIN, push_enabled=push, whatsapp_enabled=whatsapp, binding_max_age=90 * 86400,
                                 catalog_dir=catalog_dir),
            adapters={"push": self.push, "whatsapp": self.wa}, consent=self.consent, bindings=self.bindings,
            settings=self.settings, audit=lambda e: self.audit_log.append(e), clock=clock,
            spend=self.budget, claims=self.claims, guards=self.guards, alert=lambda e: self.alerts.append(e) or True,
            people=self.people, links=self.store)
        args.update(kw)
        self.svc = ChannelService(**args)

    def opt_in(self, channel, user="u1", tenant="t1", address=None):
        self.consent.grant(tenant, user, channel, "notifications", 1.0, text_version="consent-v1", language="ar")
        self.bindings.bind(tenant, user, channel, address or default_address(channel, user), self.now[0])

    def outcomes(self, channel):
        return [e["outcome"] for e in self.audit_log if e.get("channel") == channel]


def note(**kw):
    base = dict(tenant_id="t1", user_id="u1", kind="approval_waiting", count=2, link_id=LINK_ID, event_id="evt-0001",
                locale="en")
    base.update(kw)
    return Notification(**base)


def by_channel(deliveries):
    return {d.channel: d for d in deliveries}
