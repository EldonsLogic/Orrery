"""A company's own sender domain (contract section 4, EML-003, EML-019, ADR-0163).

``name_domain`` takes the name a person typed and answers with the one DNS record that proves it. ``check_domain``
(a person) and ``repeat_check`` (the later repeating job, verified domains only) read DNS through a port and are the
only places that set the state. The record stands at the registered domain and holds a code of this company, so the
owner of the domain agrees to each company: two companies share a registered domain only if its owner let both in,
and strangers on one shared domain cannot.
"""

import functools
import hashlib
import json
import re
import secrets
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .registered_domain import UnknownEnding, registered_domain
from .render import _ignorable

LABELS = json.loads((Path(__file__).parent / "sender_domain_labels.json").read_text(encoding="utf-8"))
CODE_NAME, CODE_VALUE = "_seshna-check.%s", "seshna-check=%s"
START_WARMUP = {"state": "warming", "marketingDailyCap": 50}  # contract section 10, a placeholder until Q-729 is set
FAIL_AFTER = timedelta(hours=24)  # a proposal, open as Q-976 point 4: how long a failure must last before sending stops
CHECK_JOB = "platform:sender_domain_check"  # stands where a user id stands in an audit row; no user id has a colon
TIME = "%Y-%m-%dT%H:%M:%SZ"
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
    if any(_ignorable(ch) or unicodedata.category(ch) in ("Cc", "Zs", "Zl", "Zp") for ch in name):
        refuse("hidden_character")
    if not name.isascii():  # before lower(): some other letters turn into a to z there
        plain = all(label.isascii() or ARABIC.fullmatch(label) for label in name.split("."))
        refuse("other_letters" if plain else "look_alike")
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


def _code(store, tenant, registered):
    """One code for each company and registered domain; it is public once published, so it only has to be its own."""
    store.claim("domain_codes", (tenant, registered), _new_code(), None)
    return store.get("domain_codes", (tenant, registered))["code"]


def _new_code():
    return {"code": secrets.token_hex(16)}


def _publish(registered, code):
    return {"type": "TXT", "name": CODE_NAME % registered, "value": CODE_VALUE % code}


def _row(tenant, user, ref, code, now, alert=False):
    return {"event": "email.sender_domain", "tenantId": tenant, "domainRef": ref, "code": code, "alert": alert,
            "user": user, "at": _time(now)}


def _time(now):
    return now.astimezone(timezone.utc).strftime(TIME)


@_fail_closed
def name_domain(store, tenant, user, typed, now):
    """Keep the domain as ``pending`` and return it with the TXT record to publish; the same name gives the same record.

    ``tenant`` and ``user`` come from the verified session, never from the request.
    """
    _only_admin(store, tenant, user)
    name, registered = clean_name(typed)
    ref = "dom_" + hashlib.sha256(("%s:%s" % (tenant, name)).encode()).hexdigest()[:32]
    code = _code(store, tenant, registered)  # first: a name is kept only when its record can be shown
    if store.get("domains", (tenant, ref)) is None:  # the store writes nothing if another click was faster
        store.settle_domain((tenant, ref), None, {
            "kind": "sender_domain", "tenantId": tenant, "domainId": ref, "domain": name,
            "dedicatedSubdomain": name != registered, "state": "pending", "checks": NOTHING_CHECKED,
            "checkedAt": _time(now), "goLiveItem": True}, _row(tenant, user, ref, "named", now))
    return {"record": store.get("domains", (tenant, ref)), "reason": "publish", "publish": _publish(registered, code)}


def _read(dns, name, place):
    """(TXT values at the code's name, mail checks in the contract's words); another shape is an error, not a result.

    The port raises unless all servers that answer for the domain give the same answer: one that is behind still has
    the records of an earlier owner.
    """
    answer = dns.read(name, CODE_NAME % place)
    published, checks = answer["txt"], answer["checks"]
    dmarc = checks["dmarc"]
    if not (type(published) is list and all(type(value) is str for value in published)
            and set(checks) == {"spf", "dkim", "dmarc"} and checks["spf"] in RESULTS and checks["dkim"] in RESULTS
            and set(dmarc) == {"record", "policy", "aligned"} and dmarc["record"] in ("present", "missing")
            and dmarc["policy"] in (None, "none", "quarantine", "reject") and type(dmarc["aligned"]) is bool):
        raise ValueError("unusable answer")
    return published, checks


def _mail(checks):
    """"pass", "fail", or "pending" when nothing has failed and something is not known yet."""
    dmarc, senders = checks["dmarc"], (checks["spf"], checks["dkim"])
    if "fail" in senders or dmarc["record"] != "present" or dmarc["policy"] is None:
        return "fail"
    return "pending" if "pending" in senders else "pass" if dmarc["aligned"] else "fail"


def _warmup(store, key, registered):
    """The lowest numbers the company's names under this registered domain and this name itself have, else the start."""
    known = [row["warmup"] for (owner, ref), row in store.items("domains")
             if owner == key[0] and (row.get("warmupDomain") == registered or ref == key[1]) and "warmup" in row]
    return dict(min(known, key=lambda warmup: warmup["marketingDailyCap"], default=START_WARMUP))


@_fail_closed
def check_domain(store, dns, tenant, user, ref, now):
    """Read DNS now for an administrator and set the state; the rules are in ``_check``."""
    _only_admin(store, tenant, user)
    return _check(store, dns, tenant, user, ref, _own(store, tenant, ref), now)


@_fail_closed
def repeat_check(store, dns, tenant, ref, now):
    """The same check for the platform's repeating job: it never names a domain and never makes one verified."""
    old = _own(store, tenant, ref)
    if old["state"] != "verified":
        raise DomainRefused("permission_denied", "not_allowed")
    return _check(store, dns, tenant, CHECK_JOB, ref, old, now)


def _own(store, tenant, ref):
    row = store.get("domains", (tenant, ref))
    if row is None:
        raise DomainRefused("EML-014", "unknown_domain")
    return row


def _check(store, dns, tenant, user, ref, old, now):
    """``verified`` with this company's code and every mail check; a verified domain fails only when a failure lasts.

    For a verified domain an answer that is still open changes nothing. A failure warns, and stops the domain when a
    check ``FAIL_AFTER`` later still sees it. A name that the list no longer takes stops at once.
    ``EML-019`` is told only to a company that has proved the domain. When a company proves a domain where it has no
    name yet and the code of a holder is no longer published, the domain was sold: the holder's names there fail in
    that step. A company that has a name there gets the holder's name when the code is still missing ``FAIL_AFTER``
    later (``settle_domain``).
    """
    was, since = old["state"], old.get("failingSince")
    record = {field: value for field, value in old.items() if field != "failingSince"}
    try:
        name, registered = clean_name(old["domain"])
    except DomainRefused as exc:  # a newer list calls the name an ending, or has no rule for it
        reason, publish, proof = exc.reason, None, None
        record["state"] = "pending" if was == "pending" else "failed"
    else:
        place, code = registered, _code(store, tenant, registered)
        publish = _publish(registered, code)
        published, checks = _read(dns, name, registered)
        codes = {owner: row for (owner, at), row in store.items("domain_codes") if at == registered}
        seen = {owner for owner, row in codes.items() if CODE_VALUE % row["code"] in published}
        before = old.get("warmupDomain", registered)
        if tenant not in seen and was == "verified" and before != registered and "missedSince" not in codes[tenant]:
            # a newer list moved the registered domain; the old place counts until another company proves the name
            place, code = before, _code(store, tenant, before)
            seen = {tenant} if CODE_VALUE % code in _read(dns, name, before)[0] else set()
        if tenant in seen and since == codes[tenant].get("missedSince"):
            since = None  # the warning came from another company's check, for a code that is there again
        found, mail = tenant in seen, _mail(checks)
        proof = {"at": place, "code": code, "seen": seen, "before": _time(now - FAIL_AFTER), "fresh": _new_code}
        reason = ("no_code" if not found else "mail_checks" if mail != "pass"
                  else "verified" if place == registered else "move_code")
        if found and mail == "pass":
            record.update(state="verified", checks=checks, checkedAt=_time(now), warmupDomain=place,
                          warmup=_warmup(store, (tenant, ref), place))
        elif was == "verified" and found and mail == "pending":
            store.settle_domain((tenant, ref), old, None, _row(tenant, user, ref, was, now), proof)
            raise DomainRefused("unavailable", "try_again")
        elif was == "verified" and not _lasted(since, now):
            record = dict(old, failingSince=since or _time(now))
        else:
            record.update(state="pending" if was == "pending" else "failed", checks=checks, checkedAt=_time(now))
    notice = _notice(record)
    news = "failing" if notice == "stops_soon" else record["state"]
    alert = notice == "stops_soon" and since is None or notice == "stopped" and was != "failed"
    done = store.settle_domain((tenant, ref), old, record, _row(tenant, user, ref, news, now, alert), proof)
    if done in ("taken", "taken_wait"):
        raise DomainRefused("EML-019", done)
    if done == "new_code":
        return {"record": old, "reason": "new_code", "notice": _notice(old),
                "publish": _publish(registered, _code(store, tenant, registered))}
    if done != "written":
        raise DomainRefused("unavailable", "try_again")
    return {"record": record, "reason": reason, "notice": notice, "publish": publish}


def _notice(record):
    """The words about sending itself, next to the reason: it has stopped, or it will."""
    return "stopped" if record["state"] == "failed" else "stops_soon" if "failingSince" in record else None


def _lasted(since, now):
    """Whether the failure an earlier check saw is ``FAIL_AFTER`` old by now."""
    return since is not None and now - datetime.strptime(since, TIME).replace(tzinfo=timezone.utc) >= FAIL_AFTER
