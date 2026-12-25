"""What a scheduler's store holds, for the tests: read with plain SQL, on the store's own connection or file."""


def before_the_last_look(s, act):
    """`act()` once, when every run of the tick is over and before the first of their drafts is looked at again."""
    look = s._last_look

    def first(*args):
        s._last_look = look
        act()
        return look(*args)
    s._last_look = first


def rows(s, sql, *args):
    with s._store.tx(write=False) as db:
        return db.c.execute(sql, args).fetchall()


def ledger(s, key):
    """[(time, micro-USD)] of one (tenant, owner), oldest entry first."""
    return rows(s, "SELECT at, cost FROM spend WHERE tenant_id=? AND owner_id=? ORDER BY rowid", *key)


def fails(s):
    """Schedule id -> failed runs in a row, for those that have any."""
    return dict(rows(s, "SELECT id, fails FROM schedule WHERE fails>0"))


def in_flight(s):
    return {sid for sid, in rows(s, "SELECT schedule_id FROM open_run")}


def schedules(s):
    with s._store.tx(write=False) as db:
        return {k.sch.id: k.sch for t, i in db.c.execute("SELECT tenant_id, id FROM schedule").fetchall() for k in [db.get(t, i)]}
