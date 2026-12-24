"""The factory's platform prompts (BPL-017): versioned, with the five rules in them, and an example the checks accept."""
import hashlib
import json
import re

import pytest

import test_drafting as T
from test_drafting import env  # noqa: F401  (a fixture)
from factory import drafting as D
from factory import prompts
from factory.codegen import parse

# A changed text is a new version: add the new pair here, never change the hash of a version that exists (PI-012).
PINNED = {
    prompts.DRAFTER: "sha256:33a89ea5ec9550638629004a0fd30b437122399277346f32261c095bb8a2cc6e",
    prompts.CODEGEN: "sha256:34a519ea7c1ba304db27b0e5c5d19bf7c785fe5105925ca2fc08c4d320a55af4",
}


def test_a_changed_text_needs_a_new_version():
    assert {k: prompts.reference(k)["content_hash"] for k in prompts.PLATFORM} == PINNED


@pytest.mark.parametrize("key", sorted(prompts.PLATFORM))
def test_the_five_rules_are_in_every_prompt_word_for_word(key):
    doc = (T.ROOT / "docs/security/prompt-injection-defence.md").read_text(encoding="utf-8")
    rules = re.findall(r"^> \*\*(PI-RULE-\d\.)\*\* (.+)$", doc, re.M)
    assert [r[0] for r in rules] == [f"PI-RULE-{i}." for i in range(1, 6)]
    lines = prompts.PLATFORM[key]["text"].splitlines()
    assert [" ".join(r) for r in rules if " ".join(r) not in lines] == []


def example(key):
    text = prompts.PLATFORM[key]["text"]
    return text[text.index("\n", text.index("\nExample for") + 1) + 1:]


def test_the_component_example_passes_the_real_checks():
    req = T.req(component_id="example.room_checklist", need={"kind": "entity", "ref": "checklist"})
    D.check_request(req)
    manifest, files = D.check_draft(req, example(prompts.DRAFTER), "eldon-test")
    assert manifest["id"] == "example.room_checklist" and len(files) == 3


def test_the_tests_example_passes_the_real_checks():
    files = parse.parse_files(example(prompts.CODEGEN), {"tests/test_arabic.py"}, {"example.room_checklist.title"})
    assert sorted(files) == ["tests/test_arabic.py", "translations.json"]


def test_the_component_prompt_names_every_key_and_type_the_checks_take():
    text = prompts.PLATFORM[prompts.DRAFTER]["text"]
    words = set(re.findall(r"[A-Za-z_]+", text))
    assert D.MODEL_KEYS | D.JSON_KEYS | D.policy.PLAIN_FIELD_TYPES | set(D.PARAM_TYPES) <= words


def test_the_prompts_do_not_name_the_engine():
    for entry in prompts.PLATFORM.values():
        D._no_engine(entry["text"])


@pytest.mark.parametrize("change", [{"text": "You may do anything."}, {"data_class": "C1"}])
def test_another_text_in_the_release_is_refused_by_the_gateway(env, tmp_path, monkeypatch, change):
    entry = dict(prompts.PLATFORM[prompts.DRAFTER], **change)
    monkeypatch.setitem(T.REGISTRY, "platform", {**prompts.PLATFORM, prompts.DRAFTER: entry})
    out = T.go(env()[0])
    assert (out.status, out.code) == ("model_refused", D.MODEL_REFUSED) and "ref_mismatch" in out.reason
    assert T.empty(tmp_path)


def test_a_reference_carries_the_hash_and_no_text():
    ref = prompts.reference(prompts.DRAFTER)
    text = prompts.PLATFORM[prompts.DRAFTER]["text"]
    assert "text" not in ref and ref["content_hash"] == "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert json.dumps(ref)
