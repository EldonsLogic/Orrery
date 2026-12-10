"""OPR-015 owed item (design section 9 and 13): a consent records the consent text version and language.

A consent without a valid text version or with a language outside LOCALES cannot show what the user agreed to
(PDPL accountability), so the channel refuses it as `no_consent`, like a consent without an id."""
import dataclasses

import pytest
from channel_helpers import Rig, note

from channels import LOCALES, Consent

KEY = ("t1", "u1", "push", "notifications")


def _with(r, **fields):
    r.consent._rows[KEY] = dataclasses.replace(r.consent._rows[KEY], **fields)


def _push(r):
    return [d for d in r.svc.notify(note()) if d.channel == "push"][0]


def test_consent_carries_text_version_and_language():
    names = {f.name for f in dataclasses.fields(Consent)}
    assert {"text_version", "language"} <= names
    c = Consent("c", "t1", "u1", "push", "notifications", 1.0)
    assert (c.text_version, c.language) == (None, None)  # unset by default, so a store must fill them


def test_valid_text_version_and_language_send():
    r = Rig()
    r.opt_in("push")
    row = r.consent._rows[KEY]
    assert row.text_version and row.language in LOCALES
    assert _push(r).status == "sent"


@pytest.mark.parametrize("version", [None, "", "bad version!", 7, "x" * 129])
def test_missing_or_malformed_text_version_refuses(version):
    r = Rig()
    r.opt_in("push")
    _with(r, text_version=version)
    d = _push(r)
    assert (d.status, d.reason) == ("refused", "no_consent") and r.push.sent == []


@pytest.mark.parametrize("language", [None, "", "fr", "AR", "ar-SA", 1])
def test_language_outside_locales_refuses(language):
    r = Rig()
    r.opt_in("push")
    _with(r, language=language)
    d = _push(r)
    assert (d.status, d.reason) == ("refused", "no_consent") and r.push.sent == []


@pytest.mark.parametrize("language", LOCALES)
def test_consent_in_either_locale_counts_for_any_notification_locale(language):
    # the consent language is what the user read, not the language of later notifications
    r = Rig()
    r.opt_in("push")
    _with(r, language=language)
    other = "ar" if language == "en" else "en"
    d = [d for d in r.svc.notify(note(locale=other)) if d.channel == "push"][0]
    assert d.status == "sent"


def test_revoked_consent_still_refuses_as_revoked_when_record_is_complete():
    r = Rig()
    r.opt_in("push")
    r.consent.revoke(*KEY, 2.0)
    d = _push(r)
    assert (d.status, d.reason) == ("refused", "consent_revoked")


def test_incomplete_consent_refusal_is_audited_with_its_consent_id():
    r = Rig()
    r.opt_in("push")
    _with(r, text_version=None)
    _push(r)
    row = [e for e in r.audit_log if e["outcome"] == "no_consent"][0]
    assert row["consent_id"] == r.consent._rows[KEY].consent_id


def test_revoked_and_incomplete_consent_reports_revoked():
    r = Rig()
    r.opt_in("push")
    r.consent.revoke(*KEY, 2.0)
    _with(r, language=None)
    d = _push(r)
    assert (d.status, d.reason) == ("refused", "consent_revoked")


# Partner review of #666 at a41363ec.
class _LyingStr(str):
    def __eq__(self, other):
        return True

    __hash__ = str.__hash__


@pytest.mark.parametrize("field,value", [("language", _LyingStr("fr")), ("text_version", _LyingStr("v1"))])
def test_str_subclass_in_consent_record_refuses(field, value):  # L3: exact str only, as _finite does for numbers
    r = Rig()
    r.opt_in("push")
    _with(r, **{field: value})
    d = _push(r)
    assert (d.status, d.reason) == ("refused", "no_consent") and r.push.sent == []


def test_fake_grant_requires_text_version_and_language():  # L1: a test must state what the user saw
    from fakes import MemoryConsentStore
    with pytest.raises(TypeError):
        MemoryConsentStore().grant("t1", "u1", "push", "notifications", 1.0)


def test_fake_store_keeps_history_and_unique_ids():  # L2: a re-grant is a new row with a new id
    from fakes import MemoryConsentStore
    s = MemoryConsentStore()
    ids = [s.grant("t1", "u1", c, "notifications", 1.0, text_version="v1", language="en").consent_id
           for c in ("push", "whatsapp", "push")]
    assert len(set(ids)) == 3 and len(s.history) == 3
    assert s.latest("t1", "u1", "push", "notifications").consent_id == ids[2]
    s.revoke("t1", "u1", "push", "notifications", 2.0)
    latest = s.latest("t1", "u1", "push", "notifications")
    assert latest.revoked_at == 2.0 and (latest.text_version, latest.language, latest.granted_at) == ("v1", "en", 1.0)
