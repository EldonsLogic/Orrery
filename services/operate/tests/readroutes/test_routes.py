"""OPR-046: report and department read routes (ADR-0126, contracts/report-routes.md). Tests written first."""
import hashlib
import hmac
import json
import logging
import math
import re
import threading
import time

import pytest

from evstream import EventError
from metrics import MetricService, default_registry
from metrics.registry import MetricDef, invoice_count
from readroutes import SlotPool
from rr_support import AR_REPORT, HOST, OTHER_HOST, REPORT, SECRET, FailingStore, audit_events, call, inv

RUN = "/v1/reports/run"


def run_body(**over):
    b = {"report_id": "monthly_sales", "period": "2026-11", "as_of": "2026-11-21"}
    b.update(over)
    return json.dumps(b).encode()


def body(res):
    return json.loads(res.body) if res.body else None


def hdr(res):
    return {k.lower(): v for k, v in res.headers}


# ---- (a) switch, methods and paths ------------------------------------------------------------------------------

@pytest.mark.parametrize("enabled", [False, None, "true", 1])
def test_routes_off_answer_404_for_everything(make_deps, enabled):
    deps = make_deps(enabled=enabled)
    for method, path in (("GET", "/v1/reports"), ("POST", RUN), ("GET", "/v1/departments")):
        res = call(deps, method, path, body=run_body() if method == "POST" else b"")
        assert res.status == 404 and res.body == b""
    assert deps.verifier.calls == 0


@pytest.mark.parametrize("method,path", [
    ("POST", "/v1/reports"), ("GET", RUN), ("PUT", RUN), ("DELETE", "/v1/departments"), ("OPTIONS", "/v1/reports"),
    ("OPTIONS", RUN), ("GET", "/v1/departments/hr"), ("GET", "/v1/departments/Sales"), ("GET", "/v1/departments/"),
    ("GET", "/v1/reports/"), ("GET", "/v1/other"), ("GET", "/v1/departments/sales/x"), ("HEAD", "/v1/reports")])
def test_unknown_method_or_path_is_404(make_deps, method, path):
    deps = make_deps()
    res = call(deps, method, path)
    assert res.status == 404 and res.body == b""
    assert hdr(res)["cache-control"] == "no-store"
    assert not any(k.startswith("access-control-") for k in hdr(res))
    assert deps.verifier.calls == 0


# ---- (b) browser headers -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("site", [None, "cross-site", "same-site", "SAME-SITE", ""])
def test_sec_fetch_site_must_be_same_origin_or_none(make_deps, site):
    deps = make_deps()
    res = call(deps, headers={"sec-fetch-site": site})
    assert (res.status, body(res)) == (403, {"code": "denied"})
    assert deps.verifier.calls == 0 and audit_events(deps) == []
    assert deps.counter.total("/v1/reports", "browser_headers") == 1
    assert call(make_deps(), headers={"sec-fetch-site": "none"}).status == 200


@pytest.mark.parametrize("origin", [None, "https://globex.example.test", "http://acme.example.test", "null",
                                    "https://acme.example.test.evil.test"])
def test_run_needs_origin_equal_to_the_tenant_host(make_deps, origin):
    deps = make_deps()
    res = call(deps, "POST", RUN, body=run_body(), headers={"origin": origin})
    assert (res.status, body(res)) == (403, {"code": "denied"})
    assert deps.verifier.calls == 0 and audit_events(deps) == []


# ---- (c) session, (e) host ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("who", [None, "forged", ""])
def test_no_valid_session_is_401_and_counted_not_audited(make_deps, who, world):
    deps = make_deps()
    res = call(deps, who=who)
    assert (res.status, body(res)) == (401, {"code": "denied"})
    assert audit_events(deps) == [] and audit_events(deps, "t_globex") == []
    assert deps.counter.total("/v1/reports", "no_session") == 1
    assert world.loads == 0


def test_tenant_a_session_on_tenant_b_host_is_refused_and_audited_under_a(make_deps, world):
    deps = make_deps()
    read = []
    deps.reports = lambda t: read.append(t) or []
    res = call(deps, "POST", RUN, host=OTHER_HOST, body=run_body())
    assert (res.status, body(res)) == (401, {"code": "denied"})
    assert read == [] and world.loads == 0
    assert audit_events(deps, "t_globex") == []
    [ev] = audit_events(deps)
    assert ev["data"]["outcome"] == "refused" and ev["data"]["code"] == "denied"
    assert ev["data"]["target_id"] is None and ev["data"]["period"] is None


def test_unknown_host_is_401_like_no_session(make_deps):
    res = call(make_deps(), host="unknown.example.test")
    assert (res.status, body(res)) == (401, {"code": "denied"})


def test_session_and_roles_are_verified_on_every_call(make_deps):
    deps = make_deps()
    assert call(deps).status == 200
    deps.verifier.sessions.pop("tok-owner")
    assert call(deps).status == 401
    from readroutes import Session
    deps.verifier.sessions["tok-owner"] = Session("t_acme", "u_owner", frozenset({"warehouse"}), "s1")
    assert body(call(deps)) == {"reports": []}


# ---- GET /v1/reports ---------------------------------------------------------------------------------------------

def test_list_is_role_filtered_and_visible_roles_are_cut(make_deps):
    deps = make_deps()
    owner = body(call(deps))["reports"]
    assert [r["id"] for r in owner] == ["monthly_sales"]
    assert owner[0]["visibleToRoles"] == ["owner"]
    assert owner[0]["metrics"] == [{"ref": "sales.revenue", "display": "kpi"}, {"ref": "sales.order_count"}]
    assert "provenance" not in owner[0]
    acct = body(call(deps, who="tok-acct"))["reports"]
    assert [r["id"] for r in acct] == ["monthly_sales", "receivables"]
    assert all(r["visibleToRoles"] == ["accountant"] for r in acct)
    assert body(call(deps, who="tok-clerk")) == {"reports": []}


def test_invalid_or_unreadable_definitions_are_not_listed(make_deps, world):
    bad = dict(REPORT, id="Bad Id")
    unreadable = dict(REPORT, id="clerk_view", visibleToRoles=["warehouse"])  # clerk cannot read its metrics
    world.reports["t_acme"] = [bad, unreadable, "junk", REPORT, dict(REPORT)]  # duplicate id listed once
    deps = make_deps()
    assert [r["id"] for r in body(call(deps))["reports"]] == ["monthly_sales"]
    assert body(call(deps, who="tok-clerk")) == {"reports": []}


def test_list_is_capped_at_100(make_deps, world):
    world.reports["t_acme"] = [dict(REPORT, id=f"r_{i:03d}") for i in range(150)]
    deps = make_deps()
    assert len(body(call(deps))["reports"]) == 100
    assert deps.counter.total("/v1/reports", "list_cut") == 1  # operations sees that reports are missing
    assert body(call(deps))["more"] is True  # and so does the reader


def test_a_full_list_is_not_reported_as_cut(make_deps, world):
    world.reports["t_acme"] = [dict(REPORT, id=f"r_{i:03d}") for i in range(100)]
    deps = make_deps()
    got = body(call(deps))
    assert len(got["reports"]) == 100 and "more" not in got and deps.counter.total("/v1/reports", "list_cut") == 0


def allow_list_registry():
    reg = default_registry()
    reg["sales.secret_count"] = MetricDef("sales.secret_count", "metrics.sales.secret_count", "count", "month",
                                          ("document.issued",), (), frozenset({"owner"}), invoice_count,
                                          ("sales_invoice",))
    return reg


def test_registry_metric_off_the_allow_list_is_never_listed_run_or_counted(make_deps, world):
    off = dict(REPORT, id="secret", metrics=[{"ref": "sales.secret_count"}])
    world.reports["t_acme"] = [off, REPORT]
    deps = make_deps(metrics=MetricService(allow_list_registry(), world.load))
    assert [r["id"] for r in body(call(deps))["reports"]] == ["monthly_sales"]
    res = call(deps, "POST", RUN, body=run_body(report_id="secret"))
    assert (res.status, body(res)) == (403, {"code": "RPT-005"})
    home = body(call(deps, path="/v1/departments/sales"))
    assert "sales.secret_count" not in [f["metric_id"] for f in home["figures"]]


# ---- POST /v1/reports/run ----------------------------------------------------------------------------------------

def test_run_serves_rows_from_one_load_and_writes_no_cache(make_deps, world):
    deps = make_deps()
    res = call(deps, "POST", RUN, body=run_body())
    assert res.status == 200, res.body
    out = body(res)
    assert out["report_id"] == "monthly_sales" and out["labels"] == REPORT["labels"]
    assert [(r["metric_id"], r["value"]) for r in out["rows"]] == [("sales.revenue", "150.55"),
                                                                    ("sales.order_count", 2)]
    assert out["rows"][0]["params"] == {"period": "2026-11", "currency": "SAR"}
    assert out["rows"][1]["params"] == {"period": "2026-11"}
    assert world.loads == 1 and deps.metrics.cache_size("t_acme") == 0
    assert hdr(res)["content-type"] == "application/json; charset=utf-8"
    assert hdr(res)["cache-control"] == "no-store"


def test_watermark_is_opaque_stable_and_changes_with_events(make_deps, world):
    deps = make_deps()
    first = body(call(deps, "POST", RUN, body=run_body()))["rows"][0]["watermark"]
    again = body(call(deps, "POST", RUN, body=run_body()))["rows"][0]["watermark"]
    assert first == again and isinstance(first, int) and 0 <= first <= 2 ** 53 - 1
    assert first not in (1, 2)  # never the raw event sequence
    world.events["t_acme"].append(inv(3, total="1.00"))
    assert body(call(deps, "POST", RUN, body=run_body()))["rows"][0]["watermark"] != first
    other_key = make_deps(watermark_secret=b"z" * 32)
    world.events["t_acme"].pop()
    assert body(call(other_key, "POST", RUN, body=run_body()))["rows"][0]["watermark"] != first

def test_a_watermark_of_the_old_counting_rule_never_matches(make_deps):
    """ADR-0172: the same events can give another figure now, so a mark from before must not say that nothing changed."""
    row = body(call(make_deps(), "POST", RUN, body=run_body()))["rows"][0]
    key = hmac.new(SECRET, b"seshna/report-routes/watermark/v1\x00t_acme", hashlib.sha256).digest()
    before = hmac.new(key, f"{row['metric_id']}\x002".encode(), hashlib.sha256).digest()  # two events
    assert row["watermark"] != int.from_bytes(before[:8], "big") & (2 ** 53 - 1)


@pytest.mark.parametrize("report_id", ["nope", "receivables"])  # unknown, and real but not visible to the owner
def test_run_of_unknown_or_invisible_report_is_rpt_005_before_the_builder(make_deps, world, report_id):
    deps = make_deps()
    res = call(deps, "POST", RUN, body=run_body(report_id=report_id))
    assert (res.status, body(res)) == (403, {"code": "RPT-005"})
    assert world.loads == 0
    [ev] = audit_events(deps)
    assert ev["data"]["target_id"] == report_id and ev["data"]["code"] == "RPT-005"


IDS = ["t_another", "t_globex", "t_" + "9" * 62, "t_acme", "0501234567", "0" * 64, "_", "monthly"]


@pytest.mark.parametrize("report_id", IDS)
def test_every_report_id_a_caller_sends_leaves_one_line(make_deps, report_id):
    deps = make_deps()
    res = call(deps, "POST", RUN, body=run_body(report_id=report_id))
    assert (res.status, body(res)) == (403, {"code": "RPT-005"})
    [ev] = audit_events(deps)
    assert (ev["data"]["outcome"], ev["data"]["code"], ev["data"]["period"]) == ("refused", "RPT-005", "2026-11")
    assert ev["data"]["target_id"] in (report_id, None)
    assert deps.counter.total("/v1/reports/run", "audit_failed") == 0


def test_a_stored_report_whose_id_no_line_can_carry_is_not_served_and_leaves_a_line(make_deps, world):
    world.reports["t_acme"] = [dict(REPORT, id="t_another")]
    deps = make_deps()
    res = call(deps, "POST", RUN, body=run_body(report_id="t_another"))
    assert (res.status, body(res)) == (500, {"code": "other"})
    [ev] = audit_events(deps)
    assert (ev["data"]["outcome"], ev["data"]["code"], ev["data"]["row_count"]) == ("refused", "other", 0)


@pytest.mark.parametrize("raw", [
    run_body(currency="SAR"), run_body(tenant_id="t_globex"), b'{"report_id": "monthly_sales"}', b"[]", b"nul",
    run_body(period="2026-13"), run_body(as_of="2026-02-31"), run_body(as_of="2026-11-22"),
    run_body(period="2026-12"), run_body(period="2016-10"), run_body(as_of="2016-11-20"), run_body(report_id="A"),
    run_body(period=202611), b'{"report_id": "x", "period": "2026-11", "as_of": "2026-11-21", "report_id": "y"}',
    b"\xff\xfe", run_body(report_id="x" * 2000)])
def test_bad_run_bodies_are_bad_request(make_deps, world, raw):
    deps = make_deps()
    res = call(deps, "POST", RUN, body=raw)
    assert (res.status, body(res)) == (400, {"code": "bad_request"})
    assert world.loads == 0
    [ev] = audit_events(deps)
    assert ev["data"]["outcome"] == "refused"
    for k in ("target_id", "period", "as_of"):
        v = ev["data"][k]
        assert v is None or re.fullmatch(r"[a-z0-9_]{1,64}|[0-9]{4}-[0-9]{2}(-[0-9]{2})?", v)


@pytest.mark.parametrize("over", [
    {"period": "\u0662\u0660\u0662\u0666-11"}, {"as_of": "\u0662\u0660\u0662\u0666-11-21"},
    {"period": "\uff12\uff10\uff12\uff16-11"}, {"as_of": "\uff12\uff10\uff12\uff16-11-21"},
    {"as_of": "2026-11-\u0662\u0661"}, {"as_of": "2026-\uff11\uff11-21"}, {"period": "2026-\u0661\u0661"},
    {"report_id": "\u0661\u0662\u0663"}, {"report_id": "\uff11\uff12\uff13"}])
def test_non_ascii_digits_are_bad_request_and_still_audited(make_deps, world, over):
    deps = make_deps()
    res = call(deps, "POST", RUN, body=run_body(**over))
    assert (res.status, body(res)) == (400, {"code": "bad_request"})
    assert world.loads == 0
    [ev] = audit_events(deps)
    assert ev["data"]["outcome"] == "refused" and ev["data"]["code"] == "bad_request"
    assert ev["data"]["period"] is None or ev["data"]["period"].isascii()
    assert ev["data"]["as_of"] is None or ev["data"]["as_of"].isascii()
    assert deps.counter.total(RUN, "audit_failed") == 0


def test_dates_follow_the_tenant_time_zone_and_ten_year_floor(make_deps):
    deps = make_deps()  # now is 2026-11-21 00:30 in Riyadh, still 2026-11-20 in UTC
    assert call(deps, "POST", RUN, body=run_body(as_of="2026-11-21")).status == 200
    assert call(deps, "POST", RUN, body=run_body(period="2016-11", as_of="2016-11-21")).status == 200


def test_run_content_type_and_size(make_deps):
    deps = make_deps()
    res = call(deps, "POST", RUN, body=run_body(), headers={"content-type": "text/plain"})
    assert (res.status, body(res)) == (415, {"code": "bad_request"})
    assert call(deps, "POST", RUN, body=run_body(), headers={"content-type": "application/json; charset=utf-8"}
                ).status == 200
    big = b'{"report_id": "monthly_sales", "period": "2026-11", "as_of": "2026-11-21"' + b" " * 1100 + b"}"
    res = call(deps, "POST", RUN, body=big)
    assert (res.status, body(res)) == (400, {"code": "bad_request"})


def test_any_query_parameter_is_bad_request(make_deps):
    for path in ("/v1/reports", "/v1/departments", "/v1/departments/sales"):
        res = call(make_deps(), path=path, query="tenant=t_globex")
        assert (res.status, body(res)) == (400, {"code": "bad_request"})


class RevokingMetrics(MetricService):
    """The caller's grant on `sales.revenue` is withdrawn after the route's visibility check."""

    def __init__(self, *a):
        super().__init__(*a)
        self.catalog_calls = 0

    def catalog(self, principal):
        self.catalog_calls += 1
        out = super().catalog(principal)
        return out if self.catalog_calls == 1 else [m for m in out if m["id"] != "sales.revenue"]


def test_grant_withdrawn_between_check_and_run_is_rpt_004(make_deps, world):
    deps = make_deps(metrics=RevokingMetrics(default_registry(), world.load))
    res = call(deps, "POST", RUN, body=run_body())
    assert (res.status, body(res)) == (403, {"code": "RPT-004"})


# ---- GET /v1/departments -----------------------------------------------------------------------------------------

def test_department_list_from_the_allow_list_and_caller_roles(make_deps):
    deps = make_deps()
    assert body(call(deps, path="/v1/departments")) == {"departments": ["sales", "accounting"]}
    assert body(call(deps, path="/v1/departments", who="tok-clerk")) == {"departments": []}


def test_department_home_figures_and_basis(make_deps, world):
    deps = make_deps()
    sales = body(call(deps, path="/v1/departments/sales"))
    assert sales["id"] == "sales" and sales["visibleToRoles"] == ["owner"]
    assert [(f["metric_id"], f["value"], f["basis"]) for f in sales["figures"]] == [
        ("sales.order_count", 2, {"period": "2026-11"}),
        ("sales.revenue", "150.55", {"period": "2026-11"}),
        ("sales.revenue_net", "124.47", {"period": "2026-11"})]
    assert sales["attention"] == [] and sales["recent"] == [] and sales["quick"] == []
    assert world.loads == 1
    acc = body(call(deps, path="/v1/departments/accounting", who="tok-acct"))
    assert acc["figures"][0]["basis"] == {"as_of": "2026-11-21"} and acc["visibleToRoles"] == ["accountant"]


@pytest.mark.parametrize("dept", ["purchasing", "inventory", "sales"])
def test_department_the_caller_cannot_open_is_dep_001(make_deps, dept):
    who = "tok-clerk" if dept == "sales" else "tok-owner"
    res = call(make_deps(), path=f"/v1/departments/{dept}", who=who)
    assert (res.status, body(res)) == (403, {"code": "DEP-001"})


def test_department_home_writes_capped_cache_for_the_current_period_only(make_deps):
    deps = make_deps()
    call(deps, path="/v1/departments/sales")
    assert deps.metrics.cache_size("t_acme") == 3


# ---- (d) rate limits ---------------------------------------------------------------------------------------------

def test_rate_limit_429_retry_after_first_refusal_audited_only(make_deps):
    deps = make_deps()
    for _ in range(60):
        assert call(deps).status == 200
    res = call(deps)
    assert (res.status, body(res)) == (429, {"code": "rate_limited"})
    ra = hdr(res)["retry-after"]
    assert ra.isdigit() and 1 <= int(ra) <= 300
    call(deps)
    refused = [e for e in audit_events(deps) if e["data"]["outcome"] == "refused"]
    assert len(refused) == 1 and refused[0]["data"]["code"] == "rate_limited"
    assert deps.counter.total("/v1/reports", "rate_limited_repeat") == 1


def test_runs_have_their_own_lower_limit(make_deps):
    deps = make_deps()
    for _ in range(20):
        assert call(deps, "POST", RUN, body=run_body()).status == 200
    assert call(deps, "POST", RUN, body=run_body()).status == 429
    assert call(deps).status == 200


def test_wrong_host_calls_count_against_the_user(make_deps):
    deps = make_deps()
    for _ in range(60):
        call(deps, host=OTHER_HOST)
    assert call(deps).status == 429


def test_limiter_fault_is_500_other(make_deps):
    from readroutes import default_limiter
    deps = make_deps(limiter=default_limiter(clock=lambda: math.nan))
    res = call(deps)
    assert (res.status, body(res)) == (500, {"code": "other"})


# ---- (i) audit ---------------------------------------------------------------------------------------------------

def test_audit_failure_refuses_a_served_call(make_deps):
    deps = make_deps(audit=FailingStore())
    res = call(deps, "POST", RUN, body=run_body())
    assert (res.status, body(res)) == (500, {"code": "other"})


def test_audit_failure_keeps_a_refusal_and_counts_it(make_deps):
    deps = make_deps(audit=FailingStore())
    res = call(deps, "POST", RUN, body=run_body(report_id="nope"))
    assert (res.status, body(res)) == (403, {"code": "RPT-005"})
    assert deps.counter.total(RUN, "audit_failed") == 1


class QuotingStore:
    def append(self, event):
        raise EventError("EVS-DATA-001", f"refused: {event['actor']['id']} {event['data']['target_id']}")


@pytest.mark.parametrize("store, code", [(FailingStore, "OSError"), (QuotingStore, "EVS-DATA-001")])
@pytest.mark.parametrize("report_id", ["monthly_sales", "nope"])  # served and refused
def test_a_failed_audit_write_is_logged_with_its_code_only(make_deps, caplog, store, code, report_id):
    with caplog.at_level(logging.DEBUG):
        call(make_deps(audit=store()), "POST", RUN, body=run_body(report_id=report_id))
    [line] = [r for r in caplog.records if r.name == "readroutes"]
    assert line.getMessage() == f"read routes: audit write failed code={code}" and line.levelno == logging.ERROR
    assert not line.exc_info and "u_owner" not in caplog.text and report_id not in caplog.text


def test_audit_events_carry_no_figure_label_or_title(make_deps):
    deps = make_deps()
    served = [call(deps, "POST", RUN, body=run_body()), call(deps), call(deps, path="/v1/departments"),
              call(deps, path="/v1/departments/sales"), call(deps, "POST", RUN, body=run_body(period="2026-13"))]
    events = audit_events(deps)
    assert len(events) == len(served)
    secrets = {"150.55", "124.47", "Monthly sales", "المبيعات الشهرية", "metrics.sales.revenue"}
    for ev in events:
        text = json.dumps(ev, ensure_ascii=False)
        assert not any(s in text for s in secrets)
        assert set(ev["data"]) == {"route", "target_id", "period", "as_of", "outcome", "code", "row_count",
                                   "correlation_id"}
        assert ev["data_class"] == "operational" and ev["tenant_id"] == "t_acme"
    assert [e["data"]["route"] for e in events] == ["report_run", "reports_list", "departments_list",
                                                    "department_home", "report_run"]
    assert events[0]["data"]["row_count"] == 2 and events[0]["data"]["period"] == "2026-11"


# ---- fail closed, MET-004, time limits and caps ------------------------------------------------------------------

def test_loader_failure_is_retryable_503(make_deps, world):
    world.loader_error = OSError("store down")
    deps = make_deps()
    assert (lambda r: (r.status, body(r)))(call(deps, "POST", RUN, body=run_body())) == (503, {"code": "RPT-007"})
    assert (lambda r: (r.status, body(r)))(call(deps, path="/v1/departments/sales")) == (503, {"code": "DEP-003"})


def test_cross_tenant_event_is_500_and_alerted(make_deps, world):
    world.events["t_acme"].append(inv(9, tenant="t_globex"))
    deps = make_deps()
    for res in (call(deps, "POST", RUN, body=run_body()), call(deps, path="/v1/departments/sales")):
        assert (res.status, body(res)) == (500, {"code": "other"})
    assert deps.counter.total(RUN, "cross_tenant_event") == 1
    assert deps.counter.total("/v1/departments/{id}", "cross_tenant_event") == 1


@pytest.mark.parametrize("missing", ["verifier", "resolve_tenant", "reports", "blueprint", "tenant_profile", "metrics",
                                     "limiter", "audit", "counter", "slots", "watermark_secret"])
def test_missing_dependency_fails_closed(make_deps, missing):
    deps = make_deps(**{missing: None})
    res = call(deps, "POST", RUN, body=run_body())
    assert res.status in (401, 500) and body(res)["code"] in ("denied", "other")
    assert b"rows" not in res.body


def test_bad_tenant_profile_fails_closed(make_deps):
    for profile in ({"currency": "USD", "timezone": "Asia/Riyadh"}, {"currency": "SAR", "timezone": "Mars/Base"}, {}):
        res = call(make_deps(tenant_profile=lambda t, p=profile: p), "POST", RUN, body=run_body())
        assert (res.status, body(res)) == (500, {"code": "other"})


def test_time_limit_refuses_and_slot_is_held_until_the_work_ends(make_deps, world):
    from readroutes import SlotPool
    world.gate = threading.Event()
    deps = make_deps(time_limit_s=0.2, slots=SlotPool(per_tenant=1, process=16))
    res = call(deps, "POST", RUN, body=run_body())
    assert (res.status, body(res)) == (503, {"code": "RPT-007"})
    assert deps.slots.in_use("t_acme") == 1  # the timed-out run still holds its slot
    res = call(deps, path="/v1/departments/sales")
    assert (res.status, body(res)) == (429, {"code": "rate_limited"}) and hdr(res)["retry-after"].isdigit()
    world.gate.set()
    for _ in range(50):
        if deps.slots.in_use("t_acme") == 0:
            break
        time.sleep(0.02)
    assert deps.slots.in_use("t_acme") == 0 and deps.slots.in_use() == 0
    world.gate = None
    assert call(deps, path="/v1/departments/sales").status == 200


def test_process_wide_cap_covers_every_tenant(make_deps, world):
    from readroutes import SlotPool
    world.gate = threading.Event()
    deps = make_deps(time_limit_s=0.2, slots=SlotPool(per_tenant=4, process=1))
    assert call(deps, path="/v1/departments/sales").status == 503
    res = call(deps, path="/v1/departments/sales", who="tok-globex", host=OTHER_HOST)
    assert res.status == 429
    world.gate.set()


def test_department_home_time_limit_is_dep_003(make_deps, world):
    world.gate = threading.Event()
    res = call(make_deps(time_limit_s=0.2), path="/v1/departments/sales")
    world.gate.set()
    assert (res.status, body(res)) == (503, {"code": "DEP-003"})


# ---- engine invisibility and free text ---------------------------------------------------------------------------

def test_labels_are_cleaned_of_engine_words_and_control_characters(make_deps, world):
    dirty = dict(REPORT, labels={"ar": "تقرير‮ المبيعات", "en": "Sales from ERPNext\u0007 desk"})
    world.reports["t_acme"] = [dirty]
    deps = make_deps()
    listed = body(call(deps))["reports"][0]["labels"]
    run = body(call(deps, "POST", RUN, body=run_body()))["labels"]
    for labels in (listed, run):
        assert "‮" not in labels["ar"] and "\u0007" not in labels["en"]
        assert "erpnext" not in labels["en"].lower()


def test_no_answer_names_the_engine(make_deps):
    deps = make_deps()
    answers = [call(deps), call(deps, "POST", RUN, body=run_body()), call(deps, path="/v1/departments"),
               call(deps, path="/v1/departments/sales"), call(deps, who="forged"), call(deps, path="/nope")]
    for res in answers:
        text = (res.body.decode() + json.dumps(res.headers)).lower()
        assert not re.search(r"frappe|erpnext|doctype|traceback", text)


# ---- review fixes (PR 803): unexpected failure after a verified session, closed display values ---------------------

class BrokenSlots(SlotPool):
    """The department home hits an unexpected KeyError after it has read the setup and the metrics."""

    def submit(self, tenant_id, fn):
        raise KeyError("150.55")


def test_unexpected_failure_after_verified_session_is_audited_as_refused_other_with_no_data(make_deps, world):
    deps = make_deps(slots=BrokenSlots(per_tenant=4, process=16))
    res = call(deps, path="/v1/departments/sales")
    assert (res.status, body(res)) == (500, {"code": "other"})
    events = audit_events(deps)
    assert len(events) == 1
    data = events[0]["data"]
    assert (data["route"], data["outcome"], data["code"], data["row_count"]) == ("department_home", "refused",
                                                                                 "other", 0)
    assert data["target_id"] == "sales"
    assert "150.55" not in json.dumps(events[0]) and "KeyError" not in json.dumps(events[0])


def test_unexpected_failure_with_audit_down_still_answers_a_plain_refusal(make_deps, world):
    deps = make_deps(slots=BrokenSlots(per_tenant=4, process=16), audit=FailingStore())
    res = call(deps, path="/v1/departments/sales")
    assert (res.status, body(res)) == (500, {"code": "other"})
    assert deps.counter.total("/v1/departments/{id}", "audit_failed") == 1


@pytest.mark.parametrize("display", ["<script>", "KPI", "", 7, None, ["kpi"]])
def test_list_never_copies_an_open_display_value(make_deps, world, display):
    world.reports["t_acme"] = [dict(REPORT, metrics=[{"ref": "sales.revenue", "display": display}]), AR_REPORT]
    listed = body(call(make_deps()))["reports"]
    assert listed == []  # a definition with an open display value is not listed at all


def test_list_shows_only_closed_display_values(make_deps):
    for r in body(call(make_deps()))["reports"]:
        for m in r["metrics"]:
            assert m.get("display", "table") in ("table", "kpi", "line", "bar", "pie")
