"""OPR-004 (was OPR-031): the builder reads metric definitions only through `MetricService.definition()` with the
rights of the person who drafts or runs; no refusal tells a caller which unreadable ids exist; doubt refuses."""
import dataclasses

import pytest

from metrics import MetricError, MetricService, Principal, default_registry
from reports import ReportBuilder, ReportError

T = "t_abc"
OWNER = Principal(tenant_id=T, user_id="u1", role_ids=frozenset({"owner"}))
ACCT = Principal(tenant_id=T, user_id="u3", role_ids=frozenset({"accountant"}))
PARAMS = {"period": "2026-11", "currency": "SAR"}
HIDDEN, UNKNOWN = "sales.order_count", "sales.nope"  # HIDDEN exists, only the owner may read it


def report(*refs, viewers=("owner", "accountant")):
    return {"id": "r1", "kind": "report", "labels": {"ar": "المبيعات", "en": "Sales"},
            "metrics": [{"ref": r} for r in refs], "visibleToRoles": list(viewers)}


class Public:
    """The public methods of a MetricService and nothing else (no registry to read); notes every call."""

    def __init__(self, registry=None, define=None):
        if registry is None:
            registry = default_registry()
            registry[HIDDEN] = dataclasses.replace(registry[HIDDEN], roles=frozenset({"owner"}))
        svc, self.calls, self.define = MetricService(registry, lambda t: self.calls.append("load") or []), [], define
        self.seen = []
        self._real = {n: getattr(svc, n) for n in ("catalog", "definition", "get")}

    def catalog(self, p):
        self.calls.append(("catalog", p.user_id))
        return self._real["catalog"](p)

    def definition(self, p, ref):
        self.calls.append(("definition", p.user_id, ref))
        self.seen.append(p)
        return self.define(p, ref) if self.define else self._real["definition"](p, ref)

    def get(self, p, ref, *a, **k):
        self.calls.append(("get", p.user_id, ref))
        return self._real["get"](p, ref, *a, **k)


def use(b, how, who, rep):
    return b.draft(who, "x") if how == "draft" else b.run(who, rep, PARAMS)


def act(how, svc, who, rep):
    return use(ReportBuilder(svc, lambda p, t, c: rep), how, who, rep)


def refusal(how, svc, who, rep):
    with pytest.raises(ReportError) as e:
        act(how, svc, who, rep)
    assert e.value.__cause__ is None and (e.value.__context__ is None or e.value.__suppress_context__)
    return e.value.code, str(e.value), svc.calls


both = pytest.mark.parametrize("how", ["draft", "run"])


@both
def test_definitions_come_from_the_public_method_with_the_callers_rights(how):
    svc = Public()
    act(how, svc, OWNER, report("sales.revenue", HIDDEN, viewers=("owner",)))
    assert [c for c in svc.calls if c[0] == "definition"] == [
        ("definition", "u1", "sales.revenue"), ("definition", "u1", HIDDEN)]


@both
def test_definition_gets_the_callers_own_principal(how):
    svc = Public()
    act(how, svc, ACCT, report("sales.revenue", "sales.revenue_net", viewers=("accountant",)))
    assert svc.seen == [ACCT, ACCT]  # roles too: the user id alone would not show a widened principal


def tells(p, ref):  # a service that would give the difference away, for a hidden metric only
    if ref == HIDDEN:
        raise RuntimeError("only the owner may read it")
    return MetricService(default_registry(), None).definition(p, ref)


@both
@pytest.mark.parametrize("define", [None, tells])
@pytest.mark.parametrize("before", [(), ("sales.revenue",)])
@pytest.mark.parametrize("viewers", [("accountant",), ("accountant", "warehouse")])
def test_unknown_and_unreadable_metric_are_one_refusal(how, define, before, viewers):
    unknown, hidden = (refusal(how, Public(define=define), ACCT, report(*before, ref, viewers=viewers))
                       for ref in (UNKNOWN, HIDDEN))
    assert unknown == hidden and unknown[0] == "RPT-004"  # same code, text and calls made (loads included)


def broken(**patch):
    return lambda p, ref: {"id": ref, "unit": "money", "grain": "month", "roles": frozenset({"owner"}), **patch}


def raises(exc):
    def define(p, ref):
        raise exc
    return define


class TwoFaced(dict):  # `get()` answers the true roles, `[]` answers wider ones
    def __getitem__(self, k):
        return frozenset({"owner", "accountant"}) if k == "roles" else super().__getitem__(k)


class Hostile(dict):  # `[]` raises
    def __getitem__(self, k):
        raise RuntimeError("db secret")


class Anyone(set):  # says that every set of viewers is within it
    def __ge__(self, other):
        return True


class Text(str):  # not plain text: its comparison is its own code
    def __eq__(self, other):
        raise RuntimeError("db secret")

    __hash__ = str.__hash__


class Yes(str):  # text that says it equals anything
    def __eq__(self, other):
        return True

    __hash__ = str.__hash__


class Uncompared:  # a code that is not text, and raises when compared
    def __eq__(self, other):
        raise RuntimeError("db secret")


class NoCode(MetricError):
    def __init__(self):
        Exception.__init__(self, "db secret")


def coded(code):
    e = MetricError("MET-001")
    e.code = code
    return e


BAD_CODES = [NoCode(), coded(Text("MET-001")), coded(Uncompared())]



@both
@pytest.mark.parametrize("define,code", [
    (raises(MetricError("MET-001")), "RPT-004"), (raises(MetricError("MET-002")), "RPT-004"),
    (raises(MetricError("MET-007")), "RPT-007"), (raises(OSError("db secret")), "RPT-007"),
    (lambda p, ref: None, "RPT-007"), (lambda p, ref: {}, "RPT-007"), (broken(id="sales.order_count"), "RPT-007"),
    (broken(unit="percent"), "RPT-007"), (broken(grain="year"), "RPT-007"), (broken(roles="owner"), "RPT-007"),
    (lambda p, ref: TwoFaced(broken()(p, ref)), "RPT-007"), (lambda p, ref: Hostile(broken()(p, ref)), "RPT-007"),
    (broken(roles=Anyone({"owner"})), "RPT-007"), (broken(roles=frozenset({"owner", 1})), "RPT-007"),
    (broken(roles=frozenset({Text("owner")})), "RPT-007"), (broken(unit=Text("money")), "RPT-007"),
    (broken(grain=Text("month")), "RPT-007"),
    (broken(id=Yes("sales.nope")), "RPT-007"), (broken(unit=Yes("percent")), "RPT-007"),
    (broken(grain=Yes("year")), "RPT-007"),
    *[(raises(e), "RPT-007") for e in BAD_CODES],
])
def test_a_definition_that_raises_or_is_malformed_refuses(how, define, code):
    got, text, calls = refusal(how, Public(define=define), OWNER, report("sales.revenue", viewers=("owner",)))
    assert got == code and "secret" not in text
    assert "load" not in calls  # refused before any event is read


@pytest.mark.parametrize("error", BAD_CODES, ids=["no_code", "text_subclass", "not_text"])
def test_a_metric_error_from_get_without_a_plain_code_refuses(error):
    def get(*a, **k):
        raise error

    svc = Public()
    svc.get = get
    got, text, _ = refusal("run", svc, OWNER, report("sales.revenue"))
    assert got == "RPT-007" and "secret" not in text


@both
@pytest.mark.parametrize("ref", ["sales.revenue", HIDDEN, UNKNOWN])
def test_a_broken_registry_entry_refuses_every_id_alike(how, ref):
    reg = default_registry()
    reg[HIDDEN] = dataclasses.replace(reg[HIDDEN], roles=None)
    assert refusal(how, Public(reg), OWNER, report(ref))[0] == "RPT-007"


@both
@pytest.mark.parametrize("answer", [None, [{}]])
def test_a_malformed_catalog_refuses(how, answer):
    svc = Public()
    svc.catalog = lambda p: answer
    assert refusal(how, svc, OWNER, report("sales.revenue"))[0] == "RPT-007"


def test_a_draft_runs_with_the_rights_of_the_person_who_runs_it():
    reg = default_registry()
    svc = Public(reg)
    b = ReportBuilder(svc, lambda p, t, c: report("sales.revenue", HIDDEN))
    drafted = b.draft(OWNER, "x")
    assert [r["metric_id"] for r in b.run(ACCT, drafted, PARAMS)["rows"]] == ["sales.revenue", HIDDEN]
    reg[HIDDEN] = dataclasses.replace(reg[HIDDEN], roles=frozenset({"owner"}))  # narrowed after the draft
    svc.calls.clear()
    with pytest.raises(ReportError) as e:
        b.run(ACCT, drafted, PARAMS)
    assert e.value.code == "RPT-004" and {c[1] for c in svc.calls if c != "load"} == {"u3"}
    assert len(b.run(OWNER, drafted, PARAMS)["rows"]) == 2


# Holds no right to HIDDEN; the second one is of another tenant and has the owner's user id.
NO_RIGHT = [ACCT, Principal(tenant_id="t_xyz", user_id="u1", role_ids=frozenset({"accountant"}))]
others = pytest.mark.parametrize("other", NO_RIGHT, ids=["same_tenant", "other_tenant"])


def one_figure(how):
    return report(HIDDEN, viewers=("owner",) if how == "draft" else ("owner", "accountant"))


def next_refusal(b, how, svc, who, rep):
    """The refusal of the next call on a builder that was already used; notes only that call."""
    svc.calls.clear()
    with pytest.raises(ReportError) as e:
        use(b, how, who, rep)
    return e.value.code, svc.calls


@both
@others
def test_the_readable_list_is_not_kept_between_callers(how, other):
    svc, rep = Public(), one_figure(how)
    b = ReportBuilder(svc, lambda p, t, c: rep)
    use(b, how, OWNER, rep)
    assert next_refusal(b, how, svc, other, rep) == ("RPT-004", [("catalog", other.user_id)])
    b = ReportBuilder(svc, lambda p, t, c: rep)  # the other way round
    assert next_refusal(b, how, svc, other, rep)[0] == "RPT-004"
    use(b, how, OWNER, rep)  # a list kept from `other` would refuse the owner


@both
@others
def test_a_definition_is_not_kept_between_callers(how, other):
    real = MetricService(default_registry(), None)

    def define(p, ref):  # `other` still has the figure on the list; the right is gone when the definition is read
        if p != OWNER:
            raise MetricError("MET-002")
        return real.definition(p, ref)

    svc, rep = Public(default_registry(), define), one_figure(how)
    b = ReportBuilder(svc, lambda p, t, c: rep)
    refused = ("RPT-004", [("catalog", other.user_id), ("definition", other.user_id, HIDDEN)])
    use(b, how, OWNER, rep)
    assert next_refusal(b, how, svc, other, rep) == refused
    b = ReportBuilder(svc, lambda p, t, c: rep)  # the other way round
    assert next_refusal(b, how, svc, other, rep) == refused
    svc.calls.clear()
    use(b, how, OWNER, rep)
    assert ("definition", "u1", HIDDEN) in svc.calls
