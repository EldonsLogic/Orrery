"""DSC-026, ADR-0163: a company's own sender domain (contract section 4, EML-003, EML-019). Synthetic data, no DNS."""

import copy
import json
import re
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from email_connector import registered_domain as R  # noqa: E402
from email_connector import sender_domain as S  # noqa: E402
from email_connector.gate import SendRefused, execute_send  # noqa: E402
from email_connector.sandbox_provider import SandboxProvider  # noqa: E402
from test_send_gate import CONFIG, OTHER, T, base, confirm, make_store  # noqa: E402

NOW = datetime(2026, 12, 16, 9, 0, tzinfo=timezone.utc)
GOOD = {"spf": "pass", "dkim": "pass", "dmarc": {"record": "present", "policy": "none", "aligned": True}}
SCHEMA = json.loads((Path(__file__).parents[3] / "contracts/connector-email.schema.json").read_text(encoding="utf-8"))["$defs"]
NEWS = "news.example.com.sa"


def in_the_contracts_shape(record):
    """Fields, state and name; contracts/tests/test_email_contracts.py holds real records to the whole schema."""
    shape = SCHEMA["senderDomain"]
    return (set(shape["required"]) <= set(record) <= set(shape["properties"])
            and record["state"] in shape["properties"]["state"]["enum"]
            and bool(re.search(SCHEMA["domain"]["pattern"], record["domain"])))


class FakeDns:
    """The port with answers set by the test: TXT values by name, the mail checks by domain."""

    def __init__(self):
        self.txt, self.checks, self.asked, self.answer = {}, {}, [], None

    def read(self, domain, code_name):
        self.asked.append((domain, code_name))
        if isinstance(self.answer, Exception):
            raise self.answer
        if self.answer is not None:
            return self.answer
        return {"txt": list(self.txt.get(code_name, [])), "checks": copy.deepcopy(self.checks.get(domain, GOOD))}


class World:
    def __init__(self):
        self.store, self.dns = make_store(), FakeDns()
        self.store.domains.clear()
        for tenant in (T, OTHER):
            self.store.users[(tenant, "usr_admin")] = {"human": True, "isAdmin": True}

    def name(self, typed=NEWS, tenant=T, user="usr_admin"):
        try:
            return S.name_domain(self.store, tenant, user, typed, NOW)
        except S.DomainRefused as exc:
            assert exc.__cause__ is None and exc.reason in S.LABELS["en"]
            return exc.code, exc.reason

    def check(self, ref=None, tenant=T, user="usr_admin", now=NOW):
        try:
            done = S.check_domain(self.store, self.dns, tenant, user, ref or self.ref(tenant=tenant), now)
        except S.DomainRefused as exc:
            assert exc.__cause__ is None and exc.reason in S.LABELS["en"]
            return exc.code, exc.reason
        assert in_the_contracts_shape(done["record"])
        assert self.store.domains[(tenant, done["record"]["domainId"])] == done["record"]
        return done["record"]["state"], done["reason"]

    def ref(self, typed=NEWS, tenant=T):
        return self.name(typed, tenant)["record"]["domainId"]

    def publish(self, typed=NEWS, tenant=T):
        record = self.name(typed, tenant)["publish"]
        values = self.dns.txt.setdefault(record["name"], [])
        values += [] if record["value"] in values else [record["value"]]

    def verified(self, typed=NEWS, tenant=T):
        self.publish(typed, tenant)
        assert self.check(self.ref(typed, tenant), tenant) == ("verified", "verified")
        return self.store.domains[(tenant, self.ref(typed, tenant))]

    def state(self, typed=NEWS, tenant=T):
        return self.store.domains[(tenant, self.ref(typed, tenant))]["state"]


@pytest.fixture
def w():
    return World()


# What a person types ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("typed", [NEWS, "NEWS.Example.COM.sa", " news.example.com.sa\r\n", "news.example.com.sa."])
def test_one_domain_has_one_record_however_it_is_typed(w, typed):
    first = w.name()
    assert w.name(typed) == first and len(w.store.domains) == 1
    record = first["record"]
    assert in_the_contracts_shape(record)
    assert (record["domain"], record["state"], record["dedicatedSubdomain"]) == (NEWS, "pending", True)
    assert "warmup" not in record and "warmupDomain" not in record
    assert first["publish"]["type"] == "TXT" and first["publish"]["name"] == "_seshna-check.example.com.sa"
    assert re.fullmatch(r"seshna-check=[0-9a-f]{32}", first["publish"]["value"])


FAR = "xn--" + "apple".replace("a", "\u0430").encode("punycode").decode()  # Latin letters and a Cyrillic one
REFUSED = {
    "not_a_domain": [None, 7, b"example.com", "", " ", ".", "..", "example", "localhost", "com", "example..com", ".example.com",
                     "example.com..", "-a.example.com", "a-.example.com", "a_b.example.com", "*.example.com",
                     "news example.com", "example.com\nevil.com", "exa\x00mple.com", "a" * 64 + ".com", "example.com,b.com",
                     "[1.2.3.4]", "%65xample.com", "xn--example-.com", "xn--.com"],
    "too_long": [".".join(["a" * 60] * 5) + ".com", "a" * 100000],
    "whole_address": ["https://example.com", "example.com/news", "hello@example.com", "example.com:25", "::1", "[2001:db8::1]"],
    "ip_address": ["192.168.1.1", "10.0.0.1.", "127.1", "example.1"],
    "other_letters": ["ex\u0430mple.com", "\u0645\u062b\u0627\u0644.com", "example\u3002com", "\uff45xample.com", "e\u200bxample.com",
                      "\u202eexample.com", "\u212aelvin.com", "caf\u00e9.com", "example.com\u00a0"],
    "look_alike": [FAR + ".com", "xn--80ak6aa92e.com", "xn--caf-dma.com", "xn--a.com", "ab--cd.com",
                   "xn--99999999999.com", "news." + FAR + ".com.sa",
                   "xn--" + "\u0627\u0644\u0631\u0627\u062c\u062d\u06cc".encode("punycode").decode() + ".com",  # Persian yeh
                   "xn--" + "\u0645a".encode("punycode").decode() + ".com", "xn--" + "1\u0645".encode("punycode").decode() + ".com",
                   "xn--" + "\u0645\u064e\u062b".encode("punycode").decode() + ".com",  # a vowel mark
                   "zz--" + "\u0645\u062b\u0627\u0644".encode("punycode").decode() + ".com",
                   "xn---" + "\u0645\u062b\u0627\u0644".encode("punycode").decode() + ".com"],  # a second spelling of one name
    "unknown_ending": ["example.test", "example.con", "example.com.saa", "server.local", "example.example"],
    "ending_only": ["com.sa", "co.uk", "COM.SA.", "com.eg", "sa.com", "test.ck", "github.io"],
}


@pytest.mark.parametrize("reason,typed", [(r, t) for r, names in REFUSED.items() for t in names])
def test_a_name_that_is_no_own_domain_is_refused_with_its_reason_and_nothing_is_kept(w, reason, typed):
    assert w.name(typed) == ("invalid_request", reason)
    assert w.store.domains == {} and w.store.domain_codes == {}


def test_arabic_names_are_taken_in_punycode(w):
    name = "xn--" + "\u0645\u062b\u0627\u0644-1".encode("punycode").decode() + ".xn--mgberp4a5d4ar"
    assert w.verified("news." + name)["warmupDomain"] == name


def test_a_name_of_253_characters_is_taken_and_one_more_is_not(w):
    name = ".".join(["a" * 61] * 4) + ".b.com"
    assert len(name) == 253 and w.name(name)["record"]["domain"] == name
    assert w.name("a" + name) == ("invalid_request", "too_long")


# Who may do it ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("user", [{"human": True}, {"human": True, "isAdmin": False}, {"human": True, "isAdmin": "yes"},
                                  {"isAdmin": True}, {"human": False, "isAdmin": True}, None])
def test_only_a_human_administrator_of_the_company_names_or_checks_a_domain(w, user):
    ref = w.ref()
    if user is None:
        w.store.users[(OTHER, "usr_x")] = {"human": True, "isAdmin": True}  # an administrator of another company
    else:
        w.store.users[(T, "usr_x")] = user
    assert w.name("two.example.com.sa", user="usr_x") == ("permission_denied", "not_allowed")
    assert w.check(ref, user="usr_x") == ("permission_denied", "not_allowed")
    assert len(w.store.domains) == 1 and w.dns.asked == []


@pytest.mark.parametrize("tenant,user", [(None, "usr_admin"), ("", "usr_admin"), (T, None), (T, "")])
def test_without_a_known_caller_nothing_happens(w, tenant, user):
    w.store.users[(tenant, user)] = {"human": True, "isAdmin": True}
    assert w.name(tenant=tenant, user=user) == ("permission_denied", "not_allowed")


def test_another_companys_domain_is_not_found(w):
    assert w.check(w.ref(), tenant=OTHER) == ("EML-014", "unknown_domain")


# The proof and the checks -----------------------------------------------------------------------------------------

def test_a_domain_is_verified_only_with_the_companys_own_code_at_the_registered_domain(w):
    assert w.check() == ("pending", "no_code")
    other_code = w.name(tenant=OTHER)["publish"]["value"]
    own = w.name()["publish"]["value"]
    for wrong in ([other_code], [own.upper()], [own + " "], ["x" + own], [own[:-1]]):
        w.dns.txt = {"_seshna-check.example.com.sa": wrong}
        assert w.check() == ("pending", "no_code")
    w.dns.txt = {"_seshna-check." + NEWS: [own]}  # at the subdomain only: the owner of the domain has not agreed
    assert w.check() == ("pending", "no_code")
    w.dns.txt = {"_seshna-check.example.com.sa": ["v=other", own]}
    assert w.check() == ("verified", "verified")
    assert set(w.dns.asked) == {(NEWS, "_seshna-check.example.com.sa")}


@pytest.mark.parametrize("change", [{"spf": "fail"}, {"spf": "pending"}, {"dkim": "fail"}, {"dkim": "pending"},
                                    {"record": "missing"}, {"policy": None}, {"aligned": False}])
def test_every_mail_check_of_the_contract_must_pass(w, change):
    w.publish()
    checks = copy.deepcopy(GOOD)
    for key, value in change.items():
        (checks if key in checks else checks["dmarc"])[key] = value
    w.dns.checks[NEWS] = checks
    assert w.check() == ("pending", "mail_checks")
    assert "warmup" not in w.store.domains[(T, w.ref())]
    w.dns.checks.clear()
    assert w.check() == ("verified", "verified")
    w.dns.checks[NEWS] = checks
    later = NOW + timedelta(days=1)
    assert w.check(now=later) == ("failed", "mail_checks") and w.store.audit[-1]["alert"] is True
    assert w.store.domains[(T, w.ref())]["checkedAt"] == "2026-12-17T09:00:00Z"


def test_a_verified_domain_whose_code_is_gone_fails_and_comes_back_with_its_numbers(w):
    w.verified()["warmup"]["marketingDailyCap"] = 400
    codes, w.dns.txt = w.dns.txt, {}
    assert w.check() == ("failed", "no_code") and w.store.audit[-1]["alert"] is True
    w.dns.txt = codes
    assert w.check() == ("verified", "verified")
    assert w.store.domains[(T, w.ref())]["warmup"]["marketingDailyCap"] == 400


def malformed():
    yield RuntimeError("resolver 10.0.0.1 is down")
    yield from ({}, [], "pass", {"txt": [], "checks": None}, {"txt": None, "checks": GOOD}, {"txt": "seshna-check=", "checks": GOOD},
                {"txt": [1], "checks": GOOD}, {"txt": [], "checks": dict(GOOD, extra=1)}, {"txt": [], "checks": {"spf": "pass"}})
    for key, value in (("spf", "PASS"), ("spf", True), ("dkim", None), ("dmarc", {}), ("dmarc", dict(GOOD["dmarc"], record="yes")),
                       ("dmarc", dict(GOOD["dmarc"], policy="p=none")), ("dmarc", dict(GOOD["dmarc"], aligned=1)),
                       ("dmarc", dict(GOOD["dmarc"], more=1))):
        yield {"txt": [], "checks": dict(GOOD, **{key: value})}


@pytest.mark.parametrize("answer", list(malformed()), ids=repr)
def test_an_answer_that_fails_or_has_another_shape_changes_nothing(w, answer):
    w.verified()
    before = copy.deepcopy((w.store.domains, w.store.audit))
    w.dns.answer = answer
    assert w.check() == ("unavailable", "try_again")
    assert (w.store.domains, w.store.audit) == before


@pytest.mark.parametrize("table", ["users", "domains", "domain_codes", "audit"])
def test_a_store_that_fails_changes_nothing(w, table):
    w.publish()
    ref, before = w.ref(), copy.deepcopy(w.store.domains)
    w.store.fail_tables = {table}
    assert w.check(ref) == ("unavailable", "try_again") and w.store.domains == before
    if table != "audit":
        assert w.name("two.example.com.sa") == ("unavailable", "try_again")


def test_without_the_list_no_domain_is_taken_and_a_verified_one_keeps_sending(w, monkeypatch, tmp_path):
    w.verified()
    monkeypatch.setattr(R, "LIST_PATH", tmp_path / "gone.dat")
    R._rules.cache_clear()
    try:
        assert w.name("two.example.com") == ("unavailable", "try_again") and w.check(w_ref(w)) == ("unavailable", "try_again")
        assert send(w) is None
    finally:
        R._rules.cache_clear()


def w_ref(w):
    return next(ref for tenant, ref in w.store.domains if tenant == T)


# One company for each sender domain (EML-019) ---------------------------------------------------------------------

def test_a_domain_that_one_company_has_is_refused_for_another_only_after_its_own_proof(w):
    w.verified()
    assert w.check(tenant=OTHER) == ("pending", "no_code")  # no hint before the proof that somebody has it
    w.publish(tenant=OTHER)
    before = copy.deepcopy(w.store.domains)
    assert w.check(tenant=OTHER) == ("EML-019", "taken") and w.store.domains == before
    row = w.store.audit[-1]
    assert (row["tenantId"], row["code"], row["alert"]) == (OTHER, "EML-019", True) and T not in json.dumps(row)


def test_two_companies_on_one_registered_domain_need_its_owner_twice_and_count_apart(w):
    first = w.verified("a.example.com.sa")
    ref = w.ref("b.example.com.sa", OTHER)
    assert w.check(ref, OTHER) == ("pending", "no_code")  # the first company's code is no permission for the second
    w.publish("b.example.com.sa", OTHER)
    assert w.check(ref, OTHER) == ("verified", "verified")
    assert w.store.domains[(OTHER, ref)]["warmupDomain"] == first["warmupDomain"] == "example.com.sa"


def test_companies_below_a_shared_ending_never_meet(w):
    w.verified("news.one.com.sa")
    assert w.name("news.two.com.sa", OTHER)["publish"]["name"] == "_seshna-check.two.com.sa"
    assert w.verified("news.two.com.sa", OTHER)["warmupDomain"] == "two.com.sa"


def test_a_domain_that_was_sold_moves_to_the_company_its_owner_names_now(w):
    w.verified()
    old, new = w.name()["publish"]["value"], w.name(tenant=OTHER)["publish"]["value"]
    w.dns.txt["_seshna-check.example.com.sa"] = [new]
    assert w.check(tenant=OTHER) == ("verified", "verified")
    assert w.state() == "failed" and w.state(tenant=OTHER) == "verified"
    moved = [r for r in w.store.audit if r["code"] == "domain_moved"]
    assert [(r["tenantId"], r["domainRef"], r["alert"]) for r in moved] == [(T, w.ref(), True)]
    assert w.check() == ("failed", "no_code")
    w.dns.txt["_seshna-check.example.com.sa"] = [new, old]
    assert w.check() == ("EML-019", "taken")


def test_the_old_company_loses_every_name_under_the_sold_domain_and_nothing_else(w):
    for name in ("a.example.com.sa", "b.example.com.sa", "a.example.com.eg"):
        w.verified(name)
    third = "t_third"
    w.store.users[(third, "usr_admin")] = {"human": True, "isAdmin": True}
    w.verified("c.example.com.sa", third)
    old = w.name()["publish"]["value"]
    w.publish(tenant=OTHER)
    w.dns.txt["_seshna-check.example.com.sa"].remove(old)
    w.dns.checks[NEWS] = dict(GOOD, spf="fail")
    assert w.check(tenant=OTHER) == ("pending", "mail_checks")  # not verified yet: nobody else's record is touched
    assert w.state("a.example.com.sa") == "verified"
    w.dns.checks.clear()
    assert w.check(tenant=OTHER) == ("verified", "verified")
    assert [w.state(n) for n in ("a.example.com.sa", "b.example.com.sa", "a.example.com.eg")] == ["failed", "failed", "verified"]
    assert w.state("c.example.com.sa", third) == "verified"  # its code is still there
    assert [r["tenantId"] for r in w.store.audit if r["code"] == "domain_moved"] == [T, T]


def test_a_holder_from_an_older_copy_of_the_list_still_keeps_its_name(w):
    w.verified()["warmupDomain"] = NEWS  # as an older copy of the list said
    code = w.store.domain_codes.pop((T, "example.com.sa"))
    w.dns.txt.clear()
    w.publish(tenant=OTHER)
    assert w.check(tenant=OTHER) == ("EML-019", "taken")
    w.store.domain_codes[(T, "example.com.sa")] = code  # now it has a code for the new place, and that is not published
    assert w.check(tenant=OTHER) == ("verified", "verified") and w.state() == "failed"


def test_a_holder_whose_code_is_lost_in_our_store_keeps_the_domain(w):
    w.verified()
    w.publish(tenant=OTHER)
    del w.store.domain_codes[(T, "example.com.sa")]
    assert w.check(tenant=OTHER) == ("EML-019", "taken")


def test_a_company_is_not_kept_out_by_its_own_older_record(w):
    w.store.domains[(T, "dom_old")] = dict(w.verified(), domainId="dom_old")
    assert w.check() == ("verified", "verified") and w.store.audit[-1]["code"] == "verified"


def test_of_many_checks_at_once_one_company_gets_the_domain(w):
    tenants = ["t_race_%d" % i for i in range(8)]
    for tenant in tenants:
        w.store.users[(tenant, "usr_admin")] = {"human": True, "isAdmin": True}
        w.publish(tenant=tenant)
    refs, gate, results = {t: w.ref(tenant=t) for t in tenants}, threading.Barrier(len(tenants)), []

    def run(tenant):
        gate.wait()
        results.append(w.check(refs[tenant], tenant))
    threads = [threading.Thread(target=run, args=(t,)) for t in tenants]
    [t.start() for t in threads], [t.join() for t in threads]
    assert sorted(results) == [("EML-019", "taken")] * 7 + [("verified", "verified")]
    assert [r["state"] for r in w.store.domains.values()].count("verified") == 1


# Warm-up and sending ----------------------------------------------------------------------------------------------

def test_a_new_domain_starts_warm_up_and_a_second_subdomain_takes_the_lowest_number(w):
    start = {"state": "warming", "marketingDailyCap": 50}
    first = w.verified("a.example.com.sa")
    assert (first["warmupDomain"], first["warmup"]) == ("example.com.sa", start)
    first["warmup"] = {"state": "complete", "marketingDailyCap": 900}
    assert w.verified("b.example.com.sa")["warmup"] == {"state": "complete", "marketingDailyCap": 900}
    w.store.domains[(T, w.ref("b.example.com.sa"))]["warmup"] = {"state": "warming", "marketingDailyCap": 200}
    assert w.verified("c.example.com.sa")["warmup"] == {"state": "warming", "marketingDailyCap": 200}
    assert w.verified("a.example.com.eg")["warmup"] == start  # another registered domain
    w.publish("d.example.com.sa", OTHER)
    assert w.verified("d.example.com.sa", OTHER)["warmup"] == start  # another company's numbers are never read
    assert S.START_WARMUP == start


def send(w, tenant=T, domain=NEWS):
    ref = next(ref for (owner, ref), r in w.store.domains.items() if owner == tenant and r["domain"] == domain)
    message = dict(base("transactional"), senderDomainRef=ref, fromDomain=domain)
    try:
        execute_send(w.store, SandboxProvider(), confirm(w.store, message), tenant, "usr_sender", CONFIG)
    except SendRefused as exc:
        return exc.code


def test_only_a_verified_domain_sends(w):
    w.name()
    assert send(w) == "EML-003"
    w.verified()
    assert send(w) is None
    w.dns.txt.clear()
    w.check()
    w.store.sends.clear(), w.store.recipient_claims.clear()
    assert send(w) == "EML-003"


# Words ------------------------------------------------------------------------------------------------------------

def test_every_reason_has_words_in_english_and_arabic():
    source = Path(S.__file__).read_text(encoding="utf-8")
    assert set(S.LABELS) == {"en", "ar"} and set(S.LABELS["en"]) == set(S.LABELS["ar"])
    for key in S.LABELS["en"]:
        assert '"%s"' % key in source, "unused words: " + key
        assert re.search("[\u0621-\u064a]", S.LABELS["ar"][key]) and S.LABELS["en"][key].isascii()
    everything = json.dumps(S.LABELS).lower()
    assert "frappe" not in everything and "erpnext" not in everything
