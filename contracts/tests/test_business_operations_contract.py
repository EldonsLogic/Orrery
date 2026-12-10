"""Conformance tests for the business-operations contract (DSC-027, contracts/business-operations.md, ADR-0089).

Three layers:
1. Schema: valid examples pass, every examples/invalid/business-operations-*.json fails.
2. Sync: the operation and error tables in the Markdown match the schema enums; no generic write exists.
3. Behaviour: every vector in contracts/business-operations-conformance.json runs against `ReferenceEngine`,
   a small in-memory reference of the rules (idempotency, natural-key dedupe, unknown outcome reconciled
   before any retry, permissions, approvals, atomic or per-item results). The engine side (the partner's row)
   must pass the same vectors; this fake is a reference, not an implementation, and holds no tax or ledger logic.
Run: uv run --with jsonschema --with referencing --with pytest python3 -m pytest contracts/tests -q
"""
import copy
import hashlib
import json
import re
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

C = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((C / "business-operations.schema.json").read_text(encoding="utf-8"))
DOC = (C / "business-operations.md").read_text(encoding="utf-8")


class _Token(float):
    """A JSON number with a fraction or exponent, read as a float but keeping its token (section 4.2)."""
    def __new__(cls, text):
        obj = super().__new__(cls, text)
        obj.text = text
        return obj


def _no_duplicate_names(pairs):
    names = [k for k, _ in pairs]
    if len(names) != len(set(names)):
        raise ValueError("duplicate member name")
    return dict(pairs)


def _load(text):
    return json.loads(text, object_pairs_hook=_no_duplicate_names, parse_float=_Token)


VECTORS = _load((C / "business-operations-conformance.json").read_text(encoding="utf-8"))
V = Draft202012Validator(SCHEMA)
REQUEST = Draft202012Validator({"$schema": SCHEMA["$schema"], "$defs": SCHEMA["$defs"], "$ref": "#/$defs/request"})
RESPONSE = Draft202012Validator({"$schema": SCHEMA["$schema"], "$defs": SCHEMA["$defs"], "$ref": "#/$defs/response"})

WRITES = ("reserve_stock", "release_stock", "import_bank_statement", "submit_approved_invoice",
          "post_payroll_journal", "record_payment", "reverse_payroll_journal")
LOOKUPS = ("get_outcome", "reconcile_unknown")
READS = ("read_employee_records",)  # 0.4.0 (GOV-095, ADR-0108): read only, no idempotency key, no effect
PAYMENT_DIGEST = ("providerRef", "providerPaymentId", "partyRef", "amount", "currency", "receivedAt", "invoiceRef")
APPROVED = ("submit_approved_invoice", "post_payroll_journal", "record_payment",
            "reverse_payroll_journal")  # section 4.2 Approval column
RETRYABLE = {"engine_unavailable", "in_progress"}
FAULTS = {"lose_response", "drop_request", "commit_unknown", "fail_unknown", "pending_unknown", "late_commit", "unavailable",
          "slow_commit", "grace_elapsed", "clock_advance", "approval_lapses"}
PARKED = {"pending_unknown", "slow_commit"}   # the reference parks only attempts that touch no stock
MAX_HOLD = timedelta(hours=24)                # section 5: proposed maximum stock hold, UNVERIFIED
ENGINE_NAMES = re.compile("|".join(VECTORS["forbiddenInResponses"]), re.I)
DETAILS_KEYS = set(VECTORS["detailsKeys"])
EMPLOYEE_FIELDS = tuple(VECTORS["employeeFields"])  # ADR-0108: the only fields the employee read returns (5.1)
MINOR_UNITS = VECTORS["minorUnits"]          # section 5: ISO 4217 minor-unit digits per currency
ENVELOPE = Draft202012Validator({
    "$schema": SCHEMA["$schema"], "$defs": SCHEMA["$defs"], "type": "object", "required": ["context", "operation", "input"],
    "additionalProperties": False,
    "properties": {"context": {"$ref": "#/$defs/context"}, "operation": {"$ref": "#/$defs/operation"}, "input": {"type": "object"}}})
DATE_FIELDS = set(re.findall(r'"(\w+)": \{"\$ref": "#/\$defs/(?:date|timestamp)"\}', json.dumps(SCHEMA)))


# ---------------------------------------------------------------- 1. schema

def _examples(folder):
    return sorted((C / folder).glob("business-operations-*.json"))


def test_there_are_examples():
    assert _examples("examples") and _examples("examples/invalid")


@pytest.mark.parametrize("path", _examples("examples"), ids=lambda p: p.name)
def test_valid_example(path):
    errs = [e.message for e in V.iter_errors(json.loads(path.read_text(encoding="utf-8")))]
    assert not errs, errs


@pytest.mark.parametrize("path", _examples("examples/invalid"), ids=lambda p: p.name)
def test_invalid_example_fails(path):
    assert not V.is_valid(json.loads(path.read_text(encoding="utf-8")))


def test_schema_is_valid_and_versioned():
    Draft202012Validator.check_schema(SCHEMA)
    assert SCHEMA["version"] == VECTORS["contractVersion"]
    assert re.search(rf"^Version: {re.escape(SCHEMA['version'])}$", DOC, re.M)


# ---------------------------------------------------------------- 2. sync

def _doc_codes(heading):
    part = DOC.split(heading, 1)[1].split("\n## ", 1)[0]
    return {m for m in re.findall(r"^\| `([a-z_]+)` \|", part, re.M)}


def test_operations_match_doc_and_no_generic_write():
    ops = set(SCHEMA["$defs"]["operation"]["enum"])
    assert ops == set(WRITES) | set(LOOKUPS) | set(READS)
    assert ops == _doc_codes("## 5. Operations")
    banned = re.compile(r"batch|bulk|generic|write|execute|raw|doctype|sql|any", re.I)
    assert not [o for o in ops if banned.search(o)]


def test_errors_match_doc():
    codes = set(SCHEMA["$defs"]["error"]["properties"]["code"]["enum"])
    assert codes == _doc_codes("## 8. Errors")


def test_no_input_carries_tenant_caller_or_roles():
    for name, d in SCHEMA["$defs"].items():
        if name.startswith("input_"):
            props = set(d.get("properties", {}))
            assert not props & {"tenantId", "tenant", "caller", "roleIds", "roles", "userId"}, name
            assert d.get("additionalProperties") is False, name


def test_every_write_requires_idempotency_key():
    for op in WRITES:
        assert "idempotencyKey" in SCHEMA["$defs"][f"input_{op}"]["required"], op


# ---------------------------------------------------------------- 3. behaviour

def _jcs(obj):
    """RFC 8785 (JSON Canonicalization Scheme): keys ordered by UTF-16 code units, numbers as ECMAScript prints them.
    The engine side must use a real RFC 8785 library (section 4.2); this small version covers the types in the fixtures."""
    if isinstance(obj, dict):
        return "{" + ",".join(json.dumps(k, ensure_ascii=False) + ":" + _jcs(obj[k])
                              for k in sorted(obj, key=lambda k: k.encode("utf-16-be"))) + "}"
    if isinstance(obj, list):
        return "[" + ",".join(_jcs(v) for v in obj) + "]"
    if isinstance(obj, float):
        if obj.is_integer() and abs(obj) < 1e21:
            return str(int(obj))
        return re.sub(r"e([+-])0*(\d)", r"e\1\2", repr(obj))
    return json.dumps(obj, ensure_ascii=False)


def canonical(obj):
    return _jcs(obj).encode("utf-8")


def input_hash(op, inp):
    body = {k: v for k, v in inp.items() if k != "idempotencyKey"}
    return "sha256:" + hashlib.sha256(canonical({"operation": op, "input": body})).hexdigest()


def _ts(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _valid_ts(value):
    try:
        return _ts(value).tzinfo is not None  # a zone-less timestamp cannot be judged against the trusted clock
    except (ValueError, TypeError, AttributeError):
        return False


def _error(code, audit_id, retryable=False, params=None, **details):
    e = {"code": code, "retryable": retryable, "messageKey": f"bo.error.{code}"}  # no free text (section 8)
    if params:
        e["params"] = params
    if details:
        e["details"] = details
    return {"ok": False, "error": e, "auditId": audit_id}


class ReferenceEngine:
    """The engine side as one site serving a set of tenants (section 4.3). Each tenant has its own store;
    nothing (keys, natural keys, line locks, fences, reservations, approvals, lookups) is shared."""

    def __init__(self, tenants, permissions):
        self.tenants = {tid: TenantEngine(state, permissions) for tid, state in tenants.items()}
        self.security_log = []  # refusals for unserved tenants go here, never into any tenant's store

    def handle(self, req, inject=None):
        if not ENVELOPE.is_valid(req):  # context only: the input of an unknown caller is never read (section 4.3)
            return _error("invalid_request", self._sec_id())
        ctx = req["context"]
        if ctx["contractVersion"].split(".")[:2] != SCHEMA["version"].split(".")[:2]:
            return _error("unsupported_contract_version", self._sec_id(), supported=[SCHEMA["version"]])
        store = self.tenants.get(ctx["tenantId"])
        if store is None:
            self.security_log.append(ctx["tenantId"])
            return _error("tenant_not_served", self._sec_id())
        return store.handle(req, inject)

    def _sec_id(self):
        return f"aud_sec{len(self.security_log) + 1:08d}"


# Default_Ignorable_Code_Point, Unicode 18.0.0 DerivedCoreProperties.txt
# (https://www.unicode.org/Public/18.0.0/ucd/DerivedCoreProperties.txt, accessed 2026-12-07). Pinned, not read from
# unicodedata: Python's table has no such property and its Unicode version moves with the interpreter (section 5).
DEFAULT_IGNORABLE = ((0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C), (0x115F, 0x1160), (0x17B4, 0x17B5),
                     (0x180B, 0x180F), (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x206F), (0x3164, 0x3164),
                     (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0), (0xFFF0, 0xFFF8), (0x1BCA0, 0x1BCA3),
                     (0x1D173, 0x1D17A), (0xE0000, 0xE0FFF))


# General_Category Cf (format), Unicode 18.0.0 extracted/DerivedGeneralCategory.txt
# (https://www.unicode.org/Public/18.0.0/ucd/extracted/DerivedGeneralCategory.txt, accessed 2026-12-08). Pinned for the
# same reason: `unicodedata` follows the interpreter (Python 3.11 ships Unicode 14.0.0, which lacks U+13439 to U+1343F).
FORMAT_CF = ((0x00AD, 0x00AD), (0x0600, 0x0605), (0x061C, 0x061C), (0x06DD, 0x06DD), (0x070F, 0x070F), (0x0890, 0x0891),
             (0x08E2, 0x08E2), (0x180E, 0x180E), (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x2064), (0x2066, 0x206F),
             (0xFEFF, 0xFEFF), (0xFFF9, 0xFFFB), (0x110BD, 0x110BD), (0x110CD, 0x110CD), (0x13430, 0x1343F),
             (0x1BCA0, 0x1BCA3), (0x1D173, 0x1D17A), (0xE0001, 0xE0001), (0xE0020, 0xE007F))


def _default_ignorable(cp):
    return any(lo <= cp <= hi for lo, hi in DEFAULT_IGNORABLE)


def _format_cf(cp):
    return any(lo <= cp <= hi for lo, hi in FORMAT_CF)


class TenantEngine:
    """In-memory reference of contracts/business-operations.md sections 4 to 9 for one tenant's store."""

    def __init__(self, state, permissions):
        self.stock = {(s["itemRef"], s["locationRef"]): Decimal(s["available"]) for s in state.get("stock", [])}
        self.approvals = {a["approvalId"]: a for a in state.get("approvals", [])}
        self.drafts = {d["invoiceRef"]: d["draft"] for d in state.get("drafts", [])}  # draft invoices the engine holds
        self.accounts = {a["bankAccountRef"]: a["currency"] for a in state.get("bankAccounts", [])}
        self.perm = permissions
        self.grants = {g["grantId"]: g for g in state.get("supportGrants", [])}  # this tenant's support grants only
        self.roles = state.get("roles", {})              # role -> writes it grants, this tenant only; deny by default
        self.assigned = state.get("roleAssignments", {})  # user id -> roles identity assigned in this tenant
        self.pay_threshold = state.get("paymentApprovalThreshold")  # tenant setting (AP-PAY-07); missing or null: unset
        self.records = {}      # idempotencyKey -> {op, hash, status, result, natural}
        self.effects = {}      # natural key -> result (the engine's own truth)
        self.locked = {}       # natural key -> idempotencyKey of an unknown outcome
        self.pending = {}      # operationId -> (natural key, line keys, would-be result): an attempt still in flight
        self.fenced = set()    # operationIds reconciliation declared not applied; they may never commit
        self.reservations = {}
        self.statement_lines = {}  # (bankAccountRef, bankTransactionId) -> (amount, currency, effectRef)
        self.payloads = {}         # payment natural key -> the provider's figures
        self.inputs = {}           # natural key -> the input of the effect (idempotencyKey left out)
        self.inflight = {}         # natural key -> idempotencyKey of an in_progress attempt
        self.now = _ts(state["now"])
        self.employees = state.get("employees", [])  # the tenant's employee master, with fields the read never returns
        self.employee_reads = state.get("employeeReadsServed") is True  # off unless set: ADR-0076 item 8's gate (5.1)
        self.read_log = []         # this tenant's audit of every employee read, served or refused (section 5.1)
        self.cursors = {}          # cursor -> (query it was issued for, last employeeRef returned)
        self.svc = None
        self.n = 0

    def _id(self, prefix):
        self.n += 1
        return f"{prefix}_{self.n:08d}ref"

    def _err(self, code, retryable=False, params=None, **details):
        return _error(code, self._id("aud"), retryable, params, **details)

    def _ok(self, result, replayed=False):
        return {"ok": True, "result": result, "auditId": self._id("aud"), "replayed": replayed}

    @staticmethod
    def natural(op, inp, service=None):
        return {"reserve_stock": lambda: ("hold", service, inp["holdRef"]),  # per calling service (section 5)
                "release_stock": lambda: ("release", inp["reservationId"]),
                "import_bank_statement": lambda: ("statement", inp["idempotencyKey"]),  # per attempt; lines are the natural keys
                "submit_approved_invoice": lambda: ("invoice", inp["invoiceRef"]),
                "post_payroll_journal": lambda: ("payroll", inp["payrollRunRef"]),
                "record_payment": lambda: ("payment", inp["providerRef"], inp["providerPaymentId"]),
                "reverse_payroll_journal": lambda: ("reversal", inp["payrollRunRef"])}[op]()  # one reversal per journal

    def handle(self, req, inject=None):
        resp = self._handle(req, inject)
        if req["operation"] in READS and resp is not None:  # every read is audited in this tenant's store (5.1)
            ok = resp["ok"]
            self.read_log.append({
                "auditId": resp["auditId"], "payrollRunRef": req["input"].get("payrollRunRef") if ok else None,
                "periodStart": req["input"].get("periodStart") if ok else None,
                "periodEnd": req["input"].get("periodEnd") if ok else None,
                "service": req["context"]["caller"]["service"],
                "principalKind": req["context"]["caller"]["onBehalfOf"]["kind"],
                "principal": req["context"]["caller"]["onBehalfOf"]["id"],
                "employeeRefs": [e["employeeRef"] for e in resp["result"]["employees"]] if ok else [],
                "outcome": "served" if ok else "refused",
                "errorCode": None if ok else resp["error"]["code"],  # a permitted caller's refusal shows its field too
                "field": None if ok else resp["error"].get("params", {}).get("field")})
        return resp

    def _handle(self, req, inject=None):
        ctx, op, inp = req["context"], req["operation"], req["input"]
        self.svc = ctx["caller"]["service"]
        rule = self.perm[op]
        who = ctx["caller"]["onBehalfOf"]
        if ctx["caller"]["service"] not in rule["services"] or who["kind"] not in rule["onBehalfOf"]:
            return self._err("permission_denied")
        if ctx["caller"]["service"] == "operate_gateway" and who["kind"] == "system":
            return self._err("permission_denied")  # the gateway acts only for a person (section 4.2)
        if who["kind"] == "user" and not self._roles_allow(who, inp.get("operation") if op in LOOKUPS else op):
            return self._err("permission_denied")
        if who["kind"] == "support":  # the grant must exist in this tenant, be active and cover the lookup (section 4.2)
            grant = self.grants.get(who["supportGrantId"])
            if not grant or grant["status"] != "active" or op not in grant["covers"]:
                return self._err("permission_denied")
        if op in READS and not self.employee_reads:
            return self._err("permission_denied")  # deny by default: no employee read until the tenant's switch is on (5.1)
        target_op = inp.get("operation")
        if op in LOOKUPS and target_op in WRITES:  # a missing, unknown or read target fails the input schema just below
            target = self.perm[target_op]["services"] + self.perm[op].get("alwaysServices", [])
            if ctx["caller"]["service"] not in target:
                return self._err("permission_denied")
        if not REQUEST.is_valid(req) or not self._calendar_ok(inp):  # only now is the input read
            return self._err("invalid_request", params=self._bad_field(req, inp))
        bad = self._bad_amount(op, inp) or self._bad_text(inp)
        if bad:
            return self._err("invalid_request", params={"field": bad})
        if inject == "late_commit":
            self._late_commit()
        if inject == "grace_elapsed":
            self._grace_elapsed()
        if inject == "clock_advance":
            self._clock_advance()
        if inject == "approval_lapses" and inp.get("approvalId") in self.approvals:  # section 9
            self.approvals[inp["approvalId"]]["status"] = "expired"
        if op == "get_outcome":
            return self._lookup(inp)
        if op == "reconcile_unknown":
            return self._reconcile(inp)
        if inject == "unavailable":
            return self._err("engine_unavailable", retryable=True)
        if op in READS:
            return self._read(inp, ctx)
        if inject == "drop_request":
            return None
        try:
            return self._write(op, inp, inject)
        except ValueError:  # a timestamp that cannot be read is invalid input, never a crash (section 5)
            return self._err("invalid_request")

    def _read(self, inp, ctx):
        """Section 5.1: the tenant's employees employed at any time in the period, ordered by employeeRef (code points),
        one page at a time, projected to the named fields only. The cursor is bound to this tenant (its own store),
        the calling service, the principal and the query; anything else is invalid_request on /cursor."""
        start, end = inp["periodStart"], inp["periodEnd"]
        if end < start:
            return self._err("invalid_request", params={"field": "/periodEnd"})
        who = ctx["caller"]["onBehalfOf"]  # the principal's kind and id: ids are not unique across kinds (5.1 item 6)
        query = (self.svc, who["kind"], who["id"], inp["payrollRunRef"], start, end, inp["pageSize"])
        last = None
        if "cursor" in inp:
            issued = self.cursors.get(inp["cursor"])
            if issued is None or issued[0] != query:
                return self._err("invalid_request", params={"field": "/cursor"})
            last = issued[1]
        rows = sorted((r for r in self.employees
                       if r["joiningDate"] <= end and ("leavingDate" not in r or r["leavingDate"] >= start)
                       and (last is None or r["employeeRef"] > last)), key=lambda r: r["employeeRef"])
        page = rows[:inp["pageSize"]]
        result = {"operation": "read_employee_records",
                  "employees": [{k: r[k] for k in EMPLOYEE_FIELDS if k in r} for r in page]}
        if len(rows) > len(page):
            cursor = self._id("cur")
            self.cursors[cursor] = (query, page[-1]["employeeRef"])
            result["nextCursor"] = cursor
        return self._ok(result)

    def _roles_allow(self, who, target):
        """Section 4.2: every claimed role must be assigned to this user in this tenant (identity), and one of them
        must grant the target write in this tenant's role map. Unknown roles grant nothing."""
        held = set(self.assigned.get(who["id"], []))
        claimed = set(who.get("roleIds", []))
        return bool(claimed) and claimed <= held and any(target in self.roles.get(r, []) for r in claimed)

    @staticmethod
    def _bad_text(inp):
        """Section 5: untrusted text holds no Unicode format (Cf) character (FORMAT_CF) and no default-ignorable code point
        (DEFAULT_IGNORABLE), assigned or not, both pinned at Unicode 18.0.0; the schema already refuses the listed
        controls, bidi marks, separators and the default-ignorable code points of the Basic Multilingual Plane."""
        fields = [(f"/lines/{i}/description", ln.get("description", "")) for i, ln in enumerate(inp.get("lines", []))]
        fields.append(("/note", inp.get("note", "")))
        for ptr, text in fields:
            if any(_format_cf(ord(c)) or _default_ignorable(ord(c)) for c in text):
                return ptr
        return None

    @staticmethod
    def _bad_amount(op, inp):
        """Section 5: an amount carries exactly its currency's minor-unit digits; an unknown currency is refused.
        Returns the JSON Pointer of the first field at fault, or None. Nothing is ever rounded."""
        def digits(v):
            return len(v.split(".", 1)[1]) if "." in v else 0
        checks = []
        if op == "record_payment":
            checks.append(("/amount", inp["amount"], inp["currency"], "/currency"))
        if op == "post_payroll_journal":
            for i, ln in enumerate(inp["lines"]):
                checks += [(f"/lines/{i}/debit", ln["debit"], inp["currency"], "/currency"),
                           (f"/lines/{i}/credit", ln["credit"], inp["currency"], "/currency")]
        if op == "import_bank_statement":
            checks += [(f"/lines/{i}/amount", ln["amount"], ln["currency"], f"/lines/{i}/currency")
                       for i, ln in enumerate(inp["lines"])]
        for ptr, value, cur, cur_ptr in checks:
            if cur not in MINOR_UNITS:
                return cur_ptr
            if digits(value) != MINOR_UNITS[cur]:
                return ptr
        return None

    @staticmethod
    def _calendar_ok(inp):
        """Dates and timestamps must exist, not only match the pattern (section 5)."""
        return TenantEngine._bad_calendar(inp) is None

    @staticmethod
    def _bad_calendar(node, path=""):
        """The JSON Pointer of the first date or timestamp that does not exist, or None."""
        if isinstance(node, dict):
            for k, v in node.items():
                if k in DATE_FIELDS and isinstance(v, str):
                    try:
                        _ts(v + "T00:00:00Z" if len(v) == 10 else v)
                    except ValueError:
                        return f"{path}/{k}"
                bad = TenantEngine._bad_calendar(v, f"{path}/{k}")
                if bad:
                    return bad
        elif isinstance(node, list):
            for i, v in enumerate(node):
                bad = TenantEngine._bad_calendar(v, f"{path}/{i}")
                if bad:
                    return bad
        return None

    def _bad_field(self, req, inp):
        field = self._bad_calendar(inp)
        return {"field": field} if field else None

    def _late_commit(self):
        """The in-flight attempts finish now. A fenced attempt aborts; an unfenced one commits (section 7, rule 3)."""
        for op_id, (nat, lines, result, key) in list(self.pending.items()):
            del self.pending[op_id]
            self.inflight.pop(nat, None)
            for lk in [lk for lk, holder in self.inflight.items() if holder == key]:
                del self.inflight[lk]
            if op_id not in self.fenced:
                self.effects[nat] = result
                self.statement_lines.update(lines)
                rec = self.records.get(key)
                if rec and rec["status"] == "in_progress":
                    rec.update(status="completed", result=copy.deepcopy(result))

    def _grace_elapsed(self):
        """deadlineMs plus the grace passed with no commit or abort: in_progress becomes unknown (section 7)."""
        for key, rec in self.records.items():
            if rec["status"] == "in_progress":
                rec.update(status="unknown", result={**rec["result"], "status": "unknown"})
                for held in [nk for nk, holder in self.inflight.items() if holder == key]:
                    del self.inflight[held]
                    self.locked[held] = key

    def _clock_advance(self):
        """Thirty minutes pass; the engine side releases every expired hold itself (section 5)."""
        self.now += timedelta(minutes=30)
        for rid, res in list(self.reservations.items()):
            if _ts(res["expiresAt"]) <= self.now:
                for ln in self.reservations.pop(rid)["lines"]:
                    self.stock[(ln["itemRef"], ln["locationRef"])] += Decimal(ln["quantity"])

    def _lookup(self, inp):
        rec = self.records.get(inp["idempotencyKey"])
        if rec is None or rec["op"] != inp["operation"]:
            return self._ok({"operation": inp["operation"], "idempotencyKey": inp["idempotencyKey"], "status": "not_found"})
        return self._ok(copy.deepcopy(rec["result"]), replayed=True)

    def _reconcile(self, inp):
        key = inp["idempotencyKey"]
        rec = self.records.get(key)
        if rec is None or rec["op"] != inp["operation"]:
            return self._ok({"operation": inp["operation"], "idempotencyKey": key, "status": "not_found"})
        if rec["status"] != "unknown":
            return self._ok(copy.deepcopy(rec["result"]), replayed=True)
        nat = rec["natural"]
        self.locked.pop(nat, None)
        for lk in rec.get("lines", ()):
            self.locked.pop(lk, None)
        op_id = rec["result"]["operationId"]
        own = nat in self.effects and self.effects[nat]["operationId"] == op_id  # written by this attempt, nobody else
        if not own:
            self.fenced.add(op_id)  # written with the lookup, checked by the attempt's commit
        if own:
            result = copy.deepcopy(self.effects[nat])
            rec.update(status="completed", result=result)
        else:
            result = {"operation": rec["op"], "idempotencyKey": key, "operationId": rec["result"]["operationId"],
                      "status": "not_applied"}
            rec.update(status="not_applied", result=result)
            a = self.approvals.get(rec.get("approvalId"))
            if a and a["status"] in ("approved", "executing"):
                a["status"] = "failed"  # the approval store's own move on a no-effect answer (action-policy table section 7)
        return self._ok(copy.deepcopy(result))

    def _write(self, op, inp, inject):
        key, h = inp["idempotencyKey"], input_hash(op, inp)
        rec = self.records.get(key)
        if rec is not None:
            if rec["op"] != op or rec["hash"] != h:
                return self._err("idempotency_conflict")
            if rec["status"] == "completed":
                return self._ok(copy.deepcopy(rec["result"]), replayed=True)
            if rec["status"] == "unknown":
                return self._err("reconcile_required", operationId=rec["result"]["operationId"])
            if rec["status"] == "in_progress":
                return self._err("in_progress", retryable=True, operationId=rec["result"]["operationId"])
            # not_applied: the same input may run again; the record is kept until the re-run passes every check and
            # is replaced only when the effect is attempted, so a refused re-run still answers not_applied (section 6)
        rerun = rec is not None  # only a not_applied record reaches this point
        refs = [ln["lineRef"] for ln in inp.get("lines", []) if "lineRef" in ln]
        if len(refs) != len(set(refs)):
            return self._err("invalid_request")
        nat = self.natural(op, inp, self.svc)
        line_keys = {("line", inp["bankAccountRef"], ln["bankTransactionId"]) for ln in inp["lines"]} \
            if op == "import_bank_statement" else set()
        if nat in self.locked or line_keys & set(self.locked):
            return self._err("reconcile_required")
        if nat in self.inflight or line_keys & set(self.inflight):
            return self._err("in_progress", retryable=True)
        if op == "reverse_payroll_journal":  # the journal to reverse must be settled first (section 5.2)
            target = ("payroll", inp["payrollRunRef"])
            if target in self.locked:
                return self._err("reconcile_required")
            if target in self.inflight:
                return self._err("in_progress", retryable=True)
            # R4 (action-policy table section 4; AP-FIN-02 is the model row): the approval for this run, this date, this
            # reason and the mirror lines the engine side builds from the journal it holds; no journal held, no digest
            a = self.approvals.get(inp["approvalId"])
            if self._held_journal(inp["payrollRunRef"]) is None \
                    or not self._approval_passes(a, rerun, expiry_required=True) \
                    or a["subjectRef"] != inp["payrollRunRef"] or a["digest"] != inp["expectedDigest"] \
                    or a["digest"] != self._digest(op, inp) or not self._reversal_approver_eligible(a):
                return self._err("approval_required")
        if op in ("submit_approved_invoice", "post_payroll_journal"):
            subject = inp.get("invoiceRef") or inp.get("payrollRunRef")
            digest = inp.get("expectedDigest") or inp.get("sourceDigest")
            a = self.approvals.get(inp["approvalId"])
            if not self._approval_passes(a, rerun) or a["subjectRef"] != subject or a["digest"] != digest:
                return self._err("approval_required")
            if op == "submit_approved_invoice" and inp["invoiceRef"] not in self.drafts:
                return self._err("approval_required")  # no draft held: nothing to recompute from, never hash an empty draft
            if not self._exact_numbers(self.drafts.get(inp.get("invoiceRef"))) or digest != self._digest(op, inp):
                # numbers in the digested draft must be exact integers; the engine recomputes from what it will post (4.2)
                return self._err("approval_required")
        if nat in self.effects and op != "import_bank_statement":
            ref = self.effects[nat]["effectRefs"][0]
            if op == "record_payment":
                was = self.payloads[nat]
                mismatch = [f for f in ("amount", "currency", "partyRef", "invoiceRef")
                            if (Decimal(inp[f]) != Decimal(was[f]) if f == "amount" else inp.get(f) != was.get(f))]
                if mismatch:
                    return self._err("natural_key_conflict", effectRef=ref, mismatch=mismatch)
            else:
                was = self.inputs[nat]
                mismatch = sorted(f for f in set(was) | set(inp) if f != "idempotencyKey" and was.get(f) != inp.get(f))
                if mismatch:
                    return self._err("natural_key_conflict", effectRef=ref, mismatch=mismatch)
            return self._err("duplicate_effect", effectRef=ref)
        if op == "record_payment":
            # ADR-0027, record-ownership section 6.5 rule 4: the approved posting proposal for this payment and these figures;
            # after the existing-effect check, so a changed redelivery stays natural_key_conflict (4.3, 6 rule 5)
            a = self.approvals.get(inp["approvalId"])
            subject = {"providerRef": inp["providerRef"], "providerPaymentId": inp["providerPaymentId"]}
            if not self._approval_passes(a, rerun, expiry_required=True) or a["subjectRef"] != subject \
                    or a["digest"] != self._digest(op, inp) \
                    or not self._payment_approver_eligible(a, inp):
                return self._err("approval_required")
        refusal = self._check(op, inp)
        if refusal:
            return refusal
        self.inputs[nat] = {k: v for k, v in inp.items() if k != "idempotencyKey"}  # no effect on nat yet
        op_id = self._id("bop")
        if inject == "slow_commit":  # the attempt is still running; the caller's transport times out
            shown = {"operation": op, "idempotencyKey": key, "operationId": op_id, "status": "in_progress"}
            self.records[key] = {"op": op, "hash": h, "status": "in_progress", "result": shown, "natural": nat,
                                 "lines": sorted(line_keys), "approvalId": inp.get("approvalId")}
            self.inflight[nat] = key
            for lk in line_keys:  # a running import holds its bank lines too
                self.inflight[lk] = key
            before = dict(self.statement_lines)
            result = self._apply(op, inp, op_id)
            added = {k: v for k, v in self.statement_lines.items() if k not in before}
            self.statement_lines = before  # not committed yet: park it
            self.pending[op_id] = (nat, added, copy.deepcopy(result), key)
            return None
        if inject in ("fail_unknown", "commit_unknown", "pending_unknown"):
            shown = {"operation": op, "idempotencyKey": key, "operationId": op_id, "status": "unknown"}
            self.records[key] = {"op": op, "hash": h, "status": "unknown", "result": shown, "natural": nat,
                                 "lines": sorted(line_keys), "approvalId": inp.get("approvalId")}
            self.locked[nat] = key
            for lk in line_keys:
                self.locked[lk] = key
            if inject == "fail_unknown":
                return self._ok(copy.deepcopy(shown))
            before = dict(self.statement_lines)
            result = self._apply(op, inp, op_id)
            if inject == "pending_unknown":  # still in flight: undo the in-memory apply, park it as pending
                added = {k: v for k, v in self.statement_lines.items() if k not in before}
                self.statement_lines = before
                self.pending[op_id] = (nat, added, copy.deepcopy(result), key)
            else:
                self.effects[nat] = copy.deepcopy(result)
            return self._ok(copy.deepcopy(shown))
        result = self._apply(op, inp, op_id)
        self.effects[nat] = copy.deepcopy(result)
        self.records[key] = {"op": op, "hash": h, "status": "completed", "result": result, "natural": nat}
        if inject == "lose_response":
            return None
        return self._ok(copy.deepcopy(result))

    def _approval_passes(self, a, rerun, expiry_required=False):
        """Section 4.2: the approval store judges expiry at the read from its trusted clock; `approved` and `executing`
        pass, `failed` only for the re-run of the same key and input (after not_applied) before expiry; all else refuses.
        For `record_payment` (expiry_required) a record with no usable `expiresAt` never passes: R3 expiry applies, so an
        approval that cannot expire is refused (fail closed; BO-C-070)."""
        if not a:
            return False
        if expiry_required and (not isinstance(a.get("expiresAt"), str) or not _valid_ts(a["expiresAt"])):
            return False
        if "expiresAt" in a and _ts(a["expiresAt"]) <= self.now:
            return False
        return a["status"] in ("approved", "executing") or (a["status"] == "failed" and rerun)

    def _payment_approvals_required(self, inp):
        """AP-PAY-07 (partner, 2026-12-08): one approver up to the tenant's threshold, two above it. Compared as integers
        in the currency's minor units, never as floats. Unset, malformed or in another currency than the payment's: two
        (fail closed; Eldon, 2026-12-09, BO-C-071). Never converted between currencies."""
        t = self.pay_threshold
        if not isinstance(t, dict) or set(t) != {"amountMinor", "currency"} or type(t["amountMinor"]) is not int \
                or t["amountMinor"] < 0 or t["currency"] not in MINOR_UNITS:
            return 2
        if t["currency"] != inp["currency"]:
            return 2  # no conversion: a payment in another currency than the threshold's needs two approvers
        minor = Decimal(inp["amount"]).scaleb(MINOR_UNITS[inp["currency"]])
        if minor != minor.to_integral_value():
            return None
        return 1 if int(minor) <= t["amountMinor"] else 2

    def _payment_approver_eligible(self, a, inp):
        """Section 4.2 and AP-PAY-07 (Eldon and the partner, 2026-12-08), judged by the approval store at the read from
        its own record: each approver is a human who is the tenant owner or holds the owner-granted finance approver
        role and is never the recorded initiator; above the tenant threshold, or in another currency than the threshold's,
        a second, different approver; the owner alone through break-glass with a written reason, at any amount and in
        any currency, including for a proposal the owner initiated (Eldon, 2026-12-09, BO-C-071). A missing field refuses."""
        def text(v):
            return isinstance(v, str) and bool(v.strip())

        ini, bg = a.get("initiator"), a.get("breakGlass")
        if not isinstance(ini, dict) or ini.get("kind") not in ("system", "user") or not text(ini.get("id")):
            return False  # no initiator recorded, one that is neither the platform nor a user, or an id that is no string
        approvers = [a.get("approver")] + ([a["secondApprover"]] if "secondApprover" in a else [])
        for apr in approvers:
            if not isinstance(apr, dict) or apr.get("kind") != "user" or not text(apr.get("id")):
                return False  # only a human approves (ADR-0027); agents and systems never do; ids are strings, never coerced
            roles = apr.get("roleIds")
            if not isinstance(roles, list) or not all(isinstance(r, str) for r in roles):
                return False  # roles are a list of strings; an object, a nested list or a string fails closed
            if not {"owner", "finance_approver"} & set(roles):
                return False
        if len(approvers) == 2 and approvers[0]["id"] == approvers[1]["id"]:
            return False  # two approvals by one person count once
        if bg is not None:
            reason = bg.get("reason") if isinstance(bg, dict) else None
            if len(approvers) != 1 or "owner" not in approvers[0]["roleIds"] \
                    or not isinstance(reason, str) or not reason.strip():
                return False  # break-glass is the owner's alone, with a written reason
            return True  # owner break-glass: any amount, any currency, own proposal allowed; audit-logged by the store
        if ini["kind"] == "user" and any(apr["id"] == ini["id"] for apr in approvers):
            return False  # the initiator never approves, first or second
        need = self._payment_approvals_required(inp)
        return need is not None and len(approvers) >= need

    def _held_journal(self, run):
        """Section 5.2: the payroll journal this tenant holds for the run, posted through this contract and settled;
        its input (lines, currency, posting date) is what the engine side mirrors. None when there is none."""
        nat = ("payroll", run)
        if nat in self.effects and self.effects[nat]["operation"] == "post_payroll_journal":
            return self.inputs[nat]
        return None

    @staticmethod
    def _mirror(lines):
        """The reversing lines: each posted line with its debit and credit swapped, every other field kept, same order."""
        return [{**ln, "debit": ln["credit"], "credit": ln["debit"]} for ln in lines]

    @staticmethod
    def _reversal_approver_eligible(a):
        """Section 5.2, R4 (action-policy table sections 4 and 6; AP-FIN-02 is the model row), judged by the approval store
        at the read from its own record: a human initiator; an approver who is a human holding `owner` and is not the
        initiator; any further approver the same and a different person; no self-approval and no break-glass."""
        def text(v):
            return isinstance(v, str) and bool(v.strip())

        ini = a.get("initiator")
        if "breakGlass" in a or not isinstance(ini, dict) or ini.get("kind") != "user" or not text(ini.get("id")):
            return False  # a reversal is a person's decision: never the platform, a service or an agent; never break-glass
        approvers = [a.get("approver")] + ([a["secondApprover"]] if "secondApprover" in a else [])
        for apr in approvers:
            if not isinstance(apr, dict) or apr.get("kind") != "user" or not text(apr.get("id")):
                return False
            roles = apr.get("roleIds")
            if not isinstance(roles, list) or not all(isinstance(r, str) for r in roles) or "owner" not in roles:
                return False
            if apr["id"] == ini["id"]:
                return False  # R4: never self-approved, not even by the owner (Q-41)
        return len({apr["id"] for apr in approvers}) == len(approvers)

    @staticmethod
    def _exact_numbers(node):
        """Section 4.2: a JSON number in the digested projection must be an integer of magnitude at most 2^53 - 1
        (an IEEE double holds it exactly, and no other integer parses to the same double); amounts, quantities and
        rates are decimal strings."""
        if isinstance(node, dict):
            return all(TenantEngine._exact_numbers(v) for v in node.values())
        if isinstance(node, list):
            return all(TenantEngine._exact_numbers(v) for v in node)
        if isinstance(node, bool) or node is None or isinstance(node, str):
            return True
        if isinstance(node, _Token):
            # the exact decimal value of the token, read before any binary conversion
            value = Decimal(node.text)
            return value == value.to_integral_value() and abs(value) < 2 ** 53
        if isinstance(node, float):
            return node.is_integer() and abs(node) < 2 ** 53
        return abs(node) < 2 ** 53

    def _digest(self, op, inp):
        """Section 4.2: SHA-256 over canonical JSON of what will be posted, taken from the lines in the call
        (payroll, payment) or from the draft the engine side holds (invoice), never from the caller's claim."""
        if op == "post_payroll_journal":
            body = {k: inp[k] for k in ("payrollRunRef", "postingDate", "currency", "lines")}
        elif op == "record_payment":
            # the operation is in the digest so an approval for another operation on the same payment never matches
            body = {"operation": op, **{k: inp[k] for k in PAYMENT_DIGEST if k in inp}}
        elif op == "reverse_payroll_journal":
            # built from the journal the engine side holds, never from the caller; the operation keeps the posting's own
            # approval (same run, same subject) from ever matching a reversal (section 5.2)
            held = self._held_journal(inp["payrollRunRef"])
            body = {"operation": op, "payrollRunRef": inp["payrollRunRef"], "postingDate": inp["postingDate"],
                    "reason": inp["reason"], "currency": held["currency"], "lines": self._mirror(held["lines"])}
        else:
            body = {"invoiceRef": inp["invoiceRef"], "draft": self.drafts.get(inp["invoiceRef"])}
        return "sha256:" + hashlib.sha256(canonical(body)).hexdigest()

    def _check(self, op, inp):
        if op == "reserve_stock":
            need = {}
            for ln in inp["lines"]:
                k = (ln["itemRef"], ln["locationRef"])
                need[k] = need.get(k, Decimal(0)) + Decimal(ln["quantity"])
            short = [ln["lineRef"] for ln in inp["lines"]
                     if need[(ln["itemRef"], ln["locationRef"])] > self.stock.get((ln["itemRef"], ln["locationRef"]), Decimal(0))]
            if short:
                return self._err("insufficient_stock", lineRefs=short)
            expires = _ts(inp["expiresAt"])
            if expires <= self.now or expires - self.now > MAX_HOLD:
                return self._err("invalid_request", params={"field": "/expiresAt"})
        if op == "release_stock":
            res = self.reservations.get(inp["reservationId"])
            if res is None:
                return self._err("not_found", params={"field": "/reservationId"})
            if self.svc not in (res["by"], "operate_gateway"):
                return self._err("permission_denied")
        if op == "import_bank_statement" and inp["bankAccountRef"] not in self.accounts:
            return self._err("not_found", params={"field": "/bankAccountRef"})
        if op == "post_payroll_journal":
            dr = sum(Decimal(ln["debit"]) for ln in inp["lines"])
            cr = sum(Decimal(ln["credit"]) for ln in inp["lines"])
            one_sided = all((Decimal(ln["debit"]) > 0) != (Decimal(ln["credit"]) > 0) for ln in inp["lines"])
            if dr != cr or not one_sided:
                return self._err("unbalanced_journal")
        if op == "reverse_payroll_journal" and inp["postingDate"] < self._held_journal(inp["payrollRunRef"])["postingDate"]:
            return self._err("invalid_request", params={"field": "/postingDate"})  # never dated before the journal it reverses
        return None

    def _apply(self, op, inp, op_id):
        base = {"operation": op, "idempotencyKey": inp["idempotencyKey"], "operationId": op_id, "status": "completed"}
        if op == "reserve_stock":
            rid = self._id("res")
            for ln in inp["lines"]:
                self.stock[(ln["itemRef"], ln["locationRef"])] -= Decimal(ln["quantity"])
            self.reservations[rid] = {"lines": inp["lines"], "expiresAt": inp["expiresAt"], "by": self.svc}
            return {**base, "effectRefs": [rid], "reservationId": rid, "expiresAt": inp["expiresAt"]}
        if op == "release_stock":
            for ln in self.reservations.pop(inp["reservationId"])["lines"]:
                self.stock[(ln["itemRef"], ln["locationRef"])] += Decimal(ln["quantity"])
            return {**base, "effectRefs": [inp["reservationId"]]}
        if op == "import_bank_statement":
            cur, items, refs = self.accounts[inp["bankAccountRef"]], [], []
            for ln in inp["lines"]:
                lk = (inp["bankAccountRef"], ln["bankTransactionId"])
                if lk in self.statement_lines:  # a known line first, so a changed currency is a conflict (section 5)
                    amount, currency, first = self.statement_lines[lk]
                    mismatch = [f for f, same in (("amount", Decimal(ln["amount"]) == amount),
                                                  ("currency", ln["currency"] == currency)) if not same]
                    items.append({"lineRef": ln["lineRef"], "status": "conflict", "reason": "figures_differ",
                                  "effectRef": first, "mismatch": mismatch} if mismatch
                                 else {"lineRef": ln["lineRef"], "status": "duplicate"})
                elif ln["currency"] != cur:
                    items.append({"lineRef": ln["lineRef"], "status": "rejected", "reason": "currency_mismatch"})
                else:
                    ref = self._id("bsl")
                    self.statement_lines[lk] = (Decimal(ln["amount"]), ln["currency"], ref)
                    refs.append(ref)
                    items.append({"lineRef": ln["lineRef"], "status": "imported", "effectRef": ref})
            return {**base, "effectRefs": refs or [self._id("bst")], "items": items}
        if op == "record_payment":
            self.payloads[self.natural(op, inp)] = {f: inp.get(f) for f in ("amount", "currency", "partyRef", "invoiceRef")}
        prefix = {"submit_approved_invoice": "inv", "post_payroll_journal": "jnl", "record_payment": "pay",
                  "reverse_payroll_journal": "rev"}[op]
        return {**base, "effectRefs": [self._id(prefix)]}


def _build(step, vec_file, ctx_n):
    caller = vec_file["callers"][step.get("as", "user")]
    ctx = copy.deepcopy(vec_file["context"])
    ctx["caller"] = copy.deepcopy(caller)
    ctx["requestId"] = f"01JQ0000000000000000{ctx_n:06d}"
    if "tenant" in step:
        ctx["tenantId"] = step["tenant"]
    if "contractVersion" in step:
        ctx["contractVersion"] = step["contractVersion"]
    inp = copy.deepcopy(step["input"])
    return {"context": ctx, "operation": step["op"], "input": inp}


def _strings(node):
    """Every string in a value: keys, text and nested values."""
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for k, v in node.items():
            yield k
            yield from _strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v)


def _subset(expected, actual, path="$"):
    if isinstance(expected, dict):
        assert isinstance(actual, dict), f"{path}: expected object, got {actual!r}"
        for k, v in expected.items():
            assert k in actual, f"{path}.{k} missing in {actual!r}"
            _subset(v, actual[k], f"{path}.{k}")
    elif isinstance(expected, list):
        assert isinstance(actual, list) and len(actual) == len(expected), f"{path}: {actual!r}"
        for i, (e, a) in enumerate(zip(expected, actual)):
            _subset(e, a, f"{path}[{i}]")
    else:
        assert expected == actual, f"{path}: expected {expected!r}, got {actual!r}"


def test_vectors_have_unique_ids_and_cover_the_rules():
    ids = [v["id"] for v in VECTORS["vectors"]]
    assert len(ids) == len(set(ids))
    injects = {s.get("inject") for v in VECTORS["vectors"] for s in v["steps"]}
    assert FAULTS <= injects and injects - {None} <= FAULTS
    for v in VECTORS["vectors"]:
        for s in v["steps"]:
            if s.get("inject") in PARKED:
                assert s["op"] not in ("reserve_stock", "release_stock"), "the reference parks only attempts that touch no stock"
    ops = {s["op"] for v in VECTORS["vectors"] for s in v["steps"]}
    assert set(WRITES) | set(LOOKUPS) | set(READS) <= ops
    for vid in ids:
        assert vid in DOC, f"{vid} not listed in business-operations.md section 10"


@pytest.mark.parametrize("vec", VECTORS["vectors"], ids=lambda v: v["id"])
def test_vector(vec):
    state = copy.deepcopy(VECTORS["state"])
    state.update(copy.deepcopy(vec.get("state", {})))
    tenants = {VECTORS["context"]["tenantId"]: state}
    for tid, other in VECTORS["otherTenants"].items():
        tenants[tid] = {"now": state["now"], **copy.deepcopy(other)}
    eng = ReferenceEngine(tenants, VECTORS["permissions"])
    saved = {}
    for i, step in enumerate(vec["steps"]):
        step = json.loads(re.sub(r'"\$([a-zA-Z]+)"', lambda m: json.dumps(saved[m.group(1)]), json.dumps(step)))
        req = _build(step, VECTORS, i)
        exp = step["expect"]
        if exp != "transport_lost" and exp.get("error", {}).get("code") != "invalid_request" and not step.get("inputInvalid"):
            errs = [e.message for e in REQUEST.iter_errors(req)]
            assert not errs, f"{vec['id']} step {i} request invalid: {errs}"
        resp = eng.handle(req, step.get("inject"))
        if exp == "transport_lost":
            assert resp is None, f"{vec['id']} step {i}: expected a lost response"
            continue
        assert resp is not None
        errs = [e.message for e in RESPONSE.iter_errors(resp)]
        assert not errs, f"{vec['id']} step {i} response invalid: {errs}"
        _subset(exp, resp, f"{vec['id']}[{i}]")
        assert not [t for t in _strings(resp) if ENGINE_NAMES.search(t)], "a response string names the engine (section 8)"
        if not resp["ok"]:
            err = resp["error"]
            assert err["retryable"] == (err["code"] in RETRYABLE)
            assert err["messageKey"] == f"bo.error.{err['code']}"
            assert set(err.get("details", {})) <= DETAILS_KEYS, "details holds only the documented keys"
            if err["code"] == "tenant_not_served":
                assert eng.security_log, "an unserved tenant is logged on the engine side's security log"
            if "field" in err.get("params", {}):
                cur = step["input"]
                for part in err["params"]["field"].strip("/").split("/"):  # params.field is a JSON Pointer into the input
                    cur = cur[int(part)] if isinstance(cur, list) else cur[part]
        if step["op"] in READS and resp["ok"]:  # 5.1 item 6: nextCursor only while more remain, so a last page has none
            pages_on = "/result/nextCursor" in step.get("save", {}).values()
            assert ("nextCursor" in resp["result"]) == pages_on, f"{vec['id']} step {i}: nextCursor present iff saved"
        if "auditIn" in step:  # tenant audit ids are aud_<n>ref, the security log's are aud_sec<n> (section 4.3)
            assert resp["auditId"].startswith("aud_sec") == (step["auditIn"] == "security"), f"{vec['id']} step {i}: wrong audit store"
        for name, ptr in step.get("save", {}).items():
            cur = resp
            for part in ptr.strip("/").split("/"):
                cur = cur[int(part)] if isinstance(cur, list) else cur[part]
            saved[name] = cur


# ---------------------------------------------------------------- 4. drift, canonical form, schema rules

def _doc_permissions():
    """Parse the section 4.2 table of the Markdown into {operation: (services, kinds)}."""
    part = DOC.split("### 4.2 Authorisation", 1)[1].split("\n### ", 1)[0]
    rows = re.findall(r"^\| ([a-z_, ]+) \| ([^|]+) \| ([^|]+) \| ([^|]+) \|$", part, re.M)
    out = {}
    for ops, services, kinds, approval in rows:
        for op in (o.strip() for o in ops.split(",")):
            out[op] = (services.strip(), {k.strip() for k in kinds.split(",")}, approval.strip())
    return out


def test_permission_table_in_doc_matches_the_vector_file():
    doc, perm = _doc_permissions(), VECTORS["permissions"]
    assert set(doc) == set(perm) == set(WRITES) | set(LOOKUPS) | set(READS), "the doc and the vectors list different operations"
    writes = {op: set(perm[op]["services"]) for op in WRITES}
    for op, (services, kinds, approval) in doc.items():
        assert kinds == set(perm[op]["onBehalfOf"]), f"{op}: onBehalfOf differs between doc and vectors"
        if op in WRITES or op in READS:
            assert {x.strip() for x in services.split(",")} == set(perm[op]["services"]), f"{op}: services differ between doc and vectors"
        else:
            named = {x.strip() for x in services.replace("a service allowed the target write, or", "").split(",")}
            always = set(perm[op].get("alwaysServices", []))
            assert named == always, f"{op}: the services named in the doc differ from alwaysServices"
            expected = set().union(*writes.values()) | always if services.startswith("a service allowed") else always
            assert set(perm[op]["services"]) == expected, f"{op}: services differ between doc and vectors"
        assert ("approvalId" in approval) == (op in APPROVED), f"{op}: approval column"
    # ADR-0027 and record-ownership section 6.5 rule 4: every payment posting waits for a human approval (DSC-033)
    assert "record-ownership.md" in doc["record_payment"][2] and "6.5 rule 4" in doc["record_payment"][2]


def test_payment_row_is_ap_pay_07_not_the_checkout_row():
    """DSC-033: `record_payment` is action-policy row AP-PAY-07; AP-PAY-01 is the DSC-021 hosted checkout row."""
    assert "AP-PAY-07" in DOC and "AP-PAY-01" not in DOC
    vectors = json.dumps(VECTORS, ensure_ascii=False)
    assert "AP-PAY-07" in vectors and "AP-PAY-01" not in vectors


def test_every_approved_write_requires_an_approval_id():
    """DSC-033: a write the table marks as approved cannot be sent without `approvalId`; the schema refuses it."""
    for op in APPROVED:
        assert "approvalId" in SCHEMA["$defs"][f"input_{op}"]["required"], op
    step = next(s for v in VECTORS["vectors"] for s in v["steps"] if s["op"] == "record_payment" and s["as"] == "payments")
    req = _build(step, VECTORS, 1)
    assert not list(REQUEST.iter_errors(req))
    del req["input"]["approvalId"]
    assert list(REQUEST.iter_errors(req)), "record_payment without approvalId must fail the schema"
    # every posted payment field is digested (4.2): a field added to the input must join the digest
    posted = set(SCHEMA["$defs"]["input_record_payment"]["properties"]) - {"idempotencyKey", "approvalId"}
    assert posted == set(PAYMENT_DIGEST), "PAYMENT_DIGEST differs from the record_payment input fields"


def test_schema_refuses_separators_in_text_and_raw_principal_ids():
    text = re.compile(SCHEMA["$defs"]["externalText"]["not"]["pattern"])
    assert text.search("a\u2028b") and text.search("a\u2029b"), "U+2028 and U+2029 split lines in logs (section 5)"
    assert not text.search("Transfer ref 49 تحويل")
    assert all(text.search("a" + chr(cp) + "b") for cp in range(0x2060, 0x2070)), "U+2060 to U+206F, U+2065 (unassigned) included"
    who = SCHEMA["$defs"]["context"]["properties"]["caller"]["properties"]["onBehalfOf"]["properties"]
    for name in ("id", "supportGrantId"):
        pat = re.compile(who[name]["pattern"])
        assert pat.match("grant-fixture-1") and pat.match("usr_fixture_owner")
        assert not pat.match("usr\u202efixture") and not pat.match("usr fixture") and not pat.match("usr\nfixture"), name


def test_idempotency_key_is_a_ulid_or_uuid():
    key = SCHEMA["$defs"]["idempotencyKey"]
    pat = re.compile(key["pattern"])
    assert pat.match("01JQ0000000000000000000KEY") and pat.match("3f2b8c1e-4d5a-4b6c-8d7e-9f0a1b2c3d4e")
    assert not pat.match("attempt-0001-aaaaaaaa") and not pat.match("1234567890123456")


def test_canonical_form_is_rfc_8785_not_a_sorted_dump():
    draft = next(d["draft"] for d in VECTORS["state"]["drafts"] if d["invoiceRef"] == "INV-3")
    naive = json.dumps(draft, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert canonical(draft).decode() != naive, "BO-C-037 must tell an RFC 8785 digest from a sorted-key dump"
    assert canonical({"n": 100.0, "\U0001F600": 1, "\uff5a": 2}).decode() == '{"n":100,"\U0001F600":1,"\uff5a":2}'


def test_calendar_check_finds_nonexistent_dates():
    assert TenantEngine._bad_calendar({"postingDate": "2026-02-30"}) == "/postingDate"
    assert TenantEngine._bad_calendar({"lines": [{"bookingDate": "2026-13-45"}]}) == "/lines/0/bookingDate"
    assert TenantEngine._bad_calendar({"expiresAt": "2026-12-04T25:00:00Z"}) == "/expiresAt"
    assert TenantEngine._bad_calendar({"postingDate": "2024-02-29", "expiresAt": "2026-12-04T10:15:00Z"}) is None
    assert DATE_FIELDS == {"expiresAt", "postingDate", "receivedAt", "bookingDate", "valueDate", "periodStart", "periodEnd",
                           "joiningDate", "leavingDate"}


def test_error_has_no_free_text_and_binds_the_message_key():
    err = SCHEMA["$defs"]["error"]
    assert "message" not in err["properties"], "free text stays in the internal log under the auditId (section 8)"
    assert err["properties"]["params"]["additionalProperties"] is False and set(err["properties"]["params"]["properties"]) == {"field"}
    bound = {e["if"]["properties"]["code"]["const"] for e in err["allOf"] if "const" in e["if"]["properties"]["code"]}
    assert bound == set(err["properties"]["code"]["enum"]), "every code binds its messageKey"
    bad = {"ok": False, "auditId": "aud_fixture0001", "error": {"code": "not_found", "retryable": False, "messageKey": "bo.error.in_progress"}}
    assert not RESPONSE.is_valid(bad)


def test_mismatch_names_only_input_fields():
    enum = set(SCHEMA["$defs"]["error"]["properties"]["details"]["properties"]["mismatch"]["items"]["enum"])
    natural = {"reserve_stock": {"holdRef"}, "release_stock": {"reservationId"}, "submit_approved_invoice": {"invoiceRef"},
               "post_payroll_journal": {"payrollRunRef"}, "reverse_payroll_journal": {"payrollRunRef"}}
    for op, nat in natural.items():
        assert set(SCHEMA["$defs"][f"input_{op}"]["properties"]) - {"idempotencyKey"} - nat <= enum, op
    assert {"amount", "currency", "partyRef"} <= enum


def test_decimal_normal_forms():
    d = SCHEMA["$defs"]
    signed, qty = re.compile(d["signedAmount"]["pattern"]), re.compile(d["quantity"]["pattern"])
    assert all(signed.match(v) for v in ("0.00", "-20.00", "500.00", "-0.01", "7"))
    assert not any(signed.match(v) for v in ("-0.00", "-0", "007.00", ".5", "1e3", "1.0000"))
    assert all(qty.match(v) for v in ("1", "1.5", "0.25"))
    assert not any(qty.match(v) for v in ("1.0", "1.50", "0", "01"))
    assert TenantEngine._bad_amount("record_payment", {"amount": "10.0", "currency": "SAR"}) == "/amount"
    assert TenantEngine._bad_amount("record_payment", {"amount": "10.000", "currency": "KWD"}) is None
    assert TenantEngine._bad_amount("record_payment", {"amount": "10.00", "currency": "ZZZ"}) == "/currency"
    pos = re.compile(d["positiveAmount"]["pattern"])
    assert all(pos.match(v) for v in ("0.50", "0.10", "0.001", "1.50", "100.00", "5"))
    assert not any(pos.match(v) for v in ("0.00", "0", "0.000", "-1.00", "01.00"))
    for name in ("date", "timestamp", "semver"):
        assert not re.compile(d[name]["pattern"]).match("٢٠٢٦-٠١-٠١"), f"{name} must not accept non-ASCII digits"


def test_exact_integer_limit_is_two_to_the_53_minus_one():
    """Section 4.2: 2^53 and 2^53 + 1 parse to the same double, so the largest exact JSON integer is 2^53 - 1."""
    assert TenantEngine._exact_numbers({"n": 2 ** 53 - 1}) and TenantEngine._exact_numbers({"n": -(2 ** 53 - 1)})
    assert not TenantEngine._exact_numbers({"n": 2 ** 53}) and not TenantEngine._exact_numbers({"n": float(2 ** 53)})


def test_fixture_digests_match_a_double_parsing_rfc_8785_engine():
    """BO-C-047: every integer in a digested draft survives a round trip through an IEEE double, so an RFC 8785
    engine computes the same digest as this reference; INV-6's approval matches its draft, so its refusal tests
    the integer limit, not a digest mismatch."""
    def as_double(node):
        if isinstance(node, dict):
            return {k: as_double(v) for k, v in node.items()}
        if isinstance(node, list):
            return [as_double(v) for v in node]
        if isinstance(node, int) and not isinstance(node, bool):
            return float(node)
        return node
    for d in VECTORS["state"]["drafts"]:
        body = {"invoiceRef": d["invoiceRef"], "draft": d["draft"]}
        assert canonical(body) == canonical(as_double(body)), d["invoiceRef"]
    draft = next(d["draft"] for d in VECTORS["state"]["drafts"] if d["invoiceRef"] == "INV-6")
    approval = next(a for a in VECTORS["state"]["approvals"] if a["approvalId"] == "APR-INV-6")
    assert approval["digest"] == "sha256:" + hashlib.sha256(canonical({"invoiceRef": "INV-6", "draft": draft})).hexdigest()
    assert not TenantEngine._exact_numbers(draft), "INV-6 must be refused by the integer limit (section 4.2)"


def test_engine_refuses_the_whole_tag_block():
    """Section 5: the engine side refuses every character in the Tags block U+E0000 to U+E007F, assigned or not
    (U+E0000 and U+E0002 to U+E001F are unassigned, so a Cf check alone misses them)."""
    for cp in (0xE0000, 0xE0001, 0xE0010, 0xE0041, 0xE007F):
        assert TenantEngine._bad_text({"lines": [{"description": "ref " + chr(cp)}]}) == "/lines/0/description", hex(cp)
    assert TenantEngine._bad_text({"lines": [{"description": "Transfer ref 49 تحويل"}]}) is None


EXTERNAL_TEXT = Draft202012Validator({"$schema": SCHEMA["$schema"], "$defs": SCHEMA["$defs"], "$ref": "#/$defs/externalText"})


def test_every_default_ignorable_code_point_is_refused():
    """Section 5 (DSC-031): every Default_Ignorable_Code_Point of Unicode 18.0.0 is refused in untrusted text. The schema
    refuses those of the Basic Multilingual Plane; the engine side refuses all of them, and is the only refusal outside
    that plane (a portable pattern cannot express supplementary ranges)."""
    assert all(lo <= hi for lo, hi in DEFAULT_IGNORABLE)
    assert all(a[1] < b[0] for a, b in zip(DEFAULT_IGNORABLE, DEFAULT_IGNORABLE[1:])), "sorted, not overlapping"
    assert sum(hi - lo + 1 for lo, hi in DEFAULT_IGNORABLE) == 4174    # Unicode 18.0.0 DerivedCoreProperties.txt
    for lo, hi in DEFAULT_IGNORABLE:
        for cp in range(lo, hi + 1):
            text = "ref " + chr(cp) + " 49"
            if cp <= 0xFFFF:
                assert not EXTERNAL_TEXT.is_valid(text), hex(cp)
            else:
                assert EXTERNAL_TEXT.is_valid(text), hex(cp)              # the engine side is the only refusal here
            assert TenantEngine._bad_text({"lines": [{"description": text}]}) == "/lines/0/description", hex(cp)
            assert TenantEngine._bad_text({"note": text}) == "/note", hex(cp)


def test_arabic_and_latin_bank_text_still_passes():
    for text in ("Transfer ref 49 تحويل", "حوالة واردة من مؤسسة النور ٤٩", "POS 1234 مدى", "Salary – Dec ١٤٤٨"):
        assert EXTERNAL_TEXT.is_valid(text), text
        assert TenantEngine._bad_text({"lines": [{"description": text}], "note": text}) is None, text


def test_loader_refuses_a_duplicate_member_name_and_keeps_the_number_token():
    """Section 4.2: a request or stored draft with a duplicate member name is refused; the integer check reads the
    number token's exact decimal value, so 100.00000000000000001 is not an integer even though it parses to 100.0."""
    with pytest.raises(ValueError):
        _load('{"units": 1, "units": 2}')
    assert not TenantEngine._exact_numbers(_load('{"units": 100.00000000000000001}'))
    assert TenantEngine._exact_numbers(_load('{"units": 100.0}')) and TenantEngine._exact_numbers(_load('{"units": 9007199254740991}'))
    assert not TenantEngine._exact_numbers(_load('{"units": -9007199254740992}'))


def test_every_format_code_point_is_refused():
    """Section 5: every format (Cf) code point of Unicode 18.0.0 is refused in untrusted text, whatever Unicode version
    the interpreter ships. Those that are not default-ignorable and not in the schema pattern (U+0600 to U+0605, U+06DD,
    U+070F, U+0890, U+0891, U+08E2, U+110BD, U+110CD, U+13430 to U+1343F) are refused on the engine side only."""
    assert all(lo <= hi for lo, hi in FORMAT_CF)
    assert all(a[1] < b[0] for a, b in zip(FORMAT_CF, FORMAT_CF[1:])), "sorted, not overlapping"
    assert sum(hi - lo + 1 for lo, hi in FORMAT_CF) == 170              # Unicode 18.0.0 DerivedGeneralCategory.txt
    engine_only = set()
    for lo, hi in FORMAT_CF:
        for cp in range(lo, hi + 1):
            text = "ref " + chr(cp) + " 49"
            if EXTERNAL_TEXT.is_valid(text):
                engine_only.add(cp)
            assert TenantEngine._bad_text({"lines": [{"description": text}]}) == "/lines/0/description", hex(cp)
            assert TenantEngine._bad_text({"note": text}) == "/note", hex(cp)
    assert engine_only == {*range(0x0600, 0x0606), 0x06DD, 0x070F, 0x0890, 0x0891, 0x08E2, 0x110BD, 0x110CD,
                           *range(0x13430, 0x13440), *range(0x1BCA0, 0x1BCA4), *range(0x1D173, 0x1D17B),
                           0xE0001, *range(0xE0020, 0xE0080)}


def test_vectors_pin_engine_side_format_characters_in_both_fields():
    """BO-C-050 carries engine-only Cf code points (U+0600, U+110BD, U+13430, U+1343F) in bank text and a refused code point in
    the reconcile `note`, so an engine side that skips either check fails a vector."""
    vec = next(v for v in VECTORS["vectors"] if v["id"] == "BO-C-050")
    descs = {ln["description"] for st in vec["steps"] for ln in st["input"].get("lines", [])}
    for cp in (0x0600, 0x110BD, 0x13430, 0x1343F):
        assert _format_cf(cp) and not _default_ignorable(cp)
        assert any(chr(cp) in d for d in descs), hex(cp)
    notes = [st for st in vec["steps"] if st["op"] == "reconcile_unknown" and "note" in st["input"]]
    assert {st["expect"]["error"].get("params", {}).get("field") for st in notes} == {None, "/note"}


# ---------------------------------------------------------------- 5. the employee read (0.4.0, GOV-095, ADR-0108)

SALARY_LIKE = re.compile(r"salary|slip|structure|pay|wage|allowance|deduction|bank|iban|account|national|passport|"
                         r"birth|gender|phone|email|address|document|tax|grade|bonus|loan", re.I)


def test_employee_read_returns_only_the_named_fields():
    """ADR-0076 item 8: the read returns only fields named in ADR-0108 and never a salary structure or salary slip field.
    The allow-list is closed at every level; the name scan is a second guard."""
    d = SCHEMA["$defs"]
    rec = d["employeeRecord"]
    assert rec["additionalProperties"] is False and set(rec["properties"]) == set(EMPLOYEE_FIELDS)
    assert not [f for f in rec["properties"] if SALARY_LIKE.search(f)]
    res = d["readResult"]
    assert res["additionalProperties"] is False and set(res["properties"]) == {"operation", "employees", "nextCursor"}
    assert res["properties"]["employees"]["items"] == {"$ref": "#/$defs/employeeRecord"}
    adr = (C.parent / "docs/decisions/ADR-0108-business-operations-0-4-0-employee-read.md").read_text(encoding="utf-8")
    named = set(re.findall(r"^\| `([A-Za-z]+)` \|", adr, re.M))
    assert named == set(EMPLOYEE_FIELDS), "the ADR's field table and the schema differ"
    assert named == _doc_codes_any("### 5.1 Employee read", r"^\| `([A-Za-z]+)` \|"), "the contract's field table differs"


def _doc_codes_any(heading, pattern):
    part = DOC.split(heading, 1)[1].split("\n## ", 1)[0].split("\n### ", 1)[0]
    return set(re.findall(pattern, part, re.M))


def test_employee_read_is_no_write_and_cannot_be_looked_up():
    d = SCHEMA["$defs"]
    inp = d["input_read_employee_records"]
    assert "idempotencyKey" not in inp["properties"] and inp["additionalProperties"] is False
    assert "read_employee_records" not in d["writeOperation"]["enum"], "get_outcome and reconcile_unknown never target a read"
    assert set(inp["properties"]) == {"payrollRunRef", "periodStart", "periodEnd", "pageSize", "cursor"}, \
        "no filter or sort on a field the read does not return"
    ok = {"ok": True, "auditId": "aud_fixture0001", "replayed": False,
          "result": {"operation": "read_employee_records", "employees": [
              {"employeeRef": "EMP-1", "joiningDate": "2024-01-01"}]}}
    assert RESPONSE.is_valid(ok)
    assert not RESPONSE.is_valid({**ok, "replayed": True}), "a read never replays"
    leak = copy.deepcopy(ok)
    leak["result"]["employees"][0]["baseSalary"] = "12000.00"
    assert not RESPONSE.is_valid(leak), "an unnamed field fails the schema"
    leak = copy.deepcopy(ok)
    leak["result"]["salaryStructureRef"] = "SS-1"
    assert not RESPONSE.is_valid(leak)


def test_employee_read_vectors_never_return_an_unnamed_field_or_value():
    """Every read response in the vectors carries only the named fields, and no value of a fixture field that is not
    named (salary structure, salary slips, bank account, identity numbers, birth date) reaches any response string."""
    reads = [s for v in VECTORS["vectors"] for s in v["steps"] if s["op"] in READS]
    assert len(reads) >= 10
    hidden = set()
    for state in [VECTORS["state"], *VECTORS["otherTenants"].values()]:
        for raw in state.get("employees", []):
            assert set(raw) - set(EMPLOYEE_FIELDS), "the fixture must hold fields the read may not return"
            for k, v in raw.items():
                if k not in EMPLOYEE_FIELDS:
                    hidden |= set(_strings(v))
    assert any(SALARY_LIKE.search(k) for st in [VECTORS["state"]] for r in st["employees"] for k in r)
    eng_states = {VECTORS["context"]["tenantId"]: copy.deepcopy(VECTORS["state"])}
    for tid, other in VECTORS["otherTenants"].items():
        eng_states[tid] = {"now": VECTORS["state"]["now"], **copy.deepcopy(other)}
    for vec in VECTORS["vectors"]:
        if not any(s["op"] in READS for s in vec["steps"]):
            continue
        state = copy.deepcopy(VECTORS["state"])
        state.update(copy.deepcopy(vec.get("state", {})))
        tenants = {**eng_states, VECTORS["context"]["tenantId"]: state}
        eng = ReferenceEngine(tenants, VECTORS["permissions"])
        saved = {}
        for i, step in enumerate(vec["steps"]):
            step = json.loads(re.sub(r'"\$([a-zA-Z]+)"', lambda m: json.dumps(saved[m.group(1)]), json.dumps(step)))
            resp = eng.handle(_build(step, VECTORS, i), step.get("inject"))
            if resp is None:
                continue
            assert not set(_strings(resp)) & hidden, f"{vec['id']} step {i}: a value of an unnamed field was returned"
            for emp in (resp.get("result") or {}).get("employees", []):
                assert set(emp) <= set(EMPLOYEE_FIELDS), f"{vec['id']} step {i}"
            for name, ptr in step.get("save", {}).items():
                cur = resp
                for part in ptr.strip("/").split("/"):
                    cur = cur[int(part)] if isinstance(cur, list) else cur[part]
                saved[name] = cur


def test_employee_reads_are_audited_in_the_tenant_store():
    """Section 5.1: every employee read, served or refused after the tenant is known, is written to that tenant's audit
    store with the run, the period, the principal and the employee refs returned, never the field values; a refusal
    records the calling service, the principal (kind and id) and the error code, and a permitted caller's refusal also
    its params.field, so cursor probing shows in the tenant's audit."""
    state = copy.deepcopy(VECTORS["state"])
    eng = ReferenceEngine({VECTORS["context"]["tenantId"]: state}, VECTORS["permissions"])
    step = next(s for v in VECTORS["vectors"] if v["id"] == "BO-C-072" for s in v["steps"] if s["op"] in READS)
    resp = eng.handle(_build(step, VECTORS, 1))
    assert resp["ok"] and not resp["auditId"].startswith("aud_sec")
    log = eng.tenants[VECTORS["context"]["tenantId"]].read_log
    keys = {"auditId", "payrollRunRef", "periodStart", "periodEnd", "service", "principalKind", "principal",
            "employeeRefs", "outcome", "errorCode", "field"}
    assert log[-1]["errorCode"] is None and log[-1]["field"] is None
    assert log and log[-1]["auditId"] == resp["auditId"] and log[-1]["outcome"] == "served"
    assert log[-1]["employeeRefs"] == [e["employeeRef"] for e in resp["result"]["employees"]]
    assert (log[-1]["payrollRunRef"], log[-1]["periodStart"], log[-1]["periodEnd"]) == (
        step["input"]["payrollRunRef"], step["input"]["periodStart"], step["input"]["periodEnd"])
    assert set(log[-1]) == keys
    refused = next(s for v in VECTORS["vectors"] if v["id"] == "BO-C-073" for s in v["steps"] if s["as"] == "storefront")
    resp = eng.handle(_build(refused, VECTORS, 2))
    assert not resp["ok"] and not resp["auditId"].startswith("aud_sec")
    assert len(log) == 2 and log[-1]["auditId"] == resp["auditId"] and log[-1]["outcome"] == "refused"
    assert set(log[-1]) == keys and log[-1]["service"] == "storefront"
    assert log[-1]["principal"] == VECTORS["callers"]["storefront"]["onBehalfOf"]["id"]
    assert log[-1]["payrollRunRef"] is None and log[-1]["periodStart"] is None and log[-1]["periodEnd"] is None
    assert log[-1]["employeeRefs"] == [], "a refusal records no run, period or employee ref: its input is never parsed"
    assert log[-1]["errorCode"] == "permission_denied" and log[-1]["field"] is None
    probe = {**step, "input": {**step["input"], "cursor": "cur_99999999ref"}}  # a permitted caller probing cursors
    resp = eng.handle(_build(probe, VECTORS, 3))
    assert not resp["ok"] and resp["error"]["code"] == "invalid_request"
    assert len(log) == 3 and log[-1]["outcome"] == "refused" and log[-1]["auditId"] == resp["auditId"]
    assert (log[-1]["errorCode"], log[-1]["field"]) == ("invalid_request", "/cursor")
    assert log[-1]["payrollRunRef"] is None and log[-1]["employeeRefs"] == [], "a refusal records no other input"


def test_a_lookup_on_the_read_is_invalid_input_for_every_caller():
    """4.3 item 2: the permission step compares a lookup's target with the closed write list, so a lookup naming the
    read fails the input schema (invalid_request) for every caller alike, never permission_denied for some."""
    for who in ("payroll", "storefront", "bank"):
        eng = ReferenceEngine({VECTORS["context"]["tenantId"]: copy.deepcopy(VECTORS["state"])}, VECTORS["permissions"])
        step = {"op": "get_outcome", "as": who,
                "input": {"idempotencyKey": "01JQK000770000000000000000", "operation": "read_employee_records"}}
        resp = eng.handle(_build(step, VECTORS, 1))
        assert not resp["ok"] and resp["error"]["code"] == "invalid_request", who


def test_a_read_cursor_is_bound_to_the_principal_kind_and_id():
    """5.1 item 6: a cursor is bound to the principal's kind and id, so a user whose id equals a system principal's id
    cannot continue that principal's read."""
    state = copy.deepcopy(VECTORS["state"])
    sys_id = VECTORS["callers"]["payroll"]["onBehalfOf"]["id"]
    state["roleAssignments"][sys_id] = ["payroll_reader"]
    eng = ReferenceEngine({VECTORS["context"]["tenantId"]: state}, VECTORS["permissions"])
    vf = copy.deepcopy(VECTORS)
    vf["callers"]["same_id_user"] = {"service": "payroll_service",
                                     "onBehalfOf": {"kind": "user", "id": sys_id, "roleIds": ["payroll_reader"]}}
    inp = {"payrollRunRef": "PAYRUN-2026-11", "periodStart": "2026-11-01", "periodEnd": "2026-11-30", "pageSize": 2}
    first = eng.handle(_build({"op": "read_employee_records", "as": "payroll", "input": inp}, vf, 1))
    assert first["ok"] and "nextCursor" in first["result"]
    nxt = {**inp, "cursor": first["result"]["nextCursor"]}
    assert eng.handle(_build({"op": "read_employee_records", "as": "same_id_user", "input": inp}, vf, 2))["ok"]
    resp = eng.handle(_build({"op": "read_employee_records", "as": "same_id_user", "input": nxt}, vf, 3))
    assert not resp["ok"] and resp["error"].get("params") == {"field": "/cursor"}
    assert eng.handle(_build({"op": "read_employee_records", "as": "payroll", "input": nxt}, vf, 4))["ok"]


# ---------------------------------------------------------------- 6. the payroll journal reversal (0.5.0, GOV-096, ADR-0114)

def test_reversal_input_carries_no_figures_and_no_free_text():
    """Section 5.2: the caller names the run, the date and a closed reason; the engine side builds the lines itself, so no
    amount, line or account can be sent, and no untrusted free text reaches the reversal."""
    inp = SCHEMA["$defs"]["input_reverse_payroll_journal"]
    assert set(inp["properties"]) == {"idempotencyKey", "payrollRunRef", "approvalId", "expectedDigest", "postingDate", "reason"}
    assert inp["additionalProperties"] is False and set(inp["required"]) == set(inp["properties"])
    assert set(inp["properties"]["reason"]["enum"]) == {"wrong_figures", "wrong_accounts", "wrong_cost_centres",
                                                        "wrong_employees", "wrong_posting_date"}
    assert "reverse_payroll_journal" in SCHEMA["$defs"]["writeOperation"]["enum"]


def test_reversal_digest_is_the_mirror_of_the_held_journal():
    """Section 5.2: the approval's digest is over the mirror entry of the posted journal (debit and credit swapped), with
    the operation, run, date and reason; the posting's own approval and a digest over the unmirrored lines never match."""
    post = next(s["input"] for v in VECTORS["vectors"] if v["id"] == "BO-C-078" for s in v["steps"]
                if s["op"] == "post_payroll_journal")
    approvals = {a["approvalId"]: a for a in VECTORS["state"]["approvals"]}

    def body(lines, reason="wrong_figures"):
        return {"operation": "reverse_payroll_journal", "payrollRunRef": post["payrollRunRef"], "postingDate": "2026-12-04",
                "reason": reason, "currency": post["currency"], "lines": lines}
    mirror = TenantEngine._mirror(post["lines"])
    assert [(m["debit"], m["credit"]) for m in mirror] == [(p["credit"], p["debit"]) for p in post["lines"]]
    assert approvals["APR-REV-1"]["digest"] == "sha256:" + hashlib.sha256(canonical(body(mirror))).hexdigest()
    assert approvals["APR-REV-UNMIRRORED"]["digest"] == "sha256:" + hashlib.sha256(canonical(body(post["lines"]))).hexdigest()
    assert approvals["APR-PAY-1"]["subjectRef"] == approvals["APR-REV-1"]["subjectRef"], "same subject: only the digest tells them apart"
    assert len({approvals[k]["digest"] for k in ("APR-PAY-1", "APR-REV-1", "APR-REV-UNMIRRORED", "APR-REV-2")}) == 4


def test_reversal_approval_is_r4():
    """Section 5.2: one owner approver who is not the initiator, a human initiator, no break-glass, no self-approval."""
    ok = {"initiator": {"kind": "user", "id": "u1"}, "approver": {"kind": "user", "id": "u2", "roleIds": ["owner"]}}
    assert TenantEngine._reversal_approver_eligible(ok)
    bad = [
        {**ok, "initiator": {"kind": "system", "id": "payroll_service-fixture"}},
        {**ok, "initiator": {"kind": "agent", "id": "agt_1"}},
        {**ok, "approver": {"kind": "user", "id": "u1", "roleIds": ["owner"]}},
        {**ok, "approver": {"kind": "agent", "id": "u2", "roleIds": ["owner"]}},
        {**ok, "approver": {"kind": "user", "id": "u2", "roleIds": ["finance_approver"]}},
        {**ok, "approver": {"kind": "user", "id": "u2", "roleIds": "owner"}},
        {**ok, "breakGlass": {"reason": "month end"}},
        {**ok, "breakGlass": None},
        {**ok, "secondApprover": {"kind": "user", "id": "u2", "roleIds": ["owner"]}},
        {**ok, "secondApprover": {"kind": "user", "id": "u1", "roleIds": ["owner"]}},
        {"approver": ok["approver"]},
        {"initiator": ok["initiator"]},
    ]
    assert not [b for b in bad if TenantEngine._reversal_approver_eligible(b)]


def test_a_reversal_vector_pins_every_line_field_and_the_order():
    """Section 5.2 item 1: an engine side that drops `costCentreRef` or `employeeRef` from the mirror, or reorders or
    truncates the lines, must fail a vector: BO-C-084 reverses an uneven journal of three or more lines carrying both."""
    vec = next(v for v in VECTORS["vectors"] if v["id"] == "BO-C-084")
    lines = next(s["input"]["lines"] for s in vec["steps"] if s["op"] == "post_payroll_journal")
    assert len(lines) >= 3 and len({ln["debit"] for ln in lines}) >= 3
    assert any("costCentreRef" in ln for ln in lines) and any("employeeRef" in ln for ln in lines)
    ok = next(s for s in vec["steps"] if s["op"] == "reverse_payroll_journal" and s["expect"]["ok"])
    approved = {a["approvalId"]: a for a in VECTORS["state"]["approvals"]}[ok["input"]["approvalId"]]["digest"]
    body = {"operation": "reverse_payroll_journal", "payrollRunRef": ok["input"]["payrollRunRef"],
            "postingDate": ok["input"]["postingDate"], "reason": ok["input"]["reason"], "currency": "SAR"}

    def digest(lines_):
        return "sha256:" + hashlib.sha256(canonical({**body, "lines": lines_})).hexdigest()
    mirror = TenantEngine._mirror(lines)
    assert digest(mirror) == approved
    dropped = [{k: v for k, v in ln.items() if k not in ("costCentreRef", "employeeRef")} for ln in mirror]
    assert approved not in {digest(dropped), digest(mirror[::-1]), digest(mirror[:-1])}
