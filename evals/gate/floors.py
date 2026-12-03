"""QA-021 (Q-463): detect a loosened eval floor or a new known gap between two committed versions of the gate files.

Pure functions over parsed JSON. A loosening is: a metric floor lowered or a ceiling raised (or its block dropped), a
lower min_cases, a higher max_regression, a known gap added, a suite dropped, a higher skip ceiling, a baseline case
that was pass and is now fail, xfail or gone, a baseline metric that moved the wrong way against its threshold, or
more skip or xfail markers. scripts/check_eval_floors.py turns the list into a CI failure unless the baseline history
gained an entry that carries a reason and a reviewer who is not the author."""


def _suite_blocks(th):
    return (th or {}).get("suites", {})


def threshold_loosenings(old, new, old_ab=None, new_ab=None):
    out = []
    ob, nb = _suite_blocks(old), _suite_blocks(new)
    for s, o in ob.items():
        n = nb.get(s)
        if n is None:
            out.append(f"{s}: suite removed from thresholds.json")
            continue
        if n.get("min_cases", 0) < o.get("min_cases", 0):
            out.append(f"{s}: min_cases lowered {o.get('min_cases')} -> {n.get('min_cases')}")
        if n.get("max_regression", 0.0) > o.get("max_regression", 0.0):
            out.append(f"{s}: max_regression raised {o.get('max_regression')} -> {n.get('max_regression')}")
        for g in sorted(set(n.get("known_gaps", [])) - set(o.get("known_gaps", []))):
            out.append(f"{s}: new known gap {g}")
        for m, om in o.get("metrics", {}).items():
            nm = n.get("metrics", {}).get(m)
            if nm is None:
                out.append(f"{s}.{m}: threshold removed")
                continue
            for k, worse in (("min", lambda a, b: b < a), ("max", lambda a, b: b > a)):
                if k in om and (k not in nm or worse(om[k], nm[k])):
                    out.append(f"{s}.{m}: {k} {om[k]} -> {nm.get(k, 'removed')}")
    if (new or {}).get("markers", {}).get("max_skip", 0) > (old or {}).get("markers", {}).get("max_skip", 0):
        out.append("markers.max_skip raised")
    if old_ab is not None and new_ab is not None:  # evals/sets/agent_behaviour/thresholds.json
        if new_ab.get("overall_min", 0) < old_ab.get("overall_min", 0):
            out.append(f"agent_behaviour.overall_min lowered {old_ab.get('overall_min')} -> {new_ab.get('overall_min')}")
        for k, v in old_ab.get("category_min", {}).items():
            if new_ab.get("category_min", {}).get(k, -1) < v:
                out.append(f"agent_behaviour.category_min.{k} lowered or removed")
        for k, v in old_ab.get("min_cases", {}).items():
            if new_ab.get("min_cases", {}).get(k, -1) < v:
                out.append(f"agent_behaviour.min_cases.{k} lowered or removed")
        if new_ab.get("max_regression", 0) > old_ab.get("max_regression", 0):
            out.append("agent_behaviour.max_regression raised")
    return out


def baseline_loosenings(old, new, thresholds):
    out = []
    if old is None:
        return out
    ns = (new or {}).get("suites", {})
    for s, o in old.get("suites", {}).items():
        n = ns.get(s)
        if n is None:
            out.append(f"{s}: suite removed from baseline.json")
            continue
        new_status = {i: st for st, ids in n.get("cases", {}).items() for i in ids}
        for i in o.get("cases", {}).get("pass", []):
            if new_status.get(i) != "pass":
                out.append(f"{s}: case {i} was pass, now {new_status.get(i, 'gone')}")
        for m, v in o.get("metrics", {}).items():
            th = _suite_blocks(thresholds).get(s, {}).get("metrics", {}).get(m, {})
            nv = n.get("metrics", {}).get(m)
            if nv is None:
                out.append(f"{s}.{m}: metric dropped from baseline")
            elif isinstance(v, (int, float)) and ((("min" in th) and nv < v) or (("max" in th) and nv > v)):
                out.append(f"{s}.{m}: baseline moved the wrong way {v} -> {nv}")
    for k in ("skip", "xfail"):
        if (new or {}).get("markers", {}).get(k, 0) > old.get("markers", {}).get(k, 0):
            out.append(f"markers.{k} increased")
    return out


def history_problems(old_hist, new_hist, loosenings):
    """Empty when there is nothing loosened, or the history gained an entry with a reason and a distinct reviewer."""
    if not loosenings:
        return []
    added = (new_hist or [])[len(old_hist or []):]
    if len(new_hist or []) < len(old_hist or []) or (new_hist or [])[:len(old_hist or [])] != (old_hist or []):
        return ["baseline-history.json is append-only; an earlier entry changed or was removed"]
    ok = [e for e in added if len(str(e.get("reason", "")).strip()) >= 10 and str(e.get("reviewer", "")).strip()
          and str(e["reviewer"]).strip().lstrip("@").casefold() != str(e.get("author", "")).strip().lstrip("@").casefold()]
    if ok:
        return []
    return ["a floor was lowered or a known gap added, but baseline-history.json has no new entry with a reason "
            "(10 characters or more) and a `reviewer` who is not the entry's `author` (the other founder, Q-463)"]
