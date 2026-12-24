"""WEB-062, ADR-0141: storage, spending ledger and test phone of the online judge demo."""
import sqlite3

import pytest

from services.studio import apphost  # noqa: F401  (puts the packages on the path)
from services.studio.demo_identity import IdentityError
from services.studio.demo_phone import TestPhone
from services.studio.online_store import DAY, Limits, LimitReached, SpendRefused, Store


class Clock:
    t = 1_800_000_000

    def __call__(self):
        return self.t


def test_a_disk_of_an_earlier_version_keeps_its_answers_and_takes_a_practice_company(tmp_path):
    path = str(tmp_path / "d.sqlite")
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE spaces (id TEXT PRIMARY KEY, token TEXT NOT NULL UNIQUE, created INTEGER NOT NULL, source TEXT NOT NULL, "
                "seen INTEGER NOT NULL, stamp TEXT, answers TEXT, day INTEGER NOT NULL DEFAULT 0, messages INTEGER NOT NULL DEFAULT 0)")
    old.execute("INSERT INTO spaces (id, token, created, source, seen, answers) VALUES ('s', 't', 1, 'a', 1, '{\"n\": 1}')")
    old.commit()
    old.close()
    for _ in range(2):  # the first start adds what is missing, the next one finds it
        s = Store(path)
        assert s.load("s")[0] == {"n": 1}
        s.keep_practice("s", "{}", "seal", "[]", "seal")
        assert s.practice("s") == ("{}", "seal", "[]", "seal")
        s.close()


def test_answers_and_spending_survive_a_restart_and_the_cookie_is_not_stored(tmp_path):
    path = str(tmp_path / "d.sqlite")
    s = Store(path)
    sid, token = s.open_space("a")
    s.save(sid, {"a": "دبي"}, "stamp")
    s.hold(sid, 200_000)
    s.close()
    assert token.encode() not in (tmp_path / "d.sqlite").read_bytes()
    s = Store(path)
    assert s.space_of(token) == sid and s.load(sid) == ({"a": "دبي"}, "stamp")
    with pytest.raises(SpendRefused):  # a call that never reported back stays charged
        s.hold(sid, 100_000)
    s.erase(sid)
    assert s.load(sid) == (None, None) and s.spent(sid) == 200_000


@pytest.mark.parametrize("limits", [Limits(day_micro_usd=100), Limits(total_micro_usd=100), Limits(space_micro_usd=100)])
def test_each_spending_limit_refuses_before_the_call(limits):
    s = Store(":memory:", limits)
    sid, _ = s.open_space("a")
    s.settle(s.hold(sid, 90), 50)
    s.hold(sid, 50)
    with pytest.raises(SpendRefused):
        s.hold(sid, 1)


def test_daily_limits_and_deletion():
    clock = Clock()
    s = Store(":memory:", Limits(messages_per_day=1, new_spaces_per_day=1), clock)
    sid, token = s.open_space("a")
    s.count_message(sid)
    for refused in (lambda: s.open_space("b"), lambda: s.count_message(sid)):
        with pytest.raises(LimitReached):
            refused()
    clock.t += DAY
    s.count_message(sid)
    clock.t += 30 * DAY
    assert s.space_of(token) is None and s.purge() == [sid]
    assert s.space_of("x" * 43) is None and s.space_of(None) is None


def test_a_visit_is_written_down_once_a_minute_and_keeps_the_space():
    clock = Clock()
    s = Store(":memory:", Limits(), clock)
    sid, token = s.open_space("a")
    seen = lambda: s._db.execute("SELECT seen FROM spaces").fetchone()[0] - Clock.t  # noqa: E731
    for wait, written in ((59, 0), (1, 60), (30, 60), (30, 120)):
        clock.t += wait
        assert s.space_of(token) == sid and seen() == written
    clock.t += 30 * DAY - 1
    assert s.space_of(token) == sid
    clock.t += 30 * DAY - 1
    assert s.space_of(token) == sid and s.purge() == []  # 60 days after the first visit


def test_the_phone_shows_a_code_that_works_once():
    clock = Clock()
    phone = TestPhone("tnt_demo_a", "usr_a", clock=clock)
    code, session = phone.code()["code"], phone.session()
    ticket = phone.grant(session, code, "bp", "d" * 64)
    assert phone.available(session, ticket, "bp", "d" * 64) and phone.code()["code"] is None
    with pytest.raises(IdentityError):
        phone.grant(session, code, "bp", "d" * 64)
    clock.t += 30
    assert phone.code()["code"] not in (None, code)
