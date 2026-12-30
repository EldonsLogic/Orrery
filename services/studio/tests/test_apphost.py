"""WEB-062: the loopback demo host for the app's chat and Blueprint screens (synthetic data only)."""
from __future__ import annotations

import http.client
import json
import select
import socket
import threading
from types import SimpleNamespace

import pytest

from services.studio import apphost

TOKEN = "t" * 32
ORIGIN = "http://localhost:3000"


@pytest.fixture()
def host():
    srv = apphost.make_server(port=0, token=TOKEN)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def call(srv, method, path, body=None, token=TOKEN, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
    h = {"Origin": ORIGIN, **(headers or {})}
    if token:
        h["Authorization"] = f"Bearer {token}"
    c.request(method, path, body=body, headers=h)
    r = c.getresponse()
    out = r.status, dict(r.getheaders()), r.read().decode("utf-8")
    c.close()
    return out


def say(srv, text, thread="th-1", run="r-1", locale="en"):
    body = json.dumps({"threadId": thread, "runId": run, "messages": [{"id": "m", "role": "user", "content": text}]})
    status, _, raw = call(srv, "POST", "/v1/agent/stream", body, headers={"Accept-Language": locale,
                                                                         "Content-Type": "application/json"})
    assert status == 200
    frames = [json.loads(x[6:]) for x in raw.split("\n\n") if x.startswith("data: ")]
    assert frames[-1]["type"] == "RUN_FINISHED"
    return "".join(f.get("delta", "") for f in frames if f["type"] == "TEXT_MESSAGE_CONTENT")


def draft(srv, token=TOKEN):
    status, _, raw = call(srv, "GET", "/v1/discovery/draft", token=token)
    return status, json.loads(raw)


@pytest.mark.parametrize("token", [None, "wrong" * 8])
def test_both_routes_fail_closed_without_the_token(host, token):
    assert call(host, "POST", "/v1/agent/stream", "{}", token=token,
                headers={"Content-Type": "application/json"})[0] == 401
    assert draft(host, token) == (401, {"error": {"code": "permission_denied"}})


def test_foreign_origin_and_host_are_refused(host):
    assert call(host, "GET", "/v1/discovery/draft", headers={"Origin": "https://evil.example"})[0] == 403
    assert call(host, "GET", "/v1/discovery/draft", headers={"Host": "evil.example"})[0] == 421


def test_preflight_allows_only_the_app_origin(host):
    status, headers, _ = call(host, "OPTIONS", "/v1/agent/stream", token=None)
    assert status == 204 and headers["Access-Control-Allow-Origin"] == ORIGIN
    assert "authorization" in headers["Access-Control-Allow-Headers"]


def test_refuses_to_bind_beyond_loopback():
    with pytest.raises(apphost.StudioConfigError):
        apphost.make_server(host="0.0.0.0", port=0, token=TOKEN)


def test_refuses_a_short_token():
    with pytest.raises(apphost.StudioConfigError, match="token"):
        apphost.make_server(port=0, token="t" * (apphost.MIN_TOKEN - 1))


@pytest.mark.parametrize("origin", ["https://evil.example", "http://localhost.evil.example:3000", ""])
def test_refuses_an_app_origin_beyond_loopback(origin):
    with pytest.raises(apphost.StudioConfigError, match="origin"):
        apphost.make_server(port=0, token=TOKEN, origin=origin)


def test_a_question_that_was_never_shown_takes_no_answer(host, monkeypatch):
    """A refused reply hides its question. The first one takes any text as the company's name."""
    words = apphost.LABELS["en"]
    with monkeypatch.context() as m:
        m.setitem(words, "question", "`tabSales Order` {number} {total} {text}")
        assert say(host, "hello") == words["not_shown"]
    reply = say(host, "Al Noor Trading")
    session = next(iter(host.deps.runtime._sessions.values()))[0]
    assert words["resume"] in reply and apphost.load_catalog().questions[0].text["en"] in reply and session.answers == {}
    say(host, "Al Noor Trading")  # the question has been shown now
    assert "q_company_name" in session.answers


@pytest.mark.parametrize("finished", [False, True])
def test_the_sentence_for_a_hidden_reply_is_true_before_and_after_the_last_question(host, monkeypatch, finished):
    """The next message is not read, whatever it says: its reply is the open question, or that the plan is ready."""
    words = apphost.LABELS["en"]
    assert words["not_shown"].endswith("Send me any message and we'll go on.")
    assert apphost.LABELS["ar"]["not_shown"].endswith("أرسل لي أي رسالة وسنتابع.")
    if finished:
        finish(host)
    else:
        say(host, "hello")
    with monkeypatch.context() as m:
        m.setattr(apphost, "sanitize", lambda event: None)
        assert say(host, "thanks") == words["not_shown"]
    reply = say(host, "thanks")
    assert words["resume"] in reply and (words["done"] if finished else "1/35") in reply and words["needed"] not in reply


def test_a_second_message_waits_until_a_refused_reply_is_dealt_with(monkeypatch):
    """Sent at the same moment as the one whose reply is refused, it must not answer the question that nobody saw."""
    runtime, words = apphost.DiscoveryRuntime(), apphost.LABELS["en"]
    p = apphost.Principal(tenant_id=apphost.TENANT, subject=apphost.SUBJECT, role_ids=("owner",))
    replies, second = {}, None

    def send(text):
        ctx = SimpleNamespace(principal=p, locale="en", thread_id="th-1", user_text=text)
        replies[text] = "".join(x.get("delta", "") for x in runtime.run(ctx))

    def refuse_the_first(event):
        nonlocal second
        if second is None:  # the first reply is built and about to be refused: the second message comes now
            second = threading.Thread(target=send, args=("Al Noor Trading",))
            second.start()
            second.join(0.5)
            return None
        return event
    monkeypatch.setattr(apphost, "sanitize", refuse_the_first)
    send("hello")
    second.join(10)
    session = next(iter(runtime._sessions.values()))[0]
    assert replies["hello"] == words["not_shown"] and session.answers == {}
    assert words["resume"] in replies["Al Noor Trading"] and "1/35" in replies["Al Noor Trading"]
    send("Al Noor Trading LLC")  # that question was seen, and its answer counts
    assert session.answers["q_company_name"]["values"]["name_en"] == "Al Noor Trading LLC"


@pytest.mark.parametrize("value", ["Frap" "pe Trading", "Sample \ud800 Trading"])
def test_a_reply_that_cannot_be_sent_is_a_500_with_no_detail(host, monkeypatch, value):
    monkeypatch.setattr(host.deps.runtime, "draft", lambda principal: {"status": "draft", "blueprint": value})
    assert draft(host) == (500, {"error": {"code": "internal_error"}})


@pytest.mark.parametrize("length", ["\u00b2", "9" * 5000, "-1", "", "1_0"])
def test_a_bad_content_length_gets_413_not_a_dead_thread(host, length):
    head = (f"POST /v1/agent/stream HTTP/1.1\r\nHost: 127.0.0.1\r\nOrigin: {ORIGIN}\r\n"
            f"Authorization: Bearer {TOKEN}\r\nContent-Length: {length}\r\n\r\n")
    with socket.create_connection(("127.0.0.1", host.server_address[1]), timeout=10) as s:
        s.sendall(head.encode("latin-1"))
        assert s.recv(64).split(b" ")[1] == b"413"


@pytest.mark.parametrize("path,origin,name,size,status", [
    ("/v1/discovery/decision", "http://evil.example", "127.0.0.1", 400, b"403"),
    ("/v1/reports/run", "http://evil.example", "127.0.0.1", 400, b"403"),
    ("/v1/agent/stream", "http://evil.example", "127.0.0.1", 400, b"403"),
    ("/v1/agent/stream", ORIGIN, "evil.example", 400, b"421"),
    ("/v1/nothing", ORIGIN, "127.0.0.1", 400, b"404"),
    ("/v1/agent/stream", ORIGIN, "127.0.0.1", apphost.MAX_BODY_BYTES + 1, b"413")])
def test_a_refusal_is_sent_after_the_body_is_read(host, path, origin, name, size, status):
    """A server that answers and closes on an unread body resets the connection, and the client can lose the answer."""
    head = (f"POST {path} HTTP/1.1\r\nHost: {name}\r\nOrigin: {origin}\r\n"
            f"Authorization: Bearer {TOKEN}\r\nContent-Length: {size}\r\n\r\n")
    with socket.create_connection(("127.0.0.1", host.server_address[1]), timeout=10) as s:
        s.sendall(head.encode())
        assert select.select([s], [], [], 0.3)[0] == []  # no answer yet: the body is still to come
        s.sendall(b"a" * size)
        assert s.recv(64).split(b" ")[1] == status


@pytest.mark.parametrize("locale", ["en", "ar"])
def test_interview_to_blueprint_draft(host, locale):
    assert draft(host) == (200, {"status": "incomplete"})
    first = say(host, "hello", locale=locale)
    assert "1/" in first  # the greeting is never taken as an answer
    replies = [first, say(host, "Sample Trading Co. / شركة اختبار للتجارة", locale=locale),
               say(host, "wholesale", locale=locale), say(host, "Saudi Arabia", locale=locale)]
    for i in range(150):
        if draft(host)[1]["status"] == "draft":
            break
        replies.append(say(host, "I don't know", locale=locale))
    assert all(replies), "a turn was dropped by the stream's event filter"
    status, body = draft(host)
    assert status == 200 and body["status"] == "draft"
    assert body["blueprint"]["company"]["legalName"]["en"] == "Sample Trading Co."
    assert body["blueprint"]["meta"]["id"].startswith("bp-sa-")


def test_only_the_owner_role_gets_questions_or_a_draft(host, monkeypatch):
    other = apphost.Principal(tenant_id=apphost.TENANT, subject=apphost.SUBJECT, role_ids=("accountant",))
    monkeypatch.setattr(host.deps.verifier, "verify", lambda token, tenant: other)
    body = json.dumps({"threadId": "th-1", "runId": "r-1", "messages": [{"id": "m", "role": "user", "content": "hi"}]})
    _, _, raw = call(host, "POST", "/v1/agent/stream", body, headers={"Content-Type": "application/json"})
    assert "RUN_ERROR" in raw and "TEXT_MESSAGE" not in raw
    assert draft(host)[0] == 403


@pytest.mark.parametrize("name", ["Frap" "pe Trading", "Sample \ud800 Trading", "S" * 150])
def test_a_refused_draft_asks_that_question_again_instead_of_saying_ready(host, name):
    def reply(text):
        return say(host, text)

    reply("hello")
    reply(name)
    reply("wholesale")
    last = reply("Saudi Arabia")
    for _ in range(150):
        if "cannot be used" in last or "is ready" in last:
            break
        last = reply("no" if "registered for VAT" in last else "I don't know")
    assert "cannot be used" in last and "is ready" not in last
    assert (f"at most {apphost.MAX_NAME} characters" in last) == (len(name) > apphost.MAX_NAME)
    assert draft(host) == (200, {"status": "incomplete"})
    fixed = reply("Sample Trading Co.")
    assert "is ready" in fixed and draft(host)[1]["status"] == "draft"


@pytest.mark.parametrize("quotes", ["yes", "no"])
@pytest.mark.parametrize("locale", ["en", "ar"])
def test_no_price_lists_with_quotes_is_explained_in_one_sentence_and_the_plan_can_be_built(host, locale, quotes):
    questions = {q.id: q.text[locale] for q in host.deps.runtime.interviewer.catalog.questions}
    say(host, "hello", locale=locale)
    say(host, "Sample Trading Co. / شركة اختبار للتجارة", locale=locale)
    say(host, "جملة" if locale == "ar" else "wholesale", locale=locale)
    last = say(host, "Saudi Arabia", locale=locale)
    for _ in range(150):
        if draft(host)[1]["status"] == "draft":
            break
        last = say(host, quotes if questions["q_quotes"] in last else "no" if questions["q_price_lists"] in last else "I don't know", locale=locale)
    blueprint, why = draft(host)[1]["blueprint"], apphost.LABELS[locale]["held_why_q_price_lists"]
    parts = {c["id"] for c in blueprint["components"]}
    if quotes == "yes":
        assert f"- {questions['q_price_lists']} {why}" in last.split("\n") and {"sales.quote", "sales.price_list"} <= parts
    else:
        assert why not in last and not {"sales.quote", "sales.price_list"} & parts


def test_an_over_long_name_names_the_limit_in_arabic_too(host):
    say(host, "مرحبا", locale="ar")
    say(host, "س" * 150, locale="ar")
    say(host, "جملة", locale="ar")
    last = say(host, "Saudi Arabia", locale="ar")
    for _ in range(150):
        if "لا يمكن استخدام" in last:
            break
        last = say(host, "لا أعرف", locale="ar")
    assert f"{apphost.MAX_NAME} حرفًا" in last


def test_a_new_thread_resumes_without_consuming_the_message(host):
    say(host, "hi")
    again = say(host, "Saudi Arabia", thread="th-2")
    assert "1/" in again


def test_arabic_reader_gets_arabic(host):
    assert any("؀" <= ch <= "ۿ" for ch in say(host, "مرحبا", locale="ar"))


# Read-only owner review of the draft

def review(srv, token=TOKEN):
    status, _, raw = call(srv, "GET", "/v1/discovery/review", token=token)
    return status, json.loads(raw)


def finish(srv, country="Saudi Arabia", locale="en"):
    say(srv, "hello", locale=locale)
    say(srv, "Sample Trading Co. / شركة اختبار للتجارة", locale=locale)
    say(srv, "جملة" if locale == "ar" else "wholesale", locale=locale)
    say(srv, country, locale=locale)
    for _ in range(150):
        if draft(srv)[1]["status"] == "draft":
            return
        say(srv, "I don't know", locale=locale)
    pytest.fail("the interview did not finish over HTTP")


@pytest.mark.parametrize("country", ["Saudi Arabia", "UAE", "Egypt", "Qatar"])
def test_the_finished_interview_shows_on_the_owner_review_without_decisions(host, country):
    assert review(host) == (200, {"status": "incomplete"})
    finish(host, country)
    status, body = review(host)
    assert status == 200 and body["status"] == "review"
    view = body["view"]
    assert view["blueprintId"] == draft(host)[1]["blueprint"]["meta"]["id"]
    assert [s["id"] for s in view["sections"]] == ["summary", "cost", "gaps", "simulation"]
    assert view["canDecide"] is False and not any(d["allowed"] for d in view["decisions"])
    assert view["blockers"] == [] and view["history"] == []
    assert view["state"]["value"] == "awaiting"
    # the price is one planned sentence; no other amount leaves the host
    assert view["sections"][1] == {"id": "cost", "labelKey": "oa.section.cost", "plannedKey": "oa.cost.planned"}
    assert "placeholder" not in json.dumps(view) and '"minor"' not in json.dumps(view)
    assert view["currency"] == {"Saudi Arabia": "SAR", "UAE": "AED", "Egypt": "EGP", "Qatar": "QAR"}[country]


@pytest.mark.parametrize("token", [None, "wrong" * 8])
def test_review_fails_closed_without_the_token(host, token):
    finish(host)
    assert review(host, token) == (401, {"error": {"code": "permission_denied"}})


def test_review_is_for_the_owner_role_only(host, monkeypatch):
    finish(host)
    other = apphost.Principal(tenant_id=apphost.TENANT, subject=apphost.SUBJECT, role_ids=("accountant",))
    monkeypatch.setattr(host.deps.verifier, "verify", lambda token, tenant: other)
    assert review(host) == (403, {"error": {"code": "permission_denied"}})


def test_no_route_records_a_decision(host):
    finish(host)
    for path in ("/v1/discovery/review", "/v1/discovery/decide"):
        assert call(host, "POST", path)[0] == 404  # no body: the 404 does not read one


def test_a_review_that_cannot_be_built_is_a_500_with_no_detail(host, monkeypatch):
    finish(host)
    monkeypatch.setattr(apphost, "owner_view", lambda blueprint, principal: 1 / 0)
    assert review(host) == (500, {"error": {"code": "internal_error"}})


def interview(srv, answers, locale="en"):
    """Answer by question text; every other question gets "I don't know". Returns the last reply."""
    last = say(srv, "hello", locale=locale)
    for _ in range(150):
        if draft(srv)[1]["status"] == "draft":
            return last
        last = say(srv, next((a for part, a in answers.items() if part in last), "I don't know"), locale=locale)
    raise AssertionError("the interview did not finish")


BASICS = {"legal name": "Sample Trading Co. / شركة اختبار للتجارة", "Which country": "Saudi Arabia"}


def test_the_owners_answers_reach_the_draft(host):
    last = interview(host, {**BASICS, "does a sales order need approval": "75000", "issue quotes before": "no"})
    bp = draft(host)[1]["blueprint"]
    approval = next(a for a in bp["approvals"] if a["id"] == "large_sales_order_approval")
    assert approval["conditions"][0]["value"] == 75000
    assert "sales_quote" not in [e["id"] for e in bp["entities"]]
    assert "is ready" in last and apphost.LABELS["en"]["held"] not in last


def test_an_answer_the_draft_cannot_take_yet_is_named_to_the_owner(host):
    last = interview(host, {**BASICS, "issue credit notes": "no"})
    assert apphost.LABELS["en"]["held"] in last and "Do you issue credit notes" in last
    assert "credit_note" in [e["id"] for e in draft(host)[1]["blueprint"]["entities"]]
