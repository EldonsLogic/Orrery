"""WEB-062: the start of the online demo goes a judge's whole way once, so that no judge is the first to need a part of it."""
import json
import subprocess
import sys

import pytest

from services.studio import load_check, online, rehearsal
from studio_testlib import REPO
from test_online import static  # noqa: F401  (a fixture)
from test_online_limits import events, host  # noqa: F401  (a fixture)

LATE = """
import json, pathlib, sys
sys.path[:0] = [sys.argv[1], sys.argv[1] + "/services/studio/tests"]
import test_online as T
from services.studio import online, rehearsal
from tokens import brand_tools
static = pathlib.Path(sys.argv[2])
rehearsed = sys.argv[3] == "yes" and rehearsal.rehearse(static)
before = set(sys.modules), brand_tools._loaded is not None
judge = rehearsal._Here(online.App(origin=rehearsal.ORIGIN, passcode=rehearsal.PASSCODE, secret=rehearsal.SECRET, end_day=T.END, store=T.Store(":memory:"),
                                   static=static, send=rehearsal._said))
for step in (judge.to_plan, judge.approve, judge.company):
    step()
print(json.dumps({"rehearsed": rehearsed, "late": sorted(set(sys.modules) - before[0]), "tools": before[1]}))
"""


def first_judge(static, rehearsed):  # noqa: F811
    ran = subprocess.run([sys.executable, "-B", "-c", LATE, str(REPO), str(static), rehearsed], capture_output=True, text=True, timeout=120)
    assert ran.returncode == 0, ran.stderr[-2000:]
    return json.loads(ran.stdout)


def test_after_the_rehearsal_a_judge_is_the_first_to_need_nothing(static):  # noqa: F811
    cold = first_judge(static, "no")
    assert "mfa_helpers" in cold["late"] and not cold["tools"]  # so the check below can fail
    warm = first_judge(static, "yes")
    assert warm["rehearsed"]["ok"] is True and warm["late"] == [] and warm["tools"]


def test_the_start_says_what_came_of_it_and_a_judge_finds_nothing_of_it(host, capsys):  # noqa: F811
    app = online.create_app()
    said = events(capsys)
    assert [x["event"] for x in said] == ["rehearsed", "started"] and said[0]["ok"] is True and said[1]["spaces"] == 0
    assert app.store.spent() == 0 and host.asked == [online.DemoAI.model_id]  # the real AI was asked about the key, and nothing else
    online.log("after")
    assert events(capsys)[0]["event"] == "after"


@pytest.mark.parametrize("wrong,named", [(load_check.Stopped("approve the plan: 409 words"), "approve the plan"), (KeyError("words"), "KeyError")])
def test_a_judge_who_is_stopped_is_named_in_the_log_and_the_demo_opens_all_the_same(host, capsys, monkeypatch, wrong, named):  # noqa: F811
    def stop(self):
        raise wrong
    monkeypatch.setattr(rehearsal._Here, "approve", stop)
    assert online.create_app()
    said = events(capsys)
    assert said[0]["event"] == "rehearsed" and said[0]["ok"] is False and said[0]["stopped"] == named and "words" not in json.dumps(said)
    assert said[1]["event"] == "started"


def test_nobody_can_come_in_with_what_the_rehearsal_uses(host):  # noqa: F811
    app = online.create_app()
    with pytest.raises(load_check.Stopped, match="sign in"):
        rehearsal._Here(app).to_plan()
