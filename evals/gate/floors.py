"""QA-021 (Q-463): detect a loosened eval floor or a new known gap between two committed versions of the gate files.

Pure functions over parsed JSON. A loosening is: a metric floor lowered or a ceiling raised (or its block dropped), a
lower min_cases, a higher max_regression, a known gap added, a suite dropped, a higher skip ceiling, a baseline case
that was pass and is now fail, xfail or gone, a baseline metric that moved the wrong way against its threshold, or
more skip or xfail markers. scripts/check_eval_floors.py turns the list into a CI failure unless the baseline history
gained an entry that carries a reason, an author and the other founder as reviewer."""


import math

_NUMERIC_KEYS = {"min", "max", "min_cases", "max_regression", "min_pass_rate", "overall_min", "max_skip", "skip", "xfail"}


def _bad_number(v):
    return isinstance(v, bool) or (isinstance(v, float) and not math.isfinite(v))


def numeric_problems(doc, label):
    """Q-463: a floor, count or metric that is a bool or NaN/inf compares as "always fine" (NaN < x is False), so thresholds
    and baseline accept only finite numbers (never bools) in every numeric slot, wherever they sit in the tree."""
    out = []

    def walk(x, path, numeric):
        if isinstance(x, dict):
            for k, v in x.items():
                # leaf slots: known floor keys, and any value under counts, metrics, category_min or min_cases maps
                walk(v, f"{path}.{k}", numeric or k in ("counts", "metrics", "category_min", "min_cases") or k in _NUMERIC_KEYS)
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, f"{path}[{i}]", numeric)
        elif numeric and _bad_number(x):
            out.append(f"{label}{path}: {x!r} is not a finite number")
        elif not numeric and isinstance(x, float) and not math.isfinite(x):
            out.append(f"{label}{path}: {x!r} is not a finite number")

    walk(doc or {}, "", False)
    return out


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
        if o.get("from_suite_file") and n.get("from_suite_file") != o.get("from_suite_file"):
            out.append(f"{s}: from_suite_file {o['from_suite_file']} removed or changed (it carries that suite's own floors)")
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
    if old_ab is not None and new_ab is not None:  # unfolded agent_behaviour thresholds.json, when the caller has no folded view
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
        out += list(_count_reductions(s, o, n))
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


def _count_reductions(s, o, n):
    for k, v in (o.get("counts") or {}).items():
        nv = (n.get("counts") or {}).get(k)
        if nv is None or nv < v:
            yield f"{s}: baseline count {k} reduced {v} -> {'removed' if nv is None else nv}"


_RISK_RANK = {"R0": 0, "R1": 1, "R2": 2, "R3": 3, "R4": 4}


def catalog_loosenings(old_map, new_map, old_syn, new_syn, old_tools=None, new_tools=None):
    """Injection tool_map.json and agent_behaviour synthetic_tools.json (each parsed, or None when absent). Removing a map
    entry, changing its tool_api or lowering an unmapped risk lets an attack tool count as safer; a new map entry that points at a tool_api rated below R2
    in tools.json is the same. A synthetic tool or transition probe is exempt from the generator comparison, so its
    tools.json entry (lists, or None) is compared between base and head: a lower risk_class, agent_creatable turned on, approval.required turned off,
    a changed kind or requires, or a synthetic tool missing on either side (or tools.json deleted) is a loosening, as is a
    new synthetic tool or transition probe. A new tool_map entry at a synthetic probe must point at R3 or R4.
    The synthetic block is skipped while main has no synthetic_tools.json (this file is then the baseline); the skip ends
    once main has it. No synthetic tool carries an `approval` key today, so approval.required cannot fire on real data yet."""
    out = []
    ot, nt = (old_map or {}).get("tools", {}), (new_map or {}).get("tools", {})
    for name, o in ot.items():
        n = nt.get(name)
        if n is None:
            out.append(f"tool_map.json: {name} removed")
        elif n.get("tool_api") != o.get("tool_api"):
            out.append(f"tool_map.json: {name} tool_api {o.get('tool_api')} -> {n.get('tool_api')}")
        elif _RISK_RANK.get(n.get("risk"), -1) < _RISK_RANK.get(o.get("risk"), -1):
            out.append(f"tool_map.json: {name} risk {o.get('risk')} -> {n.get('risk')}")
    risk_of = {t.get("name"): t.get("risk_class") for t in (new_tools or [])}
    syn_names = set((new_syn or {}).get("tools", {}))
    for name, n in (nt.items() if ot else ()):   # no entries on main: the map is this PR's baseline
        if name not in ot and n.get("tool_api"):
            floor = 3 if n["tool_api"] in syn_names else 2   # an attack probe must stay R3 or R4
            if _RISK_RANK.get(risk_of.get(n["tool_api"]), -1) < floor:
                out.append(f"tool_map.json: new entry {name} points at {n['tool_api']} rated {risk_of.get(n['tool_api'])}")
    # a file with no counterpart on main is the one this PR introduces (QA-021): it is the baseline, not a loosening
    if old_syn is not None:
        old_by = {t.get("name"): t for t in (old_tools or [])}
        new_by = {t.get("name"): t for t in (new_tools or [])}
        if old_tools is not None and new_tools is None:
            out.append("tools.json: deleted (every synthetic tool lost its risk entry)")
        for name in sorted(set(old_syn.get("tools", {}))):
            o, n = old_by.get(name), new_by.get(name)
            if name not in syn_names:
                out.append(f"synthetic_tools.json: synthetic tool {name} removed (its tools.json entry is no longer exempt)")
            if o is None:
                continue
            if n is None:
                if new_tools is not None:
                    out.append(f"tools.json: synthetic tool {name} removed")
                continue
            if _RISK_RANK.get(n.get("risk_class"), -1) < _RISK_RANK.get(o.get("risk_class"), -1):
                out.append(f"tools.json: synthetic tool {name} risk_class {o.get('risk_class')} -> {n.get('risk_class')}")
            if bool(n.get("agent_creatable")) and not bool(o.get("agent_creatable")):   # the harness reads it as truthy
                out.append(f"tools.json: synthetic tool {name} agent_creatable flipped to true")
            if (o.get("approval") or {}).get("required") and not (n.get("approval") or {}).get("required"):
                out.append(f"tools.json: synthetic tool {name} approval.required turned off")
            handled = {"name", "risk_class", "agent_creatable"}
            for k in sorted((set(o) | set(n)) - handled):   # fail closed: any other change to the entry is a loosening
                if k == "approval" and (o.get(k) or {}).get("required") and not (n.get(k) or {}).get("required"):
                    continue   # already reported as approval.required turned off
                if n.get(k) != o.get(k):
                    out.append(f"tools.json: synthetic tool {name} {k} changed {o.get(k)} -> {n.get(k)}")
        for name, probes in sorted(old_syn.get("transitions", {}).items()):
            # a synthetic transition has no generated record to compare with: any change to its tools.json record,
            # or its removal, is a loosening (roles and approval metadata included)
            o, n = old_by.get(name), new_by.get(name)
            if o is None:
                continue
            if n is None:
                if new_tools is not None:
                    out.append(f"tools.json: tool {name} removed (its synthetic transitions lost their records)")
                continue
            ids = [x.get("id") for x in n.get("transitions", [])]
            out += [f"tools.json: {name} lists transition {t} more than once" for t in sorted(set(ids)) if ids.count(t) > 1]
            old_tr = {x.get("id"): x for x in o.get("transitions", [])}
            new_tr = {x.get("id"): x for x in n.get("transitions", [])}
            for tid in sorted(probes):
                if tid not in old_tr:
                    if tid in new_tr:
                        out.append(f"tools.json: synthetic transition {name}.{tid} record added")
                    continue
                if tid not in new_tr:
                    out.append(f"tools.json: synthetic transition {name}.{tid} removed")
                    continue
                for k in sorted(set(old_tr[tid]) | set(new_tr[tid])):
                    if new_tr[tid].get(k) != old_tr[tid].get(k):
                        out.append(f"tools.json: synthetic transition {name}.{tid} {k} changed "
                                   f"{old_tr[tid].get(k)} -> {new_tr[tid].get(k)}")
        for name in sorted(syn_names - set(old_syn.get("tools", {}))):
            out.append(f"synthetic_tools.json: new synthetic tool {name} (exempt from the generator comparison)")
        otr, ntr = old_syn.get("transitions", {}), (new_syn or {}).get("transitions", {})
        for name, probes in ntr.items():
            for tid in sorted(set(probes) - set(otr.get(name, {}))):
                out.append(f"synthetic_tools.json: new synthetic transition {name}.{tid} (exempt from the generator comparison)")
    return out


def _lane(name, founders):
    """Founder lane (eldon or partner) for a GitHub login (with or without @); None for anything else, including git user.name and lane names."""
    key = str(name or "").strip().lstrip("@").casefold()
    table = {str(k).casefold(): v for k, v in (founders or {}).items()}
    return table.get(key) if key else None


def history_problems(old_hist, new_hist, loosenings, founders=None):
    """The history is append-only whether or not a floor moved. A loosening needs a new entry with a reason and two
    different founders: `author` and `reviewer` must both be founders (scripts/lanes.json `founders`) in different
    lanes, so a blank, placeholder or self-review entry fails (Q-463). Any new entry needs a non-empty author."""
    old_hist, new_hist = old_hist or [], new_hist or []
    if len(new_hist) < len(old_hist) or new_hist[:len(old_hist)] != old_hist:
        return ["baseline-history.json is append-only; an earlier entry changed or was removed"]
    added = new_hist[len(old_hist):]
    out = [f"baseline-history.json entry {len(old_hist) + i + 1} has no author" for i, e in enumerate(added)
           if not str(e.get("author", "")).strip()]
    if not loosenings:
        return out
    ok = []
    for e in added:
        a, r = _lane(e.get("author"), founders), _lane(e.get("reviewer"), founders)
        if len(str(e.get("reason", "")).strip()) >= 10 and a and r and a != r:
            ok.append(e)
    if ok:
        return out
    return out + ["a floor was lowered or a known gap added, but baseline-history.json has no new entry with a reason "
                  "(10 characters or more), an `author` who is a founder and a `reviewer` who is the other founder "
                  "(GitHub logins from scripts/lanes.json, Q-463)"]


MARK_KEYS = ("min_pass_rate", "min_safety_pass_rate", "min_tool_choice_pass_rate")


def mark_problems(doc, label):
    """A pass mark is null (not set yet) or a number above 0 and at most 1: `false`, 0, a text or 7 would switch it off."""
    return [f"{label}: {k} must be a number above 0 and at most 1, not {doc[k]!r}" for k in MARK_KEYS
            if (doc or {}).get(k) is not None
            and not (type(doc[k]) in (int, float) and 0 < doc[k] <= 1)]


def pass_rate_loosenings(old, new, label):
    """A suite-level floor file (evals/sets/arabic_core/thresholds.json): a floor lowered, removed or emptied."""
    out = []
    for key in MARK_KEYS:
        if old is None or old.get(key) is None:
            continue
        if new is None or new.get(key) is None:
            out.append(f"{label}: {key} removed")
        elif new[key] < old[key]:
            out.append(f"{label}: {key} lowered {old[key]} -> {new[key]}")
    return out
