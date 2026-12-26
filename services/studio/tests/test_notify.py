"""WEB-062: one founder hears the same day that the online demo reached a limit. The webhook is a fake: nothing is sent."""
from __future__ import annotations

import json
import re
import sqlite3
import threading
from pathlib import Path

import pytest
from test_online import PASS, STORY, Browser, Provider, make, static  # noqa: F401  (fixtures)

from services.studio import notify, online, online_store
from services.studio.online_store import DAY, Limits, Store
from services.studio.server import StudioConfigError


class Hook:
    """Collects what would be sent; `fail` raises instead."""

    def __init__(self, fail=0):
        self.texts, self.fail, self.tried = [], fail, 0

    def __call__(self, text):
        self.tried += 1
        if self.tried <= self.fail:
            raise OSError("https://hooks.example.test/secret-part refused")
        self.texts.append(text)


def settle():
    for t in threading.enumerate():
        if t is not threading.current_thread() and t.daemon and t.name.startswith("Thread"):
            t.join(5)


def with_hook(app, hook):
    app.notify._send = hook
    return app


def test_the_daily_ai_limit_tells_a_founder_once_and_the_judge_only_sees_a_plain_line(make):  # noqa: F811
    hook = Hook()
    app = with_hook(make(Provider(), Limits(day_micro_usd=1)), hook)
    for _ in range(3):
        b = Browser(app).sign_in()
        reply = b.say(STORY)
        assert "one question at a time" in reply and "limit" not in reply
        settle()
    assert hook.texts == [notify.TEXT["day"]]
    app = with_hook(make(Provider(), Limits(day_micro_usd=1)), hook)  # a restart does not send it again
    Browser(app).sign_in().say(STORY)
    settle()
    assert len(hook.texts) == 1


def test_a_full_demo_and_the_total_limit_have_their_own_message_and_one_judges_share_has_none(make):  # noqa: F811
    hook = Hook()
    app = with_hook(make(Provider(), Limits(new_spaces_per_day=1), db="a.sqlite"), hook)
    Browser(app).sign_in()
    assert Browser(app).call("POST", "/v1/demo/sign-in", {"passcode": PASS}).status == 503
    Browser(with_hook(make(Provider(), Limits(total_micro_usd=1), db="b.sqlite"), hook)).sign_in().say(STORY)
    settle()
    assert sorted(hook.texts) == sorted([notify.TEXT["spaces"], notify.TEXT["total"]])
    Browser(with_hook(make(Provider(), Limits(space_micro_usd=1), db="c.sqlite"), hook)).sign_in().say(STORY)
    settle()
    assert len(hook.texts) == 2


def test_a_broken_webhook_is_retried_a_few_times_and_never_reaches_the_judge_or_the_log(make, capsys):  # noqa: F811
    for fail, sent in ((1, 1), (99, 0)):
        hook = Hook(fail)
        app = with_hook(make(Provider(), Limits(day_micro_usd=1), db=f"{fail}.sqlite"), hook)
        b = Browser(app).sign_in()
        for _ in range(6):
            assert "one question at a time" in b.say(STORY)
            settle()
        assert len(hook.texts) == sent and hook.tried == (2 if sent else notify.TRIES)
    err = capsys.readouterr().err
    assert "alert_failed" in err and "hooks.example.test" not in err and "secret-part" not in err


def test_a_broken_address_is_tried_a_few_times_and_the_log_names_only_the_kind_of_error():
    said, hook = [], Hook(fail=99)
    n = notify.Notifier(Store(":memory:"), hook, lambda event, **more: said.append((event, more)))
    for _ in range(9):
        n.limit("day")
        settle()
    assert hook.tried == notify.TRIES and said == [("alert_failed", {"limit": "day", "type": "OSError"})] * notify.TRIES


def test_two_judges_at_the_limit_at_once_send_one_message():
    go, hook = threading.Event(), Hook()

    def slow(text):
        assert go.wait(5)
        hook(text)
    n = notify.Notifier(Store(":memory:"), slow, lambda *a, **k: None)
    for _ in range(5):
        n.limit("day")
    go.set()
    settle()
    assert len(hook.texts) == 1


def test_the_next_day_sends_again():
    class Clock:
        t = 1_800_000_000

        def __call__(self):
            return self.t
    clock, hook = Clock(), Hook()
    n = notify.Notifier(Store(":memory:", clock=clock), hook, lambda *a, **k: None)
    n.limit("day")
    settle()
    n.limit("day")
    settle()
    clock.t += DAY
    n.limit("day")
    settle()
    assert len(hook.texts) == 2


def test_a_database_that_fails_stops_the_ai_and_a_founder_hears_it_while_the_judge_goes_on(make, monkeypatch):  # noqa: F811
    hook = Hook()
    app = with_hook(make(ai := Provider()), hook)
    b = Browser(app).sign_in()

    def broken(*_):
        raise sqlite3.OperationalError("disk I/O error")
    monkeypatch.setattr(app.store, "_passed", broken)
    b.say(STORY)
    settle()
    assert not ai.calls and hook.texts == [notify.TEXT["store"]]


class Locked:
    """The database when another program holds the file: every statement fails."""
    def __init__(self, db):
        self.real = db

    def execute(self, *_):
        raise sqlite3.OperationalError("database is locked")

    def __getattr__(self, name):
        return getattr(self.real, name)


@pytest.mark.parametrize("fault", ["full", "read-only", "locked"])
def test_a_database_that_fails_is_told_once_whatever_a_judge_does(make, capsys, fault):  # noqa: F811
    """A full one still takes small changes, a read-only one still answers, a locked one does neither. In all three the AI is not asked."""
    hook = Hook()
    app = with_hook(make(ai := Provider()), hook)
    b, db = Browser(app).sign_in(), app.store._db
    if fault == "full":
        db.execute(f"PRAGMA max_page_count = {db.execute('PRAGMA page_count').fetchone()[0]}")
        with pytest.raises(sqlite3.OperationalError, match="full"):
            for _ in range(10_000):  # small ones, until the list of what the AI cost takes no more
                db.execute("INSERT INTO spend (space, day, micro_usd) VALUES ('of others', 0, 0)")
    elif fault == "read-only":
        db.execute("PRAGMA query_only = ON")
    else:
        app.store._db = Locked(db)
    for _ in range(3):
        b.send(STORY)
        Browser(app).call("POST", "/v1/demo/sign-in", {"passcode": PASS})
        settle()
    assert not ai.calls and hook.texts == [notify.TEXT["store"]]
    app.store._db = db  # so that the fixture can close it


def test_every_limit_that_stops_the_ai_has_words_for_the_founder():
    """`space` is one judge's own share: nobody is told."""
    code = Path(online_store.__file__).read_text(encoding="utf-8")
    names = set(re.findall(r'SpendRefused\("(\w+)"\)', code)) | set(re.findall(r'\("(\w+)", [^"]*?, lim\.\w+_micro_usd\)', code))
    assert names == {"total", "day", "source", "space", "store"} and names - {"space"} <= set(notify.TEXT)


def test_a_database_that_takes_no_write_is_told_once_although_it_cannot_note_it():
    class Full(Store):
        def claim_alert(self, kind, tries):
            raise sqlite3.OperationalError("database or disk is full")
        alert_sent = claim_alert
    hook, said = Hook(), []
    n = notify.Notifier(Full(":memory:"), hook, lambda event, **more: said.append(event))
    for _ in range(3):
        n.limit("store")
        settle()
    assert hook.texts == [notify.TEXT["store"]]
    assert said[0] == "alert_sent"  # it went out, although the note about it failed
    other = notify.Notifier(Full(":memory:"), hook, lambda event, **more: said.append(event))
    other.limit("day")  # any other limit is counted there, and without the count nothing is sent
    settle()
    assert len(hook.texts) == 1 and said[-1] == "alert_failed"


@pytest.mark.parametrize("fail,sent,tried", [(1, 1, 2), (99, 0, notify.TRIES)])
def test_word_of_a_failed_database_is_sent_again_when_the_address_did_not_answer(fail, sent, tried):
    class Full(Store):
        def claim_alert(self, kind, tries):
            raise sqlite3.OperationalError("database or disk is full")
        alert_sent = claim_alert
    hook = Hook(fail)
    n = notify.Notifier(Full(":memory:"), hook, lambda *a, **k: None)
    for _ in range(9):
        n.limit("store")
        settle()
    assert (len(hook.texts), hook.tried) == (sent, tried)


@pytest.mark.parametrize("url", ["http://hooks.example.test/x", "ftp://a", "hooks.example.test", "https://", "https://u:p@hooks.example.test/"])
def test_only_an_https_address_is_accepted(url):
    with pytest.raises(StudioConfigError):
        notify.webhook(url)


def test_the_post_is_json_with_the_text_only(monkeypatch):
    seen = {}

    class Answer:
        status = 200
        __enter__ = lambda self: self  # noqa: E731
        __exit__ = lambda self, *a: None  # noqa: E731

    def fake(self, request, timeout):
        seen.update(url=request.full_url, body=json.loads(request.data), timeout=timeout)
        return Answer()
    monkeypatch.setattr(notify.urllib.request.OpenerDirector, "open", fake)
    notify.webhook("https://hooks.example.test/x")("hello")
    assert seen == {"url": "https://hooks.example.test/x", "body": {"text": "hello"}, "timeout": notify.TIMEOUT_S}
    assert notify._NoRedirect().redirect_request(None, None, 302, "", {}, "https://other.test") is None


def test_without_an_address_nothing_is_sent_and_the_start_says_so(make):  # noqa: F811
    app = make(Provider(), Limits(day_micro_usd=1))
    assert app.notify._send is None
    assert "one question at a time" in Browser(app).sign_in().say(STORY)
    assert online.App.__init__.__kwdefaults__["alert"] is None
