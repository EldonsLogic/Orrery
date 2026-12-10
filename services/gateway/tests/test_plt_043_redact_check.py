"""PLT-043: fail-closed gateway `redact` check (contracts/model-call.md 0.4.0 section 3, ADR-0053 Decisions 7, 10)."""
from __future__ import annotations

import copy
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

GATEWAY_PARENT = Path(__file__).resolve().parents[2]
if str(GATEWAY_PARENT) not in sys.path:
    sys.path.insert(0, str(GATEWAY_PARENT))

from gateway import redact_check as rc  # noqa: E402
from gateway import GatewayContext, GatewayMeter, MeteredGatewayRouter, ModelCallRequest, ModelRoute  # noqa: E402
from gateway import ProviderResponse  # noqa: E402

step = rc._load_step()  # the module's own loader: one dynamic-load site, in the marked file

SENTINEL = "Fatima Al-Sayegh fatima@example.com"
FORBID, ALLOW = SimpleNamespace(pd_may_leave=False), SimpleNamespace(pd_may_leave=True)


class Log:
    def __init__(self, fail: bool = False):
        self.records, self.fail = [], fail

    def record_refusal(self, **kw):
        if self.fail:
            raise OSError("spool full")
        self.records.append(kw)


def raw_tool_item(flags=("pd",)):
    return {"content_id": "d_so1", "trust": "untrusted", "role": "tool", "turn": 1, "data_class": "C2",
            "source": "tool:sales_order.get audit:aud_1", "flags": list(flags),
            "text": '{"customer":"%s","currency":"SAR","status":"paid","total":10.5}' % SENTINEL}


def redacted_item():
    return step.redact_item(raw_tool_item(), "order_summary.v1", "d_so1_r")


def request(*items, version="0.4.0", call_id="call_run_1_step_1"):
    blocks = [{"content_id": "p_rules", "trust": "platform", "data_class": "C0"}, *items]
    return {"kind": "request", "contract_version": version, "call_id": call_id, "blocks": blocks}


class RedactCheckTest(unittest.TestCase):
    def refused(self, req, code, reason, policy=FORBID):
        log = Log()
        with self.assertRaises(rc.RedactCheckRefused) as cm:
            rc.admit_model_call(req, region_policy=policy, security_log=log)
        self.assertEqual((cm.exception.code, cm.exception.reason), (code, reason))
        self.assertEqual(log.records, [{"check": "redact", "code": code, "reason": reason,
                                        "call_id": cm.exception.call_id}])
        self.assertNotIn("Fatima", repr(log.records) + repr(cm.exception.as_refusal()))
        return cm.exception

    def test_pass_verified_redact_item_under_forbid_policy(self):
        req, log = request(redacted_item()), Log()
        out = rc.admit_model_call(req, region_policy=FORBID, security_log=log)
        self.assertEqual(out, req)
        self.assertIsNot(out, req)
        self.assertEqual(log.records, [])

    def test_missing_step_refused(self):
        for flags in (("pd",), (), ("other",)):
            with self.subTest(flags=flags):
                self.refused(request(raw_tool_item(flags)), "region_policy_refused", "pd_not_allowed")

    def test_mismatch_counts_as_pd(self):
        good = redacted_item()
        bad = {
            "extra_key": dict(good, text='{"currency":"SAR","name":"x","status":"paid","total":10.5}'),
            "not_canonical": dict(good, text='{"total": 10.5, "currency": "SAR", "status": "paid"}'),
            "unknown_profile": dict(good, source="tool:sales_order.get redact:hr_profile.v9"),
            "no_profile": dict(good, source="tool:sales_order.get"),
            "residual_id": dict(good, text='{"currency":"SAR","status":"paid","total":12345678}'),
            "free_text": dict(good, text=SENTINEL),
        }
        for name, item in bad.items():
            with self.subTest(name=name):
                self.refused(request(item), "region_policy_refused", "pd_not_allowed")
                # The contract rule: a failed verification is PD, not a refusal of its own.
                self.assertEqual(rc.admit_model_call(request(item), region_policy=ALLOW, security_log=Log()),
                                 request(item))

    def test_schema_breaks_refused(self):
        r = redacted_item()
        cases = {
            "version": request(r, version="0.5.0"),
            "redact_under_0_3_0": request(r, version="0.3.0"),
            "redact_no_parents": request(dict(r, parents=[])),
            "redact_no_pd_none": request(dict(r, flags=[])),
            "redact_with_pd": request(dict(r, flags=["pd_none", "pd"])),
            "parents_pd_none_no_redact": request({k: v for k, v in r.items() if k != "transform"}),
            "unknown_transform": request(dict(r, transform="anonymise")),
            "unknown_trust": request(dict(r, trust="trusted")),
            "flags_not_list": request(dict(r, flags="pd_none")),
            "no_blocks": {"contract_version": "0.4.0", "call_id": "c1", "blocks": []},
            "not_a_dict": ["contract_version", "0.4.0"],
        }
        for name, req in cases.items():
            with self.subTest(name=name):
                self.refused(req, "invalid_request", "schema", policy=ALLOW)

    def test_missing_channel_refuses_even_a_passing_call(self):
        for log in (None, object(), SimpleNamespace(record_refusal="not callable")):
            with self.subTest(log=log), self.assertRaises(rc.SecurityLogUnavailable) as cm:
                rc.admit_model_call(request(redacted_item()), region_policy=FORBID, security_log=log)
            self.assertIsNone(cm.exception.refusal)

    def test_failing_channel_never_passes_a_refusal(self):
        with self.assertRaises(rc.SecurityLogUnavailable) as cm:
            rc.admit_model_call(request(raw_tool_item()), region_policy=FORBID, security_log=Log(fail=True))
        self.assertEqual((cm.exception.refusal.code, cm.exception.refusal.reason),
                         ("region_policy_refused", "pd_not_allowed"))

    def test_missing_policy_refused(self):
        for policy in (None, object(), SimpleNamespace(pd_may_leave="yes"), SimpleNamespace(pd_may_leave=1)):
            with self.subTest(policy=policy):
                self.refused(request(), "region_policy_refused", "policy_missing", policy=policy)

    def test_other_pd_sources(self):
        tc = {"content_id": "t_glossary", "trust": "tenant_config", "data_class": "C1", "revision_id": "rev_7"}
        derived = dict(raw_tool_item(("pd_none",)), transform="summarise")
        for item in (tc, derived):
            with self.subTest(trust=item["trust"]):
                self.refused(request(item), "region_policy_refused", "pd_not_allowed")
        ok = dict(raw_tool_item(("pd_none",)), text="no identifiers")
        self.assertTrue(rc.admit_model_call(request(ok), region_policy=FORBID, security_log=Log()))

    def test_unloadable_step_leaves_item_pd(self):
        with mock.patch.object(rc, "_load_verifier", side_effect=ImportError("gone")):
            self.refused(request(redacted_item()), "region_policy_refused", "pd_not_allowed")

    def test_bad_call_id_is_not_echoed(self):
        exc = self.refused(request(raw_tool_item(), call_id="x" * 200), "region_policy_refused", "pd_not_allowed")
        self.assertIsNone(exc.call_id)

    def test_hook_routes_only_the_checked_copy(self):
        seen = []

        def transport(route, req, ctx):
            seen.append(req.payload)
            return ProviderResponse(output="ok", input_tokens=1, output_tokens=1)

        router = MeteredGatewayRouter(meter=GatewayMeter(), transport=transport,
                                      routes={"mid": ModelRoute(tier="mid", model_id="synth-mid")})
        ctx = GatewayContext(tenant_id="t_acme", actor_kind="agent", actor_id="ag_1", correlation_id="run_1")
        good = request(redacted_item())
        rc.guarded_execute(router, ctx, ModelCallRequest(tier="mid", purpose="agent", payload=good),
                           region_policy=FORBID, security_log=Log())
        self.assertEqual(seen, [good])
        self.assertIsNot(seen[0], good)
        bad = request(raw_tool_item())
        with self.assertRaises(rc.RedactCheckRefused):
            rc.guarded_execute(router, ctx, ModelCallRequest(tier="mid", purpose="agent", payload=copy.deepcopy(bad)),
                               region_policy=FORBID, security_log=Log())
        self.assertEqual(len(seen), 1)


if __name__ == "__main__":
    unittest.main()
