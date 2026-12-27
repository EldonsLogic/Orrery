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
from email_connector.limits import send_limits  # noqa: E402
from email_connector.sandbox_provider import SandboxProvider  # noqa: E402
from test_send_gate import CONFIG, KEY, OTHER, ROTATED, T, base, confirm, make_store  # noqa: E402
from test_webhooks import SES, active, lost_claim_key, lost_event, receive, stopped, unrecorded  # noqa: E402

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
        self.meanwhile = lambda: None  # what happens elsewhere after DNS has answered and before we write

    def read(self, domain, code_name):
        self.asked.append((domain, code_name))
        if isinstance(self.answer, Exception):
            raise self.answer
        if self.answer is not None:
            return self.answer
        answer = {"txt": list(self.txt.get(code_name, [])), "checks": copy.deepcopy(self.checks.get(domain, GOOD))}
        meanwhile, self.meanwhile = self.meanwhile, lambda: None
        meanwhile()
        return answer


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

    def check(self, ref=None, tenant=T, user="usr_admin", now=NOW, job=False):
        ref = ref or self.ref(tenant=tenant)
        try:
            done = (S.repeat_check(self.store, self.dns, tenant, ref, now) if job
                    else S.check_domain(self.store, self.dns, tenant, user, ref, now))
        except S.DomainRefused as exc:
            assert exc.__cause__ is None and exc.reason in S.LABELS["en"]
            return exc.code, exc.reason
        assert in_the_contracts_shape(done["record"])
        assert self.store.domains[(tenant, done["record"]["domainId"])] == done["record"]
        self.last = done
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

    def zone(self, *tenants, typed=NEWS):
        """The registered domain now holds the codes of exactly these companies."""
        self.dns.txt[self.name(typed)["publish"]["name"]] = [self.name(typed, t)["publish"]["value"] for t in tenants]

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
                     "a" * 64 + ".com", "example.com,b.com",
                     "[1.2.3.4]", "%65xample.com", "xn--example-.com", "xn--.com"],
    "too_long": [".".join(["a" * 60] * 5) + ".com", "a" * 100000],
    "whole_address": ["https://example.com", "example.com/news", "hello@example.com", "example.com:25", "::1", "[2001:db8::1]"],
    "ip_address": ["192.168.1.1", "10.0.0.1.", "127.1", "example.1"],
    "hidden_character": ["news example.com", "example.com\nevil.com", "exa\x00mple.com", "\u200fexample.com.sa", "e\u200bxample.com",
                         "\u202eexample.com", "example.com\u00a0", "exam\u00adple.com", "exam\u034fple.com", "\u3164example.com",
                         "example\ufe0f.com", "\ufeffexample.com", "example.com\u2028"],
    "other_letters": ["\u0645\u062b\u0627\u0644.com", "news.\u0645\u062b\u0627\u0644-1.com.sa"],  # these do have an xn-- form we take
    "look_alike": ["ex\u0430mple.com", "example\u3002com", "\uff45xample.com", "\u212aelvin.com", "caf\u00e9.com",
                   "\u0645\u062b\u0627\u0644a.com", "\u0645\u062b\u0627\u0644\u0661.com",
                   FAR + ".com", "xn--80ak6aa92e.com", "xn--caf-dma.com", "xn--a.com", "ab--cd.com",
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


BROKEN = [{"spf": "fail"}, {"dkim": "fail"}, {"record": "missing"}, {"policy": None}, {"aligned": False}]
DAY = timedelta(hours=24)


def broken(change):
    checks = copy.deepcopy(GOOD)
    for key, value in change.items():
        (checks if key in checks else checks["dmarc"])[key] = value
    return checks


@pytest.mark.parametrize("change", BROKEN + [{"spf": "pending"}, {"dkim": "pending"}])
def test_every_mail_check_of_the_contract_must_pass(w, change):
    w.publish()
    w.dns.checks[NEWS] = broken(change)
    assert w.check() == ("pending", "mail_checks") and w.last["notice"] is None
    assert "warmup" not in w.store.domains[(T, w.ref())]
    w.dns.checks.clear()
    assert w.check() == ("verified", "verified") and w.last["notice"] is None


# A verified domain stops only for a failure that lasts --------------------------------------------------------------

@pytest.mark.parametrize("change", [{"spf": "pending"}, {"dkim": "pending"}, {"spf": "pending", "dkim": "pending"}])
def test_an_open_answer_changes_nothing_for_a_verified_domain(w, change):
    w.verified()
    w.dns.checks[NEWS] = broken(change)
    before = copy.deepcopy((w.store.domains, w.store.audit))
    assert w.check() == ("unavailable", "try_again") and (w.store.domains, w.store.audit) == before
    w.dns.checks[NEWS] = broken({"spf": "fail"})
    w.check()
    marked = copy.deepcopy(w.store.domains)
    w.dns.checks[NEWS] = broken(change)
    assert w.check(now=NOW + 2 * DAY) == ("unavailable", "try_again") and w.store.domains == marked


def test_a_missing_code_is_a_failure_also_while_a_mail_check_is_open(w):
    """Else a former owner with one check that never settles would go on sending."""
    w.verified()
    w.dns.txt, w.dns.checks[NEWS] = {}, broken({"spf": "pending"})
    assert w.check() == ("verified", "no_code") and w.check(now=NOW + DAY) == ("failed", "no_code")


@pytest.mark.parametrize("job", [False, True])
@pytest.mark.parametrize("change", BROKEN + ["no_code"])
def test_a_failure_warns_first_and_stops_the_domain_when_it_is_still_there_after_the_waiting_time(w, change, job):
    good = copy.deepcopy(w.verified())
    codes, reason = copy.deepcopy(w.dns.txt), "no_code" if change == "no_code" else "mail_checks"
    if change == "no_code":
        w.dns.txt = {}
    else:
        w.dns.checks[NEWS] = broken(change)
    first = NOW + timedelta(hours=1)
    assert w.check(now=first, job=job) == ("verified", reason) and w.last["notice"] == "stops_soon"
    assert w.last["record"] == dict(good, failingSince="2026-12-16T10:00:00Z")  # the last good check stays on the record
    assert (w.store.audit[-1]["code"], w.store.audit[-1]["alert"]) == ("failing", True) and send(w) is None
    for later in (first, first + DAY - timedelta(seconds=1), NOW - DAY):  # again, too early, and a clock set back
        assert w.check(now=later, job=job) == ("verified", reason)
        assert w.store.audit[-1]["alert"] is False and w.last["record"]["failingSince"] == "2026-12-16T10:00:00Z"
    assert w.check(now=first + DAY, job=job) == ("failed", reason) and w.last["notice"] == "stopped"
    assert (w.store.audit[-1]["code"], w.store.audit[-1]["alert"]) == ("failed", True)
    assert w.last["record"]["checkedAt"] == "2026-12-17T10:00:00Z" and "failingSince" not in w.last["record"]
    assert w.check(now=first + 2 * DAY) == ("failed", reason)
    assert w.last["notice"] == "stopped" and w.store.audit[-1]["alert"] is False
    w.dns.txt, w.dns.checks = codes, {}
    assert w.check(now=first + 2 * DAY) == ("verified", "verified")


def test_a_check_that_passes_again_ends_the_warning(w):
    w.verified()["warmup"]["marketingDailyCap"] = 400
    w.dns.checks[NEWS] = broken({"dkim": "fail"})
    w.check()
    w.dns.checks.clear()
    assert w.check(now=NOW + timedelta(hours=2)) == ("verified", "verified") and "failingSince" not in w.last["record"]
    w.dns.checks[NEWS] = broken({"dkim": "fail"})
    assert w.check(now=NOW + DAY) == ("verified", "mail_checks")  # a new failure waits again
    assert w.last["record"]["warmup"]["marketingDailyCap"] == 400


def test_the_waiting_time_is_one_number_and_the_words_name_it():
    assert S.FAIL_AFTER == DAY
    assert all(str(int(S.FAIL_AFTER.total_seconds() // 3600)) in S.LABELS[language][key]
               for language in S.LABELS for key in ("stops_soon", "taken_wait"))


def test_the_job_looks_again_at_verified_domains_only_and_never_makes_one(w):
    w.publish()
    ref = w.ref()
    assert w.check(ref, job=True) == ("permission_denied", "not_allowed") and w.state() == "pending" and w.dns.asked == []
    w.check()
    assert w.check(ref, job=True) == ("verified", "verified") and w.store.audit[-1]["user"] == S.CHECK_JOB
    assert w.check(ref, tenant=OTHER, job=True) == ("EML-014", "unknown_domain")
    w.store.domains[(T, ref)] = dict(w.store.domains[(T, ref)], state="failed")
    assert w.check(ref, job=True) == ("permission_denied", "not_allowed") and w.state() == "failed"


# The list was renewed -----------------------------------------------------------------------------------------------

@pytest.fixture
def renewed(monkeypatch):
    rules = R._rules()
    return lambda add=(), drop=(): monkeypatch.setattr(R, "_rules", lambda: (rules | set(add)) - set(drop))


@pytest.mark.parametrize("change,reason", [({"add": ["example.com.sa"]}, "ending_only"), ({"drop": ["com.sa", "sa"]}, "unknown_ending")])
def test_a_verified_name_that_a_new_list_refuses_fails_at_its_next_check(w, renewed, change, reason):
    top = "example.com.sa"
    w.verified(top), w.name("two.example.com.eg")
    ref, asked = w.ref(top), len(w.dns.asked)
    renewed(**change)
    assert send(w, domain=top) is None
    assert w.check(ref) == ("failed", reason) and w.last["notice"] == "stopped" and w.last["publish"] is None
    assert (w.store.audit[-1]["code"], w.store.audit[-1]["alert"]) == ("failed", True) and len(w.dns.asked) == asked
    w.store.sends.clear(), w.store.recipient_claims.clear()
    assert send(w, domain=top) == "EML-003"


def test_a_name_never_verified_that_a_new_list_refuses_stays_pending(w, renewed):
    ref = w.ref("example.com.sa")
    renewed(add=["example.com.sa"])
    assert w.check(ref) == ("pending", "ending_only") and w.last["notice"] is None


def test_the_code_at_the_old_place_counts_until_the_company_has_moved_it(w, renewed):
    w.verified()["warmup"]["marketingDailyCap"] = 400
    ref = w.ref()
    renewed(add=["example.com.sa"])  # now news.example.com.sa is the registered domain itself
    assert w.check(ref) == ("verified", "move_code") and w.last["notice"] is None
    assert w.last["record"]["warmupDomain"] == "example.com.sa" and "failingSince" not in w.last["record"]
    record = w.last["publish"]
    assert record["name"] == "_seshna-check." + NEWS and record["value"] not in w.dns.txt["_seshna-check.example.com.sa"]
    w.dns.checks[NEWS] = broken({"spf": "fail"})
    assert w.check(ref) == ("verified", "mail_checks") and w.last["notice"] == "stops_soon"
    w.dns.checks.clear()
    w.dns.txt[record["name"]] = [record["value"]]
    assert w.check(ref) == ("verified", "verified") and w.last["record"]["warmupDomain"] == NEWS
    assert w.last["record"]["warmup"]["marketingDailyCap"] == 400  # its own numbers move with it
    del w.dns.txt[record["name"]]
    assert w.check(ref) == ("verified", "no_code")  # it has moved: the old place counts no more
    w.store.domains[(T, ref)] = dict(w.store.domains[(T, ref)], state="failed", warmupDomain="example.com.sa")
    assert w.check(ref) == ("failed", "no_code")  # nor for a domain that failed


def test_without_a_code_at_either_place_a_moved_domain_fails_like_any_other(w, renewed):
    w.verified()
    ref = w.ref()
    renewed(add=["example.com.sa"])
    w.dns.txt.clear()
    assert w.check(ref) == ("verified", "no_code") and w.check(ref, now=NOW + DAY) == ("failed", "no_code")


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
    assert w.name("two.example.com.sa") == ("unavailable", "try_again") and w.store.domains == before  # "nothing was changed"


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
    before = copy.deepcopy((w.store.domains, w.store.domain_codes))
    for later in (NOW, NOW + DAY, NOW + 2 * DAY):  # the holder's record is in the zone: nothing starts and nothing moves
        assert w.check(tenant=OTHER, now=later) == ("EML-019", "taken")
        assert (w.store.domains, w.store.domain_codes) == before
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


def test_a_domain_that_was_sold_moves_at_once_to_the_company_its_owner_names_now(w):
    w.verified()
    old = w.name()["publish"]["value"]
    w.zone(OTHER)
    assert w.check(tenant=OTHER) == ("verified", "verified")
    assert w.state() == "failed" and w.state(tenant=OTHER) == "verified"
    [moved] = [r for r in w.store.audit if r["code"] == "domain_moved"]
    assert (moved["tenantId"], moved["domainRef"], moved["alert"], moved["user"]) == (T, w.ref(), True, None)
    assert OTHER not in json.dumps(moved) and "usr_" not in json.dumps(moved)
    assert w.name()["publish"]["value"] != old  # the old code proves nothing any more
    assert w.check() == ("failed", "no_code") and w.last["notice"] == "stopped"
    w.zone(OTHER, T)
    assert w.check() == ("EML-019", "taken")
    w.zone(T)
    assert w.check() == ("verified", "verified") and w.state(tenant=OTHER) == "failed"  # bought back


@pytest.mark.parametrize("ever_verified", [True, False])
def test_an_old_zone_never_gives_a_sold_domain_back(w, ever_verified):
    """Also not to a company that had its code in the old zone and never checked before the sale."""
    w.publish()
    if ever_verified:
        w.check()
    old_zone = copy.deepcopy(w.dns.txt)

    def sale():
        w.zone(OTHER)
        assert w.check(tenant=OTHER) == ("verified", "verified")
    w.dns.meanwhile = sale
    ref, state = w.ref(), "failed" if ever_verified else "pending"
    late = w.check(ref)  # DNS answered before the sale, we write after it
    assert late == (("unavailable", "try_again") if ever_verified else ("pending", "new_code"))
    assert (w.state(), w.state(tenant=OTHER)) == (state, "verified")
    for _ in range(2):  # a server that still has the old zone
        w.dns.txt = copy.deepcopy(old_zone)
        assert w.check(ref) == (state, "no_code") and w.last["notice"] == ("stopped" if ever_verified else None)
        assert (w.state(), w.state(tenant=OTHER)) == (state, "verified")
    assert w.last["publish"]["value"] not in old_zone["_seshna-check.example.com.sa"]
    w.zone(T)
    assert w.check(ref) == ("verified", "verified") and w.state(tenant=OTHER) == "failed"


def test_a_warning_ends_with_the_loss_of_the_domain(w):
    w.verified()
    w.dns.txt.clear()
    w.check()
    w.zone(OTHER)
    assert w.check(tenant=OTHER) == ("verified", "verified")
    assert w.state() == "failed" and "failingSince" not in w.store.domains[(T, w.ref())]


def test_a_proof_makes_only_the_codes_of_others_at_that_domain_old(w):
    for tenant in (T, OTHER):
        w.name(tenant=tenant), w.name("news.example.com.eg", tenant)
    w.verified()
    assert [key for key, row in w.store.domain_codes.items() if row.get("old")] == [(OTHER, "example.com.sa")]


def test_an_old_code_pushes_nobody_out_and_is_replaced_once(w):
    w.publish()
    w.zone(OTHER)
    w.check(tenant=OTHER)
    first = w.name()["publish"]["value"]
    w.zone(T)
    before = copy.deepcopy(w.store.domains)
    assert w.check() == ("pending", "new_code") and w.store.domains == before and w.last["publish"]["value"] != first
    assert (w.store.audit[-1]["code"], w.store.audit[-1]["alert"]) == ("new_code", True)
    again = w.last["publish"]
    assert w.check() == ("pending", "no_code") and w.last["publish"] == again


def test_two_real_threads_the_older_answer_never_wins(w):
    w.verified()
    refs = {T: w.ref(), OTHER: w.ref(tenant=OTHER)}
    answered, sold, results = threading.Event(), threading.Event(), {}

    def slow():
        answered.set()
        assert sold.wait(10)
    w.dns.meanwhile = slow

    def old_company():
        results[T] = w.check(refs[T])

    def new_owner():
        assert answered.wait(10)
        w.zone(OTHER)
        results[OTHER] = w.check(refs[OTHER], OTHER)
        sold.set()
    threads = [threading.Thread(target=run) for run in (old_company, new_owner)]
    [t.start() for t in threads], [t.join(20) for t in threads]
    assert results == {T: ("unavailable", "try_again"), OTHER: ("verified", "verified")}
    assert (w.state(), w.state(tenant=OTHER)) == ("failed", "verified")


@pytest.mark.parametrize("table", ["domains", "domain_codes"])
def test_a_record_or_code_that_changed_meanwhile_is_not_written_over(w, table):
    w.verified()
    ref = w.ref()
    key = (T, ref) if table == "domains" else (T, "example.com.sa")

    def change():
        rows = getattr(w.store, table)
        rows[key] = dict(rows[key], **({"warmup": {"state": "warming", "marketingDailyCap": 100}} if table == "domains" else {"code": "0" * 32}))
        w.now = copy.deepcopy((w.store.domains, w.store.domain_codes, w.store.audit))
    w.dns.meanwhile = change
    assert w.check(ref) == ("unavailable", "try_again")
    assert (w.store.domains, w.store.domain_codes, w.store.audit) == w.now


def test_a_verified_company_that_checks_again_touches_nobody_else(w):
    w.verified("a.example.com.sa")
    w.verified("b.example.com.sa", OTHER)
    w.zone(T)  # the record of the other company is missing: a mistake, or a server that is behind
    before = copy.deepcopy(w.store.domains[(OTHER, w.ref("b.example.com.sa", OTHER))])
    for job in (False, True):
        assert w.check(w.ref("a.example.com.sa"), job=job) == ("verified", "verified")
    assert w.store.domains[(OTHER, before["domainId"])] == before


def test_the_old_company_loses_every_name_under_the_sold_domain_and_nothing_else(w):
    for name in ("a.example.com.sa", "b.example.com.sa", "a.example.com.eg"):
        w.verified(name)
    third = "t_third"
    w.store.users[(third, "usr_admin")] = {"human": True, "isAdmin": True}
    w.verified("c.example.com.sa", third)
    w.zone(third, OTHER)
    w.dns.checks[NEWS] = dict(GOOD, spf="fail")
    assert w.check(tenant=OTHER) == ("pending", "mail_checks")  # not verified yet: nobody else's record is touched
    assert w.state("a.example.com.sa") == "verified"
    w.dns.checks.clear()
    assert w.check(tenant=OTHER) == ("verified", "verified")
    assert [w.state(n) for n in ("a.example.com.sa", "b.example.com.sa", "a.example.com.eg")] == ["failed", "failed", "verified"]
    assert w.state("c.example.com.sa", third) == "verified"  # its code is still there
    assert [r["tenantId"] for r in w.store.audit if r["code"] == "domain_moved"] == [T, T]


def alerts(w, tenant=T):
    return [(r["code"], r["domainRef"]) for r in w.store.audit if r["tenantId"] == tenant and r["alert"]]


@pytest.fixture
def neighbour(w):
    """T has the name TOP and one below it, OTHER has another name below; then the owner takes T's record away."""
    w.verified(TOP), w.verified("shop.example.com.sa"), w.verified(NEWS, OTHER)
    w.refs = {T: w.ref(TOP), OTHER: w.ref(TOP, OTHER), "shop": w.ref("shop.example.com.sa")}
    w.zone(OTHER, typed=TOP)
    return w


TOP = "example.com.sa"


def test_a_company_with_a_name_there_gets_the_name_of_one_whose_record_stays_away(neighbour):
    w = neighbour
    ref, pending = w.refs[OTHER], w.state(TOP, OTHER)
    old_zone = {k: [w.name(TOP)["publish"]["value"]] for k in w.dns.txt}
    first = NOW + timedelta(hours=1)
    for later in (first, first + timedelta(hours=1), first + DAY - timedelta(seconds=1), NOW - DAY):
        assert w.check(ref, OTHER, now=later) == ("EML-019", "taken_wait") and w.state(TOP, OTHER) == pending == "pending"
        for typed in (TOP, "shop.example.com.sa"):  # both lost their proof, so both are warned
            assert w.store.domains[(T, w.ref(typed))]["failingSince"] == "2026-12-16T10:00:00Z" and w.state(typed) == "verified"
        assert sorted(alerts(w)) == sorted([("failing", w.refs[T]), ("failing", w.refs["shop"])])  # once
        assert (w.store.audit[-1]["tenantId"], w.store.audit[-1]["code"], w.store.audit[-1]["alert"]) == (OTHER, "EML-019", True)
    assert send(w, domain=TOP) is None
    told = [r for r in w.store.audit if r["tenantId"] == T and r["alert"]]
    assert all(r["user"] is None and r["at"] == "2026-12-16T10:00:00Z" for r in told) and OTHER not in json.dumps(told)
    assert w.check(ref, OTHER, now=first + DAY) == ("verified", "verified")
    assert [w.state(TOP), w.state("shop.example.com.sa"), w.state(NEWS, OTHER)] == ["failed", "failed", "verified"]
    assert "failingSince" not in w.store.domains[(T, w.refs[T])]
    assert sorted(alerts(w)[2:]) == sorted([("domain_moved", w.refs[T]), ("domain_moved", w.refs["shop"])])
    w.dns.txt = old_zone  # a server that is behind cannot give it back
    assert w.check(w.refs[T], now=first + DAY) == ("failed", "no_code") and w.state(TOP, OTHER) == "verified"


@pytest.mark.parametrize("who", ["holder", "job", "new company", "its other name"])
def test_a_record_that_was_only_away_for_one_answer_ends_the_warning_and_the_wait(neighbour, who):
    w = neighbour
    assert w.check(w.refs[OTHER], OTHER) == ("EML-019", "taken_wait") and "failingSince" in w.store.domains[(T, w.refs[T])]
    w.zone(T, OTHER, typed=TOP)
    look = {"holder": (w.refs[T],), "job": (w.refs[T], T, None, NOW, True), "new company": (w.refs[OTHER], OTHER),
            "its other name": (w.ref(NEWS, OTHER), OTHER)}[who]
    assert w.check(*look) in (("verified", "verified"), ("EML-019", "taken"))
    for ref in (w.refs[T], w.refs["shop"]):
        assert "failingSince" not in w.store.domains[(T, ref)]
    assert ("found_again", False, T) in {(r["code"], r["alert"], r["tenantId"]) for r in w.store.audit}
    w.zone(OTHER, typed=TOP)
    assert w.check(w.refs[OTHER], OTHER, now=NOW + 2 * DAY) == ("EML-019", "taken_wait")  # it waits from the start
    assert w.state(TOP) == "verified"


@pytest.mark.parametrize("job", [False, True])
@pytest.mark.parametrize("change", [{"dkim": "fail"}, {"spf": "fail"}, {"record": "missing"}])
def test_a_warning_from_another_companys_check_does_not_turn_one_failure_into_a_stop(neighbour, change, job):
    w = neighbour
    assert w.check(w.refs[OTHER], OTHER) == ("EML-019", "taken_wait") and w.store.domains[(T, w.refs[T])]["failingSince"]
    w.zone(T, OTHER, typed=TOP)  # the record is back, and nobody looks for 30 hours
    w.dns.checks[TOP] = broken(change)
    first = NOW + timedelta(hours=30)
    assert w.check(w.refs[T], now=first, job=job) == ("verified", "mail_checks") and w.last["notice"] == "stops_soon"
    assert w.last["record"]["failingSince"] == S._time(first)  # a failure of its own, seen for the first time
    assert (w.store.audit[-1]["code"], w.store.audit[-1]["alert"]) == ("failing", True) and send(w, domain=TOP) is None
    assert "failingSince" not in w.store.domains[(T, w.refs["shop"])]
    assert w.check(w.refs[T], now=first + DAY, job=job) == ("failed", "mail_checks")  # this one lasted


def test_an_answer_whose_mail_checks_are_still_open_ends_the_wait_too(neighbour):
    w = neighbour
    assert w.check(w.refs[OTHER], OTHER) == ("EML-019", "taken_wait")
    w.zone(T, OTHER, typed=TOP)
    w.dns.checks[TOP] = broken({"dkim": "pending"})
    assert w.check(w.refs[T]) == ("unavailable", "try_again")
    assert not any("failingSince" in w.store.domains[(T, w.refs[k])] for k in (T, "shop"))
    w.dns.checks.clear()
    w.zone(OTHER, typed=TOP)
    assert w.check(w.refs[OTHER], OTHER, now=NOW + 2 * DAY) == ("EML-019", "taken_wait") and w.state(TOP) == "verified"


def test_a_company_that_checks_again_and_again_gets_no_name_from_two_short_gaps(neighbour):
    w = neighbour
    for hour in range(72):
        w.zone(*((OTHER,) if hour in (0, 30, 60) else (T, OTHER)), typed=TOP)
        assert w.check(w.refs[OTHER], OTHER, now=NOW + timedelta(hours=hour))[0] == "EML-019" and w.state(TOP) == "verified"


def test_a_failure_of_another_kind_does_not_shorten_the_wait(neighbour):
    w = neighbour
    w.zone(T, OTHER, typed=TOP)
    w.dns.checks[TOP] = broken({"spf": "fail"})
    assert w.check(w.refs[T], now=NOW - 3 * DAY) == ("verified", "mail_checks")
    w.dns.checks.clear()
    w.zone(OTHER, typed=TOP)
    assert w.check(w.refs[OTHER], OTHER) == ("EML-019", "taken_wait")  # the first answer without the record
    assert w.state(TOP) == "verified" and w.store.domains[(T, w.refs[T])]["failingSince"] == "2026-12-13T09:00:00Z"
    w.zone(T, OTHER, typed=TOP)
    assert w.check(w.refs[OTHER], OTHER) == ("EML-019", "taken")
    assert "failingSince" in w.store.domains[(T, w.refs[T])]  # the holder's own check found it, another one does not end it


def test_the_end_of_a_wait_leaves_the_warnings_of_other_companies(neighbour):
    w = neighbour
    w.store.users[("t_third", "usr_admin")] = {"human": True, "isAdmin": True}
    w.verified("a.example.com.eg", "t_third")
    w.dns.checks["a.example.com.eg"] = broken({"spf": "fail"})
    ref = w.ref("a.example.com.eg", "t_third")
    assert w.check(ref, "t_third") == ("verified", "mail_checks")  # in the same second
    w.check(w.refs[OTHER], OTHER)
    w.zone(T, OTHER, typed=TOP)
    w.check(w.refs[OTHER], OTHER)
    assert "failingSince" in w.store.domains[("t_third", ref)] and "failingSince" not in w.store.domains[(T, w.refs[T])]


def test_a_name_taken_after_the_wait_keeps_the_code_that_other_names_rest_on(w):
    w.verified(NEWS, OTHER)
    w.verified(TOP)  # after that proof, so OTHER's code counts as old
    code = w.name(TOP, OTHER)["publish"]["value"]
    w.zone(OTHER, typed=TOP)
    ref = w.ref(TOP, OTHER)
    assert w.check(ref, OTHER) == ("EML-019", "taken_wait")
    assert w.check(ref, OTHER, now=NOW + DAY) == ("verified", "verified") and w.last["publish"]["value"] == code


def test_a_check_of_the_holder_does_not_make_the_code_of_a_buyer_old(w):
    w.verified()
    ref = w.ref(tenant=OTHER)
    w.check(), w.check(job=True)
    w.zone(OTHER)
    assert w.check(ref, OTHER) == ("verified", "verified") and w.state() == "failed"


def test_a_company_that_does_not_pass_every_check_warns_nobody(neighbour):
    w = neighbour
    w.dns.checks[TOP] = broken({"dkim": "fail"})
    before = copy.deepcopy(w.store.domains)
    assert w.check(w.refs[OTHER], OTHER) == ("pending", "mail_checks")
    assert w.store.domains[(T, w.refs[T])] == before[(T, w.refs[T])] and alerts(w) == []


def test_a_code_from_before_the_last_proof_of_a_name_pushes_nobody_out(w):
    """The zone once held only the second company's code; a server that still has it must not count later."""
    w.verified(NEWS)
    w.publish(TOP, OTHER)
    alone = {k: [w.name(TOP, OTHER)["publish"]["value"]] for k in w.dns.txt}
    ref = w.ref(TOP, OTHER)
    assert w.check(ref, OTHER) == ("verified", "verified")
    w.zone(T, typed=TOP)
    w.check(ref, OTHER), w.check(ref, OTHER, now=NOW + DAY)
    assert w.state(TOP, OTHER) == "failed" and w.verified(TOP)["state"] == "verified"
    w.dns.txt = alone
    assert w.check(ref, OTHER) == ("failed", "new_code") and w.state(TOP) == "verified"


def test_companies_of_one_group_set_up_side_by_side_keep_their_codes(w):
    second = w.name("b.example.com.sa", OTHER)["publish"]["value"]  # named before the first company is verified
    w.verified("a.example.com.sa")
    assert w.name("b.example.com.sa", OTHER)["publish"]["value"] == second
    w.verified("b.example.com.sa", OTHER)
    assert w.state("a.example.com.sa") == "verified"


@pytest.mark.parametrize("asked_before", [True, False])
def test_the_code_at_the_old_place_ends_when_another_company_proves_the_name_at_the_new_one(w, renewed, asked_before):
    w.verified()
    ref = w.ref()
    renewed(add=["example.com.sa"])
    if asked_before:
        assert w.check(ref) == ("verified", "move_code")
    other = w.ref(tenant=OTHER)
    w.publish(tenant=OTHER)
    assert w.check(other, OTHER) == ("EML-019", "taken_wait") and w.state() == "verified"
    assert w.check(ref, now=NOW + timedelta(hours=1)) == ("verified", "no_code") and w.last["notice"] == "stops_soon"
    record = w.last["publish"]
    assert record["name"] == "_seshna-check." + NEWS and record["value"] not in w.dns.txt[record["name"]]
    assert w.last["record"]["failingSince"] == "2026-12-16T09:00:00Z"
    assert w.check(other, OTHER, now=NOW + DAY) == ("verified", "verified") and w.state() == "failed"
    assert w.check(ref, now=NOW + DAY) == ("failed", "no_code")


def test_a_holder_that_moves_its_code_in_time_keeps_the_name(w, renewed):
    w.verified()
    ref = w.ref()
    renewed(add=["example.com.sa"])
    w.publish(tenant=OTHER)
    assert w.check(tenant=OTHER) == ("EML-019", "taken_wait")
    w.publish()
    assert w.check(ref) == ("verified", "verified") and "failingSince" not in w.last["record"]
    assert w.check(tenant=OTHER, now=NOW + 2 * DAY) == ("EML-019", "taken") and w.state() == "verified"


def test_a_holder_that_moved_its_code_is_not_pushed_out_by_an_older_one(w, renewed):
    w.verified()
    renewed(add=["example.com.sa"])
    w.name(tenant=OTHER)
    w.zone(T)
    assert w.check() == ("verified", "verified") and w.last["record"]["warmupDomain"] == NEWS
    w.zone(OTHER)
    assert w.check(tenant=OTHER) == ("pending", "new_code") and w.state() == "verified"


def test_a_holder_whose_code_is_lost_in_our_store_keeps_the_domain(w):
    w.verified()
    w.publish(tenant=OTHER)
    w.zone(OTHER)
    del w.store.domain_codes[(T, "example.com.sa")]
    before = copy.deepcopy(w.store.domains)
    for later in (NOW, NOW + DAY):
        assert w.check(tenant=OTHER, now=later) == ("EML-019", "taken") and w.store.domains == before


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
    assert results.count(("verified", "verified")) == 1 and len(results) == 8
    assert set(results) <= {("verified", "verified"), ("EML-019", "taken"), ("unavailable", "try_again")}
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


def send(w, tenant=T, domain=NEWS, **more):
    ref = next(ref for (owner, ref), r in w.store.domains.items() if owner == tenant and r["domain"] == domain)
    message = dict(base("transactional", tenant=tenant), senderDomainRef=ref, fromDomain=domain, **more)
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
    w.check(), w.check(now=NOW + DAY)
    w.store.sends.clear(), w.store.recipient_claims.clear()
    assert send(w) == "EML-003"


KEYS = ("01JF000000000000000000%04d" % n for n in range(100, 9999))


def from_domain(w, message, domain):
    """The message sent from ``domain``, found in the store: a newer list may refuse to take the name again."""
    ref = next(ref for (owner, ref), r in w.store.domains.items() if (owner, r["domain"]) == (message["tenantId"], domain))
    return dict(message, senderDomainRef=ref, fromDomain=domain)


def campaign(w, provider, typed=NEWS, later=timedelta(0)):
    """(refusal code or None, mails that went out) of a campaign to the synthetic segment, which has three people."""
    message = dict(from_domain(w, base(mode="campaign_batch"), typed), idempotencyKey=next(KEYS))
    before, code = len(provider.outbox), None
    w.store._clock_offset = None
    try:
        execute_send(w.store, provider, confirm(w.store, message), T, "usr_sender",
                     dict(CONFIG, clock=lambda: CONFIG["clock"]() + later))
    except SendRefused as exc:
        code = exc.code
    return code, len(provider.outbox) - before


def test_a_campaign_stops_when_its_domain_is_lost_while_it_runs(w):
    w.verified()

    class SoldMeanwhile(SandboxProvider):
        def send(self, message):
            if not self.outbox:
                w.zone(OTHER)
                assert w.check(w.ref(tenant=OTHER), OTHER) == ("verified", "verified") and w.state() == "failed"
            return super().send(message)
    assert campaign(w, SoldMeanwhile()) == ("EML-003", 1)


def cap(w, typed, number):
    w.store.domains[(T, w.ref(typed))]["warmup"]["marketingDailyCap"] = number


@pytest.mark.parametrize("change,old,new,sibling", [
    ({"add": ["example.com.sa"]}, "example.com.sa", NEWS, "shop.example.com.sa"),
    ({"drop": ["sa.com"]}, "one.sa.com", "sa.com", "two.sa.com")], ids=["down", "up"])
def test_a_newer_list_that_moves_the_registered_domain_gives_no_second_allowance(w, renewed, change, old, new, sibling):
    name = NEWS if old == TOP else old
    assert w.verified(name)["warmupDomain"] == old
    cap(w, name, 4)
    provider = SandboxProvider()
    assert campaign(w, provider, name) == (None, 3)
    renewed(**change)
    w.publish(name)
    assert w.check(w.ref(name)) == ("verified", "verified") and w.last["record"]["warmupDomain"] == new
    w.verified(sibling)  # a name that joins after the move has no count of its own yet
    wait = timedelta(hours=22)  # the clock of the send is an hour ahead of the check
    assert [campaign(w, provider, n, later) for n in (name, sibling) for later in (timedelta(0), wait)] == [("EML-007", 0)] * 4
    assert send(w, domain=name) is None and send(w, domain=sibling, idempotencyKey=next(KEYS)) is None  # invoices go on
    assert campaign(w, provider, name, timedelta(hours=23)) == ("EML-007", 0)  # a day after the check, to the second
    assert campaign(w, provider, name, DAY) == (None, 3)


@pytest.mark.parametrize("change,old,sibling", [
    ({"add": ["example.com.sa"]}, NEWS, "shop.example.com.sa"), ({"drop": ["sa.com"]}, "one.sa.com", "two.sa.com")], ids=["down", "up"])
def test_a_name_that_joins_before_the_old_one_is_checked_again_shares_its_allowance(w, renewed, change, old, sibling):
    before = w.verified(old)["warmupDomain"]
    cap(w, old, 4)
    provider = SandboxProvider()
    assert campaign(w, provider, old) == (None, 3)
    renewed(**change)
    after = w.verified(sibling)["warmupDomain"]
    assert after != before
    for name in (old, sibling):  # each mail counts at both places
        limits = send_limits(w.store, from_domain(w, base(mode="campaign_batch"), name), CONFIG["clock"]())
        assert {scope: n for scope, _, n in limits if scope[0] == "warmup_domain"} == {("warmup_domain", T, p): 4 for p in (before, after)}
    assert campaign(w, provider, sibling) == ("EML-007", 1) and campaign(w, provider, old) == ("EML-007", 0)
    assert send(w, domain=old) is None and send(w, domain=sibling, idempotencyKey=next(KEYS)) is None  # invoices go on
    assert campaign(w, provider, sibling, DAY) == (None, 3) and campaign(w, provider, old, DAY) == ("EML-007", 1)


@pytest.mark.parametrize("other", ["b.example.com.sa", TOP])
def test_two_names_of_which_only_one_was_checked_again_share_no_second_allowance(w, renewed, other):
    w.verified("a.example.com.sa"), w.verified(other)
    cap(w, "a.example.com.sa", 4), cap(w, other, 4)
    provider = SandboxProvider()
    assert campaign(w, provider, "a.example.com.sa") == (None, 3)
    renewed(add=["example.com.sa"])
    w.publish("a.example.com.sa")
    assert w.check(w.ref("a.example.com.sa")) == ("verified", "verified")
    assert [campaign(w, provider, n) for n in ("a.example.com.sa", other)] == [("EML-007", 0)] * 2


def test_a_move_holds_back_no_other_name_and_no_other_company(w, renewed):
    w.verified(), w.verified("a.example.com.eg"), w.verified("shop.example.com.sa", OTHER)
    renewed(add=["example.com.sa"])
    w.publish()
    assert w.check() == ("verified", "verified")
    provider = SandboxProvider()
    assert campaign(w, provider, "a.example.com.eg") == (None, 3) and campaign(w, provider) == ("EML-007", 0)
    others = from_domain(w, base(mode="campaign_batch", tenant=OTHER), "shop.example.com.sa")
    assert send_limits(w.store, others, CONFIG["clock"]())[-1] == (("warmup_domain", OTHER, TOP), 86400, 50)


def test_a_registered_domain_that_only_ends_in_the_same_letters_has_its_own_count(w):
    w.verified("a.example.com.eg"), w.verified("a.myexample.com.eg")
    for name in ("example.com.eg", "myexample.com.eg"):
        limits = send_limits(w.store, from_domain(w, base(mode="campaign_batch"), "a." + name), CONFIG["clock"]())
        assert [scope for scope, _, _ in limits if scope[0] == "warmup_domain"] == [("warmup_domain", T, name)]


def test_a_move_that_cannot_be_noted_or_read_gives_no_allowance(w, renewed):
    w.verified()
    renewed(add=["example.com.sa"])
    w.publish()
    w.store.fail_tables = {"warmup_moves"}
    assert w.check() == ("unavailable", "try_again") and w.store.domains[(T, w.ref())]["warmupDomain"] == "example.com.sa"
    assert campaign(w, SandboxProvider()) == ("unavailable", 0) and send(w) is None


# While an event waits for a key, or no key is held (contract section 5) ---------------------------------------------

def world_of(store):
    """A World on a store in which a send of the synthetic company was not recorded."""
    w = World()
    w.store = store
    for tenant in (T, OTHER):
        store.users[(tenant, "usr_admin")] = {"human": True, "isAdmin": True}
    return w


def sold(w):
    w.zone(OTHER)
    assert w.check(w.ref(tenant=OTHER), OTHER) == ("verified", "verified") and w.state() == "failed"


@pytest.mark.parametrize("change", ["proved", "sold", "failed"])
def test_a_waiting_event_holds_and_is_applied_whatever_happens_to_the_domain(change):
    w = world_of(lost_claim_key(SES))
    if change != "proved":
        w.verified()
    assert receive(w.store, lost_event(SES, "complained")) == 503
    waits = dict(w.store.events_waiting_for_key)
    if change == "proved":
        w.verified()
    elif change == "sold":
        sold(w)
    else:
        w.dns.txt.clear()
        w.check(), w.check(now=NOW + DAY)
        assert w.state() == "failed"
    assert w.store.events_waiting_for_key == waits and stopped(w.store) == "EML-005"
    assert stopped(w.store, tenant=OTHER) is None  # the opt-out is the first company's; the new owner has its own list
    w.store.hash_keys[T] = {"key_v1": KEY, "key_v2": ROTATED}
    assert receive(w.store, lost_event(SES, "complained")) == 200
    assert w.store.events_waiting_for_key == {} and stopped(w.store) == "EML-005"
    assert [(e["tenantId"], e["contactRef"]) for e in active(w.store, "complaint")] == [(T, "ct_a")]


def test_a_domain_can_be_proved_and_lost_without_a_key_and_opens_no_way_around_the_stop():
    w = world_of(unrecorded(SES, claimed=NOW + timedelta(minutes=30)))
    w.store.documents.update({(t, "SINV-ct_b"): {"noticeType": "invoice", "party": "ct_b"} for t in (T, OTHER)})
    keys = iter("01JF00000000000000000000%02d" % n for n in range(20, 30))

    def to_ct_b(tenant=T, domain=NEWS):
        w.store._clock_offset = None  # the send that was not recorded ran on another clock of the tests
        return send(w, tenant, domain, contactRef="ct_b", idempotencyKey=next(keys),
                    documentRef={"noticeType": "invoice", "id": "SINV-ct_b"})
    w.store.hash_keys[T] = {}
    assert receive(w.store, lost_event(SES, "complained")) == 503
    w.verified()
    assert to_ct_b() == "unavailable"
    w.store.hash_keys[T] = {"key_v1": KEY}  # the key is back, the event is not: still nobody of this company
    w.verified("two.example.com.eg")
    assert [to_ct_b(), to_ct_b(domain="two.example.com.eg")] == ["unavailable"] * 2
    sold(w)
    assert to_ct_b(OTHER) is None and len(w.store.events_waiting_for_key) == 1  # it does not stop the new owner
    assert receive(w.store, lost_event(SES, "complained")) == 200 and stopped(w.store) == "EML-005"
    assert (to_ct_b(), to_ct_b(domain="two.example.com.eg")) == ("EML-003", None)


# Audit ------------------------------------------------------------------------------------------------------------

def test_every_audit_row_says_who_and_when_also_for_a_new_name(w):
    ref = w.ref()
    assert w.store.audit == [{"event": "email.sender_domain", "tenantId": T, "domainRef": ref, "code": "named", "alert": False,
                              "user": "usr_admin", "at": "2026-12-16T09:00:00Z"}]
    w.name()
    assert len(w.store.audit) == 1  # nothing new was kept
    w.publish()
    w.check(now=NOW + DAY)
    assert (w.store.audit[-1]["code"], w.store.audit[-1]["user"], w.store.audit[-1]["at"]) == ("verified", "usr_admin", "2026-12-17T09:00:00Z")
    w.publish(tenant=OTHER)
    w.check(tenant=OTHER)
    assert (w.store.audit[-1]["code"], w.store.audit[-1]["user"], w.store.audit[-1]["at"]) == ("EML-019", "usr_admin", "2026-12-16T09:00:00Z")


# Words ------------------------------------------------------------------------------------------------------------

def test_every_reason_has_words_in_english_and_arabic():
    source = Path(S.__file__).read_text(encoding="utf-8")
    assert set(S.LABELS) == {"en", "ar"} and set(S.LABELS["en"]) == set(S.LABELS["ar"])
    for key in S.LABELS["en"]:
        assert '"%s"' % key in source, "unused words: " + key
        assert re.search("[\u0621-\u064a]", S.LABELS["ar"][key]) and S.LABELS["en"][key].isascii()
    everything = json.dumps(S.LABELS).lower()
    assert "frappe" not in everything and "erpnext" not in everything


def test_latin_pieces_in_arabic_words_are_isolated_from_the_text_around_them():
    """Without U+2066 and U+2069 a reader sees ".--xn" and "//:https" in a right-to-left line."""
    for key, text in S.LABELS["ar"].items():
        outside = re.sub("\u2066[^\u2066\u2069]+\u2069", "", text)
        assert not re.search("[A-Za-z@/_\u2066\u2069]|--", outside), key
    raw = (Path(S.__file__).parent / "sender_domain_labels.json").read_text(encoding="utf-8")
    assert "\u2066" not in raw and "\\u2066" in raw  # written as escapes, so a reviewer sees them


def test_a_domain_that_stopped_and_one_that_is_about_to_say_so():
    for language, words in (("en", ("stop", "invoices")), ("ar", ("\u062a\u0648\u0642\u0641", "\u0627\u0644\u0641\u0648\u0627\u062a\u064a\u0631"))):
        for key in ("stopped", "stops_soon"):
            assert all(word in S.LABELS[language][key] for word in words), (language, key)
