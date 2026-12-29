"""WEB-050, ADR-0150: who may see, sign and publish a pack, over the real workflow and the real step-up tickets."""
import copy
import dataclasses
import json

import pytest
from desk_support import ACC, ACC2, D, FDR, FDR2, NOTES, OTHER, DeskWorld
from pp_support import EDITS, EVIDENCE, HAVE_SCHEMA, schema_errors

from identity import IdentityError, PrincipalKind, Realm
from packpublish import PublishError
from packpublish.desk import PackDesk
from packpublish.stepup import publish_binding, sign_off_binding

HEX = "0" * 64


@pytest.fixture
def w():
    world = DeskWorld()
    world.save()
    return world


def code(fn, *a, **k):
    with pytest.raises(PublishError) as e:
        fn(*a, **k)
    return e.value.code


def test_two_people_sign_with_their_own_code_and_one_of_them_publishes(w):
    w.sign_as(ACC, "market_accountant")
    w.sign_as(FDR, "founder")
    out = w.publish_as(FDR)
    assert out["status"] == "published" and out["publishId"] == w.index()["published"][0]["publishId"]
    rec = w.store.records[out["publishId"]]
    assert [(s["role"], s["signerId"]) for s in rec["signOffs"]] == [("founder", FDR), ("market_accountant", ACC)]
    signed = ["country_pack.sign_off.requested", "country_pack.sign_off"]
    assert w.actions() == ["country_pack.draft_saved", *signed, *signed, "country_pack.publish"]
    if HAVE_SCHEMA:
        assert schema_errors("record", rec) == [] and schema_errors("index", w.index()) == []


# --- the role comes from the roster ---------------------------------------------------------------------------
def body(**kw):
    return json.dumps(kw).encode()


@pytest.mark.parametrize("claimed", ["founder", "market_accountant", "platform_admin", None])
def test_a_role_and_a_signer_in_the_request_are_ignored(w, claimed):
    c = w.claims(ACC)
    b = sign_off_binding(w.row(), "market_accountant")
    status, out = w.routes.sign_off(c, D, body(digest=b[2], ticket=w.ticket(c, b), role=claimed, signerId=FDR, market="AE",
                                               mfa={"method": "webauthn"}, me={"roles": ["founder"]}))
    assert (status, out) == (200, {"status": "signed"})
    assert w.signed_by() == [("market_accountant", ACC)]
    assert w.row().sign_offs[0].record["mfa"]["method"] == "totp"


def test_a_ticket_for_another_role_signs_nothing(w):
    assert code(w.sign_as, ACC, "founder") == "PP-020"  # the digest is not the one of the person's own role
    c = w.claims(ACC)
    ticket = w.ticket(c, sign_off_binding(w.row(), "founder"))
    assert code(w.desk.sign_off, c, D, sign_off_binding(w.row(), "market_accountant")[2], ticket) == "PP-013"
    assert w.row().sign_offs == ()


def test_only_people_on_the_roster_sign(w):
    assert code(w.sign_as, OTHER, "founder") == "PP-017"
    w.trusted.accountants[("AE", OTHER)] = "Accountant of another country"
    assert code(w.sign_as, OTHER, "market_accountant") == "PP-020"  # as if the draft did not exist
    del w.trusted.accountants[("SA", ACC)]
    assert code(w.sign_as, ACC, "market_accountant") == "PP-017"


def test_a_founder_needs_the_roster_and_identity_to_agree(w):
    w.set_staff(FDR, founder=False)
    assert code(w.sign_as, FDR, "founder") == "PP-017"
    w.set_staff(ACC, founder=True)  # identity calls the accountant a founder: neither role
    assert code(w.sign_as, ACC, "market_accountant") == "PP-017"


# --- two different people ---------------------------------------------------------------------------------------
def test_one_person_never_does_both_parts(w):
    w.trusted.accountants[("SA", FDR)] = "Also on the accountant list"
    w.sign_as(FDR, "founder")
    assert code(w.sign_as, FDR, "market_accountant") == "PP-020"
    w.sign_as(FDR, "founder")  # signing again adds nothing
    assert w.signed_by() == [("founder", FDR)]
    c = w.claims(FDR)
    b = publish_binding(w.row(), w.row().sign_offs)
    assert code(w.desk.publish, c, D, b[2], w.ticket(c, b)) == "PP-012"


@pytest.mark.parametrize("join", ["link", "link_back", "channel"])
def test_two_accounts_of_one_person_are_one_person(w, join):
    w.sign_as(ACC, "market_accountant")
    {"link": lambda: w.link(ACC, FDR), "link_back": lambda: w.link(FDR, ACC), "channel": lambda: w.share_channel(ACC, FDR)}[join]()
    assert code(w.sign_as, FDR, "founder") == "PP-011"
    assert w.signed_by() == [("market_accountant", ACC)]


def test_accounts_joined_after_both_signed_do_not_publish(w):
    w.both_sign()
    w.link(FDR, ACC)
    assert code(w.publish_as, FDR) == "PP-011" and w.index() is None
    w.repo.founder_ids = lambda: ()  # a list that lags behind: the one who signs here still counts as a founder
    assert code(w.publish_as, FDR) == "PP-011" and w.index() is None


@pytest.mark.parametrize("join", ["link", "share_channel"])
def test_an_account_of_any_founder_is_never_the_accountant(w, join):
    """Else two founders publish alone: one as founder, the other through a second account on the accountant roster."""
    getattr(w, join)(FDR2, ACC)
    assert code(w.sign_as, ACC, "market_accountant") == "PP-011" and w.row().sign_offs == ()


def test_an_accountant_account_joined_to_another_founder_after_signing_does_not_publish(w):
    w.both_sign()
    w.link(FDR2, ACC)
    assert code(w.publish_as, FDR) == "PP-011" and code(w.publish_as, ACC) == "PP-011" and w.index() is None


def test_a_second_person_of_the_same_role_does_not_sign_over_the_first(w):
    w.sign_as(ACC, "market_accountant")
    assert code(w.sign_as, ACC2, "market_accountant") == "PP-016"
    assert w.signed_by() == [("market_accountant", ACC)]


def test_only_a_signer_publishes(w):
    w.both_sign()
    assert code(w.publish_as, FDR2) == "PP-012" and w.index() is None


# --- the step-up --------------------------------------------------------------------------------------------------
def test_no_used_foreign_or_late_ticket_signs(w):
    c, b = w.claims(ACC), sign_off_binding(w.row(), "market_accountant")
    good = w.ticket(c, b)
    assert code(w.desk.sign_off, c, D, b[2], None) == "PP-013"
    assert code(w.desk.sign_off, c, D, b[2], HEX) == "PP-013"
    assert code(w.desk.sign_off, w.claims(ACC), D, b[2], good) == "PP-013"  # another session of the same person
    assert code(w.desk.sign_off, c, D, b[2], good) == "PP-013"  # and that try used it up
    late = w.ticket(c, b)
    w.advance(121)
    assert code(w.desk.sign_off, c, D, b[2], late) == "PP-013"
    assert w.row().sign_offs == ()


def test_a_sign_off_ticket_does_not_publish(w):
    w.both_sign()
    c = w.claims(FDR)
    ticket = w.ticket(c, sign_off_binding(w.row(), "founder"))
    assert code(w.desk.publish, c, D, publish_binding(w.row(), w.row().sign_offs)[2], ticket) == "PP-013"
    assert w.index() is None


def test_what_cannot_work_costs_no_code(w):
    c = w.claims(FDR)
    b = publish_binding(w.row(), w.row().sign_offs)
    t = w.ticket(c, b)
    assert code(w.desk.publish, c, D, b[2], t) == "PP-012"
    w.mfa.svc.redeem_step_up(c, t, *b)  # still unspent


def test_an_old_publish_digest_costs_no_code(w):
    w.both_sign()
    c, b = w.claims(FDR), publish_binding(w.row(), w.row().sign_offs)
    t = w.ticket(c, b)
    assert code(w.desk.publish, c, D, HEX, t) == "PP-020" and w.index() is None
    w.mfa.svc.redeem_step_up(c, t, *b)  # still unspent


def test_the_record_names_the_step_up_and_never_claims_a_newer_check(w):
    c, b = w.claims(ACC), sign_off_binding(w.row(), "market_accountant")
    t = w.ticket(c, b)
    checked = w.now
    w.advance(100)
    w.desk.sign_off(c, D, b[2], t)
    from identity.mfa.stepup import ticket_hash
    from packpublish.workflow import _t
    mfa = w.row().sign_offs[0].record["mfa"]
    assert mfa["assertionRef"] == "stepup:" + ticket_hash(t) and t not in json.dumps(mfa)
    assert checked - 120 <= _t(mfa["authTime"]).timestamp() <= checked


def test_production_signs_nothing_without_a_security_key():
    w = DeskWorld("production")
    w.save()
    c, b = w.claims(ACC), sign_off_binding(w.row(), "market_accountant")
    t = w.ticket(c, b)
    from packpublish.fakes import fake_signature
    for sig in (None, fake_signature(ACC, w.row().draft.statement_digest)):
        assert code(w.desk.sign_off, c, D, b[2], t, sig) == "PP-014"
    w.mfa.svc.redeem_step_up(c, t, *b)  # not spent


# --- a changed pack ---------------------------------------------------------------------------------------------------
CHANGED = {
    "content": dict(edits=EDITS[:1]),
    "evidence": dict(evidence_refs=[{"id": "evidence:sa:0.2.0:02", "sha256": "sha256:" + "cd" * 32}], notes={"evidence:sa:0.2.0:02": "Another notice"}),
    "note": dict(notes={k: "Another text" for k in NOTES}),
}


@pytest.mark.parametrize("what", sorted(CHANGED))
def test_a_changed_pack_voids_the_sign_offs(w, what):
    w.both_sign()
    before = w.row()
    c, old = w.claims(FDR), publish_binding(before, before.sign_offs)
    ticket = w.ticket(c, old)
    w.save(seq=before.seq, **CHANGED[what])
    assert w.row().sign_offs == () and w.view(FDR)["signOffs"] == []
    assert code(w.desk.publish, c, D, old[2], ticket) == "PP-012"
    if what == "evidence":  # fixed at the first sign-off: nobody signs this version with other evidence (ADR-0152)
        assert code(w.sign_as, ACC, "market_accountant") == "PP-023"
    else:
        w.sign_as(ACC, "market_accountant")
    assert code(w.publish_as, FDR) == "PP-012" and w.index() is None


REFERENCES = {  # what the first person signed, and a correction with the same version and content
    "evidence": ({}, CHANGED["evidence"]),
    "evidence file": ({}, dict(evidence_refs=[{**EVIDENCE[0], "sha256": "sha256:" + "cd" * 32}])),
    "review": (dict(change_kind="urgent", review_ref="review:sa:01"), dict(change_kind="urgent", review_ref="review:sa:02")),
}


def first_signed(what):
    first, other = REFERENCES[what]
    w = DeskWorld()
    w.save(**first)
    w.sign_as(ACC, "market_accountant")
    return w, first, other


@pytest.mark.parametrize("what", sorted(REFERENCES))
def test_a_corrected_reference_is_refused_before_the_code_is_spent(what):
    """Evidence and review are fixed at the first sign-off (ADR-0152). The desk says so before it takes the code."""
    w, first, other = first_signed(what)
    c, b = w.claims(FDR), sign_off_binding(w.row(), "founder")
    ticket = w.ticket(c, b)  # for the draft as the first person signed it
    w.save(seq=w.row().seq, **other)
    tried, held = w.actions(), copy.deepcopy(w.store.bindings)
    w.refused.clear()
    assert w.routes.sign_off(c, D, body(digest=b[2], ticket=ticket)) == (409, {"code": "PP-023"})
    assert code(w.sign_as, ACC, "market_accountant") == "PP-023"  # nor the one who signed first, with a code for this one
    assert [(n["code"], n["stepUpSpent"]) for n in w.refused] == [("PP-023", False)] * 2
    assert w.actions() == tried and w.store.bindings == held and w.row().sign_offs == ()
    w.save(seq=w.row().seq, **first)  # the references of the first sign-off again: the same code signs
    assert w.desk.sign_off(c, D, b[2], ticket) == {"status": "signed"} and w.signed_by() == [("founder", FDR)]
    with pytest.raises(IdentityError):
        w.mfa.svc.redeem_step_up(c, ticket, *b)  # and now it is spent


@pytest.mark.parametrize("what", sorted(REFERENCES))
def test_a_new_version_takes_the_corrected_reference(what):
    w, _, other = first_signed(what)
    w.save(draft_id="sa-030", new_version="0.3.0", **other)
    w.both_sign("sa-030")
    out = w.publish_as(FDR, "sa-030")
    rec = w.store.records[out["publishId"]]
    assert (rec["version"], rec["evidenceRefs"], rec["followUp"].get("reviewRef")) == (
        "0.3.0", list(w.row("sa-030").draft.evidence_refs), other.get("review_ref"))


@pytest.mark.parametrize("what", sorted(REFERENCES))
@pytest.mark.parametrize("moment", ["while the code is checked", "at the last write"])
def test_a_reference_changed_between_the_check_and_the_signature_is_refused(what, moment):
    """The accountant signs a twin of this draft, with other references, just after the desk looked."""
    first, other = REFERENCES[what]
    w = DeskWorld()
    w.save(**first)
    twin = w.second_row(**other)
    port, name = (w.desk.step_up, "spend") if moment == "while the code is checked" else (w.store, "bind_draft")
    real = getattr(port, name)

    def then(*a):
        setattr(port, name, real)
        out = real(*a) if port is w.desk.step_up else None
        w.sign_as(ACC, "market_accountant", twin)
        return out or real(*a)
    setattr(port, name, then)
    w.refused.clear()
    assert code(w.sign_as, FDR, "founder") == "PP-023" and w.refused[0]["stepUpSpent"] is True
    assert w.row().sign_offs == () and w.signed_by(twin) == [("market_accountant", ACC)]
    refused = {e["requestedAuditId"] for e in w.audit.entries.values() if e["action"] == "country_pack.sign_off.refused"}
    counted = [e["actor"]["subject"] for e in w.audit.entries.values()
               if e["action"] == "country_pack.sign_off" and e["requestedAuditId"] not in refused]
    assert counted == [ACC] and code(w.publish_as, FDR) == "PP-012" and w.index() is None


def test_a_draft_re_saved_with_other_evidence_while_the_code_is_checked_is_not_signed(w):
    spend = w.desk.step_up.spend

    def then(*a):
        out = spend(*a)
        w.save(seq=w.row().seq, **CHANGED["evidence"])
        return out
    w.desk.step_up.spend = then
    assert code(w.sign_as, ACC, "market_accountant") == "PP-025"
    assert w.row().sign_offs == () and w.store.bindings == {}


def test_a_sign_off_that_the_store_does_not_count_is_not_shown_and_can_be_made_again(w):
    """The store counts a signer only after the entry in the audit trail. Without that count nobody publishes, and the
    screen offers the sign-off again."""
    w.both_sign()
    w.store.bindings.clear()
    assert w.view(FDR)["signOffs"] == [] and code(w.publish_as, FDR) == "PP-012" and w.index() is None
    w.both_sign()
    assert w.signed_by() == [("founder", FDR), ("market_accountant", ACC)] and w.publish_as(FDR)["status"] == "published"


@pytest.mark.parametrize("what", sorted(CHANGED))
def test_old_sign_offs_put_back_on_a_changed_pack_do_not_count(w, what):
    """The store is not trusted to drop them: each sign-off names what its person was shown."""
    w.both_sign()
    kept = w.row().sign_offs
    w.save(seq=w.row().seq, **CHANGED[what])
    w.drafts.rows[D] = dataclasses.replace(w.row(), sign_offs=kept)
    assert code(w.publish_as, FDR) == "PP-012" and w.view(FDR)["signOffs"] == [] and w.index() is None


def test_a_draft_that_changed_under_the_reader_is_not_signed(w):
    c, b = w.claims(ACC), sign_off_binding(w.row(), "market_accountant")
    t = w.ticket(c, b)
    w.save(seq=1, **CHANGED["content"])
    assert code(w.desk.sign_off, c, D, b[2], t) == "PP-020"


def test_stored_bytes_changed_behind_the_desk_are_refused(w):
    w.both_sign()
    d = w.row().draft
    files = {**d.files, "pack.json": d.files["pack.json"].replace(b"arab", b"latn")}
    w.drafts.rows[D] = dataclasses.replace(w.row(), draft=dataclasses.replace(d, files=files))
    assert code(w.publish_as, FDR) == "PP-020" and code(w.sign_as, ACC, "market_accountant") == "PP-020"


# --- a signer who no longer counts ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("lost", ["disabled", "sessions_ended", "off_the_roster", "not_a_human"])
def test_a_sign_off_counts_only_while_its_signer_does(w, lost):
    w.both_sign()
    if lost == "disabled":
        w.set_staff(ACC, active=False)
    elif lost == "sessions_ended":
        w.idn.revoke_staff_sessions(w.claims(ACC), ACC)  # their own: free (SEC-026)
    elif lost == "not_a_human":
        w.set_staff(ACC, kind=PrincipalKind.SERVICE)
    else:
        del w.trusted.accountants[("SA", ACC)]
    assert [s["role"] for s in w.view(FDR)["signOffs"]] == ["founder"]
    assert code(w.publish_as, FDR) == "PP-012" and w.index() is None
    w.sign_as(ACC2, "market_accountant")  # the other accountant takes the free place
    assert w.publish_as(FDR)["status"] == "published"


# --- who may see -------------------------------------------------------------------------------------------------------------
def test_signers_see_their_own_countries_and_nobody_else_sees_a_pack(w):
    assert w.view(FDR)["myRole"] == "founder" and w.view(ACC)["myRole"] == "market_accountant"
    assert code(w.desk.list_drafts, w.claims(OTHER)) == "PP-017"
    w.staff_roles.held[OTHER] = {"platform_admin", "component_reviewer"}
    assert code(w.desk.list_drafts, w.claims(OTHER)) == "PP-017"
    w.trusted.accountants[("AE", OTHER)] = "Accountant of another country"
    assert w.desk.list_drafts(w.claims(OTHER)) == {"me": {"staffId": OTHER}, "drafts": []}


def test_a_desk_that_names_no_viewer_role_has_none_and_only_signers_read(w):
    """The default of `PackDesk` itself: `platform_admin` reads only once both founders have said yes (ADR-0150 item 3)."""
    desk = PackDesk(publisher=w.pub, drafts=w.drafts, identity=w.idn, step_up=w.desk.step_up, refusals=w.refused.append)
    assert desk.viewer_role is None
    w.staff_roles.held[OTHER] = {"platform_admin", "component_reviewer"}
    assert code(desk.list_drafts, w.claims(OTHER)) == "PP-017"
    for signer in (FDR, ACC):
        assert [d["id"] for d in desk.list_drafts(w.claims(signer))["drafts"]] == [D]


def test_a_viewer_role_only_reads():
    w = DeskWorld(viewer_role="platform_admin")
    w.save()
    w.staff_roles.held[OTHER] = {"platform_admin"}
    assert w.view(OTHER)["myRole"] is None
    assert code(w.sign_as, OTHER, "founder") == "PP-010" and code(w.publish_as, OTHER) == "PP-010"
    assert code(w.save, OTHER, seq=1) == "PP-010" and w.row().seq == 1
    w.idn.staff_roles = None  # the role store is away: signers go on, the role gives nothing
    assert code(w.desk.list_drafts, w.claims(OTHER)) == "PP-017" and w.view(FDR)["myRole"] == "founder"


def test_each_read_by_the_viewer_role_is_logged_first():
    w = DeskWorld(viewer_role="platform_admin")
    w.save()
    w.staff_roles.held[OTHER] = {"platform_admin"}
    reads = lambda: [e for e in w.audit.entries.values() if e["action"] == "country_pack.drafts_read"]  # noqa: E731
    w.view(FDR)
    assert reads() == []  # a signer reads what they sign
    w.view(OTHER)
    w.view(OTHER)
    assert [(e["actor"]["subject"], e["drafts"]) for e in reads()] == [(OTHER, [{"draftId": D, "seq": 1}])] * 2
    c = w.claims(OTHER)
    for _ in range(3):
        w.desk.list_drafts(c)  # one session, one second, the same drafts: three reads are three entries
    assert len(reads()) == 5
    w.audit.fail = True
    assert code(w.desk.list_drafts, w.claims(OTHER)) == "PP-030" and w.view(FDR)["id"] == D


def test_no_session_a_customer_a_service_and_a_dead_session_get_nothing(w):
    c = w.claims(FDR)
    w.idn.revoke_staff_sessions(c, FDR)  # their own: free (SEC-026)
    for bad in (None, {"subject": FDR, "realm": "staff"}, c):
        assert code(w.desk.list_drafts, bad) == "PP-017"
        assert code(w.desk.sign_off, bad, D, HEX, HEX) == "PP-017"
        assert code(w.desk.publish, bad, D, HEX, HEX) == "PP-017"


@pytest.mark.parametrize("other", [{"realm": Realm.CUSTOMER}, {"tenant": "t_other"}, {"mfa_satisfied": False}])
def test_claims_that_are_not_a_staff_session_with_mfa_get_nothing(w, other, monkeypatch):
    claims = w.claims(FDR)
    assert w.desk.list_drafts(claims)["drafts"]
    for field, value in other.items():
        object.__setattr__(claims, field, value)  # identity never mints these; the desk does not lean on that
    monkeypatch.setattr(w.idn, "require_human", lambda _: None)
    assert code(w.desk.list_drafts, claims) == "PP-017" and code(w.desk.publish, claims, D, HEX, HEX) == "PP-017"


def test_the_view_has_what_a_person_must_read(w):
    v = w.view(FDR)
    assert {k: v[k] for k in ("country", "packId", "version", "baseVersion", "changeKind", "reviewRef", "status", "basePublished")} == {
        "country": "SA", "packId": "sa", "version": "0.2.0", "baseVersion": "0.1.0", "changeKind": "scheduled",
        "reviewRef": None, "status": "draft", "basePublished": False}
    assert v["changes"][0] == {"file": "pack.json", "path": "formats.numberSystem", "op": "changed", "before": '"latn"',
                               "after": '"arab"', "class": "product_choice"}
    assert [e["note"] for e in v["evidence"]] == ["Fictional notice A"]
