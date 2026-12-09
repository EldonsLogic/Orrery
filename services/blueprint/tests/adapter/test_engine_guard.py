"""QA-032: the shared guard refuse_engine_module and make_harness refuse the engine in-process (ADR-0080 point 3)."""
import importlib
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
    imports = []
    monkeypatch.setattr(importlib, "import_module", lambda *a, **k: imports.append(a) or fake)  # Sam #523 item 6
    monkeypatch.setenv("ADAPTER_HARNESS", "frappe:x")
    with pytest.raises(ValueError):
        make_harness()
    assert touched == [] and imports == []  # the import call itself is never reached


@pytest.mark.parametrize("spec", ENGINE_SPECS + [s for s in BAD_SHAPES if s])  # "" means the fake
def test_make_harness_never_calls_the_import_for_a_rejected_spec(spec, monkeypatch):
    imports = []
    monkeypatch.setattr(importlib, "import_module", lambda *a, **k: imports.append(a))
    monkeypatch.setenv("ADAPTER_HARNESS", spec)
    with pytest.raises(ValueError):
        make_harness()
    assert imports == []


def test_make_harness_refuses_bad_shape(monkeypatch):
    monkeypatch.setenv("ADAPTER_HARNESS", "os:getcwd extra")
    with pytest.raises(ValueError):
        make_harness()


def test_make_harness_default_and_valid_spec(monkeypatch):
    monkeypatch.delenv("ADAPTER_HARNESS", raising=False)
    assert make_harness() is not None
    monkeypatch.setenv("ADAPTER_HARNESS", "adapter.harness:FakeHarness")
    assert make_harness() is not None


def _module_that_loads_the_engine(tmp_path, monkeypatch, name="adapter_loads_engine"):
    (tmp_path / f"{name}.py").write_text(
        "import sys, types\nsys.modules['frappe.utils'] = types.ModuleType('frappe.utils')\n"
        "def make():\n    return object()\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    return name


def test_make_harness_refuses_an_adapter_that_pulled_the_engine_in(tmp_path, monkeypatch):
    """Sam #523 item 5 (Q-795 default): an allowed module that loads the engine in-process fails closed after import."""
    name = _module_that_loads_the_engine(tmp_path, monkeypatch)
    monkeypatch.setenv("ADAPTER_HARNESS", f"{name}:make")
    try:
        with pytest.raises(ValueError):
            make_harness()
    finally:
        sys.modules.pop("frappe.utils", None)
        sys.modules.pop(name, None)


def _adapter(tmp_path, monkeypatch, name, top_level, factory_body):
    (tmp_path / f"{name}.py").write_text(
        "import sys, types\nCALLS = []\n" + top_level + "def make():\n    CALLS.append(1)\n" + factory_body
        + "    return object()\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    return name


def test_refuse_loaded_engine_raises_a_dedicated_error(monkeypatch):
    """lbl #523 C: callers can tell an engine load apart from any other ValueError."""
    from adapter.harness import EngineLoaded, refuse_loaded_engine
    assert issubclass(EngineLoaded, ValueError)
    monkeypatch.setitem(sys.modules, "frappe", types.ModuleType("frappe"))
    with pytest.raises(EngineLoaded):
        refuse_loaded_engine()


def test_make_harness_never_calls_the_factory_when_the_import_loaded_the_engine(tmp_path, monkeypatch):
    from adapter.harness import EngineLoaded
    name = _adapter(tmp_path, monkeypatch, "adapter_pre_engine",
                    "sys.modules['frappe'] = types.ModuleType('frappe')\n", "")
    monkeypatch.setenv("ADAPTER_HARNESS", f"{name}:make")
    try:
        with pytest.raises(EngineLoaded):
            make_harness()
        assert sys.modules[name].CALLS == []
    finally:
        sys.modules.pop("frappe", None)
        sys.modules.pop(name, None)


def test_make_harness_refuses_a_factory_that_loads_the_engine(tmp_path, monkeypatch):
    """lbl #523 C: the engine check runs again after the factory returns."""
    from adapter.harness import EngineLoaded
    name = _adapter(tmp_path, monkeypatch, "adapter_factory_engine", "",
                    "    sys.modules['frappe'] = types.ModuleType('frappe')\n")
    monkeypatch.setenv("ADAPTER_HARNESS", f"{name}:make")
    try:
        with pytest.raises(EngineLoaded):
            make_harness()
        assert sys.modules[name].CALLS == [1]
    finally:
        sys.modules.pop("frappe", None)
        sys.modules.pop(name, None)


def test_make_harness_never_calls_a_factory_whose_lookup_loaded_the_engine(tmp_path, monkeypatch):
    """Sam #523 review 4 Medium 1: a lazy module __getattr__ can load the engine while the factory is looked up, so the
    engine check runs again between the lookup and the call."""
    from adapter.harness import EngineLoaded
    name = _adapter(tmp_path, monkeypatch, "adapter_lazy_engine",
                    "def __getattr__(attr):\n    sys.modules['frappe'] = types.ModuleType('frappe')\n    return make\n",
                    "")
    monkeypatch.setenv("ADAPTER_HARNESS", f"{name}:lazy_make")
    try:
        with pytest.raises(EngineLoaded):
            make_harness()
        assert sys.modules[name].CALLS == []
    finally:
        sys.modules.pop("frappe", None)
        sys.modules.pop(name, None)
