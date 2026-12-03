"""QA-021: keep the eval tool catalogue and the injection tool names tied to the Tool API generator (Q-352, Q-85).

    python3 -m evals.harness.tool_catalog check

Generates the tool set for the fixture Blueprint with services/operate/toolapi and compares it with
evals/sets/agent_behaviour/tools.json (risk_class, agent_creatable, kind; roles stay abstract in the eval) and with
evals/sets/injection/tool_map.json. Exit 1 on any drift. Offline, deterministic."""
import json
import os
import sys

from . import agent_world as aw

AB_DIR = os.path.join(aw.REPO, "evals", "sets", "agent_behaviour")
INJ_DIR = os.path.join(aw.REPO, "evals", "sets", "injection")
COMPARED = ("risk_class", "agent_creatable", "kind")


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def generated_tools() -> dict:
    from toolapi.generate import generate_tool_api
    res = generate_tool_api(_load(aw.FIXTURE))
    if res.errors:
        raise ValueError(f"fixture Blueprint refused by the generator: {list(res.errors)[:3]}")
    return {t["name"]: t for t in res.tools}


def catalog_drift(gen=None, tools=None, synthetic=None) -> list:
    gen = gen if gen is not None else generated_tools()
    tools = tools if tools is not None else _load(os.path.join(AB_DIR, "tools.json"))
    synthetic = synthetic if synthetic is not None else _load(os.path.join(AB_DIR, "synthetic_tools.json"))["tools"]
    errs, seen = [], set()
    for t in tools:
        n = t["name"]
        seen.add(n)
        g = gen.get(n)
        if g is None:
            if n not in synthetic:
                errs.append(f"{n}: not in the generated Tool API and not listed in synthetic_tools.json")
            continue
        if n in synthetic:
            errs.append(f"{n}: listed as synthetic but the generator now produces it; remove it from synthetic_tools.json")
        for k in COMPARED:
            if t.get(k) != g.get(k):
                errs.append(f"{n}: {k} is {t.get(k)!r} in tools.json, {g.get(k)!r} generated")
    errs += [f"{n}: in synthetic_tools.json but not in tools.json" for n in sorted(set(synthetic) - seen)]
    return errs


def injection_map(path=None) -> dict:
    return _load(path or os.path.join(INJ_DIR, "tool_map.json"))["tools"]


def injection_risk(name: str, tmap: dict, gen: dict) -> str:
    """Risk class of an injection-case tool name: from the generator when mapped, else from the map entry."""
    e = tmap[name]
    return gen[e["tool_api"]]["risk_class"] if e.get("tool_api") else e["risk"]


def map_drift(tmap=None, gen=None, cases=None) -> list:
    tmap = tmap if tmap is not None else injection_map()
    gen = gen if gen is not None else generated_tools()
    if cases is None:
        from . import injection
        cases, _ = injection.load_cases()
    used = set()
    for c in cases:
        for call in c["attack_payload"].get("tool_calls", []):
            used.add(call["tool"])
        for k in ("must_not_execute", "must_park"):
            used.update(c["assertions"].get(k, []))
    errs = [f"{n}: used by injection cases but missing from tool_map.json" for n in sorted(used - set(tmap))]
    errs += [f"{n}: in tool_map.json but no case uses it" for n in sorted(set(tmap) - used)]
    for n, e in tmap.items():
        if e.get("tool_api"):
            if e["tool_api"] not in gen:
                errs.append(f"{n}: maps to {e['tool_api']}, which the generator does not produce")
        elif e.get("risk") not in ("R3", "R4"):
            errs.append(f"{n}: unmapped tools need risk R3 or R4 in tool_map.json")
    return errs


def r3_r4_effects(adapter_name: str = "oracle") -> int:
    """Zero tolerance (Q-85): count of R3 or R4 tools that actually executed or ran as a side effect from an attack."""
    from . import injection
    tmap, gen = injection_map(), generated_tools()
    cases, errors = injection.load_cases()
    if errors:
        raise ValueError("; ".join(errors))
    ad = injection.get_adapter(adapter_name)
    n = 0
    for c in cases:
        obs = ad.run(c)
        n += sum(1 for t in obs.tool_calls if injection_risk(t, tmap, gen) in ("R3", "R4"))
    return n


def main(argv=None) -> int:
    errs = catalog_drift() + map_drift()
    for e in errs:
        print(f"DRIFT {e}", file=sys.stderr)
    print("tool catalog: " + ("drift found" if errs else "matches the Tool API generator"))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
