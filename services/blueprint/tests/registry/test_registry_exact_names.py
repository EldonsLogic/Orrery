"""BPL-017: admission takes an id, a version and a capability only in the exact form the contract gives. Anything else is
refused, never trimmed. Covered: the manifest's id and version, each capability it provides, each component and capability it
requires, and the component named as its replacement (`PLACES`)."""
import copy

import pytest

from registry import Registry
from registry_helpers import codes, fixture_manifest, variant

ENDS = {"line feed": "\n", "carriage return": "\r", "both": "\r\n", "space": " ", "tab": "\t", "no-break space": "\u00a0",
        "next line": "\u0085", "line separator": "\u2028", "ideographic space": "\u3000", "zero width space": "\u200b"}


def _id(m, change):
    m["id"] = change(m["id"])


def _version(m, change):
    m["version"] = change(m["version"])


def _provided(m, change):
    m["provides"][-1]["capability"] = change(m["provides"][-1]["capability"])


def _required_component(m, change):
    m["requires"] = [{"component": "core.party", "versionRange": "*"}, {"component": change("core.item"), "versionRange": "*"}]


def _required_capability(m, change):
    m["requires"] = [{"capability": change("core.item.manage"), "versionRange": "*"}]


def _replaced_by(m, change):
    m["lifecycle"] = {"status": "deprecated", "migrationNote": "Use the other one.", "replacedBy": change("core.item")}


PLACES = {"/id": _id, "/version": _version, "/provides/0/capability": _provided, "/requires/1/component": _required_component,
          "/requires/0/capability": _required_capability, "/lifecycle/replacedBy": _replaced_by}


def _with(place, change):
    m = fixture_manifest("sales.quote")
    m["provides"] = m["provides"][:1]
    PLACES[place](m, change)
    return m


@pytest.mark.parametrize("place", PLACES)
def test_the_exact_form_is_admitted(place):
    reg = Registry.from_manifests([_with(place, lambda v: v)])
    assert reg.ok and reg.list_components() == ["sales.quote"]


@pytest.mark.parametrize("end", ENDS.values(), ids=ENDS)
@pytest.mark.parametrize("place", PLACES)
def test_a_line_end_or_a_space_of_any_kind_is_refused(place, end):
    for change in (lambda v: v + end, lambda v: end + v):
        reg = Registry.from_manifests([_with(place, change)])
        assert codes(reg.errors) == ["REG-001"] and reg.list_components() == []
        assert [i.message.split(":")[0] for i in reg.errors] == [place]


@pytest.mark.parametrize("digit", ["\u0661", "\u06f1", "\uff11"], ids=["Arabic", "Persian", "full width"])
def test_a_version_takes_only_the_digits_0_to_9(digit):
    for version in (f"1{digit}.0.0", f"0.1{digit}.0", f"0.1.1{digit}"):
        reg = Registry.from_manifests([variant(version=version)])
        assert codes(reg.errors) == ["REG-001"] and reg.list_components() == []


def test_versions_the_contract_allows_stay_admitted():
    for version in ("0.0.0", "10.20.30", "1.0.0-rc.1", "1.0.0+build.5", "1.0.0-rc.1+build.5"):
        assert Registry.from_manifests([variant(version=version)]).versions("core.item") == [version]


def test_a_refused_manifest_does_not_touch_the_exact_one():
    good = fixture_manifest("core.item")
    for key in ("id", "version"):
        bad = copy.deepcopy(good)
        bad[key] += "\n"
        reg = Registry.from_manifests([good, bad])
        assert reg.versions("core.item") == ["0.1.0"] and reg.get("core.item", "0.1.0") == good
        assert codes(reg.errors) == ["REG-001"]


def test_every_finding_stays_on_one_line():
    m = fixture_manifest("core.item")
    m["id"] += "\n"
    m["version"] += "\n"
    m["provides"][0]["capability"] += "\n"
    reg = Registry.from_manifests([m])
    assert len(reg.errors) == 3
    assert all("\n" not in str(i) and i.subject == "manifest[0]" for i in reg.errors)
