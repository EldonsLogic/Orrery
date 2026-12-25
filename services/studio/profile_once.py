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
app = App(origin=ORIGIN, passcode=PASSCODE, secret=SECRET, end_day="9999-12-31", store=Store(":memory:", Limits()), static=static, send=said)

Real = jsonschema.Draft202012Validator
def inline(node, root, inside=()):
    if isinstance(node, list): return [inline(x, root, inside) for x in node]
    if not isinstance(node, dict): return node
    ref = node.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/") and ref not in inside:
        there = root
        for part in ref[2:].split("/"): there = there[part.replace("~1", "/").replace("~0", "~")]
        rest = {k: v for k, v in node.items() if k != "$ref"}
        made = inline(there, root, (*inside, ref))
        return made if not rest else {**inline(rest, root, inside), "allOf": [made, *inline(rest.get("allOf", []), root, inside)]}
    return {k: (v if k in ("enum", "const", "default", "examples") else inline(v, root, inside)) for k, v in node.items() if k != "$defs" or inside == ()}
cache, keep = {}, []
def ready(schema, *a, **k):
    key = (id(schema), id(k.get("format_checker")))
    if key not in cache: keep.append((schema, k)); cache[key] = Real(inline(schema, schema), *a, **k)
    return cache[key]
users = [m for n, m in list(sys.modules.items()) if getattr(m, "Draft202012Validator", None) is Real and not n.startswith("jsonschema")]
import compiler.artifact as c_art, compiler.mapping as c_map, registry.admission as r_adm
own = [(m, m._validator) for m in (c_art, c_map, r_adm)]
def refs(on):
    for m in users: m.Draft202012Validator = ready if on else Real
    for m, real in own: m._validator = (lambda *a, real=real: ready(real(*a).schema, **({"format_checker": real(*a).format_checker} if real(*a).format_checker else {}))) if on else real
from types import SimpleNamespace
lib, Reg, PARTS = build.library, build.Registry, build.library()
READY, PARTS_TEXT, real_dumps = Reg.from_manifests(PARTS), json.dumps(PARTS, sort_keys=True), json.dumps
def parts(on):
    build.library = (lambda: PARTS) if on else lib
    build.Registry = SimpleNamespace(from_manifests=lambda m: READY) if on else Reg
    json.dumps = (lambda o, *a, **k: PARTS_TEXT if o is PARTS else real_dumps(o, *a, **k)) if on else real_dumps
def files(on):
    """every file of the code that a visit reads, read once: text kept by path"""
    Path.read_text = kept_text if on else real_text
    Path.read_bytes = kept_bytes if on else real_bytes
real_text, real_bytes, texts, seen_files = Path.read_text, Path.read_bytes, {}, collections.Counter()
def kept_text(self, *a, **k):
    if str(self) not in texts: texts[str(self)] = real_text(self, *a, **k)
    return texts[str(self)]
def kept_bytes(self): return real_bytes(self)
real_loads, parsed = json.loads, {}
def loads(s, *a, **k):  # a file's text that was read once is also parsed once; each caller gets a copy of its own
    if isinstance(s, str) and len(s) > 300 and id(s) in ids:
        if id(s) not in parsed: parsed[id(s)] = __import__("marshal").dumps(real_loads(s, *a, **k))
        return __import__("marshal").loads(parsed[id(s)])
    return real_loads(s, *a, **k)
ids = {}
def files2(on):
    files(on)
    if on: ids.update({id(t): 1 for t in texts.values()})
    json.loads = loads if on else real_loads
from identity.mfa import service as mfa
real_new = mfa.MfaService._new_recovery
def codes(on): mfa.MfaService._new_recovery = (lambda self, realm, sid: ()) if on else real_new
CHANGES = {"contract references resolved once": (refs,), "other files read and parsed once": (files2,), "parts library read, checked and joined once": (parts,),
           "test phone without the discarded recovery codes": (codes,), "all four": (refs, files2, parts, codes)}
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
for x in CHANGES.values(): [f(True) for f in x]; visit(); [f(False) for f in x]  # warm
for r in range(rounds):
    for n in random.Random(r).sample(names, len(names)):
        fs = CHANGES.get(n, ()); [f(True) for f in fs]; gc.collect()
        res[n].append(visit()); [f(False) for f in fs]
def seen(fs):  # the whole answer of the same company, to see that nothing changed
    company["n"] = 9000; [f(True) for f in fs]; j = _Here(app); lc = __import__("services.studio.load_check", fromlist=["x"]); lc.STORY = STORY.replace("Al Noor Trading", name())
    for step in (j.to_plan, j.approve, j.company): step()
    got = [json.loads(j.ask("x", "GET", f"/v1/demo/{p}")) for p in ("practice", "records", "figures")]; [f(False) for f in fs]
    return real_dumps(got, sort_keys=True)
def differs(a, b, at=""):
    if type(a) is not type(b): return [at]
    if isinstance(a, dict): return [x for k in {*a, *b} for x in differs(a.get(k), b.get(k), f"{at}/{k}")]
    if isinstance(a, list): return [x for n, (p, q) in enumerate(zip(a, b)) for x in differs(p, q, f"{at}/{n}")] if len(a) == len(b) else [at + " length"]
    return [] if a == b else [at]
one, two, new = seen(()), seen(()), seen(CHANGES["all four"])
print("the same company twice as it is, places that differ:", differs(real_loads(one), real_loads(two))[:5], "; with all four:", differs(real_loads(one), real_loads(new))[:5], file=out)
base = statistics.median(v["visit"] for v in res["as it is"])
for n in names:
    m = {k: statistics.median(v[k] for v in res[n]) for k in res[n][0]}
    print(f"{n:52} visit {m['visit']:.3f} s ({(m['visit'] / base - 1) * 100:+.0f} %)   to plan {m['to_plan']:.3f}  approve {m['approve']:.3f}  company and its pages {m['company']:.3f}", file=out)
