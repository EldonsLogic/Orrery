"""Build the model-call request. Trusted instructions travel by reference (platform block); the only request-derived
content is one untrusted data block holding identifiers from the validated draft: no free text, no names, no
descriptions, so nothing a tenant or an earlier model wrote as prose reaches the code-drafting model."""
from __future__ import annotations

import json
from typing import Any

CONTRACT_VERSION = "0.3.0"
PROMPT_VERSION = "blueprint.factory.v1"
RULES_BLOCK = "factory_codegen_rules"      # platform content, resolved by the gateway release manifest
TIER, PURPOSE = "mid", "build"
MAX_OUTPUT_TOKENS = 8000
ALLOWED_ROOT_FILES = ("translations.json", "loader.py", "__init__.py")


def facts(draft: dict) -> dict:
    """Identifiers only. Capability ids, entity and field names, i18n keys, test ids and paths, role ids and actions."""
    m, s = draft["manifest"], draft["spec"]
    return {
        "component_id": m["id"],
        "capabilities": [c["id"] for c in s["capabilities"]],
        "fields": [{k: f[k] for k in ("entity", "name", "type", "required", "options", "target") if k in f}
                   for f in s["fields"]],
        "permissions": [{"role": p["role"], "action": p["action"]} for p in s["permissions"]],
        "i18n_keys": list(s["i18n_keys"]),
        "tests": [{"id": t["id"], "kind": t["kind"], "path": t["path"], "blocking": t["blocking"]} for t in m["tests"]],
    }


def allowed_paths(draft: dict) -> frozenset:
    return frozenset([t["path"] for t in draft["manifest"]["tests"]] + list(ALLOWED_ROOT_FILES) + ["tests/__init__.py"])


def build_request(record_id: str, draft_digest: str, draft: dict, caller: dict, attempt: int = 1) -> dict:
    tag = f"{record_id}:{draft_digest[:16]}"
    return {
        "kind": "request", "contract_version": CONTRACT_VERSION,
        "call_id": f"factory.{tag}.{attempt}", "idempotency_key": f"factory:{tag}:{attempt}",
        "caller": caller, "tier": TIER, "purpose": PURPOSE, "prompt_version": PROMPT_VERSION,
        "blocks": [
            {"content_id": RULES_BLOCK, "trust": "platform", "data_class": "C0"},
            # `pd_none` (contract 0.3.0) is truthful only because the gate checks every identifier in facts() against a
            # plain-identifier pattern before the call (gate.check_identifiers): no name, no free text, no personal data.
            {"content_id": "component_facts", "trust": "untrusted", "role": "tool", "turn": 0, "data_class": "C1",
             "flags": ["pd_none"], "source": f"component_request:{record_id}",
             "text": json.dumps(facts(draft), sort_keys=True, ensure_ascii=False)},
        ],
        "max_output_tokens": MAX_OUTPUT_TOKENS, "accepts_untrusted": True, "thread_tainted": False,
        "metadata": {"feature": "blueprint.factory", "step": "codegen"},
    }
