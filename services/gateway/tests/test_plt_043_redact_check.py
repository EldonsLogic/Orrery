"""PLT-043: fail-closed gateway `redact` check (contracts/model-call.md 0.4.0 section 3, ADR-0053 Decisions 7, 10)."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

GATEWAY_PARENT = Path(__file__).resolve().parents[2]
EXAMPLES = GATEWAY_PARENT.parent / "contracts" / "examples"
if str(GATEWAY_PARENT) not in sys.path:
    sys.path.insert(0, str(GATEWAY_PARENT))

from gateway import redact_check as rc  # noqa: E402
from gateway import GatewayContext, GatewayMeter, MeteredGatewayRouter, ModelCallRequest, ModelRoute  # noqa: E402
from gateway import ProviderResponse  # noqa: E402

step = rc._load_step()  # the module's own loader: one dynamic-load site, in the marked file

SENTINEL = "Fatima Al-Sayegh fatima@example.com"
FORBID = SimpleNamespace(pd_may_leave=False, market="SA")  # a known non-Egypt market (the host fills it)
ALLOW = SimpleNamespace(pd_may_leave=True, market="SA")
EG_FORBID = SimpleNamespace(pd_may_leave=False, market="EG")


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
        self.assertIsNot(out["blocks"][1], req["blocks"][1])
        self.assertIsNot(out["blocks"][1]["parents"], req["blocks"][1]["parents"])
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
            "kind_reply": dict(request(r), kind="reply"),
            "extra_request_key": dict(request(r), notes=SENTINEL),
            "flags_not_list": request(dict(r, flags="pd_none")),
            "no_blocks": {"contract_version": "0.4.0", "call_id": "c1", "blocks": []},
            "not_a_dict": ["contract_version", "0.4.0"],
        }
        for name, req in cases.items():
            with self.subTest(name=name):
                self.refused(req, "invalid_request", "schema", policy=ALLOW)

    def test_extra_keys_refused(self):
        """H1: no content rides in a key outside the block's schema shape, whatever the trust label or verification."""
        platform_text = {"content_id": "p2", "trust": "platform", "data_class": "C0", "text": SENTINEL}
        cases = {
            "platform_text": platform_text,
            "platform_flags": {"content_id": "p2", "trust": "platform", "data_class": "C0", "flags": ["pd_none"]},
            "tenant_config_text": {"content_id": "t1", "trust": "tenant_config", "data_class": "C1",
                                   "revision_id": "rev_7", "text": SENTINEL},
            "verified_redact_extra_key": dict(redacted_item(), note=SENTINEL),
            "pd_none_item_extra_key": dict(raw_tool_item(("pd_none",)), text="no identifiers", extra=SENTINEL),
        }
        self.assertTrue(step.verify_redacted(cases["verified_redact_extra_key"]))  # the step alone would pass it
        for name, block in cases.items():
            for policy in (FORBID, ALLOW):
                with self.subTest(name=name, policy=policy):
                    self.refused(request(block), "invalid_request", "schema", policy=policy)

    def test_key_sets_match_the_schema(self):
        """The shape check refuses nothing the schema allows: each key set equals its schema shape's properties."""
        defs = json.loads((EXAMPLES.parent / "model-call.schema.json").read_text(encoding="utf-8"))["$defs"]
        self.assertEqual(rc.REQUEST_KEYS, set(defs["request"]["properties"]))
        for trust, shape in (("platform", "platform_block"), ("tenant_config", "tenant_config_block"),
                             ("user", "conversation_block"), ("untrusted", "conversation_block")):
            self.assertEqual(rc.BLOCK_KEYS[trust], set(defs[shape]["properties"]), trust)
        platform_classes = defs["platform_block"]["properties"]["data_class"]["enum"]
        self.assertEqual(rc.REF_DATA_CLASSES["platform"], set(platform_classes))

    def test_by_reference_values_refused(self):
        """H1 residual: free text in an allowed key of a block that counts as never PD."""
        ref = {"content_id": "p2", "trust": "platform", "data_class": "C0"}
        tc = {"content_id": "t1", "trust": "tenant_config", "data_class": "C1", "revision_id": "rev_7"}
        cases = {
            "platform_id_text": dict(ref, content_id=SENTINEL),
            "platform_id_newline": dict(ref, content_id="p2\n"),
            "platform_hash_text": dict(ref, content_hash=SENTINEL),
            "platform_class_c2": dict(ref, data_class="C2"),
            "platform_no_id": {"trust": "platform", "data_class": "C0"},
            "tenant_revision_text": dict(tc, revision_id=SENTINEL),
            "tenant_class_text": dict(tc, data_class=SENTINEL),
        }
        for name, block in cases.items():
            with self.subTest(name=name):
                self.refused(request(block), "invalid_request", "schema", policy=ALLOW)

    def test_every_schema_key_is_accepted(self):
        """The shape check refuses nothing the schema allows: the contract examples and a full-key request pass."""
        for name in ("model-call-request-agent.json", "model-call-request-redacted.json"):
            with self.subTest(example=name):
                req = json.loads((EXAMPLES / name).read_text(encoding="utf-8"))
                self.assertEqual(rc.admit_model_call(req, region_policy=ALLOW, security_log=Log()), req)
        full = dict(request(redacted_item()), idempotency_key="idem_0001", caller={}, tier="mid", purpose="agent",
                    prompt_version="pv_1", tools=[], output_schema={}, max_output_tokens=10, min_output_tokens=1,
                    accepts_untrusted=True, thread_tainted=False, locale="ar", metadata={})
        self.assertEqual(set(full), rc.REQUEST_KEYS)
        full["blocks"][0]["content_hash"] = "sha256:" + "0" * 64
        full["blocks"].insert(1, {"content_id": "t1", "trust": "tenant_config", "data_class": "C1",
                                  "revision_id": "rev_7", "content_hash": "sha256:" + "0" * 64})
        self.assertEqual(set(full["blocks"][2]), rc.BLOCK_KEYS["untrusted"])
        self.assertEqual(rc.admit_model_call(full, region_policy=ALLOW, security_log=Log()), full)

    def test_platform_text_never_reaches_transport(self):
        seen = []
        router = MeteredGatewayRouter(meter=GatewayMeter(), transport=lambda route, req, ctx: seen.append(req),
                                      routes={"mid": ModelRoute(tier="mid", model_id="synth-mid")})
        ctx = GatewayContext(tenant_id="t_acme", actor_kind="agent", actor_id="ag_1", correlation_id="run_1")
        bad = request({"content_id": "p2", "trust": "platform", "data_class": "C0", "text": SENTINEL})
        with self.assertRaises(rc.RedactCheckRefused):
            rc.guarded_execute(router, ctx, ModelCallRequest(tier="mid", purpose="agent", payload=bad),
                               region_policy=FORBID, security_log=Log())
        self.assertEqual(seen, [])

    def test_missing_or_unknown_trust_label(self):
        """M1: the contract's own reason, not `schema` (contract section 3, ADR-0053 Decision 9)."""
        r = redacted_item()
        no_trust = {k: v for k, v in r.items() if k != "trust"}
        cases = {"unknown": dict(r, trust="trusted"), "missing": no_trust, "not_str": dict(r, trust=["user"]),
                 "none": dict(r, trust=None)}
        for name, block in cases.items():
            with self.subTest(name=name):
                self.refused(request(block), "invalid_request", "missing_trust_label", policy=ALLOW)

    def test_missing_channel_refuses_even_a_passing_call(self):
        async def async_record(**kw):
            return None

        class Unreadable:
            @property
            def record_refusal(self):
                raise RuntimeError("down")

        for log in (None, object(), SimpleNamespace(record_refusal="not callable"),
                    SimpleNamespace(record_refusal=async_record), Unreadable()):
            with self.subTest(log=log), self.assertRaises(rc.SecurityLogUnavailable) as cm:
                rc.admit_model_call(request(redacted_item()), region_policy=FORBID, security_log=log)
            self.assertIsNone(cm.exception.refusal)

    def test_failing_channel_never_passes_a_refusal(self):
        cases = [(request(raw_tool_item()), FORBID, ("region_policy_refused", "pd_not_allowed")),
                 (request(raw_tool_item(), version="0.5.0"), ALLOW, ("invalid_request", "schema")),
                 (request(), None, ("region_policy_refused", "policy_missing"))]
        for req, policy, expected in cases:
            with self.subTest(expected=expected), self.assertRaises(rc.SecurityLogUnavailable) as cm:
                rc.admit_model_call(req, region_policy=policy, security_log=Log(fail=True))
            self.assertEqual((cm.exception.refusal.code, cm.exception.refusal.reason), expected)

    def test_awaitable_channel_result_is_not_a_log(self):
        """L3: a channel that hands back an awaitable has not persisted anything: SecurityLogUnavailable."""
        async def later():
            return None

        log = SimpleNamespace(record_refusal=lambda **kw: later())
        with self.assertRaises(rc.SecurityLogUnavailable) as cm:
            rc.admit_model_call(request(raw_tool_item()), region_policy=FORBID, security_log=log)
        self.assertEqual(cm.exception.refusal.reason, "pd_not_allowed")

    def test_missing_policy_refused(self):
        class Unreadable:
            market = "SA"  # a valid market, so only the unreadable pd_may_leave is under test

            @property
            def pd_may_leave(self):
                raise RuntimeError("store down")

        for policy in (None, object(), SimpleNamespace(market="SA"), SimpleNamespace(pd_may_leave="yes", market="SA"),
                       SimpleNamespace(pd_may_leave=1, market="SA"), Unreadable()):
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

    def test_missing_or_unknown_market_refused_under_every_policy(self):
        """H2: the market comes only from the host-built policy; missing, unreadable or unknown is policy_missing,
        even when the policy lets PD leave."""
        class Unreadable:
            def __init__(self, pd_may_leave):
                self.pd_may_leave = pd_may_leave

            @property
            def market(self):
                raise RuntimeError("tenant registry down")

        class LooksLikeSA(str):
            pass

        for leave in (False, True):
            cases = {"missing": SimpleNamespace(pd_may_leave=leave),
                     "none": SimpleNamespace(pd_may_leave=leave, market=None),
                     "not_str": SimpleNamespace(pd_may_leave=leave, market=["EG"]),
                     "bytes": SimpleNamespace(pd_may_leave=leave, market=b"SA"),
                     "str_subclass": SimpleNamespace(pd_may_leave=leave, market=LooksLikeSA("SA")),
                     "raising": Unreadable(leave),
                     "unknown": SimpleNamespace(pd_may_leave=leave, market="US"),
                     "empty": SimpleNamespace(pd_may_leave=leave, market=""),
                     "lower_case": SimpleNamespace(pd_may_leave=leave, market="eg"),
                     "padded": SimpleNamespace(pd_may_leave=leave, market=" SA"),
                     "trailing_newline": SimpleNamespace(pd_may_leave=leave, market="SA\n"),
                     "name_not_code": SimpleNamespace(pd_may_leave=leave, market="Egypt")}
            for name, policy in cases.items():
                with self.subTest(pd_may_leave=leave, market=name):
                    # A request that would pass under a valid policy: only the market is wrong.
                    self.refused(request(redacted_item()), "region_policy_refused", "policy_missing", policy=policy)

    def test_every_known_market_is_accepted(self):
        for market in ("EG", "SA", "AE", "QA"):
            for leave in (False, True):
                with self.subTest(market=market, pd_may_leave=leave):
                    policy = SimpleNamespace(pd_may_leave=leave, market=market)
                    req = request(redacted_item())
                    self.assertEqual(rc.admit_model_call(req, region_policy=policy, security_log=Log()), req)

    def test_egypt_caller_pd_none_does_not_clear_pd(self):
        """H2, ADR-0053 Decision 7 / Q-881: in Egypt only a verified redact item counts as not PD."""
        plain = dict(raw_tool_item(("pd_none",)), text="no identifiers")
        user = {"content_id": "u1", "trust": "user", "role": "user", "turn": 1, "data_class": "C2",
                "flags": ["pd_none"], "text": "no identifiers"}
        for name, item in {"untrusted_pd_none": plain, "user_pd_none": user}.items():
            with self.subTest(item=name):
                self.refused(request(item), "region_policy_refused", "pd_not_allowed", policy=EG_FORBID)
                # The same item outside Egypt keeps passing (behaviour at 5161d707).
                self.assertEqual(rc.admit_model_call(request(item), region_policy=FORBID, security_log=Log()),
                                 request(item))

    def test_egypt_verified_redact_item_passes(self):
        req, log = request(redacted_item()), Log()
        self.assertEqual(rc.admit_model_call(req, region_policy=EG_FORBID, security_log=log), req)
        self.assertEqual(log.records, [])
        bad = dict(redacted_item(), text=SENTINEL)  # a redact item that fails verification stays PD in Egypt too
        self.refused(request(bad), "region_policy_refused", "pd_not_allowed", policy=EG_FORBID)

    def test_request_never_supplies_the_market(self):
        """The check reads no country from the request: `locale`, `metadata` or `caller` naming a market changes
        nothing, in either direction."""
        plain = dict(raw_tool_item(("pd_none",)), text="no identifiers")
        carriers = {"locale": {"locale": "EG"}, "metadata": {"metadata": {"market": "EG", "country": "EG"}},
                    "caller": {"caller": {"tenant_id": "t_acme", "market": "EG"}}}
        for name, extra in carriers.items():
            with self.subTest(carrier=name, policy="SA"):
                req = dict(request(plain), **extra)
                self.assertEqual(rc.admit_model_call(req, region_policy=FORBID, security_log=Log()), req)
            with self.subTest(carrier=name, policy="EG"):
                swapped = {k: (dict(v, market="SA", country="SA") if isinstance(v, dict) else "SA")
                           for k, v in extra.items()}
                self.refused(dict(request(plain), **swapped), "region_policy_refused", "pd_not_allowed",
                             policy=EG_FORBID)
            with self.subTest(carrier=name, policy="none"):
                self.refused(dict(request(plain), **extra), "region_policy_refused", "policy_missing",
                             policy=SimpleNamespace(pd_may_leave=False))

    def test_market_is_read_once(self):
        """A policy whose market changes between reads cannot pass the known-code check as one market and be
        judged as another."""
        class Flipping:
            pd_may_leave = False

            def __init__(self):
                self.reads = 0

            @property
            def market(self):
                self.reads += 1
                return "EG" if self.reads == 1 else "SA"

        policy = Flipping()
        plain = dict(raw_tool_item(("pd_none",)), text="no identifiers")
        self.refused(request(plain, plain), "region_policy_refused", "pd_not_allowed", policy=policy)
        self.assertEqual(policy.reads, 1)

    def test_unloadable_step_leaves_item_pd(self):
        with mock.patch.object(rc, "_load_verifier", side_effect=ImportError("gone")):
            self.refused(request(redacted_item()), "region_policy_refused", "pd_not_allowed")

    def test_bad_call_id_is_not_echoed(self):
        for bad in ("x" * 200, "abc\n", "abc def", ""):
            with self.subTest(call_id=bad):
                exc = self.refused(request(raw_tool_item(), call_id=bad), "region_policy_refused", "pd_not_allowed")
                self.assertIsNone(exc.call_id)
        exc = self.refused(request(raw_tool_item(), call_id="call_run_1"), "region_policy_refused", "pd_not_allowed")
        self.assertEqual(exc.call_id, "call_run_1")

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
