"""A company's own sender domain (contract section 4, EML-003, EML-019, ADR-0163).

``name_domain`` takes the name a person typed and answers with the one DNS record that proves it. ``check_domain``
reads DNS through a port and is the only place that sets the state. The record stands at the registered domain and
holds a code of this company, so the owner of the domain agrees to each company: two companies share a registered
domain only if its owner let both in, and strangers on one shared domain cannot.
"""

import functools
import hashlib
import json
import re
import secrets
from datetime import timezone
from pathlib import Path

from .registered_domain import UnknownEnding, registered_domain

LABELS = json.loads((Path(__file__).parent / "sender_domain_labels.json").read_text(encoding="utf-8"))
CODE_NAME, CODE_VALUE = "_seshna-check.%s", "seshna-check=%s"
START_WARMUP = {"state": "warming", "marketingDailyCap": 50}  # contract section 10, a placeholder until Q-729 is set
NAME = re.compile(r"([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")
ARABIC = re.compile("[\u0621-\u063a\u0641-\u064a][\u0621-\u063a\u0641-\u064a0-9-]*")  # the letters of Arabic itself
RESULTS = ("pass", "fail", "pending")
NOTHING_CHECKED = {"spf": "pending", "dkim": "pending", "dmarc": {"record": "missing", "policy": None, "aligned": False}}


class DomainRefused(Exception):
    """``code`` is for programs, ``reason`` names the words for the person (``LABELS``)."""

    def __init__(self, code, reason):
        super().__init__(code)
        self.code, self.reason = code, reason


def _fail_closed(step):
    """Anything unexpected (store, list or port down, a broken record) is a refusal without its cause text."""
    @functools.wraps(step)
    def run(*args):
        try:
            return step(*args)
        except DomainRefused as exc:
            refusal = exc
        except Exception:
            refusal = DomainRefused("unavailable", "try_again")
        raise refusal from None
    return run


def _arabic(label):
    """An ``xn--`` label in Arabic letters, digits and hyphens. Any other script is refused: it holds look-alikes."""
    try:
        text = label[4:].encode("ascii").decode("punycode")
    except ValueError:
        return False
    return label.startswith("xn--") and bool(ARABIC.fullmatch(text)) and text.encode("punycode").decode() == label[4:]


def clean_name(typed):
    """(name, registered domain) of what a person typed.

    Only capital letters, spaces around the name and the one dot that ends a full DNS name are put right; anything
    else that is not a plain domain name is refused, never repaired into a name the person did not write.
    """
    def refuse(reason):
        raise DomainRefused("invalid_request", reason)
    if not isinstance(typed, str):
        refuse("not_a_domain")
    name = typed.strip(" \t\r\n").removesuffix(".")
    if len(name) > 253:
        refuse("too_long")
    if any(mark in name for mark in "@/:"):
        refuse("whole_address")
    if not name.isascii():  # before lower(): some other letters turn into a to z there
        refuse("other_letters")
    name = name.lower()
    if not NAME.fullmatch(name):
        refuse("not_a_domain")
    labels = name.split(".")
    if labels[-1].isdigit():
        refuse("ip_address")
    if any(label[2:4] == "--" and not _arabic(label) for label in labels):
        refuse("look_alike")
    try:
        registered = registered_domain(name)
    except UnknownEnding:
        refuse("unknown_ending")
    if registered is None:
        refuse("ending_only")
    return name, registered


def _only_admin(store, tenant, user):
    row = store.get("users", (tenant, user)) if tenant and user else None
    if row is None or row.get("human") is not True or row.get("isAdmin") is not True:
        raise DomainRefused("permission_denied", "not_allowed")


def _code_value(store, tenant, registered):
    """One code for each company and registered domain; it is public once published, so it only has to be its own."""
    store.claim("domain_codes", (tenant, registered), secrets.token_hex(16), None)
    return CODE_VALUE % store.get("domain_codes", (tenant, registered))


def _time(now):
    return now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@_fail_closed
def name_domain(store, tenant, user, typed, now):
    """Keep the domain as ``pending`` and return it with the TXT record to publish; the same name gives the same record.

    ``tenant`` and ``user`` come from the verified session, never from the request.
    """
    _only_admin(store, tenant, user)
    name, registered = clean_name(typed)
    ref = "dom_" + hashlib.sha256(("%s:%s" % (tenant, name)).encode()).hexdigest()[:32]
    store.claim("domains", (tenant, ref), {
        "kind": "sender_domain", "tenantId": tenant, "domainId": ref, "domain": name,
        "dedicatedSubdomain": name != registered, "state": "pending", "checks": NOTHING_CHECKED,
        "checkedAt": _time(now), "goLiveItem": True}, None)
    return {"record": store.get("domains", (tenant, ref)), "reason": "publish",
            "publish": {"type": "TXT", "name": CODE_NAME % registered, "value": _code_value(store, tenant, registered)}}


def _read(dns, name, registered):
    """(TXT values at the code's name, mail checks in the contract's words); another shape is an error, not a result."""
    answer = dns.read(name, CODE_NAME % registered)
    published, checks = answer["txt"], answer["checks"]
    dmarc = checks["dmarc"]
    if not (type(published) is list and all(type(value) is str for value in published)
            and set(checks) == {"spf", "dkim", "dmarc"} and checks["spf"] in RESULTS and checks["dkim"] in RESULTS
            and set(dmarc) == {"record", "policy", "aligned"} and dmarc["record"] in ("present", "missing")
            and dmarc["policy"] in (None, "none", "quarantine", "reject") and type(dmarc["aligned"]) is bool):
        raise ValueError("unusable answer")
    return published, checks


def _mail_ready(checks):
    dmarc = checks["dmarc"]
    return (checks["spf"] == checks["dkim"] == "pass" and dmarc["record"] == "present" and dmarc["policy"] is not None
            and dmarc["aligned"])


def _first_warmup(store, tenant, registered):
    """The lowest numbers the company's names under this registered domain have, else the start (Q-944)."""
    known = [row["warmup"] for (owner, _), row in store.items("domains")
             if owner == tenant and row.get("warmupDomain") == registered and "warmup" in row]
    return dict(min(known, key=lambda warmup: warmup["marketingDailyCap"], default=START_WARMUP))


@_fail_closed
def check_domain(store, dns, tenant, user, ref, now):
    """Read DNS now and set the state: ``verified`` with this company's code and every mail check, else not.

    ``EML-019`` is told only to a company that has proved the domain. A holder whose own code is no longer published
    has lost the domain (it was sold): it fails in the same step and the new company gets it.
    """
    _only_admin(store, tenant, user)
    old = store.get("domains", (tenant, ref))
    if old is None or old["tenantId"] != tenant:
        raise DomainRefused("EML-014", "unknown_domain")
    name, registered = clean_name(old["domain"])
    code = _code_value(store, tenant, registered)
    published, checks = _read(dns, name, registered)
    reason = "no_code" if code not in published else "verified" if _mail_ready(checks) else "mail_checks"
    record = dict(old, checks=checks, checkedAt=_time(now))
    if reason == "verified":
        record.update(state="verified", warmupDomain=registered,
                      warmup=old.get("warmup") or _first_warmup(store, tenant, registered))
    elif old["state"] != "pending":
        record["state"] = "failed"
    gone = set()  # companies that have a code for this registered domain, and it is no longer there
    for (owner, _), row in store.items("domains"):
        theirs = store.get("domain_codes", (owner, registered)) if row.get("domain") == name else None
        if theirs is not None and CODE_VALUE % theirs not in published:
            gone.add(owner)
    row = {"event": "email.sender_domain", "tenantId": tenant, "domainRef": ref, "code": record["state"],
           "alert": record["state"] == "failed"}
    if not store.settle_domain((tenant, ref), record, gone, row):
        raise DomainRefused("EML-019", "taken")
    return {"record": record, "reason": reason}
