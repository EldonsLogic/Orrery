"""What only the PostgreSQL stores can get wrong (OPR-015, ADR-0151): rights, companies and regions kept apart, evidence
that cannot be edited, and a server that is slow, gone or not ours."""
import logging
import re
import ssl
import threading
import time

import channels_pg
import pytest
from fakes import XorBox
from test_channels_store_contract import A, NOW, OTHER, P1, P2, World, pg  # noqa: F401  (pg is a fixture)

from channels import AddressVault, ChannelDatabase, StoreUnavailable, postgres_stores


@pytest.fixture
def w(pg):  # noqa: F811
    pg.empty()
    clock = [NOW]
    world = World(pg.stores(lambda: clock[0]), clock, None, None)
    world.db = pg
    return world


def as_app(w, sql):
    return w.db.admin(sql, user=w.db.user, password=w.db.password)


TABLES = ("store", "push_host", "send_limit", "tenant_setting", "consent", "binding", "opt_out", "opt_in", "claim",
          "budget_use", "budget_attempt", "inbox", "link")


@pytest.mark.parametrize("table", TABLES)
def test_the_service_login_has_no_right_on_a_table(w, table):
    for sql in (f"SELECT * FROM channels.{table}", f"DELETE FROM channels.{table}"):
        with pytest.raises(Exception, match="permission denied"):
            as_app(w, sql)


def test_the_service_login_may_run_exactly_the_granted_functions(w):
    run = {r[0] for r in as_app(w, "SELECT p.proname::text FROM pg_proc p WHERE p.pronamespace = 'channels'::regnamespace "
                                "AND has_function_privilege(p.oid, 'EXECUTE')")}
    called = set(re.findall(r'(?:_one|_rows)\("(\w+)"|channels\.(\w+)\(', __import__("inspect").getsource(
        __import__("channels.postgres", fromlist=["x"]))))
    assert run == {a or b for a, b in called} and not run & {"enter", "anywhere", "keep_consent"}


def test_every_company_table_has_the_policy_and_no_policy_means_no_table_forgotten(w):
    rows = w.db.admin("SELECT c.relname::text, c.relrowsecurity AND c.relforcerowsecurity, "
                      "(SELECT count(*) FROM pg_policy p WHERE p.polrelid = c.oid) FROM pg_class c "
                      "WHERE c.relnamespace = 'channels'::regnamespace AND c.relkind = 'r'")
    kept = {r[0] for r in rows if r[1] and r[2] == 1}
    assert {r[0] for r in rows} == set(TABLES) and set(TABLES) - kept == {"store", "push_host", "send_limit", "opt_out"}


def test_a_function_that_forgets_its_company_still_finds_only_its_own_rows(w):
    w.link(P1, A)
    w.link(OTHER, "+966500000009")
    w.db.admin("""CREATE FUNCTION channels.careless(p_tenant text) RETURNS SETOF text LANGUAGE plpgsql SECURITY DEFINER
                  SET search_path = pg_catalog, pg_temp AS $$ BEGIN PERFORM channels.enter(p_tenant);
                  RETURN QUERY SELECT b.tenant_id FROM channels.binding b; END $$;
                  ALTER FUNCTION channels.careless OWNER TO channels_owner""", script=True)
    try:
        assert [r[0] for r in w.db.admin("SELECT channels.careless('t1')")] == ["t1"]
        for bad in ("*", "", "t1' OR '1'='1"):
            with pytest.raises(Exception, match="bad company id"):
                w.db.admin("SELECT channels.careless($1)", bad)
    finally:
        w.db.admin("DROP FUNCTION channels.careless", script=True)


def test_a_consent_row_cannot_be_edited_deleted_or_revoked_twice(w):
    w.link(P1, A)
    for sql in ("DELETE FROM channels.consent", "UPDATE channels.consent SET text_version = 'v9', revoked_at = 1",
                "UPDATE channels.consent SET language = 'en'", "UPDATE channels.consent SET revoked_by = 'x'"):
        with pytest.raises(Exception, match="only added, or revoked once"):
            w.db.admin(sql)
    w.s.opt_ins.close("t1", "u1", "whatsapp", "withdrawn")
    with pytest.raises(Exception, match="only added, or revoked once"):
        w.db.admin("UPDATE channels.consent SET revoked_at = NULL")


def test_no_number_and_no_code_can_be_read_in_the_database_and_an_ended_link_keeps_none(w):
    oid, _ = w.coded(P1, A, code="135790")
    assert w.confirm(oid, code="135790") == "ok"
    w.coded(P2, A, code="246801")
    dump = lambda: "".join(repr(tuple(r)) for t in ("binding", "opt_in", "consent")  # noqa: E731
                           for r in w.db.admin(f"SELECT * FROM channels.{t}"))
    seen = dump()
    assert not any(x in seen for x in (A, A[1:], "135790", "246801"))
    w.s.opt_ins.stop("whatsapp", A)
    left = w.db.admin("SELECT address_sealed, address_hash FROM channels.binding UNION ALL "
                      "SELECT address_sealed, NULL FROM channels.opt_in")
    assert left and all(tuple(r) == (None, None) for r in left)


def test_a_sealed_number_moved_to_another_person_does_not_open(w):
    w.link(P1, A)
    w.link(P2, "+966500000002")
    w.db.admin("UPDATE channels.binding b SET address_sealed = (SELECT x.address_sealed FROM channels.binding x "
               "WHERE x.user_id = 'u1') WHERE b.user_id = 'u2'")
    with pytest.raises(ValueError):
        w.binding(P2)


def overlapping(w, first, args, second, login=None, then=None):
    """Runs the statement `first` in a transaction that stays open until the call `second` waits for it, runs `then` and
    commits. Answers what both calls said. Two calls that only start together would meet like this by luck."""
    import asyncio

    import asyncpg

    async def hold(started, go_on):
        conn = await asyncpg.connect(**(login or w.db.login()))
        async with conn.transaction():
            said.append(await conn.fetchval(first, *args))
            started.set()
            await asyncio.to_thread(go_on.wait, 60)
            if then:
                await conn.execute(then)
        await conn.close()

    said, also, started, go_on = [], [], threading.Event(), threading.Event()
    one = threading.Thread(target=lambda: asyncio.run(hold(started, go_on)))
    two = threading.Thread(target=lambda: also.append(second()))
    one.start()
    assert started.wait(60)
    two.start()
    blocked = "SELECT count(*) FROM pg_stat_activity WHERE datname = $1 AND wait_event_type = 'Lock'"
    end = time.monotonic() + 8
    while not w.db.admin(blocked, w.db.name)[0][0] and time.monotonic() < end:
        time.sleep(0.02)
    go_on.set()
    one.join(60)
    two.join(60)
    return said[0], also[0]


def while_confirming(w, second):
    """A confirm with the right code that is still running when `second` is called with its opt-in id."""
    oid, _ = w.coded(P1, A)
    code = AddressVault(XorBox(), channels_pg.KEY).code(oid, "123456")
    return overlapping(
        w, "SELECT channels.opt_in_confirm('t1', 'u1', $1, $2, 'c-slow', 'notifications', 1, '{sales}', $3, 5)",
        (oid, code, NOW), lambda: second(oid))


def test_a_withdrawal_waits_for_a_confirm_that_is_running_and_wins(w):
    said, _ = while_confirming(w, lambda oid: w.s.opt_ins.close("t1", "u1", "whatsapp", "withdrawn"))
    assert said == "ok" and w.binding() is None and w.consent().revoked_at == NOW


def test_a_stop_waits_for_a_confirm_that_is_running_and_wins(w):
    both = while_confirming(w, lambda oid: w.s.opt_ins.stop("whatsapp", A))
    assert both == ("ok", [("t1", "u1")]) and w.binding() is None and w.consent().revoked_at == NOW


def test_a_code_entered_twice_at_once_counts_once(w):
    assert while_confirming(w, lambda oid: w.confirm(oid, consent_id="c-second")) == ("ok", "gone")
    assert w.consent().consent_id == "c-slow"


def test_a_confirm_that_meets_a_withdrawal_or_a_stop_links_nothing(w):
    for first, args in (("SELECT channels.close_links('t1', 'u1', 'whatsapp', 'withdrawn', $1)", (NOW,)),
                        ("SELECT channels.number_stop('whatsapp', $2, $1)",
                         (NOW, AddressVault(XorBox(), channels_pg.KEY).lookup("whatsapp", A)))):
        w.clock[0] += 1
        oid, answer = w.coded(P1, A)
        assert answer == "ok" and overlapping(w, first, args, lambda: w.confirm(oid))[1] == "gone"
        assert w.binding() is None and w.consent() is None


def test_the_last_unit_goes_to_one_of_two_sends_that_overlap(w):
    w.db.admin("INSERT INTO channels.tenant_setting VALUES ('t1', true, true, 2)")
    assert w.s.spend.reserve("t1", "a", 1, "u1", 100) is True
    assert overlapping(w, "SELECT channels.budget_reserve('t1', 'b', 1, '2026-12', 'u2', 100)", (),
                       lambda: w.s.spend.reserve("t1", "c", 1, "u3", 100)) == ("ok", False)


def test_the_last_unit_of_a_share_goes_to_one_of_two_sends_that_overlap(w):
    w.db.admin("INSERT INTO channels.tenant_setting VALUES ('t1', true, true, 10)")
    assert w.s.spend.reserve("t1", "a", 1, "u1", 20) is True
    assert overlapping(w, "SELECT channels.budget_reserve('t1', 'b', 1, '2026-12', 'u1', 20)", (),
                       lambda: w.s.spend.reserve("t1", "c", 1, "u1", 20)) == ("ok", "person")


def test_the_last_try_of_a_day_goes_to_one_of_two_that_overlap(w):
    w.s.opt_ins.start(P1, "o-1", "whatsapp", "consent-v1", "en", keep=5)
    first = "SELECT channels.opt_in_code('t1', 'u1', 'o-1', '\\x01', 'h1', 'c1', $1, $2, 0, 1, 3)"
    assert overlapping(w, first, (NOW, NOW + 600),
                       lambda: w.coded(P1, A, oid="o-2", per_person=1)[1]) == ("ok", "person_limit")


def test_the_marks_of_claims_that_were_given_back_go_and_the_claims_stay(w):
    w.s.claims.claim("t1", "sent", "u", "push", "a")
    w.s.claims.release("t1", "old", "u", "push", "b")
    w.clock[0] += 3 * 86400
    w.s.claims.release("t1", "new", "u", "push", "c")
    w.s.opt_ins.sweep(opt_in_age=2 * 86400, link_kept=7 * 86400, link_age=90 * 86400)
    assert sorted(r[0] for r in w.db.admin("SELECT event_id FROM channels.claim")) == ["new", "sent"]


def test_a_code_and_a_stop_that_overlap_send_nothing_after_the_stop(w):
    w.s.opt_ins.start(P1, "o-late", "whatsapp", "consent-v1", "en", keep=5)
    seen = AddressVault(XorBox(), channels_pg.KEY).lookup("whatsapp", A)
    assert overlapping(w, "SELECT channels.number_stop('whatsapp', $1, $2)", (seen, NOW), lambda: w.s.opt_ins.set_code(
        P1, "o-late", "whatsapp", A, "123456", valid=600, offer_age=3600, per_person=5, per_number=3))[1] == "stopped"


def test_a_late_claim_that_meets_a_release_of_its_own_attempt_holds_nothing(w):
    assert overlapping(w, "SELECT channels.release_claim('t1', 'e', 'u', 'push', 'a', $1)", (NOW,),
                       lambda: w.s.claims.claim("t1", "e", "u", "push", "a"))[1] is False
    assert not w.s.claims.is_claimed("t1", "e", "u", "push")


def test_a_sweep_that_is_asked_again_by_the_same_call_names_the_same_links(w):
    """What `ChannelDatabase.call` does when the first answer is lost."""
    w.link(P1, A)
    ask = "SELECT * FROM channels.sweep($1::float8, $1 - 172800, $1 - 604800, $1 - 7776000)"
    got = [[tuple(r) for r in w.db.admin(ask, NOW + 91 * 86400.0 + i)] for i in (0, 0, 1)]
    assert got == [[("t1", "u1", "whatsapp")]] * 2 + [[]]


@pytest.mark.parametrize("now", ["NaN", "Infinity", "-Infinity", None])
def test_a_sweep_without_a_real_time_is_refused(w, now):
    with pytest.raises(Exception, match="under a day"):
        w.db.admin("SELECT channels.sweep($1::float8, 0, 0, 0)", None if now is None else float(now))


@pytest.mark.parametrize("missing", range(3))
def test_a_sweep_without_one_of_its_ages_is_refused(w, missing):
    with pytest.raises(Exception, match="under a day"):
        w.db.admin("SELECT channels.sweep($1::float8, $2::float8, $3::float8, $4::float8)", NOW,
                   *(None if i == missing else 0.0 for i in range(3)))


def test_the_number_of_a_stop_is_kept_as_its_hash_only(w):
    w.s.opt_ins.stop("whatsapp", A)
    (row,) = w.db.admin("SELECT * FROM channels.opt_out")
    assert tuple(row) == ("whatsapp", AddressVault(XorBox(), channels_pg.KEY).lookup("whatsapp", A), NOW)


def test_a_reservation_without_a_person_is_refused(w):
    w.db.admin("INSERT INTO channels.tenant_setting VALUES ('t1', true, true, 10)")
    with pytest.raises(StoreUnavailable):
        w.s.spend.reserve("t1", "a", 1, None, 20)


def test_a_send_that_waits_for_the_budget_counts_what_was_spent_meanwhile(w):
    """`budget_reserve` could also read first and wait only when it writes; it would then add to a full budget."""
    w.db.admin("INSERT INTO channels.tenant_setting VALUES ('t1', true, true, 2)")
    assert w.s.spend.reserve("t1", "a", 1, "u1", 100) is True
    assert overlapping(w, "SELECT units FROM channels.budget_use FOR UPDATE", (),
                       lambda: w.s.spend.reserve("t1", "b", 1, "u1", 100), w.db.admin_login(),
                       "UPDATE channels.budget_use SET units = 2") == (1, False)


def test_a_link_opened_twice_at_once_opens_once(w):
    w.s.inbox.put("t1", "u1", "e1", "run_failed", 1, "h1", 60)
    assert overlapping(w, "SELECT status FROM channels.link_open('t1', 'u1', 'h1', 'call-1', $1)", (NOW,),
                       lambda: w.s.inbox.open(P1, "h1")) == ("ok", ("used", None))


def test_a_link_that_is_asked_again_by_the_same_call_still_opens(w):
    """What `ChannelDatabase.call` does when the first answer is lost."""
    w.s.inbox.put("t1", "u1", "e1", "run_failed", 1, "h1", 60)
    ask = "SELECT status, (item).opened_at FROM channels.link_open('t1', 'u1', 'h1', $2, $1)"
    got = [tuple(w.db.admin(ask, NOW + i * 90, call)[0]) for i, call in enumerate(("one", "one", "two"))]
    assert got == [("ok", NOW), ("ok", NOW), ("used", None)]


def test_a_company_of_another_region_is_refused_before_anything_is_sent(w):
    asked = []
    db = w.db.connect(connect_args=lambda: asked.append(1) or w.db.login())
    for region_of in (lambda t: "r2", lambda t: None, lambda t: 1 / 0):
        s = postgres_stores(db, tenant_region=region_of, vault=None)
        for call in (lambda: s.settings.whatsapp_cleared("t1"), lambda: s.claims.claim("t1", "e", "u", "push", "a"),
                     lambda: s.inbox.items(P1, 5)):
            with pytest.raises(StoreUnavailable):
                call()
    assert asked == []


def test_another_regions_database_is_refused(w):
    with pytest.raises(StoreUnavailable):
        w.db.stores(lambda: NOW, region="r2", tenant_region=lambda t: "r2").claims.is_claimed("t1", "e", "u", "push")


@pytest.mark.parametrize("more, less", [
    ("GRANT SELECT ON channels.binding TO {u}", "REVOKE SELECT ON channels.binding FROM {u}"),
    ("GRANT SELECT (address_hash) ON channels.binding TO channels_runtime",
     "REVOKE SELECT (address_hash) ON channels.binding FROM channels_runtime"),
    ("GRANT DELETE ON channels.claim TO PUBLIC", "REVOKE DELETE ON channels.claim FROM PUBLIC"),
    ("GRANT channels_owner TO {u}", "REVOKE channels_owner FROM {u}"),
    ("ALTER ROLE {u} BYPASSRLS", "ALTER ROLE {u} NOBYPASSRLS"),
])
def test_a_login_that_may_do_more_is_refused(w, more, less):
    w.db.admin(more.format(u=w.db.user), script=True)
    try:
        with pytest.raises(StoreUnavailable):
            w.db.stores(lambda: NOW).claims.is_claimed("t1", "e", "u", "push")
    finally:
        w.db.admin(less.format(u=w.db.user), script=True)
    assert w.db.stores(lambda: NOW).claims.is_claimed("t1", "e", "u", "push") is False


def test_a_failure_says_nothing_of_the_values(w, caplog):
    with caplog.at_level(logging.WARNING, logger="seshna.channels"), pytest.raises(StoreUnavailable) as e:
        w.s.inbox.put("t1", "u1", "secret-event", None, 1, "secret-hash", 60)  # breaks a NOT NULL: the driver names the row
    said = caplog.text + repr(e.value) + repr(e.value.__cause__)
    assert "NotNullViolationError/23502" in said and "secret" not in said


def test_a_blocked_statement_ends_in_time_and_the_store_works_again(w):
    import asyncio

    import asyncpg

    s = w.db.stores(lambda: NOW, attempt_seconds=0.4)
    assert s.claims.claim("t1", "e", "u", "push", "a") is True

    async def hold(ready, done):
        conn = await asyncpg.connect(**w.db.admin_login())
        async with conn.transaction():
            await conn.execute("LOCK TABLE channels.claim IN ACCESS EXCLUSIVE MODE")
            ready.set()
            await asyncio.to_thread(done.wait, 60)
        await conn.close()

    ready, done = threading.Event(), threading.Event()
    t = threading.Thread(target=lambda: asyncio.run(hold(ready, done)))
    t.start()
    assert ready.wait(60)
    begin = time.monotonic()
    with pytest.raises(StoreUnavailable):
        s.claims.is_claimed("t1", "e", "u", "push")
    took = time.monotonic() - begin
    done.set()
    t.join(60)
    assert took < 5
    assert w.s.claims.is_claimed("t1", "e", "u", "push") is True


def test_lost_connections_are_replaced_within_the_call(w):
    assert w.s.claims.is_claimed("t1", "e", "u", "push") is False
    w.db.admin("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = $1 AND application_name = 'channels'",
               w.db.name)
    assert w.s.claims.claim("t1", "e", "u", "push", "a") is True


# --- without a server -------------------------------------------------------------------------------------------------
GOOD = {"host": "db.example.test", "port": 5432, "user": "u", "password": "p", "database": "d"}


def test_a_remote_server_needs_a_verified_name(monkeypatch):
    asyncpg = pytest.importorskip("asyncpg")
    tried = []

    async def connect(**kw):
        tried.append(kw["ssl"])
        raise OSError

    monkeypatch.setattr(asyncpg, "connect", connect)
    unchecked = ssl.create_default_context()
    unchecked.check_hostname = False
    good = ssl.create_default_context()
    for tls in (False, True, "require", unchecked, good):
        db = ChannelDatabase(region="r1", connect_args=lambda: {**GOOD, "ssl": tls})
        with pytest.raises(StoreUnavailable):
            db.call("x", "SELECT 1")
        db.close()
    assert tried == [good, good]  # one call, tried twice


LOCAL = {**GOOD, "host": "127.0.0.1"}  # needs no TLS, so that nothing else refuses it


@pytest.mark.parametrize("args", [{**LOCAL, "password": ""}, {**LOCAL, "dsn": "postgres://x"},
                                  {k: v for k, v in LOCAL.items() if k != "host"}])
def test_settings_that_are_not_complete_never_reach_the_driver(monkeypatch, args):
    asyncpg = pytest.importorskip("asyncpg")
    monkeypatch.setattr(asyncpg, "connect", lambda **kw: pytest.fail("connected"))
    db = ChannelDatabase(region="r1", connect_args=lambda: args)
    with pytest.raises(StoreUnavailable):
        db.call("x", "SELECT 1")
    db.close()
    with pytest.raises(StoreUnavailable):
        db.call("x", "SELECT 1")
