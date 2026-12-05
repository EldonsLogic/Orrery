"""QA-032: the shared guard refuse_engine_module and make_harness refuse the engine in-process (ADR-0080 point 3)."""
import sys
import types

import pytest

from adapter.harness import make_harness, refuse_engine_module

ENGINE_SPECS = ["frappe:x", "frappe.app:x", "erpnext.a.b:make", "hrms:make", "FRAPPE.app:x", "pkg.frappe.sub:x",
                "pkg.Hrms:x"]
BAD_SHAPES = ["", "nocolon", "a:b:c", ":x", "x:", "a b:c", "a:b c", "a.:b", ".a:b", "a..b:c", "a:b.c", "1a:b", "a:1b",
              "a:b\n", "m\u00f6d:x", "a/b:c", "a;b:c"]


@pytest.mark.parametrize("spec", ENGINE_SPECS)
def test_engine_modules_refused(spec):
    with pytest.raises(ValueError):
        refuse_engine_module(spec)


@pytest.mark.parametrize("spec", BAD_SHAPES)
def test_bad_shape_refused(spec):
    with pytest.raises(ValueError):
        refuse_engine_module(spec)


def test_good_spec_returns_module_and_factory():
    assert refuse_engine_module("adapter.harness:FakeHarness") == ("adapter.harness", "FakeHarness")
    assert refuse_engine_module("frappe_client:make") == ("frappe_client", "make")


def test_make_harness_refuses_engine_without_importing_it(monkeypatch):
    touched = []
    fake = types.ModuleType("frappe")
    fake.x = lambda: touched.append(1)
    monkeypatch.setitem(sys.modules, "frappe", fake)
    monkeypatch.setenv("ADAPTER_HARNESS", "frappe:x")
    with pytest.raises(ValueError):
        make_harness()
    assert touched == []


def test_make_harness_refuses_bad_shape(monkeypatch):
    monkeypatch.setenv("ADAPTER_HARNESS", "os:getcwd extra")
    with pytest.raises(ValueError):
        make_harness()


def test_make_harness_default_and_valid_spec(monkeypatch):
    monkeypatch.delenv("ADAPTER_HARNESS", raising=False)
    assert make_harness() is not None
    monkeypatch.setenv("ADAPTER_HARNESS", "adapter.harness:FakeHarness")
    assert make_harness() is not None
