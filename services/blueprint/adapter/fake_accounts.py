"""Accounts on a site of the in-memory fake that the adapter's own record of members has lost (contracts/engine-adapter.md 5.9)."""
from __future__ import annotations

import hashlib

from .fake_model import _Site


def lose(site: _Site, member_ref: str) -> None:
    """The record loses the member; the account stays on the site as it is."""
    site.lost[member_ref] = site.members.pop(member_ref)


def on_site(site: _Site, member_ref: str) -> dict | None:
    """The account as the site has it, whatever the record says."""
    return site.members.get(member_ref) or site.lost.get(member_ref)


def switch_off(site: _Site, tenant: str, audit_id: str) -> None:
    """A `full` call: no lost account can act after it. The log gets one line, without the name or the id of a member."""
    acting = [account for account in site.lost.values() if account["status"] == "active"]
    for account in acting:
        account["status"] = "disabled"
    if acting:
        site.lost_log.append({"auditId": audit_id, "tenant": tenant, "accounts": len(acting),
                              "site": "site_" + hashlib.sha256(tenant.encode()).hexdigest()[:12]})
