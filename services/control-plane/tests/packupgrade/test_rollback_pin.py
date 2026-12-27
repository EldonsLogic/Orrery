"""CMP-047, Q-948, ADR-0166: `rollback_pin` of the publishing workflow has no way of its own to a pin. It asks the
registry's emergency path, so every rule of `test_emergency_rollback.py` holds here too. All data is fictional."""
import json
from pathlib import Path

import pytest

from packpublish import fakes as publish_fakes, ports as publish_ports
from packpublish.errors import PublishError
from packpublish.workflow import Actor, PackPublisher
from packupgrade.approval import emergency_statement
from packupgrade.emergency import EmergencyRollback
from pu_support import ACC, D2, D3, FDR, FDR2, OTHER
from test_emergency_rollback import CALL, Emergency
from test_live_checks import nothing_written, world
from test_pinregistry import PID, SCHED, idx, refused

CODE = Path(publish_ports.__file__).resolve().parents[1]


def publisher(r, rollbacks):
    return PackPublisher(trusted=r.reg.trusted, verifier=None, audit=r.audit, store=publish_fakes.FakePackStore(),
                         clock=r.reg.clock, key_env="production", kid="kid-sa-1", product_choice_paths={},
                         rollbacks=rollbacks)


class Desk(Emergency):
    def __init__(self):
        super().__init__()
        self.pub = publisher(self, EmergencyRollback(self.reg))

    def pin_back(self, rid="req:em-1", **change):
        call = {"tenant_id": "t_co_c1", "country": "SA", "target_version": "0.2.0", "expected_version": "0.3.0",
                "actor": Actor(FDR, "tok-founder-a"), "step_up_ref": "stepup:em-1", "reason_ref": "reason:em-01",
                "approval_ref": "appr:em-01", **change}
        return self.pub.rollback_pin(rid, **call)


@pytest.fixture
def r():
    return Desk()


def code(fn, *a, **k):
    with pytest.raises(PublishError) as e:
        fn(*a, **k)
    return e.value.code


def test_the_registry_moves_the_pin_and_writes_everything_a_roll_back_writes(r):
    out = r.pin_back()
    pin = r.pin()
    assert (out["status"], out["toVersion"], pin["version"], pin["pinSeq"]) == ("moved", "0.2.0", "0.2.0", 3)
    assert pin["approval"] == {"kind": "founder_rollback", "ref": "appr:em-01", "approvedBy": FDR,
                               "stepUpRef": "stepup:em-1", "reasonRef": "reason:em-01"}
    assert pin["changedBy"] == {"actorKind": "staff", "subject": FDR, "tokenId": "jti:tok-founder-a"}
    assert r.reg.stepups.spent_on("stepup:em-1", FDR) == emergency_statement(**CALL)
    assert r.audit.entries[out["auditId"]]["action"] == "country_pack.pin.rollback"
    assert [e["data"]["emergency"] for e in r.store.events] == [True]


def test_it_counts_once(r):
    out = r.pin_back()
    assert r.pin_back() == out and r.store.commits == 1
    r.store.seed_pin("t_co_c1", "SA", "sa", "0.3.0", D3, PID["0.3.0"])
    refused(r.pin_back("req:em-2"), "approval_used", True)


@pytest.mark.parametrize("change, why", [
    ({"actor": Actor(ACC, "tok-a")}, "actor_not_allowed"), ({"actor": Actor(OTHER, "tok-o")}, "actor_not_allowed"),
    ({"step_up_ref": "stepup:unknown"}, "step_up_invalid"), ({"approval_ref": "appr:other"}, "step_up_invalid"),
    ({"reason_ref": ""}, "input_invalid"), ({"target_version": "0.3.0"}, "input_invalid"),
    ({"target_version": "0.1.0"}, "version_never_live"), ({"expected_version": "0.4.0"}, "pin_changed")])
def test_the_registrys_refusal_comes_back_as_it_is(r, change, why):
    r.sign(statement=emergency_statement(**CALL))
    before = world(r)
    out = r.pin_back(**change)
    assert (out["status"], out["code"]) == ("refused", why)
    nothing_written(r, before)


@pytest.mark.parametrize("age, subject", [(301, FDR), (-1, FDR), (10, FDR2)])
def test_the_sign_in_is_the_founders_own_and_fresh_by_the_identity_service(r, age, subject):
    """The caller names the sign-in only, never its time."""
    r.reg.stepups.refs.clear()
    r.sign(age=age, subject=subject)
    refused(r.pin_back(), "step_up_invalid", True)


def test_not_a_withdrawn_version_nor_beside_an_open_schedule(r):
    r.schedule("scheduled")
    refused(r.pin_back(), "in_open_schedule", False)
    r.reg.schedules.schedules.pop(SCHED)
    r.index.put(idx(4, withdrawn=("0.2.0",)))
    refused(r.pin_back(), "target_not_allowed", True)


@pytest.mark.parametrize("damage, why", [("the store does not answer", "registry_unavailable"),
                                         ("the record is missing", "pack_content_mismatch"),
                                         ("the older files are damaged", "pack_content_mismatch"),
                                         ("the current files are damaged", "pack_content_mismatch")])
def test_a_person_who_meets_an_unreadable_record_is_told_what_to_do(r, damage, why):
    """The answer stays a code. The screen takes the sentence from `labels.json`, in both languages."""
    if damage == "the record is missing":
        r.packs.records[PID["0.2.0"]] = None
    elif damage.endswith("damaged"):
        content = D3 if "current" in damage else D2
        r.packs.packs[content] = {**r.packs.packs[content], "pack.json": b"{}"}
    else:
        r.packs.get_record = lambda publish_id: 1 / 0
    assert r.pin_back() == {"status": "refused", "code": why, "permanent": False}
    labels = json.loads((CODE / "packupgrade" / "labels.json").read_text(encoding="utf-8"))
    assert set(labels) == {"en", "ar"} and set(labels["en"]) == set(labels["ar"])
    en, ar = (labels[lang]["emergency_rollback." + why] for lang in ("en", "ar"))
    assert "stays on its current version" in en and "again" in en and "technical team" in en
    if why == "pack_content_mismatch":  # the code does not say which of the two versions it is
        assert "the current or the older version" in en and "both versions" in en and "choose" not in en
        assert "الإصدار الحالي أو الإصدار الأقدم" in ar and "الإصدارين" in ar and "فاختر" not in ar
    assert ar.isprintable() and not any("a" <= c.lower() <= "z" for c in ar)
    assert "stepup:em-1" not in r.reg.stepups.used


def test_every_sentence_says_that_the_company_stays_and_what_to_do_next():
    labels = json.loads((CODE / "packupgrade" / "labels.json").read_text(encoding="utf-8"))
    codes = ("registry_unavailable", "pack_content_mismatch", "step_up_invalid", "approval_used")
    assert set(labels["en"]) == set(labels["ar"]) == {"emergency_rollback." + c for c in codes}
    for text in labels["en"].values():
        assert "The company stays on its current version." in text and text.count(". ") >= 2
    for text in labels["ar"].values():
        assert "بقيت الشركة على إصدارها الحالي." in text and text.isprintable()
        assert not any("a" <= c.lower() <= "z" for c in text)


def test_an_unknown_outcome_is_never_called_a_refusal(r):
    r.store.fail_commit = True
    with pytest.raises(PublishError) as lost:
        r.pin_back()
    assert lost.value.code == "PP-041"
    assert "publish" not in str(lost.value) and "same request can be sent again" in str(lost.value)
    r.store.fail_commit = False
    assert r.pin_back()["status"] == "moved" and len(r.store.events) == 1


def test_without_the_registrys_path_it_refuses(r):
    r.pub = publisher(r, None)
    before = world(r)
    assert code(r.pin_back) == "PP-031"
    nothing_written(r, before)
    assert r.reg.stepups.used == {}


@pytest.mark.parametrize("bad", [None, {"kind": "staff", "subject": FDR, "tokenId": "tok:founder-a"}, Actor("", "tok-a"),
                                 Actor(FDR, ""), Actor(FDR, "jti:a"), Actor(FDR, "a b"), Actor(FDR, None),
                                 Actor(FDR, "a" * 129)])
def test_only_a_signed_in_person_asks(r, bad):
    assert code(r.pin_back, actor=bad) == "PP-001" and r.store.commits == 0


@pytest.mark.parametrize("token_id", ["-aZ_9", "_x"])
def test_a_bare_token_id_is_written_as_a_ref(r, token_id):
    """Identity's ids are URL-safe base64 and can begin with `-` or `_`; the pin's `ref` cannot."""
    out = r.pin_back(actor=Actor(FDR, token_id))
    assert r.pin()["changedBy"]["tokenId"] == r.audit.entries[out["auditId"]]["actor"]["tokenId"] == f"jti:{token_id}"


def test_only_the_pin_registry_writes_a_pin():
    """No other code of the control plane writes a pin, and the publisher's store has no such call."""
    writers = {f.relative_to(CODE).as_posix() for f in CODE.rglob("*.py")
               if "tests" not in f.relative_to(CODE).parts and ".commit_pin(" in f.read_text(encoding="utf-8")}
    assert writers == {"packupgrade/pinregistry.py"}
    for owner in (publish_ports.PackStore, publish_fakes.FakePackStore):
        assert not [n for n in vars(owner) if "pin" in n]
    assert "country_pack_pin" not in json.dumps([f.read_text(encoding="utf-8") for f in (CODE / "packpublish").glob("*.py")])
