"""contracts/pack-publish-routes.json is what the browser, the gateway and the desk agree on (ADR-0150). The web tests
read the same file (`web/app/src/packpublish/httpPort.test.ts`)."""
import json
from pathlib import Path

from desk_support import ACC, D, FDR, DeskWorld
from pp_support import bundle

from packpublish import desk
from packpublish.canon import canonical
from packpublish.errors import CODES
from packpublish.routes import _STATUS
from packpublish.stepup import publish_binding, sign_off_binding

FILE = Path(__file__).resolve().parents[4] / "contracts" / "pack-publish-routes.json"


def example():
    """One draft with every kind of change, Arabic, quotes and a line break, signed by both people."""
    w = DeskWorld()
    w.trusted.founders[FDR] = "fictional-founder"
    base = bundle()
    pack = json.loads(base["pack.json"])
    pack["labels"] = {"old": "goes", "title": 'A "quoted" title'}
    base["pack.json"] = canonical(pack) + b"\n"
    ev = "evidence:sa:0.2.0:01"
    w.save(base_files=base, notes={ev: "إشعار تجريبي رقم 7 \\ sample"}, change_kind="urgent", review_ref="review:sa:01", edits=[
        {"file": "pack.json", "path": "tax.codes", "op": "set", "value": ["S", "Z", "E"]},
        {"file": "pack.json", "path": "labels.title", "op": "set", "value": "سطر\nثانٍ \u2028 </b>"},
        {"file": "pack.json", "path": "labels.old", "op": "delete"},
        {"file": "pack.json", "path": "limits", "op": "set", "value": {"days": 30, "on": True, "none": None}}])
    before = {role: sign_off_binding(w.row(), role) for role in ("founder", "market_accountant")}
    w.both_sign()
    return {"list": w.desk.list_drafts(w.claims(FDR)),
            "bindings": {"signOffAsFounder": list(before["founder"]), "signOffAsAccountant": list(before["market_accountant"]),
                         "publish": list(publish_binding(w.row(), w.row().sign_offs))}}


def test_the_contract_example_is_what_the_desk_answers():
    assert json.loads(FILE.read_text(encoding="utf-8"))["example"] == json.loads(json.dumps(example()))


def test_the_contract_names_the_limits_of_the_desk():
    limits = json.loads(FILE.read_text(encoding="utf-8"))["limits"]
    assert limits == {"noteCharacters": desk.MAX_NOTE, "evidence": desk.MAX_EVIDENCE, "changes": desk.MAX_CHANGES}


def test_the_contract_names_the_formats_of_the_desk():
    formats = json.loads(FILE.read_text(encoding="utf-8"))["formats"]
    assert formats == {name: rule.pattern for name, rule in desk.FORMATS.items()}
    common = json.loads((FILE.parent / "country-pack-common.schema.json").read_text(encoding="utf-8"))["$defs"]
    assert common["packId"]["pattern"] == formats["packId"][:-1] + "(?![\\s\\S])"  # the record's own rule
    assert common["countryCode"]["enum"] == list(desk.COUNTRIES)


def test_the_contract_lists_every_code_the_routes_can_answer():
    doc = json.loads(FILE.read_text(encoding="utf-8"))
    listed = {c: int(status) for status, codes in doc["refusals"].items() for c in codes}
    assert set(listed) <= set(CODES) and set(_STATUS) <= set(listed)
    assert all(_STATUS.get(c, 409) == s for c, s in listed.items())


def test_a_request_as_the_contract_shows_it_signs_and_publishes():
    w = DeskWorld()
    w.save()
    for sid, role in ((ACC, "market_accountant"), (FDR, "founder")):
        c, b = w.claims(sid), sign_off_binding(w.row(), role)
        assert w.routes.sign_off(c, D, json.dumps({"digest": b[2], "ticket": w.ticket(c, b)}).encode()) == (200, {"status": "signed"})
    c, b = w.claims(FDR), publish_binding(w.row(), w.row().sign_offs)
    status, out = w.routes.publish(c, D, json.dumps({"digest": b[2], "ticket": w.ticket(c, b)}).encode())
    assert status == 200 and set(out) == {"status", "publishId", "replayed"}
