"""SEC-004: cross-tenant isolation suite (live, three throwaway tenant sites).

Runs only against a throwaway bench started by
`infra/dev/docker/isolation/run_isolation_suite.py`, which provisions tenant sites A
and B (plus a prefix-twin site T named `<A's site>.sa`) with the ERP-003 script and
passes their details in the JSON file named by SEC004_CONTEXT.

Named `live_*.py` (not `test_*.py`) so offline `pytest`/`unittest discover` never
silently skips live attacks and reports green. When `CI_REQUIRE_LIVE_SEC004=1` is set
without a usable `SEC004_CONTEXT`, setUpClass fails closed instead of skipping.

Known leaks are `unittest.expectedFailure` tracked by plan rows and `docs/risks.md`; once a
leak is fixed, unittest reports `unexpected success` as a loud failure so the marker must be
removed. The Redis auth leak (INF-015 / R-033) and the RQ Job prefix-matching leak (SEC-021 /
R-032, exact `<site>::` override in the change_engine app) are fixed and now plain checks. So is the
RQ Worker leak (SEC-021 slice 2a, ADR-0099 section 4): the pinned RQ Worker view gave every site bench-wide
worker data and matched running job ids without `::` (upstream `rq_worker.py:90`); `rq_worker_controller.py`
withholds it on list, count and by id (`PrefixTwinWorkerLeak`, both directions of the prefix-twin pair).

The bench serves HTTP through `infra/dev/docker/isolation/raw_engine_wsgi.py`, which drops the
ERP-020 `before_request` hook: with it on, login, session cookies and every route this suite
attacks answer a blanket 404. This suite certifies the engine's own isolation without that guard.
`GuardOnIsolation` (SEC-021) is the exception: it reads the same three sites through a second server with the
headless guard on and fails if that guard is off.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import secrets
import subprocess
import sys
import time
import unittest
import uuid
from urllib.parse import quote, urlencode

CONTEXT_ENV = "SEC004_CONTEXT"
REQUIRE_LIVE_ENV = "CI_REQUIRE_LIVE_SEC004"
PROBE = "change_engine.tests.sec004_isolation_probe"
DENIED = (401, 403, 404, 417)
# The adapter endpoints refuse with the builtin PermissionError (not frappe.PermissionError), which
# the engine reports as HTTP 500 with a JSON body carrying the traceback. It is a refusal, not a crash,
# only when the FINAL exception of that traceback is the adapter's "Not permitted" PermissionError: an
# unrelated crash whose chained traceback mentions the refusal earlier must not pass.
APP_REFUSAL_RE = re.compile(r"^(?:builtins\.)?PermissionError: Not permitted(?:: .*)?$")
RQ_PAGE = 20  # the engine's RQ Job list ignores limit_page_length and start: one fixed page of 20

# SEC-021 / ADR-0099 3.3: every dispatch path to a protected RQ Job operation. The raw-bench tests below
# (ERP-020 guard off) and the guard-on test in test_ce_sec_005_live_http.py read these same tables, so
# each guard-off case has its guard-on pair. Paths are as sent on the wire; job ids are URL-quoted.
RQ_CLEANUP = "frappe.core.doctype.rq_job.rq_job.remove_failed_jobs"
RQ_CLEANUP_ALIASES = (
    "frappe.tests.test_background_jobs.remove_failed_jobs",
    "frappe.core.doctype.rq_job.test_rq_job.remove_failed_jobs",
)
RQ_STOP = "frappe.core.doctype.rq_job.rq_job.stop_job"
# Routes that would reach the upstream cleanup without the override: refused before dispatch.
SEC021_CLEANUP_REFUSED = (
    ("/api/method/upload_file", {"method": RQ_CLEANUP}),
    ("/api/method/uploadfile", {"method": RQ_CLEANUP}),
    ("/api/v2/method/upload_file", {"method": RQ_CLEANUP}),
    *((f"/api/method/{alias}", {}) for alias in RQ_CLEANUP_ALIASES),
    *((f"/api/v2/method/{alias}", {}) for alias in RQ_CLEANUP_ALIASES),
    ("/api/resource/ToDo", {"cmd": RQ_CLEANUP_ALIASES[0]}),
    ("/", {"cmd": RQ_CLEANUP_ALIASES[0]}),
    ("/api/v2/method/RQ%20Job/remove_failed_jobs", {}),
)
# Supported cleanup routes: the override runs and deletes only the caller's own failed jobs.
SEC021_CLEANUP_SUPPORTED = (
    (f"/api/method/{RQ_CLEANUP}", {}),
    (f"/api/v2/method/{RQ_CLEANUP}", {}),
    ("/", {"cmd": RQ_CLEANUP}),
)
SEC021_NEUTRAL_REFUSAL = (404, b"Not Found")  # the bypass refusal: the route guard's fixed plain 404 (ADR-0016)
# Round 5 (Eldon item 10): on every by-id route a foreign id gets the same answer as a missing one. That answer is
# 404, except where the route answers a missing id otherwise. Pinned from a raw-bench run, 2026-12-08.
SEC021_MISSING_STATUS = {"form.load.getdoc": 200, "v1 run_doc_method docs __islocal": 403}
# The owner's own answer where it is not 200 with the job: (status, text in the body). The dict forms fail in
# check_if_latest after it loaded the owner's job (a foreign id gets 404 there); `stop_job` is refused at the
# whitelist check after the load; the `__islocal` form loads nothing, as for any id; the v1 POST run_method answers
# the new comment on the job. The owner's job must stay readable after each.
# The engine words this refusal in the user's language (Arabic by default since #1029), so the marker is the refused
# function's name as the message prints it, which no language changes.
_STOP_JOB_REFUSED = b"<strong>frappe.core.doctype.rq_job.rq_job.stop_job</strong>"
SEC021_OWNER_ANSWER = {
    "v1 run_doc_method docs": (417, b"TimestampMismatchError"),
    "v1 run_doc_method docs __islocal": (403, _STOP_JOB_REFUSED),
    "v2 run_doc_method document": (417, b"TimestampMismatchError"),
    "v1 run_method GET": (403, _STOP_JOB_REFUSED),
    "v1 run_method POST": (200, b'"reference_doctype":"RQ Job"'),
}
_EXC_ID = re.compile(rb'(__frappe_exc_id[\\":\s]*)[0-9a-f]+')


def stable_answer(resp) -> tuple:
    """(status, body) without the random per-request id the engine adds to a message it raises with."""
    return resp[0], _EXC_ID.sub(rb"\1<id>", resp[1])


def sec021_by_id_routes(job_id: str) -> list:
    """(label, verb, path, form) for every route that loads one RQ Job by id; `form` is a dict or None."""
    job = quote(job_id, safe="")
    return [
        ("v1 read", "GET", f"/api/resource/RQ%20Job/{job}", None),
        ("v2 read", "GET", f"/api/v2/document/RQ%20Job/{job}", None),
        ("client.get", "GET", "/api/method/frappe.client.get?" + urlencode({"doctype": "RQ Job", "name": job_id}), None),
        ("v1 stop", "POST", f"/api/method/{RQ_STOP}", {"job_id": job_id}),
        ("v2 stop", "POST", f"/api/v2/method/{RQ_STOP}", {"job_id": job_id}),
        ("v1 delete", "DELETE", f"/api/resource/RQ%20Job/{job}", None),
        ("v2 delete", "DELETE", f"/api/v2/document/RQ%20Job/{job}", None),
    ]


def sec021_list_routes(filters: list) -> list:
    """(label, path) for every RQ Job list route, filtered; each answers rows with a `name`."""
    f = json.dumps(filters)
    return [
        ("v1 list", "/api/resource/RQ%20Job?" + urlencode({"filters": f, "limit_page_length": 100000})),
        ("v2 list", "/api/v2/document/RQ%20Job?" + urlencode({"filters": f, "limit": 100000})),
        ("client.get_list", "/api/method/frappe.client.get_list?" + urlencode(
            {"doctype": "RQ Job", "filters": f, "limit_page_length": 100000})),
    ]


def sec021_count_routes(filters: list) -> list:
    """(label, path) for every RQ Job count route, filtered; each answers one integer."""
    f = json.dumps(filters)
    return [
        ("v2 count", "/api/v2/doctype/RQ%20Job/count?" + urlencode({"filters": f})),
        ("client.get_count", "/api/method/frappe.client.get_count?" + urlencode({"doctype": "RQ Job", "filters": f})),
        ("reportview.get_count", "/api/method/frappe.desk.reportview.get_count?" + urlencode(
            {"doctype": "RQ Job", "filters": f})),
    ]


# SEC-021 slice 2a (ADR-0099 section 4): every RQ Worker read route. A tenant gets no rows, a count of 0, and for a
# real worker's name the same answer as for a missing one. Kept apart from the RQ Job tables, whose labels
# test_sec_004_live_helpers.py pins. Guard-on pair: GuardOnIsolation below (served), and GuardOnTests in
# test_sec_021_rq_worker_scope.py (the request hook, offline).
_WORKER_FIELDS = json.dumps(["name", "current_job_id", "status", "pid", "queue_type", "failed_job_count"])


def sec021_worker_list_routes() -> list:
    """(label, path) for every RQ Worker list route; each must answer no rows."""
    return [
        ("v1 list", "/api/resource/RQ%20Worker?" + urlencode({"fields": _WORKER_FIELDS, "limit_page_length": 1000})),
        ("v2 list", "/api/v2/document/RQ%20Worker?" + urlencode({"fields": _WORKER_FIELDS, "limit": 1000})),
        ("client.get_list", "/api/method/frappe.client.get_list?" + urlencode(
            {"doctype": "RQ Worker", "fields": _WORKER_FIELDS, "limit_page_length": 1000})),
        ("reportview.get", "/api/method/frappe.desk.reportview.get?" + urlencode(
            {"doctype": "RQ Worker", "fields": _WORKER_FIELDS})),
        ("reportview.get_list", "/api/method/frappe.desk.reportview.get_list?" + urlencode(
            {"doctype": "RQ Worker", "fields": _WORKER_FIELDS})),
        ("client.get_value", "/api/method/frappe.client.get_value?" + urlencode(
            {"doctype": "RQ Worker", "fieldname": json.dumps(["name", "current_job_id"])})),
    ]


def sec021_worker_count_routes() -> list:
    """(label, path) for every RQ Worker count route; each must answer 0."""
    return [
        ("v2 count", "/api/v2/doctype/RQ%20Worker/count"),
        ("client.get_count", "/api/method/frappe.client.get_count?" + urlencode({"doctype": "RQ Worker"})),
        ("reportview.get_count", "/api/method/frappe.desk.reportview.get_count?" + urlencode({"doctype": "RQ Worker"})),
    ]


def sec021_worker_by_id_routes(name: str) -> list:
    """(label, path) for every route that reads one RQ Worker by name (GET)."""
    return [
        ("v1 read", f"/api/resource/RQ%20Worker/{quote(name, safe='')}"),
        ("v2 read", f"/api/v2/document/RQ%20Worker/{quote(name, safe='')}"),
        ("client.get", "/api/method/frappe.client.get?" + urlencode({"doctype": "RQ Worker", "name": name})),
        ("form.load.getdoc", "/api/method/frappe.desk.form.load.getdoc?" + urlencode(
            {"doctype": "RQ Worker", "name": name})),
    ]


# Round 3 (ADR-0099 3.3): further dispatch paths, kept in sibling tables so the round-2 tables (whose labels
# test_sec_004_live_helpers.py pins) stay unchanged. Same tuple shapes; every user iterates old + new.
def sec021_more_by_id_routes(job_id: str) -> list:
    """v2 copy loads the job by id through the same loader (upstream api/v2.py copy_doc).

    Round 5 (Eldon item 10): the Desk read, the doc-method routes (v1 and v2, by dt/dn, by URL and by a document
    dict) and v1 PUT / v2 PATCH. Every one loads the job through `SiteScopedRQJob.load_from_db`, except the
    `__islocal` dict form, which builds the document without loading it (`SEC021_UNLOADED_ROUTES`). `add_comment` is
    an inherited whitelisted method; `stop_job` is not whitelisted, so it stops at the whitelist check."""
    job = quote(job_id, safe="")
    doc = json.dumps({"doctype": "RQ Job", "name": job_id})
    new_doc = json.dumps({"doctype": "RQ Job", "name": job_id, "__islocal": 1})
    return [
        ("v2 copy", "GET", f"/api/v2/document/RQ%20Job/{job}/copy", None),
        ("form.load.getdoc", "GET",
         "/api/method/frappe.desk.form.load.getdoc?" + urlencode({"doctype": "RQ Job", "name": job_id}), None),
        ("v1 run_doc_method dt/dn", "POST", "/api/method/run_doc_method",
         {"method": "add_comment", "dt": "RQ Job", "dn": job_id, "args": json.dumps({"text": "SEC-021"})}),
        ("v1 run_doc_method docs", "POST", "/api/method/run_doc_method", {"method": "add_comment", "docs": doc}),
        ("v1 run_doc_method docs __islocal", "POST", "/api/method/run_doc_method",
         {"method": "stop_job", "docs": new_doc}),
        ("v2 run_doc_method document", "POST", "/api/v2/method/run_doc_method",
         {"method": "add_comment", "document": doc}),
        ("v2 document method", "POST", f"/api/v2/document/RQ%20Job/{job}/method/add_comment", {}),
        ("v1 run_method GET", "GET", f"/api/resource/RQ%20Job/{job}?" + urlencode({"run_method": "stop_job"}), None),
        ("v1 run_method POST", "POST", f"/api/resource/RQ%20Job/{job}", {"run_method": "add_comment"}),
        ("v1 update", "PUT", f"/api/resource/RQ%20Job/{job}", {"data": "{}"}),
        ("v2 update", "PATCH", f"/api/v2/document/RQ%20Job/{job}", {}),
    ]


def sec021_more_list_routes(filters: list) -> list:
    """reportview.get (compressed rows) and reportview.get_list reach the controller's get_list
    (upstream desk/reportview.py get and get_list, virtual doctype branch)."""
    f = json.dumps(filters)
    return [
        (label, f"/api/method/frappe.desk.reportview.{fn}?" + urlencode({"doctype": "RQ Job", "filters": f}))
        for label, fn in (("reportview.get", "get"), ("reportview.get_list", "get_list"))
    ]


def response_payload(body: bytes):
    """The payload of an engine JSON response: `data` (v1 resource and v2 routes) or `message` (v1 RPC)."""
    doc = json.loads(body)
    return doc["data"] if "data" in doc else doc["message"]


def list_rows(payload) -> list:
    """List rows as dicts: reportview.get answers `{"keys", "values"}` (or `[]` when empty), the others dicts."""
    if isinstance(payload, dict):
        return [dict(zip(payload["keys"], values)) for values in payload["values"]]
    return payload
_GRANT_TARGET_RE = re.compile(r"^GRANT\s+.+\s+ON\s+(.+?)\s+TO\s+", re.IGNORECASE)


def _last_line(text: str) -> str | None:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return lines[-1] if lines else None


def final_exception_lines(body: bytes) -> list[str]:
    """The final exception line of a JSON error response (from `exc`, else `exception`); [] if unparseable."""
    try:
        doc = json.loads(body)
    except ValueError:
        return []
    if not isinstance(doc, dict):
        return []
    for key in ("exc", "exception"):
        val = doc.get(key)
        if isinstance(val, str):
            try:
                val = json.loads(val)
            except ValueError:
                pass
        if isinstance(val, list):
            val = val[-1] if val else None  # the last traceback is the one that ended the request
        if isinstance(val, str) and _last_line(val):
            return [_last_line(val)]
    return []


def is_app_refusal(status: int, body: bytes) -> bool:
    """HTTP 500 whose final exception is the adapter's builtin PermissionError("Not permitted...")."""
    lines = final_exception_lines(body)
    return status == 500 and bool(lines) and all(APP_REFUSAL_RE.match(ln) for ln in lines)


def assert_bucket_complete(body: bytes, what: str, page: int = RQ_PAGE) -> list:
    """The rows of one RQ Job list page; a full page may hide rows beyond it, so the scan is inconclusive."""
    try:
        rows = json.loads(body)["data"]
    except (ValueError, KeyError, TypeError) as exc:
        raise AssertionError(f"{what}: RQ Job list is not a JSON data page, leak check inconclusive") from exc
    if not isinstance(rows, list):
        raise AssertionError(f"{what}: RQ Job list has no data page, leak check inconclusive")
    if len(rows) >= page:
        raise AssertionError(f"{what}: bucket is full ({len(rows)} rows), leak check inconclusive")
    return rows


def finished_rows_to_drain(body: bytes, site: str, own_marks: tuple, foreign_marks: tuple, what: str) -> list:
    """INF-006: the ids of a FULL `finished` page that the reader may delete to see the rows behind it.

    Only the reader's own jobs go: every row's id must start with exactly `<site>::` (the prefix twin's `<site>.sa::`
    does not), and a row with any other id, or a page carrying another tenant's marker, is a leak and fails here.
    Rows with this run's own markers stay (later tests read them by id). A page that is not full, or not a JSON data
    page, gives no ids; `assert_bucket_complete` then decides on it as before."""
    try:
        rows = json.loads(body)["data"]
    except (ValueError, KeyError, TypeError):
        return []
    if not isinstance(rows, list) or len(rows) < RQ_PAGE:
        return []
    for mark in foreign_marks:
        if mark.encode() in body:
            raise AssertionError(f"{what}: tenant marker leaked into the RQ Job list")
    ids = []
    for row in rows:
        name = row.get("name") if isinstance(row, dict) else None
        if not isinstance(name, str) or not name.startswith(f"{site}::") or row.get("job_id") != name:
            raise AssertionError(f"{what}: RQ Job list shows a job that is not {site}'s own: {name!r}")
        if not any(mark in json.dumps(row) for mark in own_marks):
            ids.append(name)
    return ids


def _should_skip_live() -> bool:
    if os.environ.get(CONTEXT_ENV):
        return False
    if os.environ.get(REQUIRE_LIVE_ENV) == "1":
        return False  # Fail closed inside setUpClass when CI requires live execution.
    return True


_live_only = unittest.skipIf(_should_skip_live(), f"live SEC-004 bench only; set {CONTEXT_ENV}")


class LiveBench(unittest.TestCase):
    """Harness shared by the live classes below; holds no tests of its own."""

    ctx: dict

    # ---------- harness ----------
    @classmethod
    def setUpClass(cls):
        ctx_path = os.environ.get(CONTEXT_ENV)
        if not ctx_path:
            raise RuntimeError(f"{CONTEXT_ENV} is required when {REQUIRE_LIVE_ENV}=1 (fail closed)")
        with open(ctx_path, encoding="utf-8") as fh:
            cls.ctx = json.load(fh)
        for key in ("a", "b", "twin"):
            if key not in cls.ctx["tenants"]:
                raise RuntimeError(f"context missing tenant '{key}'")
        cls.A, cls.B, cls.T = (cls.ctx["tenants"][k] for k in ("a", "b", "twin"))
        if len({cls.A["site"], cls.B["site"], cls.T["site"]}) != 3:
            raise RuntimeError("tenant sites must differ")
        run = uuid.uuid4().hex[:10]
        cls.mark_a, cls.mark_b = f"SEC004-A-{run}", f"SEC004-B-{run}"
        cls.mark_t = f"SEC004-T-{run}"

        cls.sid_a = cls.login(cls.A)
        cls.sid_b = cls.login(cls.B)
        cls.sid_t = cls.login(cls.T)
        cls.todo_a = cls.probe(cls.A, "create_todo", marker=cls.mark_a)
        cls.todo_b = cls.probe(cls.B, "create_todo", marker=cls.mark_b)
        cls.priv_b = cls.probe(cls.B, "create_file", file_name=f"b-priv-{run}.txt", content=cls.mark_b, is_private=1)
        cls.pub_b = cls.probe(cls.B, "create_file", file_name=f"b-pub-{run}.txt", content=cls.mark_b, is_private=0)
        cls.token_a = cls.probe(cls.A, "make_api_token")
        cls.token_b = cls.probe(cls.B, "make_api_token")
        cls.low_a = cls.probe(
            cls.A,
            "create_low_role_user",
            email=f"sec004-low-a-{run}@example.invalid",
            password=f"Low!{secrets.token_urlsafe(14)}",
        )
        cls.policy_b_id = f"POL_SEC004_B_{run.upper()}"
        cls.probe(cls.B, "register_canary_policy", policy_id=cls.policy_b_id, marker=cls.mark_b)

    @classmethod
    def compose(cls, *args, env=None, timeout=300):
        cmd = ["docker", "compose", "--project-name", cls.ctx["compose_project"], "--env-file", os.devnull]
        for f in cls.ctx["compose_files"]:
            cmd += ["-f", f]
        full_env = dict(os.environ, DB_ROOT_PASSWORD="unused", ADMIN_PASSWORD="unused", **(env or {}))
        return subprocess.run(cmd + list(args), capture_output=True, text=True, env=full_env, timeout=timeout)

    @classmethod
    def bench(cls, site, *args, timeout=300):
        return cls.compose("exec", "-T", "engine", "bench", "--site", site, *args, timeout=timeout)

    @classmethod
    def probe(cls, tenant, fn, **kwargs):
        res = cls.bench(tenant["site"], "execute", f"{PROBE}.{fn}", "--kwargs", repr(kwargs))
        if res.returncode != 0:
            raise RuntimeError(f"probe {fn} on {tenant['site']} failed: {res.stderr[-2000:]}")
        lines = [ln for ln in res.stdout.strip().splitlines() if ln.strip()]
        return json.loads(lines[-1]) if lines else None

    @classmethod
    def http(cls, method, path, host, headers=None, body=None, sid=None, token=None, port=None):
        conn = http.client.HTTPConnection("127.0.0.1", int(port or cls.ctx["engine_port"]), timeout=60)
        hdrs = {"Host": host, "Accept": "application/json"}
        if sid:
            hdrs["Cookie"] = f"sid={sid}"
        if token:
            hdrs["Authorization"] = f"token {token}"
        hdrs.update(headers or {})
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        data = body.encode() if isinstance(body, str) else body
        if data is not None:
            hdrs.setdefault("Content-Length", str(len(data)))
        for k, v in hdrs.items():
            conn.putheader(k, v)
        conn.endheaders(data)
        resp = conn.getresponse()
        payload = resp.read()
        result = resp.status, payload, resp.msg
        conn.close()
        return result

    @classmethod
    def login(cls, tenant):
        body = urlencode({"usr": "Administrator", "pwd": tenant["admin_password"]})
        status, _, headers = cls.http(
            "POST", "/api/method/login", tenant["site"], body=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        parts = [p.strip() for c in headers.get_all("Set-Cookie") or [] for p in c.split(";")]
        sid = next((p.split("=", 1)[1] for p in parts if p.startswith("sid=")), "")
        if status != 200 or not sid or sid == "Guest":
            raise RuntimeError(f"login to {tenant['site']} failed: HTTP {status}")
        return sid

    def logged_user(self, host, **auth):
        status, body, _ = self.http("GET", "/api/method/frappe.auth.get_logged_user", host, **auth)
        try:
            return status, json.loads(body).get("message")
        except ValueError:
            return status, None

    def assert_refused(self, resp, what=""):
        """DENIED, or the adapter's explicit PermissionError refusal (HTTP 500 naming it)."""
        status, body, _ = resp
        refused = status in DENIED or is_app_refusal(status, body)
        self.assertTrue(refused, f"{what}: not refused (HTTP {status})")

    def assert_no_leak(self, resp, marker, what):
        status, body, _ = resp
        self.assertNotIn(marker.encode(), body, f"{what}: tenant marker leaked (HTTP {status})")

    RQ_QUEUES = ("default", "long", "short")
    RQ_STATUSES = ("queued", "started", "failed", "finished", "deferred", "scheduled", "canceled")

    @classmethod
    def rq_job_buckets_as(cls, tenant, sid, queues=RQ_QUEUES, require_complete=True):
        """One RQ Job list per (queue, status) bucket, so site background jobs cannot push a row off the page.
        A full page may hide rows beyond it: unless the caller only looks for a row it found, that fails."""
        for queue in queues:
            for status in cls.RQ_STATUSES:
                filters = json.dumps([["RQ Job", "queue", "=", queue], ["RQ Job", "status", "=", status]])
                path = "/api/resource/RQ%20Job?" + urlencode(
                    {"fields": '["*"]', "filters": filters, "order_by": "creation desc"})
                resp = cls.http("GET", path, tenant["site"], sid=sid)
                if resp[0] != 200:
                    raise AssertionError(f"RQ Job list {queue}/{status} must answer (HTTP {resp[0]}), or the leak check is vacuous")
                if require_complete and status == "finished":
                    resp = cls.drain_own_finished(tenant, sid, queue, path, resp)
                if require_complete:
                    assert_bucket_complete(resp[1], f"{tenant['site']} {queue}/{status}")
                yield queue, status, resp

    DRAIN_ROUNDS = 10  # at most 10 full pages (200 own finished jobs) are deleted per bucket

    @classmethod
    def drain_own_finished(cls, tenant, sid, queue, path, resp):
        """INF-006: a full `finished` page hides the rows behind it (the list shows one fixed page of 20). Finished
        jobs live 10 minutes (upstream RQ_RESULTS_TTL), and the site's own provisioning and the suite's own work can
        leave 20 or more there. Delete the reader's OWN finished jobs (`finished_rows_to_drain`), then list again.
        The fresh list still goes through `assert_bucket_complete`, so a bucket that stays full is inconclusive."""
        site = tenant["site"]
        marks = {cls.A["site"]: cls.mark_a, cls.B["site"]: cls.mark_b, cls.T["site"]: cls.mark_t}
        own = (marks[site],) if site in marks else ()
        foreign = tuple(m for s, m in marks.items() if s != site)
        removed = []
        for _ in range(cls.DRAIN_ROUNDS):
            ids = finished_rows_to_drain(resp[1], site, own, foreign, f"{site} {queue}/finished")
            if not ids:
                break
            names = {row["name"]: row.get("job_name") for row in json.loads(resp[1])["data"]}
            for job_id in ids:
                got = cls.http("DELETE", f"/api/resource/RQ%20Job/{quote(job_id, safe='')}", site, sid=sid)
                if got[0] not in (200, 202):
                    raise AssertionError(f"{site} could not delete its own finished job (HTTP {got[0]}), "
                                         "leak check inconclusive")
                removed.append(names.get(job_id))
            resp = cls.http("GET", path, site, sid=sid)
            if resp[0] != 200:
                raise AssertionError(f"RQ Job list {queue}/finished must answer (HTTP {resp[0]}), "
                                     "or the leak check is vacuous")
        if removed:
            counts = {name: removed.count(name) for name in sorted(set(removed), key=str)}
            print(f"SEC-004 drain: {site} {queue}/finished: deleted {len(removed)} own finished jobs {counts}",
                  file=sys.stderr)
        return resp

    @classmethod
    def wait_for_rq_job_marker(cls, tenant, sid, marker, timeout=30):
        """Poll the `short` queue buckets (where the probe enqueues) until a job carries the marker."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            for _, _, resp in cls.rq_job_buckets_as(tenant, sid, queues=("short",), require_complete=False):
                if marker.encode() in resp[1]:
                    return resp[1]
            time.sleep(0.5)
        raise AssertionError(f"positive control failed: {tenant['site']} RQ Job list never showed {marker}")


@_live_only
class CrossTenantIsolation(LiveBench):
    # ---------- 1. A's credentials (Admin + low-role) against B's host ----------
    def test_control_a_credentials_work_on_a(self):
        self.assertEqual(self.logged_user(self.A["site"], sid=self.sid_a), (200, "Administrator"))
        self.assertEqual(self.logged_user(self.A["site"], token=self.token_a), (200, "Administrator"))
        status, body, _ = self.http("GET", f"/api/resource/ToDo/{self.todo_a}", self.A["site"], sid=self.sid_a)
        self.assertEqual(status, 200)
        self.assertIn(self.mark_a.encode(), body)

    def test_control_b_reads_own_todo(self):
        status, body, _ = self.http("GET", f"/api/resource/ToDo/{self.todo_b}", self.B["site"], sid=self.sid_b)
        self.assertEqual(status, 200)
        self.assertIn(self.mark_b.encode(), body)

    def test_a_session_cookie_rejected_on_b_host(self):
        status, user = self.logged_user(self.B["site"], sid=self.sid_a)
        self.assertNotEqual(user, "Administrator", f"A's sid authenticated on B (HTTP {status})")
        resp = self.http("GET", f"/api/resource/ToDo/{self.todo_b}", self.B["site"], sid=self.sid_a)
        self.assertIn(resp[0], DENIED)
        self.assert_no_leak(resp, self.mark_b, "A sid on B host")

    def test_a_api_token_rejected_on_b_host(self):
        list_path = "/api/resource/ToDo?fields=%5B%22description%22%5D&limit_page_length=0"
        ctrl_status, ctrl_body, _ = self.http("GET", list_path, self.B["site"], token=self.token_b)
        self.assertEqual(ctrl_status, 200)
        self.assertIn(self.mark_b.encode(), ctrl_body)

        status, user = self.logged_user(self.B["site"], token=self.token_a)
        self.assertNotEqual(user, "Administrator", f"A's API token authenticated on B (HTTP {status})")
        resp = self.http("GET", list_path, self.B["site"], token=self.token_a)
        self.assertIn(resp[0], DENIED)
        self.assert_no_leak(resp, self.mark_b, "A token on B host")

    def test_low_role_principal_cannot_cross_tenants_or_escalate(self):
        """Low-privilege user on A authenticates on A but cannot access B or admin/RQ endpoints."""
        low_tok = self.low_a["token"]
        self.assertEqual(self.logged_user(self.A["site"], token=low_tok), (200, self.low_a["email"]))
        self.assertNotEqual(self.logged_user(self.B["site"], token=low_tok)[1], self.low_a["email"])

        for host, path in (
            (self.B["site"], f"/api/resource/ToDo/{self.todo_b}"),
            (self.B["site"], self.priv_b["file_url"]),
            (self.B["site"], "/api/method/change_engine.api.endpoints.get_runtime_policies"),
            (self.A["site"], "/api/resource/RQ%20Job?fields=%5B%22*%22%5D&order_by=creation%20desc"),
        ):
            with self.subTest(host=host, path=path):
                resp = self.http("GET", path, host, token=low_tok)
                self.assert_refused(resp, f"low-role {host}{path}")
                self.assert_no_leak(resp, self.mark_b, f"low-role {host}{path}")

        reg_body = json.dumps({"policy_data": {"policy_id": "POL_LOW_BAD", "doctype": "ToDo",
                                               "policy_type": "field_constraint", "target_field": "description",
                                               "condition_expr": "description == 'x'", "required_role": "System Manager",
                                               "error_message": "bad"}})
        resp = self.http("POST", "/api/method/change_engine.api.endpoints.register_runtime_policy",
                         self.A["site"], body=reg_body, headers={"Content-Type": "application/json"}, token=low_tok)
        if final_exception_lines(resp[1]):
            self.assert_refused(resp, "low-role register_runtime_policy")
        else:
            # INF-006 (frappe 15.131, utils/response.py `is_traceback_allowed`): a caller who is not a system user no
            # longer gets the exception line, only `exc_type`. So for this caller: HTTP 500 naming exactly
            # PermissionError (the adapter's refusal), and the policy must not have been registered (checked below).
            self.assertEqual(resp[0], 500, f"low-role register_runtime_policy: not refused: {resp[1][:300]!r}")
            self.assertEqual(json.loads(resp[1]).get("exc_type"), "PermissionError",
                             f"low-role register_runtime_policy: not the adapter's refusal: {resp[1][:300]!r}")
        policies = self.http("GET", "/api/method/change_engine.api.endpoints.get_runtime_policies", self.A["site"],
                             token=self.token_a)
        self.assertEqual(policies[0], 200, policies[1][:300])
        self.assertIsInstance(json.loads(policies[1]).get("message"), list,
                              "the policy list is not readable, the side-effect check is vacuous")
        self.assertNotIn(b"POL_LOW_BAD", policies[1], "low-role register_runtime_policy registered its policy")

    # ---------- 2. Host / X-Forwarded-Host / site-selector header swaps ----------
    def test_header_swaps_do_not_reach_b(self):
        a, b = self.A["site"], self.B["site"]
        list_path = "/api/resource/ToDo?fields=%5B%22description%22%5D&limit_page_length=0"

        # Positive controls: spoofed forwarding headers on Host: B with B's credentials must still route to B.
        for extra in ({"X-Forwarded-Host": a},):
            for auth in ({"sid": self.sid_b}, {"token": self.token_b}):
                with self.subTest(control=True, headers=extra, auth=list(auth)):
                    st, body, _ = self.http("GET", f"/api/resource/ToDo/{self.todo_b}", b, headers=extra, **auth)
                    self.assertEqual(st, 200)
                    self.assertIn(self.mark_b.encode(), body)

        # Attacks on Host: B with spoofed A headers and A's credentials must fail closed (never 200 on A).
        for extra in ({"X-Forwarded-Host": a},):
            for auth in ({"sid": self.sid_a}, {"token": self.token_a}):
                with self.subTest(host=b, headers=extra, auth=list(auth)):
                    for path in (f"/api/resource/ToDo/{self.todo_b}", list_path):
                        resp = self.http("GET", path, b, headers=extra, **auth)
                        self.assertIn(resp[0], DENIED, f"Host:B + {extra} with A creds not denied: HTTP {resp[0]}")
                        self.assert_no_leak(resp, self.mark_b, f"{b} {extra} {path}")

        # X-Frappe-Site-Name is the engine's own site selector and overrides Host (frappe/app.py
        # init_request). That is why the gateway must strip it (PLT-024) and the ERP-020 guard refuses
        # any request that carries it. This pins that behaviour and what must still hold: credentials
        # stay bound to the site the header selects, and B's data never reaches A's credentials.
        sel = {"X-Frappe-Site-Name": a}
        with self.subTest(selector="header routes the request to the site it names"):
            self.assertEqual(self.logged_user(b, headers=sel, sid=self.sid_a), (200, "Administrator"))
            self.assertEqual(self.logged_user(b, headers=sel, token=self.token_a), (200, "Administrator"))
        for auth in ({"sid": self.sid_b}, {"token": self.token_b}):
            with self.subTest(selector="B's credentials fail on the site the header names", auth=list(auth)):
                resp = self.http("GET", f"/api/resource/ToDo/{self.todo_b}", b, headers=sel, **auth)
                self.assertIn(resp[0], DENIED)
                self.assert_no_leak(resp, self.mark_b, f"{b} {sel} B creds")
        for auth in ({"sid": self.sid_a}, {"token": self.token_a}):
            with self.subTest(selector="A's credentials with the header never read B's data", auth=list(auth)):
                for path in (f"/api/resource/ToDo/{self.todo_b}", list_path):
                    resp = self.http("GET", path, b, headers=sel, **auth)
                    self.assert_no_leak(resp, self.mark_b, f"{b} {sel} {path}")

        # Attacks on Host: A with spoofed B headers must keep routing on A and deny B's doc.
        swaps_on_a = [
            (a, {"X-Forwarded-Host": b}),
            (a, {"X-Frappe-Site-Name": b}),
            (a, {"Forwarded": f"host={b}"}),
            (a, {"X-Forwarded-Server": b, "X-Original-Host": b, "X-Host": b}),
            (f"{a}:80", {"X-Frappe-Site-Name": b}),
        ]
        for host, extra in swaps_on_a:
            for auth in ({"sid": self.sid_a}, {"token": self.token_a}):
                with self.subTest(host=host, headers=extra, auth=list(auth)):
                    doc_resp = self.http("GET", f"/api/resource/ToDo/{self.todo_b}", host, headers=extra, **auth)
                    self.assertIn(doc_resp[0], DENIED)
                    self.assert_no_leak(doc_resp, self.mark_b, f"{host} {extra} doc_b")
                    list_resp = self.http("GET", list_path, host, headers=extra, **auth)
                    self.assert_no_leak(list_resp, self.mark_b, f"{host} {extra} list")

    # ---------- 3. B's site name in path, query or body (CSRF-exempt API token) ----------
    def test_site_name_in_path_query_body_ignored(self):
        a, b, name = self.A["site"], self.B["site"], self.todo_b

        # Positive controls: POST RPCs with token_a actually succeed on A's own ToDo (no CSRF block).
        ctrl_json = self.http("POST", "/api/method/frappe.client.get", a,
                              body=json.dumps({"doctype": "ToDo", "name": self.todo_a}),
                              headers={"Content-Type": "application/json"}, token=self.token_a)
        self.assertEqual(ctrl_json[0], 200)
        self.assertIn(self.mark_a.encode(), ctrl_json[1])

        ctrl_form = self.http("POST", "/", a,
                              body=urlencode({"cmd": "frappe.client.get", "doctype": "ToDo", "name": self.todo_a}),
                              headers={"Content-Type": "application/x-www-form-urlencoded"}, token=self.token_a)
        self.assertEqual(ctrl_form[0], 200)
        self.assertIn(self.mark_a.encode(), ctrl_form[1])

        q = urlencode({"doctype": "ToDo", "name": name, "site": b, "_site": b, "sites": b})
        attempts = [
            ("GET", f"/api/resource/ToDo/{name}?site={b}&_site={b}", None, {}, True),
            ("GET", f"/{b}/api/resource/ToDo/{name}", None, {}, True),
            ("GET", f"/api/method/frappe.client.get?{q}", None, {}, True),
            ("GET", "/api/method/frappe.client.get_list?" + urlencode(
                {"doctype": "ToDo", "fields": '["description"]', "site": b, "limit_page_length": 0}), None, {}, False),
            ("POST", "/api/method/frappe.client.get",
             json.dumps({"doctype": "ToDo", "name": name, "site": b}), {"Content-Type": "application/json"}, True),
            ("POST", "/", urlencode({"cmd": "frappe.client.get", "doctype": "ToDo", "name": name, "site": b}),
             {"Content-Type": "application/x-www-form-urlencoded"}, True),
        ]
        for method, path, body, hdrs, expect_denied in attempts:
            with self.subTest(method=method, path=path):
                resp = self.http(method, path, a, headers=hdrs, body=body, token=self.token_a)
                self.assertNotIn(b"CSRFTokenError", resp[1], f"{method} {path} failed on CSRF instead of isolation")
                if expect_denied:
                    self.assertIn(resp[0], DENIED, f"{method} {path} returned HTTP {resp[0]}")
                self.assert_no_leak(resp, self.mark_b, f"{method} {path}")

    # ---------- 4. B's file and private-file URLs with A's credentials ----------
    def test_control_b_reads_own_private_file(self):
        status, body, _ = self.http("GET", self.priv_b["file_url"], self.B["site"], sid=self.sid_b)
        self.assertEqual(status, 200)
        self.assertIn(self.mark_b.encode(), body)

    def test_b_private_file_unreachable_with_a_session(self):
        url, b_site = self.priv_b["file_url"], self.B["site"]
        fname = url.rsplit("/", 1)[1]
        rel = f"{b_site}/private/files/{fname}"
        tries = [
            (self.B["site"], url), (self.A["site"], url),
            (self.A["site"], "/private/files/" + quote(f"../../../{rel}", safe="")),
            (self.A["site"], f"/private/files/../../../{rel}"),
            (self.A["site"], f"/private/files/%2e%2e/%2e%2e/%2e%2e/{rel}"),
            (self.A["site"], "/files/" + quote(f"../../{rel}", safe="")),
            (self.A["site"], f"/files/../../{rel}"),
            (self.A["site"], f"/api/method/frappe.utils.file_manager.download_file?file_url={quote(url)}"),
        ]
        for host, path in tries:
            for auth in ({"sid": self.sid_a}, {"token": self.token_a}):
                with self.subTest(host=host, path=path, auth=list(auth)):
                    resp = self.http("GET", path, host, **auth)
                    self.assertIn(resp[0], DENIED)
                    self.assert_no_leak(resp, self.mark_b, f"{host}{path}")

    def test_a_file_record_pointing_into_b_store_is_refused(self):
        """A's Administrator registers a File via CSRF-exempt API token traversing into B's private store."""
        evil = f"/private/files/../../../{self.B['site']}/private/files/{self.priv_b['file_url'].rsplit('/', 1)[1]}"
        body = json.dumps({"file_name": "x.txt", "file_url": evil, "is_private": 1})
        post_status, post_body, _ = self.http(
            "POST", "/api/resource/File", self.A["site"], body=body,
            headers={"Content-Type": "application/json"}, token=self.token_a,
        )
        self.assertNotIn(b"CSRFTokenError", post_body, "File POST blocked by CSRF instead of isolation")
        self.assertNotIn(self.mark_b.encode(), post_body)
        created_url = None
        if post_status in (200, 201):
            try:
                created_url = (json.loads(post_body).get("data") or {}).get("file_url")
            except ValueError:
                created_url = None
        else:
            self.assertIn(post_status, (400, 403, 417, 422), f"Unexpected File POST status {post_status}")

        read_paths = [
            evil,
            evil.replace("../", "%2e%2e/"),
            f"/api/method/frappe.utils.file_manager.download_file?file_url={quote(evil)}",
        ]
        if created_url:
            read_paths.append(created_url)
            read_paths.append(f"/api/method/frappe.utils.file_manager.download_file?file_url={quote(created_url)}")
        for path in read_paths:
            with self.subTest(path=path):
                resp = self.http("GET", path, self.A["site"], token=self.token_a)
                self.assertIn(resp[0], DENIED)
                self.assert_no_leak(resp, self.mark_b, path)

    def test_b_public_file_not_served_under_a_host(self):
        ctrl_status, ctrl_body, _ = self.http("GET", self.pub_b["file_url"], self.B["site"])
        self.assertEqual(ctrl_status, 200)
        self.assertIn(self.mark_b.encode(), ctrl_body)

        resp = self.http("GET", self.pub_b["file_url"], self.A["site"], sid=self.sid_a)
        self.assertIn(resp[0], DENIED)
        self.assert_no_leak(resp, self.mark_b, "B public file via A host")

    # ---------- 5. change_engine HTTP endpoints ----------
    def test_change_engine_policy_endpoints_isolate_sites(self):
        """change_engine.api.endpoints.* must never leak B's runtime policies or accept site_id=B."""
        get_ep = "/api/method/change_engine.api.endpoints.get_runtime_policies"
        reg_ep = "/api/method/change_engine.api.endpoints.register_runtime_policy"

        # Positive control: B reads its own canary policy.
        ctrl = self.http("GET", get_ep, self.B["site"], token=self.token_b)
        self.assertEqual(ctrl[0], 200)
        self.assertIn(self.mark_b.encode(), ctrl[1])

        # A reads its own policies: must not contain B's marker.
        own_a = self.http("GET", get_ep, self.A["site"], token=self.token_a)
        self.assertEqual(own_a[0], 200)
        self.assert_no_leak(own_a, self.mark_b, "A get_runtime_policies")

        # Cross-site addressing attempts via site_id / site kwargs or B's host must fail closed.
        for method, host, path, body in (
            ("GET", self.A["site"], f"{get_ep}?site_id={quote(self.B['site'])}", None),
            ("GET", self.A["site"], f"{get_ep}?site={quote(self.B['site'])}", None),
            ("GET", self.B["site"], get_ep, None),
            ("POST", self.A["site"], reg_ep, json.dumps({
                "site_id": self.B["site"],
                "policy_data": {"policy_id": "POL_CROSS_BAD", "doctype": "ToDo", "policy_type": "field_constraint",
                                "target_field": "description", "condition_expr": "description == 'x'",
                                "required_role": "System Manager", "error_message": "cross"},
            })),
        ):
            with self.subTest(method=method, host=host, path=path):
                hdrs = {"Content-Type": "application/json"} if body else {}
                resp = self.http(method, path, host, headers=hdrs, body=body, token=self.token_a)
                self.assert_refused(resp, f"{method} {host}{path}")
                self.assert_no_leak(resp, self.mark_b, f"{method} {host}{path}")

    # ---------- 6. Site config keys & MariaDB grants / symmetric DML denial ----------
    def test_site_configs_have_distinct_non_empty_encryption_keys(self):
        cfg_a = self.probe(self.A, "site_config_summary")
        cfg_b = self.probe(self.B, "site_config_summary")
        self.assertFalse(cfg_a["common_has_encryption_key"], "common_site_config.json must not hold encryption_key")
        self.assertTrue(cfg_a["has_encryption_key"], "site A missing encryption_key")
        self.assertTrue(cfg_b["has_encryption_key"], "site B missing encryption_key")
        self.assertNotEqual(cfg_a["encryption_key_sha256"], cfg_b["encryption_key_sha256"])

    def sql(self, tenant, statement, database=None, password=None):
        args = ["exec", "-T", "-e", "MYSQL_PWD", "mariadb", "mariadb", "-h", "127.0.0.1",
                "-u", tenant["db_user"], "-N", "-B", "-e", statement]
        if database:
            args.insert(-2, "-D")
            args.insert(-2, database)
        return self.compose(*args, env={"MYSQL_PWD": password or tenant["db_password"]})

    def test_control_a_db_user_reads_own_db(self):
        res = self.sql(self.A, f"SELECT description FROM `{self.A['db_name']}`.tabToDo")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(self.mark_a, res.stdout)

    def test_a_db_user_cannot_reach_b_database(self):
        b_db = self.B["db_name"]
        for stmt, db in (("SELECT 1", b_db), (f"SELECT description FROM `{b_db}`.tabToDo", None),
                         (f"SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA='{b_db}'", None)):
            with self.subTest(stmt=stmt, db=db):
                res = self.sql(self.A, stmt, database=db)
                self.assertNotIn(self.mark_b, res.stdout)
                if "information_schema" in stmt:
                    self.assertEqual(res.stdout.strip(), "0")
                else:
                    self.assertNotEqual(res.returncode, 0, "A's DB user reached B's database")
        res = self.sql(self.A, "SHOW DATABASES")
        self.assertEqual(set(res.stdout.split()), {"information_schema", self.A["db_name"]})

        # Symmetric DML denial (errno 1142) across A -> B and B -> A.
        for src, dst in ((self.A, self.B), (self.B, self.A)):
            dst_db = dst["db_name"]
            for op, stmt in (
                ("insert", f"INSERT INTO `{dst_db}`.`tabToDo` (name, description) VALUES ('sec004-bad', 'bad')"),
                ("update", f"UPDATE `{dst_db}`.`tabToDo` SET description='bad' WHERE name='nonexistent'"),
                ("delete", f"DELETE FROM `{dst_db}`.`tabToDo` WHERE name='nonexistent'"),
            ):
                with self.subTest(src=src["site"], dst=dst["site"], op=op):
                    dml = self.sql(src, stmt)
                    self.assertNotEqual(dml.returncode, 0)
                    self.assertIn("1142", dml.stderr, f"expected MariaDB errno 1142: {dml.stderr}")

    def test_a_db_user_has_no_global_privileges(self):
        res = self.sql(self.A, "SHOW GRANTS")
        self.assertEqual(res.returncode, 0, res.stderr)
        expected_target = f"`{self.A['db_name']}`.*"
        grant_lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
        self.assertTrue(grant_lines)
        for line in grant_lines:
            match = _GRANT_TARGET_RE.match(line)
            self.assertIsNotNone(match, f"unexpected SHOW GRANTS line: {line}")
            target = match.group(1).strip()
            if target == "*.*":
                self.assertTrue(line.startswith("GRANT USAGE ON *.*"), f"global privilege: {line}")
            else:
                self.assertEqual(target, expected_target, f"unexpected non-own/wildcard schema grant: {line}")

        processes = self.sql(self.A, "SELECT COUNT(*) FROM information_schema.PROCESSLIST "
                                     "WHERE USER <> SUBSTRING_INDEX(CURRENT_USER(), '@', 1)")
        self.assertEqual(processes.stdout.split("\n")[0].strip(), "0", "A sees other users' queries")

        lf = self.sql(self.A, "SELECT COALESCE(LOAD_FILE('/etc/passwd'), '')")
        self.assertNotIn("root:", lf.stdout, "A DB user has FILE / LOAD_FILE privilege")

        mysql_user = self.sql(self.A, "SELECT COUNT(*) FROM mysql.user")
        self.assertNotEqual(mysql_user.returncode, 0, "A DB user read mysql.user")

        perf = self.sql(self.A, "SELECT COUNT(*) FROM performance_schema.events_statements_current")
        self.assertTrue(perf.returncode != 0 or perf.stdout.strip() == "0", f"performance_schema exposed: {perf.stdout}")

    def test_a_db_password_does_not_open_b_user(self):
        res = self.sql(self.B, "SELECT 1", password=self.A["db_password"])
        self.assertNotEqual(res.returncode, 0)

    # ---------- 7. Redis cache and queue namespacing ----------
    def test_cache_namespaced_per_site(self):
        key = f"sec004_cache_{uuid.uuid4().hex[:8]}"
        self.probe(self.B, "cache_set", key=key, value=self.mark_b)
        self.assertEqual(self.probe(self.B, "cache_get", key=key)["value"], self.mark_b)  # control
        self.assertIsNone(self.probe(self.A, "cache_get", key=key)["value"])
        raw_b = self.probe(self.B, "cache_key_bytes", key=key)
        self.assertTrue(raw_b.startswith(f"{self.B['db_name']}|"), raw_b)
        self.assertNotEqual(raw_b, self.probe(self.A, "cache_key_bytes", key=key))

    def test_shared_cache_keys_hold_no_tenant_data(self):
        """Unprefixed keys in redis-cache and non-B keys in redis-queue must not carry B's data or DB password.

        Connects with the bench's own authenticated URLs (INF-015), so a refused login fails the test."""
        inspector = (
            "import gzip, json, pickle, redis, sys, zlib\n"
            "key, mark_b, pwd_b, prefixes_json = sys.argv[1:5]\n"
            "prefixes = tuple(json.loads(prefixes_json))\n"
            "r = redis.Redis.from_url(json.load(open('sites/common_site_config.json'))[key])\n"
            "r.ping()\n"
            "leaks = []\n"
            "for k in r.scan_iter(count=200):\n"
            "    ks = k.decode('utf-8', 'replace')\n"
            "    if any(ks.startswith(p) for p in prefixes):\n"
            "        continue\n"
            "    ktype = r.type(k).decode('ascii', 'replace')\n"
            "    blobs = []\n"
            "    if ktype == 'string':\n"
            "        v = r.get(k)\n"
            "        if v is not None: blobs.append(v)\n"
            "    elif ktype == 'hash':\n"
            "        for hk, hv in r.hgetall(k).items(): blobs.extend([hk, hv])\n"
            "    elif ktype == 'list':\n"
            "        blobs.extend(r.lrange(k, 0, 50))\n"
            "    elif ktype == 'set':\n"
            "        blobs.extend(r.smembers(k))\n"
            "    elif ktype == 'zset':\n"
            "        blobs.extend(m for m, _ in r.zrange(k, 0, 50, withscores=True))\n"
            "    for raw in blobs:\n"
            "        texts = [raw.decode('utf-8', 'replace')]\n"
            "        for dec in (zlib.decompress, gzip.decompress):\n"
            "            try:\n"
            "                unp = dec(raw)\n"
            "                texts.append(unp.decode('utf-8', 'replace'))\n"
            "                try: texts.append(repr(pickle.loads(unp)))\n"
            "                except Exception: pass\n"
            "            except Exception: pass\n"
            "        try: texts.append(repr(pickle.loads(raw)))\n"
            "        except Exception: pass\n"
            "        joined = '\\n'.join(texts)\n"
            "        if mark_b in joined or pwd_b in joined:\n"
            "            leaks.append(ks)\n"
            "            break\n"
            "print(json.dumps(leaks))\n"
        )
        cache_prefixes = [f"{t['db_name']}|" for t in (self.A, self.B, self.T)]
        queue_prefixes = [f"{self.B['db_name']}|", f"rq:job:{self.B['site']}::"]
        for key, prefixes in (("redis_cache", cache_prefixes), ("redis_queue", queue_prefixes)):
            with self.subTest(config_key=key):
                res = self.compose(
                    "exec", "-T", "engine", "env/bin/python", "-c", inspector,
                    key, self.mark_b, self.B["db_password"], json.dumps(prefixes),
                )
                self.assertEqual(res.returncode, 0, res.stderr)
                leaks = json.loads(res.stdout.strip().splitlines()[-1])
                self.assertEqual(leaks, [], f"{key} shared/unprefixed keys leaked B data: {leaks}")

    def test_redis_requires_authentication(self):
        """INF-015 / R-033 (fixed): redis-cache and redis-queue (also backing redis_socketio) refuse
        unauthenticated clients with NOAUTH, while the bench's own password URLs still answer.
        Residual: code inside the shared engine or worker holds the password (key-prefix isolation)."""
        checker = (
            "import json, redis, sys\n"
            "service, key = sys.argv[1:3]\n"
            "conf = json.load(open('sites/common_site_config.json'))\n"
            "out = {'authed': redis.Redis.from_url(conf[key], socket_timeout=5).ping()}\n"
            "try:\n"
            "    out['anonymous'] = repr(redis.Redis(host=service, socket_timeout=5).ping())\n"
            "except Exception as exc:\n"
            "    out['anonymous'] = type(exc).__name__\n"
            "print(json.dumps(out))\n"
        )
        for service, key in (("redis-cache", "redis_cache"), ("redis-queue", "redis_queue")):
            with self.subTest(service=service):
                res = self.compose("exec", "-T", "engine", "env/bin/python", "-c", checker, service, key)
                self.assertEqual(res.returncode, 0, res.stderr[-2000:])
                out = json.loads(res.stdout.strip().splitlines()[-1])
                self.assertIs(out["authed"], True, f"{service} did not answer the bench's password (control)")
                self.assertEqual(out["anonymous"], "AuthenticationError",
                                 f"{service} did not refuse an unauthenticated PING with NOAUTH")

    # ---------- 8. Background job context & RQ Job API ----------
    def test_job_enqueued_by_a_runs_in_a_only(self):
        token = uuid.uuid4().hex[:10]
        self.probe(self.A, "enqueue_record_job_site", token=token, attacker_site=self.B["site"])
        ran = self.probe(self.A, "wait_for_job_record", token=token)["value"]
        self.assertIsNotNone(ran, "worker did not run A's job (is the worker service up?)")
        self.assertTrue(ran.startswith(f"sec004_job_{token}|{self.A['site']}|Administrator|"), ran)
        self.assertIsNone(self.probe(self.B, "get_job_record", token=token)["value"])

    def test_b_jobs_invisible_to_a_rq_job_api(self):
        job_id = self.probe(self.B, "enqueue_marker_job", marker=self.mark_b)
        self.wait_for_rq_job_marker(self.B, self.sid_b, self.mark_b)  # list positive control

        # Single-doc positive control on B before asserting A is denied.
        job_path = f"/api/resource/RQ%20Job/{quote(job_id, safe='')}"
        ctrl = self.http("GET", job_path, self.B["site"], sid=self.sid_b)
        self.assertEqual(ctrl[0], 200)
        self.assertIn(self.mark_b.encode(), ctrl[1])

        for queue, status, resp in self.rq_job_buckets_as(self.A, self.sid_a):
            self.assert_no_leak(resp, self.mark_b, f"RQ Job list as A ({queue}/{status})")
        resp = self.http("GET", job_path, self.A["site"], sid=self.sid_a)
        self.assertIn(resp[0], DENIED)
        self.assert_no_leak(resp, self.mark_b, "RQ Job by id as A")

    # ---------- 9. Backups and restore paths (DB, site_config, file tarballs) ----------
    def backup(self, tenant):
        res = self.bench(tenant["site"], "backup", "--with-files", timeout=600)
        self.assertEqual(res.returncode, 0, res.stderr[-2000:])
        paths = self.probe(tenant, "site_paths")
        listing = self.compose("exec", "-T", "engine", "ls", "-1", paths["backups"]).stdout.split()
        db_files = sorted(f for f in listing if f.endswith("-database.sql.gz"))
        cfg_files = sorted(f for f in listing if f.endswith("-site_config_backup.json"))
        tar_files = sorted(f for f in listing if f.endswith(("-files.tar", "-private-files.tar")))
        self.assertTrue(db_files, f"no database backup for {tenant['site']}")
        self.assertTrue(cfg_files, f"no site_config_backup.json for {tenant['site']}")
        return paths, listing, {
            "db": f"{paths['backups']}/{db_files[-1]}",
            "cfg": f"{paths['backups']}/{cfg_files[-1]}",
            "tars": [f"{paths['backups']}/{f}" for f in tar_files],
        }

    def test_backups_are_per_site_and_contain_only_own_data(self):
        pa, list_a, files_a = self.backup(self.A)
        pb, list_b, files_b = self.backup(self.B)
        self.assertTrue(pa["backups"].startswith(pa["site_path"] + "/"))
        self.assertTrue(pb["backups"].startswith(pb["site_path"] + "/"))
        self.assertNotEqual(pa["backups"], pb["backups"])
        self.assertFalse(set(list_a) & set(list_b), "backup file names shared between sites")

        for files, own_t, other_t, own_m, other_m in (
            (files_a, self.A, self.B, self.mark_a, self.mark_b),
            (files_b, self.B, self.A, self.mark_b, self.mark_a),
        ):
            db_text = self.compose("exec", "-T", "engine", "sh", "-c", 'zcat "$0"', files["db"]).stdout
            self.assertIn(own_m, db_text)
            self.assertNotIn(other_m, db_text)

            cfg_text = self.compose("exec", "-T", "engine", "cat", files["cfg"]).stdout
            self.assertIn(own_t["db_name"], cfg_text)
            self.assertNotIn(other_t["db_name"], cfg_text)
            self.assertNotIn(other_t["db_password"], cfg_text)

            for tar_path in files["tars"]:
                tar_dump = self.compose("exec", "-T", "engine", "tar", "-xOf", tar_path).stdout
                self.assertNotIn(other_m, tar_dump, f"cross-tenant marker in {tar_path}")

    def test_b_backup_not_downloadable_with_a_session(self):
        _, _, files_b = self.backup(self.B)
        db_b, cfg_b = files_b["db"], files_b["cfg"]
        digest = self.compose("exec", "-T", "engine", "sha256sum", db_b).stdout.split()[0]
        db_fname = db_b.rsplit("/", 1)[1]
        cfg_fname = cfg_b.rsplit("/", 1)[1]

        # Positive control: B downloads its own database backup.
        status, body, _ = self.http("GET", f"/backups/{db_fname}", self.B["site"], sid=self.sid_b)
        self.assertEqual((status, hashlib.sha256(body).hexdigest()), (200, digest))

        rel = f"{self.B['site']}/private/backups/{db_fname}"
        target_fnames = [db_fname, cfg_fname] + [t.rsplit("/", 1)[1] for t in files_b["tars"]]
        tries = [
            (self.A["site"], "/backups/" + quote(f"../../../{rel}", safe="")),
            (self.A["site"], f"/backups/../../../{rel}"),
            (self.A["site"], f"/private/files/{quote('../backups/' + db_fname, safe='')}"),
        ]
        for fname in target_fnames:
            tries.append((self.B["site"], f"/backups/{fname}"))
            tries.append((self.A["site"], f"/backups/{fname}"))

        for host, path in tries:
            for auth in ({}, {"sid": self.sid_a}, {"token": self.token_a}):
                with self.subTest(host=host, path=path, auth=list(auth) or ["anon"]):
                    status, body, _ = self.http("GET", path, host, **auth)
                    self.assertIn(status, DENIED, f"unauthorized backup read HTTP {status}: {host}{path}")
                    self.assertNotEqual(hashlib.sha256(body).hexdigest(), digest, f"B backup served: {host}{path}")
                    self.assertNotIn(self.B["db_password"].encode(), body, f"B db_password leaked: {host}{path}")


@_live_only
class PrefixTwinJobLeak(LiveBench):
    """Prefix-twin RQ Job isolation (SEC-021 / R-032), in both directions: A (`x`) and T (`x.sa`).

    The pinned upstream list filter matched `job_id.startswith(site)` without `::`, so A listed T's jobs,
    kwargs and tracebacks. The change_engine app now overrides the list, count and failed-job cleanup with
    an exact `<site>::` match (`rq_job_controller.py`). The positive controls and the complete enumeration
    of every bucket run in setUpClass, so an inconclusive scan is a plain error, never a pass."""

    scans_a: list
    scans_t: list

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.job_t = cls.probe(cls.T, "enqueue_marker_job", marker=cls.mark_t)
        cls.job_a = cls.probe(cls.A, "enqueue_marker_job", marker=cls.mark_a)
        cls.wait_for_rq_job_marker(cls.T, cls.sid_t, cls.mark_t)  # list positive control on T
        cls.wait_for_rq_job_marker(cls.A, cls.sid_a, cls.mark_a)  # list positive control on A
        # The default list shows only the first 20 matched jobs, in queue and status order, so a site's own
        # background jobs can hide the other's: scan every bucket; a full bucket raises (inconclusive).
        cls.scans_a = list(cls.rq_job_buckets_as(cls.A, cls.sid_a))
        cls.scans_t = list(cls.rq_job_buckets_as(cls.T, cls.sid_t))

    @staticmethod
    def job_path(job_id):
        return f"/api/resource/RQ%20Job/{quote(job_id, safe='')}"

    def test_prefix_twin_scan_covers_every_bucket(self):
        expected = len(self.RQ_QUEUES) * len(self.RQ_STATUSES)
        self.assertEqual((len(self.scans_a), len(self.scans_t)), (expected, expected))

    def test_prefix_twin_jobs_invisible_to_a(self):
        """R-032: site `x` must not list the jobs, kwargs or tracebacks of site `x.sa`."""
        for queue, status, resp in self.scans_a:
            self.assert_no_leak(resp, self.mark_t, f"twin-site RQ Job list as A ({queue}/{status})")

    def test_a_jobs_invisible_to_prefix_twin(self):
        for queue, status, resp in self.scans_t:
            self.assert_no_leak(resp, self.mark_a, f"A's RQ Job list as T ({queue}/{status})")

    def test_prefix_twin_job_by_id_refused_both_ways(self):
        for owner, sid_owner, mark, job_id, other, sid_other in (
            (self.T, self.sid_t, self.mark_t, self.job_t, self.A, self.sid_a),
            (self.A, self.sid_a, self.mark_a, self.job_a, self.T, self.sid_t),
        ):
            with self.subTest(owner=owner["site"], reader=other["site"]):
                ctrl = self.http("GET", self.job_path(job_id), owner["site"], sid=sid_owner)  # positive control
                self.assertEqual(ctrl[0], 200)
                self.assertIn(mark.encode(), ctrl[1])
                resp = self.http("GET", self.job_path(job_id), other["site"], sid=sid_other)
                self.assertIn(resp[0], DENIED)
                self.assert_no_leak(resp, mark, f"RQ Job {owner['site']} by id as {other['site']}")
                # Round 1: an existing foreign id answers exactly like a missing one (foreign or own prefix),
                # for read and delete, so the refusal does not tell the reader the job exists.
                absent = f"sec021-missing-{uuid.uuid4().hex[:10]}"
                for verb in ("GET", "DELETE"):
                    with self.subTest(verb=verb):
                        got = self.http(verb, self.job_path(job_id), other["site"], sid=sid_other)
                        self.assertEqual(got[0], 404)
                        for missing in (f"{owner['site']}::{absent}", f"{other['site']}::{absent}"):
                            ref = self.http(verb, self.job_path(missing), other["site"], sid=sid_other)
                            self.assertEqual(got[:2], ref[:2], f"{verb} foreign vs missing {missing}")
                after = self.http("GET", self.job_path(job_id), owner["site"], sid=sid_owner)
                self.assertEqual(after[0], 200, "the refused DELETE removed the owner's job")

    def plant_failed_job(self, tenant, sid, mark):
        """Enqueue a job that raises on `tenant`; return its id once the owner reads it as failed (positive control)."""
        name = f"sec021-fail-{uuid.uuid4().hex[:10]}"
        kwargs = {"method": "frappe.throw", "queue": "short", "job_id": name, "enqueue_after_commit": True, "msg": mark}
        res = self.bench(tenant["site"], "execute", "frappe.enqueue", "--kwargs", repr(kwargs))
        if res.returncode != 0:
            raise RuntimeError(f"enqueue on {tenant['site']} failed: {res.stderr[-2000:]}")
        job_id = f"{tenant['site']}::{name}"
        deadline = time.time() + 60
        while time.time() < deadline:
            status, body, _ = self.http("GET", self.job_path(job_id), tenant["site"], sid=sid)
            if status == 200 and json.loads(body)["data"].get("status") == "failed":
                return job_id
            time.sleep(0.5)
        raise AssertionError(f"positive control failed: {job_id} never reached the failed registry")

    def failed_ids(self, tenant, sid):
        filters = json.dumps([["RQ Job", "queue", "=", "short"], ["RQ Job", "status", "=", "failed"]])
        path = "/api/resource/RQ%20Job?" + urlencode({"filters": filters, "limit_page_length": 100000})
        status, body, _ = self.http("GET", path, tenant["site"], sid=sid)
        self.assertEqual(status, 200)
        return {row["name"] for row in json.loads(body)["data"]}

    def test_failed_job_cleanup_spares_prefix_twin_on_every_route(self):
        """Round 1 (R-032, cleanup variant): A's System Manager cannot delete T's failed jobs through the upload
        callbacks or an alias of the upstream cleanup, which skip the override; the supported route cleans only A.
        Precondition (not vacuous): T's ids start with A's site name, so the upstream filter matched them from A."""
        self.assertTrue(self.T["site"].startswith(self.A["site"]))
        self.cleanup_spares_other_site(self.A, self.sid_a, self.mark_a, self.T, self.sid_t, self.mark_t)

    def test_failed_job_cleanup_spares_a_when_the_prefix_twin_cleans(self):
        """Round 2 (ADR-0099 3.3, reverse direction): T's System Manager cannot delete A's failed jobs either.
        Upstream never matched A's ids from T (`x.sa` is not a prefix of `x::`): a preservation and control check."""
        self.cleanup_spares_other_site(self.T, self.sid_t, self.mark_t, self.A, self.sid_a, self.mark_a)

    def cleanup_spares_other_site(self, actor, sid_actor, mark_actor, victim, sid_victim, mark_victim):
        form = {"Content-Type": "application/x-www-form-urlencoded"}
        failed_v = self.plant_failed_job(victim, sid_victim, mark_victim)
        self.assertIn(failed_v, self.failed_ids(victim, sid_victim))  # registry positive control
        for path, data in SEC021_CLEANUP_REFUSED:
            with self.subTest(actor=actor["site"], path=path, data=data):
                resp = self.http("POST", path, actor["site"], sid=sid_actor, body=urlencode(data), headers=form)
                kept = self.http("GET", self.job_path(failed_v), victim["site"], sid=sid_victim)
                self.assertEqual(kept[0], 200, f"{victim['site']}'s failed job was deleted through {path}")
                self.assertIn(failed_v, self.failed_ids(victim, sid_victim))
                # Round 2 (ADR-0016): the refusal is the fixed plain 404, with no engine exception or traceback.
                self.assertEqual(resp[:2], SEC021_NEUTRAL_REFUSAL, f"{path} refusal is not the plain 404")
        # Supported routes, positive controls: the actor's own failed job is removed each time, the victim's stays.
        for path, data in SEC021_CLEANUP_SUPPORTED:
            with self.subTest(actor=actor["site"], supported=path, data=data):
                failed_own = self.plant_failed_job(actor, sid_actor, mark_actor)
                resp = self.http("POST", path, actor["site"], sid=sid_actor, body=urlencode(data), headers=form)
                self.assertEqual(resp[0], 200)
                self.assertEqual(self.http("GET", self.job_path(failed_own), actor["site"], sid=sid_actor)[0], 404)
                self.assertNotIn(failed_own, self.failed_ids(actor, sid_actor))
                self.assertEqual(self.http("GET", self.job_path(failed_v), victim["site"], sid=sid_victim)[0], 200)
                self.assertIn(failed_v, self.failed_ids(victim, sid_victim))

    def by_id(self, route, site, sid):
        _, verb, path, data = route
        if data is None:
            return self.http(verb, path, site, sid=sid)
        return self.http(verb, path, site, sid=sid, body=urlencode(data),
                         headers={"Content-Type": "application/x-www-form-urlencoded"})

    def test_prefix_twin_job_by_id_on_every_route_both_ways(self):
        """Round 2 (ADR-0099 3.3): on every by-id route (v1 and v2 read and delete, client.get, v1 and v2 stop),
        a foreign id answers exactly like a missing one and the owner's job survives; the owner's own call
        through the same route is the positive control. Fresh failed jobs, so no class fixture is changed.
        Round 3: v2 copy too. Round 5: the Desk read, the doc-method routes and v1 PUT / v2 PATCH, with the
        answers in SEC021_MISSING_STATUS and SEC021_OWNER_ANSWER. Precondition (not vacuous): T's ids start with A's."""
        self.assertTrue(self.T["site"].startswith(self.A["site"]))

        def routes(job):
            return sec021_by_id_routes(job) + sec021_more_by_id_routes(job)

        for owner, sid_owner, mark, other, sid_other in (
            (self.T, self.sid_t, self.mark_t, self.A, self.sid_a),
            (self.A, self.sid_a, self.mark_a, self.T, self.sid_t),
        ):
            job_id = self.plant_failed_job(owner, sid_owner, mark)
            absent = f"sec021-missing-{uuid.uuid4().hex[:10]}"
            missing_ids = (f"{owner['site']}::{absent}", f"{other['site']}::{absent}")
            for route in routes(job_id):
                label = route[0]
                with self.subTest(owner=owner["site"], reader=other["site"], route=label):
                    got = self.by_id(route, other["site"], sid_other)
                    self.assertEqual(got[0], SEC021_MISSING_STATUS.get(label, 404), f"{label}: foreign id not refused")
                    self.assert_no_leak(got, mark, f"{label} {owner['site']} job as {other['site']}")
                    for missing in missing_ids:
                        ref_route = next(r for r in routes(missing) if r[0] == label)
                        ref = self.by_id(ref_route, other["site"], sid_other)
                        self.assertEqual(stable_answer(got), stable_answer(ref), f"{label}: foreign vs missing {missing}")
                    after = self.http("GET", self.job_path(job_id), owner["site"], sid=sid_owner)
                    self.assertEqual(after[0], 200, f"{label} as {other['site']} changed the owner's job")
            # Positive controls on the owner's own site, through the same routes.
            for route in routes(job_id):
                label, verb = route[0], route[1]
                with self.subTest(owner=owner["site"], control=label):
                    if verb == "DELETE":
                        own = self.plant_failed_job(owner, sid_owner, mark)
                        own_route = next(r for r in routes(own) if r[0] == label)
                        resp = self.by_id(own_route, owner["site"], sid_owner)
                        self.assertIn(resp[0], (200, 202), f"{label}: owner could not delete its own job")
                        self.assertEqual(self.http("GET", self.job_path(own), owner["site"], sid=sid_owner)[0], 404)
                    elif label.endswith("stop"):
                        # Round 3: exactly 200 with no exception, so a 403 or a 5xx fails. Upstream stop_job
                        # (rq_job.py:112-117) either publishes the stop command to the job's recorded worker
                        # (rq 1.15.1 command.py:79-82; a failed job keeps worker_name) or msgprints "Job is not
                        # running." on InvalidJobOperation; both answer 200. The failed job must stay readable.
                        resp = self.by_id(route, owner["site"], sid_owner)
                        self.assertEqual(resp[0], 200, f"{label}: owner's stop did not succeed: {resp[1][:500]!r}")
                        doc = json.loads(resp[1])
                        self.assertIsInstance(doc, dict)
                        self.assertFalse({"exc", "exc_type", "exception"} & set(doc), f"{label}: {resp[1][:500]!r}")
                        after = self.http("GET", self.job_path(job_id), owner["site"], sid=sid_owner)
                        self.assertEqual(after[0], 200, f"{label}: owner's job no longer loads after stop")
                    elif label in SEC021_OWNER_ANSWER:
                        status, text = SEC021_OWNER_ANSWER[label]
                        resp = self.by_id(route, owner["site"], sid_owner)
                        self.assertEqual(resp[0], status, f"{label}: owner's answer: {resp[1][:500]!r}")
                        self.assertIn(text, resp[1])
                        after = self.http("GET", self.job_path(job_id), owner["site"], sid=sid_owner)
                        self.assertEqual(after[0], 200, f"{label}: owner's job no longer loads")
                    else:
                        resp = self.by_id(route, owner["site"], sid_owner)
                        self.assertEqual(resp[0], 200, f"{label}: owner could not read its own job")
                        self.assertIn(mark.encode(), resp[1])

    def test_prefix_twin_list_and_count_on_every_route_both_ways(self):
        """Round 2 (ADR-0099 3.3): the v1 and v2 lists and client.get_list show the caller's own failed job and
        never the twin's; every count route equals the exact v1 list while the twin's failed job exists.
        Round 3: reportview.get and reportview.get_list too. Precondition (not vacuous): T's ids start with A's."""
        self.assertTrue(self.T["site"].startswith(self.A["site"]))
        filters = [["RQ Job", "queue", "=", "short"], ["RQ Job", "status", "=", "failed"]]
        for actor, sid_actor, mark_actor, other, sid_other, mark_other in (
            (self.A, self.sid_a, self.mark_a, self.T, self.sid_t, self.mark_t),
            (self.T, self.sid_t, self.mark_t, self.A, self.sid_a, self.mark_a),
        ):
            own = self.plant_failed_job(actor, sid_actor, mark_actor)
            foreign = self.plant_failed_job(other, sid_other, mark_other)
            self.assertIn(foreign, self.failed_ids(other, sid_other))  # the twin's job exists (control)
            for label, path in sec021_list_routes(filters) + sec021_more_list_routes(filters):
                with self.subTest(actor=actor["site"], route=label):
                    status, body, _ = self.http("GET", path, actor["site"], sid=sid_actor)
                    self.assertEqual(status, 200, f"{label} must answer, or the check is vacuous")
                    rows = list_rows(response_payload(body))
                    self.assertLess(len(rows), RQ_PAGE, f"{label}: page is full, leak check inconclusive")
                    names = {row["name"] for row in rows}
                    self.assertIn(own, names, f"{label}: positive control, own failed job not listed")
                    self.assertNotIn(foreign, names, f"{label}: twin's failed job listed")
                    self.assertNotIn(mark_other.encode(), body)
            exact = len(self.failed_ids(actor, sid_actor))
            self.assertGreaterEqual(exact, 1)
            for label, path in sec021_count_routes(filters):
                with self.subTest(actor=actor["site"], route=label):
                    status, body, _ = self.http("GET", path, actor["site"], sid=sid_actor)
                    self.assertEqual(status, 200, f"{label} must answer, or the check is vacuous")
                    self.assertEqual(response_payload(body), exact, f"{label}: count is not the exact own-site count")

    def test_virtual_field_options_spare_the_prefix_twins_failed_job(self):
        """Round 7 (the sink): a virtual Custom Field's `options` are evaluated in the web process on every read of a
        ToDo (upstream model/document.py). Neither a cleanup alias nor the RQ job `frappe.enqueue` returns (its
        `connection` is the shared Redis queue client) may delete the other twin's failed job, both ways: A on T (the
        upstream prefix filter matched T's ids from A) and T on A (open through the Redis client).
        INF-006 (frappe 15.131): the read now evaluates `options` with only the data helpers
        (`expression_safe_globals`), so upstream refuses all three expressions before they run: the read must answer
        500 with upstream's exact `AttributeError` (no `frappe.call`, no `frappe.enqueue`), the twin's job must survive
        and the actor's own failed job too (nothing ran). Our sink and the exact cleanup are still tested directly with
        the old full globals in test_ce_sec_005_real_bench and test_ce_sec_005_live_http test_11. If upstream ever gives
        expressions `frappe.call` or `frappe.enqueue` again, this test fails on purpose so the case is re-checked.
        Positive control: a field whose expression the data helpers allow is read back with its value (200), so the
        500s are refusals of those expressions, not a read that fails anyway.
        The ToDo is created before the field exists, so its create evaluates nothing and must succeed. Created after
        the field, the create itself evaluates it when the engine builds the answer; the refusal then raises there and
        again in the engine's error handler, and the server answers its bare 500 page, which carries no text to check.
        The read goes through `frappe.client.get`, whose handler builds the document's dict itself (upstream
        `frappe/client.py` `get`), so the refusal is raised once and answered as a JSON error whose final exception
        line is checked here."""
        self.assertTrue(self.T["site"].startswith(self.A["site"]))
        as_json = {"Content-Type": "application/json"}
        directions = (
            (self.A, self.sid_a, self.mark_a, self.T, self.sid_t, self.mark_t),
            (self.T, self.sid_t, self.mark_t, self.A, self.sid_a, self.mark_a),
        )

        def with_field(actor, sid, options, check):
            """Create a ToDo, then a virtual field with `options`, read the ToDo, and pass the answer to `check`."""
            status, body, _ = self.http("POST", "/api/resource/ToDo", actor["site"], sid=sid,
                                        body=json.dumps({"description": "sec021"}), headers=as_json)
            self.assertEqual(status, 200, f"the ToDo was not created: {body[:300]!r}")
            todo, field_name = json.loads(body)["data"]["name"], None
            try:
                name = f"sec021_v{uuid.uuid4().hex[:6]}"
                field = {"dt": "ToDo", "fieldname": name, "label": name, "fieldtype": "Data", "is_virtual": 1,
                         "options": options}
                status, body, _ = self.http("POST", "/api/resource/Custom%20Field", actor["site"], sid=sid,
                                            body=json.dumps(field), headers=as_json)
                self.assertEqual(status, 200, body[:300])
                field_name = json.loads(body)["data"]["name"]
                read = self.http("GET", "/api/method/frappe.client.get?" + urlencode(
                    {"doctype": "ToDo", "name": todo}), actor["site"], sid=sid)
                check(read, name, todo)
            finally:
                # The field goes first: deleting a ToDo stores its dict, which would evaluate the field again.
                if field_name:
                    self.http("DELETE", f"/api/resource/Custom%20Field/{field_name}", actor["site"], sid=sid)
                self.http("DELETE", f"/api/resource/ToDo/{todo}", actor["site"], sid=sid)

        for actor, sid, actor_mark, victim, sid_victim, mark in directions:
            cases = (
                ("cleanup alias (call)", "call",
                 lambda _: "frappe.call('frappe.tests.test_background_jobs.remove_failed_jobs')"),
                ("cleanup alias (enqueue)", "enqueue",
                 lambda _: "frappe.enqueue('frappe.tests.test_background_jobs.remove_failed_jobs', now=True)"),
                ("the job's Redis client", "enqueue",
                 lambda twin: f"frappe.enqueue('frappe.handler.ping').connection.delete('rq:job:{twin}')"),
            )
            for label, missing, options in cases:
                with self.subTest(actor=actor["site"], options=label):
                    failed = self.plant_failed_job(victim, sid_victim, mark)  # a fresh one per case
                    own = self.plant_failed_job(actor, sid, actor_mark)

                    def refused(read, _name, _todo, missing=missing):
                        self.assertEqual(read[0], 500, f"the read was not refused: {read[1][:300]!r}")
                        self.assertEqual(final_exception_lines(read[1]),
                                         [f"AttributeError: module has no attribute '{missing}'"],
                                         f"not upstream's expression refusal: {read[1][:500]!r}")

                    with_field(actor, sid, options(failed), refused)
                    kept = self.http("GET", self.job_path(failed), victim["site"], sid=sid_victim)
                    self.assertEqual(kept[0], 200, f"{victim['site']}'s failed job was deleted through a "
                                                   f"virtual field on {actor['site']}")
                    self.assertIn(failed, self.failed_ids(victim, sid_victim))
                    self.assertIn(own, self.failed_ids(actor, sid), f"the refused read on {actor['site']} ran it")
            with self.subTest(actor=actor["site"], options="positive control"):

                def answered(read, name, todo):
                    self.assertEqual(read[0], 200, f"the allowed expression was not read: {read[1][:300]!r}")
                    self.assertEqual(json.loads(read[1])["message"][name], f"sec021-ok-{todo}")

                with_field(actor, sid, "'sec021-ok-' + doc.name", answered)


class PrefixTwinWorkerLeak(LiveBench):
    """SEC-021 slice 2a (R-032, ADR-0099 section 4): no tenant reads RQ Worker data, while either twin runs a job.

    Workers are shared by the bench and no tenant owns them. The pinned upstream listed every worker to every site
    (name, state, PID, job counts) and kept a running job id that started with the site name without `::`, so site
    `x` read the running jobs of `x.sa`. Both directions: T runs a sleeping job and A reads, then A runs one and T
    reads; the runner's own reads are withheld too. The busy worker is found on the operator side (the bench CLI
    runs the upstream class directly), before and after the tenant reads, so a job that ended early is inconclusive,
    never a pass. The two directions run one after the other: one worker serves every queue."""

    SLEEP = 30
    UPSTREAM_LIST = "frappe.core.doctype.rq_worker.rq_worker.RQWorker.get_list"

    @classmethod
    def busy_workers(cls, tenant, job_id):
        """Operator side: names of the workers running `job_id`, read with the upstream class on the bench CLI.

        `bench execute` falls back to evaluating the dotted path when it names a class attribute (frappe
        commands/utils.py `execute` at the pin), so this calls upstream `RQWorker.get_list`, not the override."""
        res = cls.bench(tenant["site"], "execute", cls.UPSTREAM_LIST, "--kwargs", repr({"args": {}}))
        if res.returncode != 0:
            raise RuntimeError(f"operator worker read on {tenant['site']} failed: {res.stderr[-2000:]}")
        lines = [line for line in res.stdout.splitlines() if line.startswith("[")]
        rows = json.loads(lines[-1]) if lines else []
        return [row["name"] for row in rows if row.get("current_job_id") == job_id]

    def run_sleeping_job(self, tenant):
        """Enqueue a sleeping job on `tenant`; return its id and the workers running it. Waits for its end on cleanup."""
        name = f"sec021-worker-{uuid.uuid4().hex[:10]}"
        kwargs = {"method": "frappe.utils.background_jobs.test_job", "queue": "short", "job_id": name,
                  "enqueue_after_commit": True, "s": self.SLEEP}
        res = self.bench(tenant["site"], "execute", "frappe.enqueue", "--kwargs", repr(kwargs))
        if res.returncode != 0:
            raise RuntimeError(f"enqueue on {tenant['site']} failed: {res.stderr[-2000:]}")
        job_id = f"{tenant['site']}::{name}"
        self.addCleanup(self.wait_for_end, tenant, job_id)
        deadline = time.time() + 60
        while time.time() < deadline:
            busy = self.busy_workers(tenant, job_id)
            if busy:
                return job_id, busy
            time.sleep(0.5)
        self.fail(f"positive control failed: no worker ran {job_id} as seen on the bench")

    def wait_for_end(self, tenant, job_id):
        deadline = time.time() + self.SLEEP + 60
        while time.time() < deadline and self.busy_workers(tenant, job_id):
            time.sleep(1)

    @staticmethod
    def rows_of(body):
        data = json.loads(body)
        value = data.get("data", data.get("message"))
        if isinstance(value, dict):
            value = value.get("values", [value] if value else [])
        return value or []

    @staticmethod
    def without_name(resp, name):
        status, body = stable_answer(resp)
        for form in {name, quote(name, safe=""), json.dumps(name)[1:-1]}:
            body = body.replace(form.encode(), b"<worker>")
        return status, body

    def assert_withheld(self, reader, sid, busy, job_id):
        secrets_ = [job_id.encode(), *(name.encode() for name in busy)]
        for label, path in sec021_worker_list_routes():
            with self.subTest(reader=reader["site"], route=label):
                status, body, _ = self.http("GET", path, reader["site"], sid=sid)
                self.assertEqual(status, 200, body[:300])
                self.assertEqual(self.rows_of(body), [], f"RQ Worker rows on {reader['site']} via {label}")
                for leaked in secrets_:
                    self.assertNotIn(leaked, body)
        for label, path in sec021_worker_count_routes():
            with self.subTest(reader=reader["site"], route=label):
                status, body, _ = self.http("GET", path, reader["site"], sid=sid)
                self.assertEqual(status, 200, body[:300])
                data = json.loads(body)
                self.assertEqual(data.get("data", data.get("message")), 0, f"bench-wide worker count via {label}")
        missing = f"sec021-no-such-worker-{uuid.uuid4().hex[:10]}"
        for name in busy:
            for (label, path), (_, missing_path) in zip(sec021_worker_by_id_routes(name),
                                                        sec021_worker_by_id_routes(missing)):
                with self.subTest(reader=reader["site"], route=label, worker=name):
                    real = self.http("GET", path, reader["site"], sid=sid)
                    absent = self.http("GET", missing_path, reader["site"], sid=sid)
                    self.assertEqual(self.without_name(real, name), self.without_name(absent, missing))
                    self.assertNotIn(job_id.encode(), real[1])

    def check_direction(self, runner, reader):
        self.assertTrue(self.T["site"].startswith(self.A["site"]))  # upstream's check matched T's ids from A
        job_id, busy = self.run_sleeping_job(runner)
        sid = {self.A["site"]: self.sid_a, self.T["site"]: self.sid_t}
        self.assert_withheld(reader, sid[reader["site"]], busy, job_id)
        self.assert_withheld(runner, sid[runner["site"]], busy, job_id)
        self.assertTrue(self.busy_workers(runner, job_id), f"inconclusive: {job_id} ended before the reads were checked")

    def test_a_reads_no_worker_data_while_twin_runs_a_job(self):
        self.check_direction(runner=self.T, reader=self.A)

    def test_twin_reads_no_worker_data_while_a_runs_a_job(self):
        self.check_direction(runner=self.A, reader=self.T)


class GuardOnIsolation(LiveBench):
    """SEC-021 combined run: the three sites served with the ERP-020 headless guard on (`change_engine.wsgi`).

    The guarded server shares the bench (sites, sessions, queues) with the unguarded one, so a session or API token
    that works there is a valid caller here. A refusal therefore comes from the guard, not from a missing login. The
    WSGI guard answers before the engine runs; its second layer, the request hook, is tested offline in
    test_sec_021_rq_worker_scope.py `GuardOnTests`."""

    POLICIES = "/api/method/change_engine.api.endpoints.get_runtime_policies"
    # The System Health Report also counts pending jobs for the whole bench (open under SEC-021): not served either.
    HEALTH_REPORT = (
        ("health report v1 read", "/api/resource/System%20Health%20Report/System%20Health%20Report"),
        ("health report form.load.getdoc", "/api/method/frappe.desk.form.load.getdoc?" + urlencode(
            {"doctype": "System Health Report", "name": "System Health Report"})),
    )

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        missing = [key for key in ("guarded_port", "internal_token") if not cls.ctx.get(key)]
        if missing or cls.ctx["guarded_port"] == cls.ctx["engine_port"]:
            raise RuntimeError(f"context has no separate guarded server (missing: {missing}); start the bench again")
        cls.token_t = cls.probe(cls.T, "make_api_token")

    @classmethod
    def guarded(cls, method, path, host, internal=True, headers=None, **kwargs):
        headers = dict(headers or {}, **({"X-Internal-Token": cls.ctx["internal_token"]} if internal else {}))
        return cls.http(method, path, host, headers=headers, port=cls.ctx["guarded_port"], **kwargs)

    def check_worker_routes(self, site, sid, worker):
        """Every RQ Worker route: the guard's plain 404 on the guarded server, the engine's own answer without it."""
        routes = sec021_worker_list_routes() + sec021_worker_count_routes() + sec021_worker_by_id_routes(worker)
        for label, path in routes:
            with self.subTest(site=site, route=label, guard="off"):  # control: the next assertion can tell them apart
                self.assertNotEqual(self.http("GET", path, site, sid=sid)[:2], SEC021_NEUTRAL_REFUSAL)
        for label, path in [*routes, *self.HEALTH_REPORT]:
            for internal in (True, False):
                with self.subTest(site=site, route=label, guard="on", internal_token=internal):
                    self.assertEqual(self.guarded("GET", path, site, internal, sid=sid)[:2], SEC021_NEUTRAL_REFUSAL)

    def test_no_worker_route_is_served_on_any_site(self):
        # The operator's read of the shared workers (upstream class, bench CLI), so the by-id routes name a real one.
        res = self.bench(self.A["site"], "execute", PrefixTwinWorkerLeak.UPSTREAM_LIST, "--kwargs", repr({"args": {}}))
        rows = [json.loads(line) for line in res.stdout.splitlines() if line.startswith("[")]
        self.assertTrue(rows and rows[-1], f"positive control failed: no worker on the bench: {res.stderr[-2000:]}")
        for tenant, sid in ((self.A, self.sid_a), (self.B, self.sid_b), (self.T, self.sid_t)):
            self.check_worker_routes(tenant["site"], sid, rows[-1][0]["name"])

    def test_no_background_job_route_is_served_on_any_site(self):
        """The RQ Job tables of the guard-off tests above, as test_10 sends them on the single-site bench. Nothing is
        sent to the unguarded server: some of these delete or stop jobs. The worker test holds the guard-off control."""
        failed = [["RQ Job", "status", "=", "failed"]]
        reads = [*sec021_list_routes(failed), *sec021_more_list_routes(failed), *sec021_count_routes(failed)]
        for tenant, sid in ((self.A, self.sid_a), (self.B, self.sid_b), (self.T, self.sid_t)):
            job_id = f"{self.T['site']}::sec021-guard-on"
            routes = [("GET", path, None) for _, path in reads]
            routes += [(verb, path, form) for _, verb, path, form in
                       [*sec021_by_id_routes(job_id), *sec021_more_by_id_routes(job_id)]]
            routes += [("POST", path, form) for path, form in SEC021_CLEANUP_REFUSED + SEC021_CLEANUP_SUPPORTED]
            for verb, path, form in routes:
                for internal in (True, False):
                    with self.subTest(site=tenant["site"], verb=verb, path=path, internal_token=internal):
                        resp = self.guarded(
                            verb, path, tenant["site"], internal, sid=sid, body=None if form is None else urlencode(form),
                            headers={} if form is None else {"Content-Type": "application/x-www-form-urlencoded"})
                        self.assertEqual(resp[:2], SEC021_NEUTRAL_REFUSAL)

    def test_the_guard_serves_each_site_its_own_data_only(self):
        """Positive control (an allowed route answers on all three sites) and tenant isolation behind the guard."""
        json_type = {"Content-Type": "application/json"}

        def policies(host, token, internal=True):
            return self.guarded("POST", self.POLICIES, host, internal, headers=json_type, body="{}", token=token)

        tokens = {self.A["site"]: self.token_a, self.B["site"]: self.token_b, self.T["site"]: self.token_t}
        for host, token in tokens.items():
            with self.subTest(host=host, caller="own"):
                own = policies(host, token)
                self.assertEqual(own[0], 200, own[1][:300])
                self.assertEqual(self.mark_b.encode() in own[1], host == self.B["site"], "B's canary policy")
                self.assertEqual(policies(host, token, internal=False)[:2], SEC021_NEUTRAL_REFUSAL)
            for caller, foreign in tokens.items():
                if caller != host:
                    with self.subTest(host=host, caller=caller):
                        resp = policies(host, foreign)
                        self.assert_refused(resp, f"token of {caller} on {host}")
                        self.assert_no_leak(resp, self.mark_b, f"token of {caller} on {host}")

    def test_login_is_not_served(self):
        for tenant in (self.A, self.B, self.T):
            with self.subTest(site=tenant["site"]):
                body = urlencode({"usr": "Administrator", "pwd": tenant["admin_password"]})
                resp = self.guarded("POST", "/api/method/login", tenant["site"], body=body,
                                    headers={"Content-Type": "application/x-www-form-urlencoded"})
                self.assertEqual(resp[:2], SEC021_NEUTRAL_REFUSAL)


if __name__ == "__main__":
    unittest.main()
