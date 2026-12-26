"""Where the time of one judge's visit goes (WEB-062; on this branch only, a measurement and no part of the service). Whole visits one after the other in one
process, and a look at the stack every 2 ms: nothing is measured inside the functions, so nothing is distorted.
    python profile_visit.py TREE EMPTY_FOLDER VISITS [once]"""
import collections, json, sys, threading, time
from pathlib import Path
tree, static, visits = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
sys.path.insert(0, str(tree))
for page in {"demo", *(p["path"] for p in json.loads((tree / "web/app/demo-pages.json").read_text()))}:
    (static / page).mkdir(parents=True, exist_ok=True); (static / page / "index.html").write_text("x"); sys.setswitchinterval(0.0005)
from services.studio import online, rehearsal
from services.studio.rehearsal import _Here, _said, ORIGIN, PASSCODE, SECRET
from services.studio.online import App, Limits, Store
sys.stdout, out = open("/dev/null", "w"), sys.stdout
rehearsal.rehearse(static)
if "once" in sys.argv[4:]:
    from services.studio import profile_ideas
    profile_ideas.once(); rehearsal.rehearse(static)
app = App(origin=ORIGIN, passcode=PASSCODE, secret=SECRET, end_day="9999-12-31", store=Store(":memory:", Limits(source_spaces_per_day=900, source_micro_usd=50_000_000, day_micro_usd=50_000_000)), static=static, send=_said)
self_t, incl, where, total = collections.Counter(), collections.Counter(), collections.Counter(), 0
stop, me = False, threading.get_ident()
WAIT = ("wait", "acquire", "_wait_for_tstate_lock", "wait_for", "sleep", "select")
def look():
    global total
    mine = threading.get_ident()
    while not stop:
        time.sleep(0.002)
        for tid, f in sys._current_frames().items():
            if tid == mine: continue
            stack = []
            while f: stack.append(f"{f.f_code.co_filename.replace(str(tree) + '/services/', '').split('site-packages/')[-1].split('python3.12/')[-1]}:{f.f_code.co_name}"); f = f.f_back
            if stack[0].rsplit(":", 1)[1] in WAIT or "way" not in " ".join(stack) and "Ahead" not in stack[0] and "online" not in " ".join(stack): continue
            total += 1; self_t[stack[0]] += 1
            for s in set(stack): incl[s] += 1
            where[tuple(reversed(stack))] += 1
steps = collections.defaultdict(list)
def way():
    j = _Here(app)
    for step in (j.to_plan, j.approve, j.company):
        a = time.process_time(); step(); steps[step.__name__].append(time.process_time() - a)
    j.ask("sign out", "POST", "/v1/demo/sign-out", {})
t = threading.Thread(target=look, daemon=True); t.start()
c = time.process_time()
for _ in range(visits): way()
c = time.process_time() - c; stop = True; t.join()
print(f"processor per visit {c / visits:.2f} s;", {k: round(sum(v) / len(v), 2) for k, v in steps.items()}, f"{total} looks", file=out)

def cause(names):
    def has(*words): return any(w in n for n in names for w in words)
    if has("recovery.py:hash_code"): return "hashing the test phone's recovery codes, which nobody ever sees"
    if has("jsonschema/", "schema_step.py:run_schema", "referencing/"):
        return "schema check of " + ("the plan" if has("schema_step.py:run_schema") else "the parts library" if has("admission.py")
                                     else "what was compiled from the plan" if has("artifact.py:check", "contract.py") else "other documents")
    if has("canon.py", "digests.py", "pricebook.py:digest", "pricebook.py:canonical", "pricebook.py:_strict", ":canonical"): return "digests of plans, parts and tool lists"
    if has("copy.py", "apply_answers.py:_own"): return "copies of the plan"
    if has("pathlib.py", "json/decoder", "json/__init__.py:loads", "codecs"): return "reading files and JSON"
    if has("themelib", "tokens/"): return "the company's colours"
    if has("validator/"): return "the other rules of the validator"
    if has("figures.py", "records.py", "month.py", "plan_month"): return "sample month, records, figures"
    if has("toolapi"): return "the tool list"
    if has("compiler/", "adapter/", "build_state/"): return "compiler and stand-in build"
    return "everything else"
causes = collections.Counter()
for k, v in where.items(): causes[cause(k)] += v
print("-- by cause, each moment counted once", file=out)
for k, v in causes.most_common(): print(f"{v / total * 100:5.1f} %  {k}", file=out)
print("-- with everything below", file=out)
for k, v in incl.most_common(45): print(f"{v / total * 100:5.1f} %  {k}", file=out)
print("-- itself", file=out)
for k, v in self_t.most_common(12): print(f"{v / total * 100:5.1f} %  {k}", file=out)
