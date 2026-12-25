"""What would be saved when work that is the same for every company were done once at the start (WEB-062; on this branch only, a measurement and no part of
the service). Whole visits, each of another company, with and without each change by turns; processor time only.
    python profile_once.py TREE EMPTY_FOLDER ROUNDS"""
import collections, copy, functools, gc, json, os, random, statistics, sys, time
from pathlib import Path
tree, static, rounds = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
sys.path.insert(0, str(tree))
for page in {"demo", *(p["path"] for p in json.loads((tree / "web/app/demo-pages.json").read_text()))}:
    (static / page).mkdir(parents=True, exist_ok=True); (static / page / "index.html").write_text("x")
out = sys.stdout; sys.stdout = open(os.devnull, "w")
import jsonschema
from services.studio import online, rehearsal, stand_in_ai, demo_identity
from services.studio.demo_ai import ProviderResponse
from services.studio.rehearsal import _Here, ORIGIN, PASSCODE, SECRET
from services.studio.online import App, Limits, Store
from services.studio.practice import build
from services.studio.load_check import STORY
company = {"n": 0}
FACTS = dict(stand_in_ai.FACTS)
def said(route, request, _ctx):
    user = json.loads(request.payload["user"])
    if "message" not in user: return ProviderResponse(output=json.dumps({"id": "none"}), model_id=route.model_id, input_tokens=1, output_tokens=1)
    facts = [{"question": q, "value": v if q != "q_company_name" else name(), "value_ar": "", "quote": name() if q == "q_company_name" else w}
             for q, (v, *b) in FACTS.items() for w in b if (w if q != "q_company_name" else name()) in user["message"]]
    seen = {f["question"]: f for f in facts}
    return ProviderResponse(output=json.dumps({"facts": list(seen.values()), "other_requests": []}), model_id=route.model_id, input_tokens=1, output_tokens=1)
def name(): return f"Company {company['n']:04d} Trading"
rehearsal.rehearse(static)
app = App(origin=ORIGIN, passcode=PASSCODE, secret=SECRET, end_day="9999-12-31", store=Store(":memory:", Limits(source_spaces_per_day=900, source_micro_usd=50_000_000, day_micro_usd=50_000_000)), static=static, send=said)
app.pace._take = lambda *_: True  # all visits come from one address here, faster than any room


from services.studio import profile_ideas as ideas
PARTS = {"a plan's digest once": ideas.digests, "a plan's tool list once": ideas.tools, "accepted parts of a document not checked again": ideas.schemas,
         "parts library read, checked and joined once": ideas.parts, "no recovery codes for the test phone": ideas.phone, "copies in one go": ideas.copies, "the colours of a theme once": ideas.colours, "all five (once)": ideas.once, "all five, a decision takes nothing from earlier": ideas.whole, "the same with copies and colours": lambda: (ideas.light(), ideas.whole()), "all five with copies and colours": lambda: (ideas.light(), ideas.once())}
# Every place that a change touches, so that it can be taken back: the switches of profile_ideas.py only turn on.
def places(): return {(m.__name__, n): v for m in list(sys.modules.values()) if getattr(m, "__name__", "").split(".")[0] in ours for n, v in list(m.__dict__.items()) if callable(v) or n == "json"}
ours = {n.split(".")[0] for n, m in sys.modules.items() if str(getattr(m, "__file__", "") or "").startswith(str(tree))} | {"copy"}
from identity.mfa import service as mfa
real_new, start = mfa.MfaService._new_recovery, places()
def back():
    mfa.MfaService._new_recovery = real_new
    for (m, n), v in start.items():
        if sys.modules[m].__dict__.get(n) is not v: setattr(sys.modules[m], n, v)
states = {}
for n, change in PARTS.items():  # each with a memory of its own, kept over the rounds as in a service that goes on running
    change(); states[n] = ({k: v for k, v in places().items() if start.get(k) is not v}, mfa.MfaService._new_recovery); back()
CHANGES = {n: (n,) for n in PARTS}
def on(n):
    for (m, k), v in states[n][0].items(): setattr(sys.modules[m], k, v)
    mfa.MfaService._new_recovery = states[n][1]
def visit():
    company["n"] += 1; got = {}
    j = _Here(app)
    rehearsal_story = STORY.replace("Al Noor Trading", name()); import services.studio.load_check as lc; lc.STORY = rehearsal_story
    c0 = time.process_time()
    for step in (j.to_plan, j.approve, j.company):
        c = time.process_time(); step(); got[step.__name__] = time.process_time() - c
    got["visit"] = time.process_time() - c0
    j.ask("sign out", "POST", "/v1/demo/sign-out", {}); return got
res = collections.defaultdict(list); names = ["as it is", *CHANGES]
for x in CHANGES: on(x); visit(); visit(); back()  # warm
for r in range(rounds):
    for n in random.Random(r).sample(names, len(names)):
        gc.collect(); (n in CHANGES and on(n))
        res[n].append(visit()); back()
def seen(fs):  # the whole answer of the same company, to see that nothing changed
    company["n"] = 9000; [on(f) for f in fs]; j = _Here(app); lc = __import__("services.studio.load_check", fromlist=["x"]); lc.STORY = STORY.replace("Al Noor Trading", name())
    for step in (j.to_plan, j.approve, j.company): step()
    got = [json.loads(j.ask("x", "GET", f"/v1/demo/{p}")) for p in ("practice", "records", "figures")]; back()
    return json.dumps(got, sort_keys=True)
def differs(a, b, at=""):
    if type(a) is not type(b): return [at]
    if isinstance(a, dict): return [x for k in {*a, *b} for x in differs(a.get(k), b.get(k), f"{at}/{k}")]
    if isinstance(a, list): return [x for n, (p, q) in enumerate(zip(a, b)) for x in differs(p, q, f"{at}/{n}")] if len(a) == len(b) else [at + " length"]
    return [] if a == b else [at]
one, two, new = seen(()), seen(()), seen(CHANGES["all five (once)"])
print("the same company twice as it is, places that differ:", differs(json.loads(one), json.loads(two))[:5], "; with all five:", differs(json.loads(one), json.loads(new))[:5], file=out)
base = statistics.median(v["visit"] for v in res["as it is"])
for n in names:
    m = {k: statistics.median(v[k] for v in res[n]) for k in res[n][0]}
    print(f"{n:52} visit {m['visit']:.3f} s ({(m['visit'] / base - 1) * 100:+.0f} %)   to plan {m['to_plan']:.3f}  approve {m['approve']:.3f}  company and its pages {m['company']:.3f}", file=out)
