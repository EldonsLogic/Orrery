"""WEB-062, ADR-0141: storage, spending ledger and test phone of the online judge demo."""
import sqlite3
import stat
import subprocess
import sys
import threading

import pytest

from services.studio import _paths as P
from services.studio import apphost, demo_ai  # noqa: F401  (apphost puts the packages on the path)
from services.studio.demo_identity import IdentityError
from services.studio.demo_phone import TestPhone
from services.studio.online_store import DAY, MOST, RUNNING, Limits, LimitReached, SourceLimitReached, SpendRefused, Store

NOTHING = (None, None, None, None)
HOME = "the digest of the address that asks"
WORDS, PAGE = "the judge's own words", "the practice company's page"


class Clock:
    t = 1_800_000_000

    def __call__(self):
        return self.t


def filled(s):
    """A space with answers and a practice company: (its id, its cookie)."""
    sid, token = s.open_space("a")
    s.save(sid, {"a": WORDS}, "stamp")
    s.keep_practice(sid, PAGE, "seal", "[]", "seal")
    return sid, token


def test_a_disk_of_an_earlier_version_keeps_its_answers_and_takes_a_practice_company(tmp_path):
    path = str(tmp_path / "d.sqlite")
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE spaces (id TEXT PRIMARY KEY, token TEXT NOT NULL UNIQUE, created INTEGER NOT NULL, source TEXT NOT NULL, "
                "seen INTEGER NOT NULL, stamp TEXT, answers TEXT, day INTEGER NOT NULL DEFAULT 0, messages INTEGER NOT NULL DEFAULT 0)")
    old.execute("INSERT INTO spaces (id, token, created, source, seen, answers) VALUES ('s', 't', 1, 'a', 1, '{\"n\": 1}')")
    old.execute("CREATE TABLE spend (id INTEGER PRIMARY KEY, space TEXT NOT NULL, day INTEGER NOT NULL, micro_usd INTEGER NOT NULL)")
    old.execute("INSERT INTO spend (space, day, micro_usd) VALUES ('s', 1, 7)")
    old.commit()
    old.close()
    for spent in (12, 17):  # the first start adds what is missing, the next one finds it
        s = Store(path)
        assert s.load("s")[0] == {"n": 1}
        s.keep_practice("s", "{}", "seal", "[]", "seal")
        assert s.practice("s") == ("{}", "seal", "[]", "seal")
        s.settle(s.hold("s", 90, HOME), 5)
        assert s.spent() == spent
        s.close()


def test_answers_and_spending_survive_a_restart_and_the_cookie_is_not_stored(tmp_path):
    path = str(tmp_path / "d.sqlite")
    s = Store(path)
    sid, token = s.open_space("a")
    s.save(sid, {"a": "دبي"}, "stamp")
    s.hold(sid, 200_000, HOME)
    s.close()
    assert token.encode() not in (tmp_path / "d.sqlite").read_bytes()
    s = Store(path)
    assert s.space_of(token) == sid and s.load(sid) == ({"a": "دبي"}, "stamp")
    with pytest.raises(SpendRefused):  # a call that never reported back stays charged
        s.hold(sid, 100_000, HOME)
    s.erase(sid)
    assert s.load(sid) == (None, None) and s.spent(sid) == 200_000


@pytest.mark.parametrize("limits", [Limits(day_micro_usd=100), Limits(total_micro_usd=100), Limits(space_micro_usd=100), Limits(source_micro_usd=100)])
def test_each_spending_limit_refuses_before_the_call(limits):
    s = Store(":memory:", limits)
    sid, _ = s.open_space("a")
    s.settle(s.hold(sid, 90, HOME), 50)
    s.hold(sid, 50, HOME)
    with pytest.raises(SpendRefused):
        s.hold(sid, 1, HOME)


@pytest.mark.parametrize("cost", [-1, -10_000_000, 1.5, 0.0, "7", True, None])
def test_a_cost_that_is_no_whole_number_of_zero_or_more_changes_nothing(cost):
    s = Store(":memory:")
    hold = s.hold(s.open_space("a")[0], 90, HOME)
    with pytest.raises(ValueError):
        s.settle(hold, cost)
    assert s.spent() == 90
    s.settle(hold, 0)  # the hold is still open
    assert s.spent() == 0


def test_a_hold_is_settled_once_and_only_when_it_exists():
    s = Store(":memory:")
    hold = s.hold(s.open_space("a")[0], 90, HOME)
    assert hold == 1  # and so is True, to SQLite
    for other in (2, "1", True, None):
        with pytest.raises(ValueError):
            s.settle(other, 5)
    s.settle(hold, 50)
    with pytest.raises(ValueError):  # a second report gives no money back
        s.settle(hold, 0)
    assert s.spent() == 50


def test_a_cost_above_its_hold_counts_in_full():
    s = Store(":memory:", Limits(day_micro_usd=100))
    a, b = s.open_space("a")[0], s.open_space("b")[0]
    s.settle(s.hold(a, 60, HOME), 130)
    assert s.spent(a) == 130
    with pytest.raises(SpendRefused, match="day"):
        s.hold(b, 1, HOME)


@pytest.mark.parametrize("worst", [0, -1, 1.5, 2.0, "7", True, None])
def test_only_a_whole_amount_above_zero_is_held(worst):
    s = Store(":memory:")
    sid, _ = s.open_space("a")
    with pytest.raises(SpendRefused):
        s.hold(sid, worst, HOME)
    assert s._db.execute("SELECT COUNT(*) FROM spend").fetchone() == (0,)


def test_a_space_without_a_row_gets_no_money():
    clock = Clock()
    s = Store(":memory:", clock=clock)
    old, _ = s.open_space("a")
    clock.t += 30 * DAY
    assert s.purge() == [old]
    for sid in (old, "invented", "", None, ["a"]):
        with pytest.raises(SpendRefused):
            s.hold(sid, 1, HOME)
    assert s.spent() == 0


def test_a_signed_out_space_gets_no_money():
    s = Store(":memory:")
    sid, _ = s.open_space("a")
    s.close_space(sid)
    with pytest.raises(SpendRefused):
        s.hold(sid, 1, HOME)
    assert s.spent() == 0


def test_one_address_shares_its_money_and_its_new_spaces():
    s = Store(":memory:", Limits(source_micro_usd=100, source_spaces_per_day=2))
    (a, _), (b, _), (other, _) = s.open_space("home"), s.open_space("home"), s.open_space("office")
    s.hold(a, 60, HOME)
    for _ in range(2):
        with pytest.raises(SpendRefused, match="source"):
            s.hold(b, 60, HOME)
        with pytest.raises(SpendRefused, match="source"):
            s.hold(b, 60, "on the way")  # nor does another network: the spaces were opened at home
        s.close_space(a)  # leaving gives nothing back
    s.hold(other, 60, "the digest of the office")
    with pytest.raises(SourceLimitReached):
        s.open_space("home")
    s.open_space("office")


def test_an_address_spends_its_share_of_today_whenever_its_spaces_were_opened():
    """M1 of the review of 25 December 2026: spaces opened on earlier days brought a fresh share each, so one person could end the
    day's AI for every judge."""
    clock = Clock()
    s = Store(":memory:", clock=clock)
    spaces = []
    for day in range(3):
        spaces += [s.open_space(f"home on day {day}")[0] for _ in range(4)]
        clock.t += DAY
    other = s.open_space("office")[0]
    held = 0
    for sid in spaces:
        try:
            s.hold(sid, 250_000, "home today")
            held += 250_000
        except SpendRefused as exc:
            assert exc.limit == "source"
    assert held == s.limits.source_micro_usd
    s.hold(other, 250_000, "office today")  # a judge somewhere else is not touched
    clock.t += DAY
    s.hold(spaces[-1], 1, "home tomorrow")  # the share of an address comes back each day


@pytest.mark.parametrize("address", ["", None, 7])
def test_without_the_address_of_the_request_no_money_is_held(address):
    s = Store(":memory:")
    with pytest.raises(SpendRefused):
        s.hold(s.open_space("a")[0], 1, address)
    assert s.spent() == 0


def test_a_refusal_says_whether_the_money_is_spent_or_only_set_aside_for_running_calls():
    s = Store(":memory:", Limits(source_micro_usd=100))
    a, b = s.open_space("home")[0], s.open_space("home")[0]
    running = s.hold(a, 60, HOME)
    with pytest.raises(SpendRefused) as said:
        s.hold(b, 60, HOME)
    assert (said.value.limit, said.value.soon) == ("source", True)
    with pytest.raises(SpendRefused) as said:
        s.hold(b, 101, HOME)  # more than the whole share
    assert not said.value.soon
    s.settle(running, 60)
    with pytest.raises(SpendRefused) as said:
        s.hold(b, 60, HOME)
    assert (said.value.limit, said.value.soon) == ("source", False)
    with pytest.raises(SpendRefused) as said:
        s.hold(b, 1, HOME, turn=False)  # there is money, and somebody waits for it
    assert (said.value.limit, said.value.soon) == ("", True) and s.spent() == 60


def test_money_that_nobody_gave_back_is_no_longer_waited_for_once_every_call_has_ended():
    """A call has ended by then, so what is still set aside could not be settled: it stays charged, and the next judge hears so at once."""
    clock = Clock()
    s = Store(":memory:", Limits(source_micro_usd=100), clock=clock)
    sid = s.open_space("home")[0]
    lost = s.hold(sid, 60, HOME)

    def soon():
        with pytest.raises(SpendRefused) as said:
            s.hold(sid, 60, HOME)
        return said.value.limit, said.value.soon
    assert soon() == ("source", True)
    assert demo_ai.TIMEOUT_S < RUNNING <= demo_ai.TIMEOUT_S + 15  # a call has ended, and nobody waits long for money that will not come back
    clock.t += RUNNING - 1
    assert soon() == ("source", True)
    clock.t += 2
    assert soon() == ("source", False) and s.spent() == 60
    s.settle(lost, 10)  # late, and still right
    young = s.hold(sid, 60, HOME)
    assert soon() == ("source", True)  # only what is old ends
    s.settle(young, 60)


def test_what_a_stopped_service_had_set_aside_is_spent_and_nobody_waits_for_it(tmp_path):
    lim = Limits(source_micro_usd=100)
    s = Store(tmp_path / "x.sqlite", lim)
    sid = s.open_space("home")[0]
    s.hold(sid, 60, HOME)
    s._db.close()
    s = Store(tmp_path / "x.sqlite", lim)
    with pytest.raises(SpendRefused) as said:
        s.hold(sid, 60, HOME)
    assert not said.value.soon and s.spent() == 60


def test_the_digest_of_the_address_beside_a_cost_is_gone_the_next_day_and_the_cost_stays():
    clock = Clock()
    s = Store(":memory:", clock=clock)
    sid, _ = s.open_space("a")
    s.settle(s.hold(sid, 90, HOME), 40)
    digests = lambda: s._db.execute("SELECT source FROM spend").fetchall()  # noqa: E731
    s.purge()
    assert digests() == [(HOME,)]
    clock.t += DAY
    s.purge()
    assert digests() == [("",)] and s.spent(sid) == 40


def test_a_full_disk_or_any_other_database_error_means_no_call(tmp_path):
    s = Store(str(tmp_path / "d.sqlite"), Limits(space_micro_usd=10**9))
    sid, _ = s.open_space("a")
    s._db.execute("PRAGMA max_page_count = 1")  # SQLite takes the present size instead: the disk is full from here on
    held = 0
    with pytest.raises(SpendRefused, match="store"):
        while True:
            s.hold(sid, 1, HOME)
            held += 1
    assert s.spent() == held
    s.close()
    with pytest.raises(SpendRefused, match="store"):
        s.hold(sid, 1, HOME)


def test_sixteen_calls_at_once_stop_exactly_at_the_limit():
    for _ in range(20):
        s, start = Store(":memory:", Limits(space_micro_usd=100)), threading.Barrier(16)
        sid, _ = s.open_space("a")

        def call():
            start.wait()
            try:
                s.hold(sid, 25, HOME)
            except SpendRefused:
                pass
        calls = [threading.Thread(target=call) for _ in range(16)]
        for c in calls:
            c.start()
        for c in calls:
            c.join()
        assert s.spent() == 100


ONE_OF_FOUR = """
import sys, time
from services.studio.online_store import Limits, Store
try:
    s = Store(sys.argv[1], Limits(space_micro_usd=100))
except Exception as exc:
    print(exc, flush=True)
else:
    s.hold(sys.argv[2], 60, "home")
    print("held", flush=True)
    time.sleep(60)
"""


def test_one_process_has_the_file_until_it_ends_and_its_charge_stays(tmp_path):
    path = str(tmp_path / "d.sqlite")
    s = Store(path, Limits(space_micro_usd=100))
    sid, _ = s.open_space("a")
    s.close()
    four = [subprocess.Popen([sys.executable, "-c", ONE_OF_FOUR, path, sid], stdout=subprocess.PIPE, text=True, cwd=P.REPO) for _ in range(4)]
    try:
        assert sorted(p.stdout.readline().strip() for p in four) == ["database is locked"] * 3 + ["held"]
    finally:
        for p in four:
            p.kill()  # in the middle of its call
            p.communicate()
    s = Store(path, Limits(space_micro_usd=100))
    assert s.spent() == 60
    with pytest.raises(SpendRefused):
        s.hold(sid, 60, HOME)


@pytest.mark.parametrize("way", ["erase", "close_space"])
def test_start_again_and_sign_out_delete_the_words_in_one_write_and_from_every_file(tmp_path, way):
    s, writes = Store(str(tmp_path / "d.sqlite")), []
    sid, token = filled(s)
    s.save(sid, {"a": WORDS * 500}, "stamp")  # longer than a page of the file, as a real conversation is
    s.keep_practice(sid, PAGE * 500, "seal", "[]", "seal")
    on_disk = lambda: b"".join(f.read_bytes() for f in tmp_path.iterdir())  # noqa: E731
    assert WORDS.encode() in on_disk() and PAGE.encode() in on_disk()
    s._db.set_trace_callback(writes.append)
    getattr(s, way)(sid)
    s._db.set_trace_callback(None)
    assert len(writes) == 1
    assert s.load(sid) == (None, None) and s.practice(sid) == NOTHING
    assert WORDS.encode() not in on_disk() and PAGE.encode() not in on_disk()
    assert s.space_of(token) == (sid if way == "erase" else None)


def test_nothing_is_written_after_sign_out_but_a_running_call_is_still_settled():
    s = Store(":memory:")
    sid, _ = filled(s)
    hold = s.hold(sid, 90, HOME)
    s.close_space(sid)
    s.save(sid, {"a": WORDS}, "stamp")
    s.keep_practice(sid, PAGE, "seal", "[]", "seal")
    assert s.load(sid) == (None, None) and s.practice(sid) == NOTHING
    s.settle(hold, 5)
    assert s.spent(sid) == 5


def test_a_text_over_the_cap_is_refused_and_the_earlier_one_stays():
    s = Store(":memory:")
    sid, _ = filled(s)
    room = MOST - len('{"a": ""}')
    with pytest.raises(ValueError):
        s.save(sid, {"a": "x" * (room + 1)}, "late")
    for place in range(4):
        with pytest.raises(ValueError):
            s.keep_practice(sid, *("x" * (MOST + (n == place)) for n in range(4)))
    assert s.load(sid) == ({"a": WORDS}, "stamp") and s.practice(sid)[0] == PAGE
    s.save(sid, {"a": "ش" * room}, "stamp")  # counted as the judge typed it, not by its six characters in the file
    s.keep_practice(sid, "x" * MOST, "seal", "[]", "seal")
    assert len(s.load(sid)[0]["a"]) == room and len(s.practice(sid)[0]) == MOST


@pytest.mark.parametrize("text", ["{", "[" * 200_000 + "]" * 200_000])
def test_a_damaged_or_deeply_nested_saved_text_reads_as_none(text):
    s = Store(":memory:")
    sid, _ = filled(s)
    s._db.execute("UPDATE spaces SET answers = ?", (text,))
    assert s.load(sid) == (None, None)


def test_the_cookie_is_the_only_key_and_does_not_give_the_space_away():
    s = Store(":memory:")
    sid, token = s.open_space("a")
    assert sid not in token and sid not in s._hash(token)
    for length, opens in ((19, None), (20, sid), (100, sid), (101, None)):
        s._db.execute("UPDATE spaces SET token = ?", (s._hash("x" * length),))
        assert s.space_of("x" * length) == opens


def test_only_the_service_itself_can_read_its_files(tmp_path):
    path = tmp_path / "d.sqlite"
    path.touch(0o644)  # of an earlier version
    s = Store(str(path))
    filled(s)
    assert {stat.S_IMODE(f.stat().st_mode) for f in tmp_path.iterdir()} == {0o600}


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


def test_questions_the_ai_picks_share_the_day_with_the_chat_and_take_nothing_from_an_approval():
    clock = Clock()
    s = Store(":memory:", Limits(messages_per_day=5, picks_per_day=3), clock)
    sid, _ = s.open_space("a")
    counted = lambda: s._db.execute("SELECT messages, picks FROM spaces").fetchone()  # noqa: E731
    for _ in range(3):
        s.count_pick(sid)
    with pytest.raises(LimitReached):
        s.count_pick(sid)  # their own limit
    s.count_message(sid, chat=True), s.count_message(sid, chat=True)
    with pytest.raises(LimitReached):
        s.count_message(sid, chat=True)  # three questions and two messages are the day's five
    for _ in range(3):
        s.count_message(sid)  # builds and approvals still have their five
    with pytest.raises(LimitReached):
        s.count_message(sid)
    assert counted() == (5, 3)
    clock.t += DAY
    s.count_message(sid)
    assert counted() == (1, 0)  # a new day starts both again
    for _ in range(3):
        s.count_pick(sid)
    with pytest.raises(LimitReached):
        s.count_message(sid, chat=True) or s.count_message(sid, chat=True)
    clock.t += DAY
    s.count_pick(sid)
    assert counted() == (0, 1)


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
