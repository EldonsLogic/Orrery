"""OPR-016 (ADR-0130, condition on the scheduler slice): the caps of a day are checked and reserved in one step."""
import copy
import json
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from agentdefs import AgentRefused, load_definition
from agentdefs.usage import UsageStore

CAPS, WAIT = load_definition()["caps"], 10
ME = ("t_a", "ag_1", "2026-12-17")


@pytest.fixture
def path(tmp_path):
    return str(tmp_path / "usage.db")


def refused(code, fn, *a):
    with pytest.raises(AgentRefused) as e:
        fn(*a)
    assert e.value.code == code


def test_a_run_holds_its_whole_cap_until_it_is_settled(path):
    s = UsageStore(path)
    before, room = s.reserve(*ME, "r1", CAPS)
    assert before == dict.fromkeys(("runs", "tool_calls", "rows_read", "drafts", "model_cost_micro_usd"), 0)
    assert room == {"tool_calls": 60, "rows_read": 200, "drafts": 20}
    assert s.today(*ME) == {"runs": 1, "tool_calls": 60, "rows_read": 200, "drafts": 20, "model_cost_micro_usd": 0}
    s.settle("t_a", "ag_1", "r1", {"tool_calls": 5, "rows_read": 9, "drafts": 4})
    assert s.today(*ME) == {"runs": 1, "tool_calls": 5, "rows_read": 9, "drafts": 4, "model_cost_micro_usd": 0}


def test_only_a_settled_run_gives_its_drafts_back_and_keeps_what_it_read(path):
    s = UsageStore(path)
    s.reserve(*ME, "r1", CAPS)
    s.no_drafts("t_a", "ag_1", "r1")
    assert s.today(*ME)["drafts"] == 20, "still running: it keeps its share"
    s.settle("t_a", "ag_1", "r1", {"tool_calls": 5, "rows_read": 9, "drafts": 4})
    for other in (("t_b", "ag_1", "r1"), ("t_a", "ag_2", "r1"), ("t_a", "ag_1", "r2")):
        s.no_drafts(*other)
    assert s.today(*ME)["drafts"] == 4
    s.no_drafts("t_a", "ag_1", "r1")
    assert s.today(*ME) == {"runs": 1, "tool_calls": 5, "rows_read": 9, "drafts": 0, "model_cost_micro_usd": 0}


def test_a_run_gets_no_more_than_the_day_has_left(path):
    s = UsageStore(path)
    s.reserve(*ME, "r1", CAPS)
    caps = copy.deepcopy(CAPS)
    caps["per_day"].update(tool_calls=70, rows_read=390, drafts=21)
    before, room = s.reserve(*ME, "r2", caps)
    assert room == {"tool_calls": 10, "rows_read": 190, "drafts": 1} and before["runs"] == 1


@pytest.mark.parametrize("cap", ["runs", "tool_calls", "rows_read", "drafts"])
def test_at_the_cap_of_the_day_no_run_starts(path, cap):
    s, caps = UsageStore(path), copy.deepcopy(CAPS)
    s.reserve(*ME, "r1", CAPS)
    caps["per_day"][cap] = s.today(*ME)[cap]
    refused("daily_cap_reached", s.reserve, *ME, "r2", caps)
    assert s.today(*ME)["runs"] == 1
    assert s.reserve("t_a", "ag_1", "2026-12-18", "r2", caps) and s.reserve("t_b", "ag_1", "2026-12-17", "r2", caps)


def test_runs_that_start_at_once_get_no_more_than_the_cap_together(path):
    UsageStore(path)
    start, got = threading.Barrier(8, timeout=WAIT), []

    def run(i):
        s = UsageStore(path)                                               # as another process would
        start.wait()
        try:
            got.append(s.reserve(*ME, f"r{i}", CAPS)[1])
        except AgentRefused as exc:
            got.append(exc.code)
    threads = [threading.Thread(target=run, args=(i,)) for i in range(8)]
    [t.start() for t in threads]
    [t.join(WAIT) for t in threads]
    rooms = [g for g in got if isinstance(g, dict)]
    assert len(got) == 8 and len(rooms) == 2 and got.count("daily_cap_reached") == 6
    assert sum(r["tool_calls"] for r in rooms) == 120 and sum(r["drafts"] for r in rooms) == 40


def test_processes_that_start_runs_at_once_get_no_more_than_the_cap_together(path):
    UsageStore(path)
    code = ("import json, sys; sys.path.insert(0, sys.argv[1]); from agentdefs.usage import UsageStore\n"
            "from agentdefs.definition import AgentRefused\n"
            "s, me, caps = UsageStore(sys.argv[2]), sys.argv[4:7], json.loads(sys.argv[7])\n"
            "print('ready', flush=True); sys.stdin.readline()\n"
            "for i in range(4):\n"
            "    try: s.reserve(*me, sys.argv[3] + str(i), caps); print('got')\n"
            "    except AgentRefused as exc: print(exc.code)\n")
    root = str(Path(__file__).resolve().parents[2])
    ps = [subprocess.Popen([sys.executable, "-c", code, root, str(path), f"p{i}-", *ME, json.dumps(CAPS)],
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) for i in range(3)]
    try:
        assert [p.stdout.readline() for p in ps] == ["ready\n"] * 3
        [(p.stdin.write("go\n"), p.stdin.flush()) for p in ps]
        said = [word for p in ps for word in p.communicate(timeout=60)[0].split()]
    finally:
        [p.kill() for p in ps]
    assert sorted(said) == ["daily_cap_reached"] * 10 + ["got"] * 2


def test_one_run_is_claimed_once_also_after_it_was_settled(path):
    s = UsageStore(path)
    s.reserve(*ME, "r1", CAPS)
    refused("run_claimed", UsageStore(path).reserve, *ME, "r1", CAPS)
    s.settle("t_a", "ag_1", "r1", dict.fromkeys(("tool_calls", "rows_read", "drafts"), 0))
    refused("run_claimed", s.reserve, *ME, "r1", CAPS)


@pytest.mark.parametrize("used", [{"tool_calls": 61, "rows_read": 0, "drafts": 0}, {"tool_calls": -1, "rows_read": 0, "drafts": 0},
                                  {"tool_calls": True, "rows_read": 0, "drafts": 0}, {"tool_calls": 1}, None], ids=str)
def test_a_settlement_that_makes_no_sense_keeps_the_whole_reservation(path, used):
    s = UsageStore(path)
    s.reserve(*ME, "r1", CAPS)
    refused("usage_unrecordable", s.settle, "t_a", "ag_1", "r1", used)
    assert s.today(*ME)["tool_calls"] == 60


def test_a_run_is_settled_once(path):
    s = UsageStore(path)
    s.reserve(*ME, "r1", CAPS)
    s.settle("t_a", "ag_1", "r1", {"tool_calls": 5, "rows_read": 9, "drafts": 4})
    refused("usage_unrecordable", s.settle, "t_a", "ag_1", "r1", {"tool_calls": 0, "rows_read": 0, "drafts": 0})
    refused("usage_unrecordable", s.settle, "t_b", "ag_1", "r1", {"tool_calls": 0, "rows_read": 0, "drafts": 0})
    assert s.today(*ME)["tool_calls"] == 5


def test_a_store_that_cannot_be_used_refuses(path):
    s = UsageStore(path)
    con = sqlite3.connect(path)
    con.execute("DROP TABLE usage")
    con.commit()
    con.close()
    refused("usage_unreadable", s.reserve, *ME, "r1", CAPS)
    refused("usage_unreadable", s.today, *ME)
    refused("usage_unrecordable", s.settle, "t_a", "ag_1", "r1", {"tool_calls": 0, "rows_read": 0, "drafts": 0})
