"""The staff desk of pack publishing (WEB-050, ADR-0150, Tier 3 compliance): who may see a draft, sign it, publish it.

`PackPublisher` holds the rules of a sign-off and of a publish, but takes the signer, the role and the step-up from its
caller. This is that caller, and it takes none of them from a request:
- the person is a verified staff session, the role is what the reviewed roster gives that person for the draft's country;
- every sign-off and every publish spends its own ticket, bound to what the person was shown (`stepup.py`);
- a sign-off counts only while the draft is what its signer was shown and the signer still counts;
- the index says whether a version is published, never the draft row, so a retry or a lost answer never publishes twice.
Everything is asked again after the ticket is spent. Fail closed: any error refuses."""
from __future__ import annotations

import contextlib
import json
import re
import unicodedata
from dataclasses import replace

from identity import IdentityError, PrincipalKind, Realm

from .canon import SUBJECT_RE
from .errors import PublishError
from .ports import DraftConflict, DraftRow, Signed
from .stepup import publish_binding, shown_changes, shown_digest, sign_off_binding, ticket_ref
from .workflow import Actor, PackPublisher, _check, _derive_id, _port, _stamp

COUNTRIES = ("SA", "AE", "EG", "QA")
DRAFT_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")  # one path segment of a gateway route
MAX_NOTE = 200
_TICKET_REFUSED = {"IDN-065": "PP-013", "IDN-064": "PP-032"}  # any other identity code: the session itself


def _note_ok(v) -> bool:
    return (isinstance(v, str) and 0 < len(v) <= MAX_NOTE and v == v.strip()
            and not any(unicodedata.category(c)[0] == "C" or unicodedata.category(c) in ("Zl", "Zp") for c in v))


def _actor(claims) -> Actor:
    """The token id as a contract `ref`: identity's ids are URL-safe base64 and can begin with `-` or `_`, a `ref` cannot."""
    return Actor(claims.subject, "jti:" + claims.token_id)


class PackDesk:
    def __init__(self, *, publisher: PackPublisher, drafts, identity, step_up, refusals, viewer_role: str | None = None):
        """`identity` is the IdentityService, `refusals(dict)` the platform security stream (best effort).
        `viewer_role` names the staff role that may read every draft and do nothing else; None (the default, until the
        founders answer the question in ADR-0150) lets nobody read but the people on the roster."""
        self.pub, self.drafts, self.idn = publisher, drafts, identity
        self.step_up, self.refusals, self.viewer_role = step_up, refusals, viewer_role

    # --- who is asking -------------------------------------------------------------------------------------------
    def _person(self, claims):
        """The staff row of a live staff session of a person who signed in with MFA."""
        try:
            self.idn.require_human(claims)
            staff = self.idn.repo.get_staff(claims.subject)
        except IdentityError:
            raise PublishError("PP-017") from None
        except Exception:
            raise PublishError("PP-032") from None
        _check(claims.realm is Realm.STAFF and claims.tenant is None and claims.mfa_satisfied is True
               and self._counts(staff, claims.session_version), "PP-017")
        return staff

    @staticmethod
    def _counts(staff, session_version) -> bool:
        return (staff is not None and staff.active is True and staff.kind is PrincipalKind.HUMAN
                and staff.session_version == session_version)

    def _role(self, country, staff):
        """The one role the roster gives this person for this country, or None. A founder needs the roster and identity
        to agree, and whoever either of them calls a founder is never the accountant."""
        founder = bool(_port("PP-032", self.pub.trusted.founder_login, staff.staff_id))
        if founder or staff.founder:
            return "founder" if founder and staff.founder is True else None
        named = _port("PP-032", self.pub.trusted.accountant_name, country, staff.staff_id)
        return "market_accountant" if named else None

    def _reads_all(self, staff) -> bool:
        """The permission `packs.view`: a signer reads the drafts of the countries they sign for, the viewer role
        (when one is named) reads all. Refuses everybody else before anything about a draft is said."""
        if self.viewer_role is not None:
            try:
                if self.viewer_role in self.idn.staff_roles_of(staff.staff_id):
                    return True
            except Exception:
                pass  # no answer gives no right; a signer goes on
        _check(any(self._role(c, staff) for c in COUNTRIES), "PP-017")
        return False

    def _different_people(self, a, b) -> None:
        """By identity's own rule (links, shared verified channels), not by comparing two ids."""
        same = _port("PP-032", self.idn.same_human_as_any, a, (b,))
        _check(same is not True, "PP-011")
        _check(same is False, "PP-032")

    # --- the draft -------------------------------------------------------------------------------------------------
    def _open(self, claims, draft_id):
        """(staff, role, row). A draft this person may not read answers like one that does not exist."""
        staff = self._person(claims)
        reads_all = self._reads_all(staff)
        row = _port("PP-031", self.drafts.get, draft_id) if isinstance(draft_id, str) else None
        role = self._role(row.draft.country, staff) if row else None
        _check(row is not None and (role or reads_all), "PP-020")
        _check(role is not None, "PP-010")
        self.pub._recheck_draft(row.draft)
        return staff, role, row

    def _standing(self, row) -> tuple:
        """The sign-offs that still count."""
        shown = shown_digest(row)
        return tuple(s for s in row.sign_offs if s.shown == shown and self._still_signs(row.draft.country, s))

    def _still_signs(self, country, s) -> bool:
        staff = _port("PP-032", self.idn.repo.get_staff, s.record["signerId"])
        return self._counts(staff, s.session_version) and self._role(country, staff) == s.record["role"]

    def _index(self, country) -> dict:
        raw = _port("PP-031", self.pub.store.latest_index, country)
        return json.loads(raw) if raw else {"published": [], "withdrawn": []}

    @staticmethod
    def _landed(d, index):
        """("published", publishId), ("withdrawn", None) or None, by the exact content."""
        for state in ("published", "withdrawn"):
            for e in index[state]:
                if (e["version"], e["contentDigest"]) == (d.version, d.content_digest):
                    return state, e.get("publishId")
        return None

    # --- the acts ---------------------------------------------------------------------------------------------------
    def list_drafts(self, claims) -> dict:
        with self._noted("list", claims, None, None, []):
            staff = self._person(claims)
            reads_all, out, indexes = self._reads_all(staff), [], {}
            for row in _port("PP-031", self.drafts.all):
                country = row.draft.country
                role = self._role(country, staff)
                if role or reads_all:
                    if country not in indexes:
                        indexes[country] = self._index(country)
                    out.append(self._view(row, role, indexes[country]))
            return {"me": {"staffId": staff.staff_id}, "drafts": sorted(out, key=lambda v: v["id"])}

    def _view(self, row, role, index) -> dict:
        d, landed = row.draft, self._landed(row.draft, index)
        record = _port("PP-031", self.pub.store.get_record, landed[1]) if landed and landed[1] else None
        base = (d.base_version, d.base_digest)
        return {"id": row.draft_id, "country": d.country, "packId": d.pack_id, "version": d.version,
                "baseVersion": d.base_version, "baseDigest": d.base_digest, "changeKind": d.change_kind,
                "reviewRef": d.review_ref, "statementDigest": d.statement_digest,
                "evidence": [{**e, "note": dict(row.notes)[e["id"]]} for e in d.evidence_refs],
                "changes": shown_changes(d), "myRole": role, "status": landed[0] if landed else "draft",
                "basePublished": any((e["version"], e["contentDigest"]) == base for e in index["published"]),
                "publishedAt": record["publishedAt"] if record else None,
                # what was published stays as it was signed; before that only sign-offs that count are shown
                "signOffs": [{"role": s.record["role"], "signerId": s.record["signerId"], "signedAt": s.record["signedAt"],
                              "signerName": s.record.get("name") or s.record["founderLogin"]}
                             for s in (row.sign_offs if landed else self._standing(row))]}

    def _to_sign(self, claims, draft_id):
        staff, role, row = self._open(claims, draft_id)
        _check(self._landed(row.draft, self._index(row.draft.country)) is None, "PP-024")
        standing = self._standing(row)
        for s in standing:
            if s.record["signerId"] != staff.staff_id:
                self._different_people(staff.staff_id, s.record["signerId"])
                _check(s.record["role"] != role, "PP-016")
        return staff, role, row, standing

    def sign_off(self, claims, draft_id, digest, ticket, signature: dict | None = None) -> dict:
        """One person's sign-off, in the role the roster gives them. `digest` is the one the browser made its ticket
        for: a draft that changed since is refused before the ticket is spent."""
        spent = []
        with self._noted("sign_off", claims, draft_id, ticket, spent):
            staff, role, row, standing = self._to_sign(claims, draft_id)
            binding = sign_off_binding(row, role)
            _check(digest == binding[2], "PP-020")
            if any(s.record["signerId"] == staff.staff_id for s in standing):
                return {"status": "signed"}  # a retry: it is there and it counts
            if self.pub.key_env == "production":  # Q-652: the signer's own key, which identity cannot check yet
                _check(signature is not None and self.step_up.method == "webauthn", "PP-014")
            mfa = self._spend(claims, ticket, binding, spent)
            again = self._to_sign(claims, draft_id)
            _check((again[1], again[2]) == (role, row), "PP-025")
            record = self.pub.sign_off(row.draft, role=role, signer_id=staff.staff_id, mfa=mfa, signature=signature)
            d = row.draft
            self._audit("sign_off", mfa["assertionRef"], claims, row, statementDigest=d.statement_digest, role=role,
                        contentDigest=d.content_digest, stepUpRef=mfa["assertionRef"])
            signed = Signed(record, shown_digest(row), staff.session_version)
            self._save(row.seq, replace(row, seq=row.seq + 1, sign_offs=(*again[3], signed)))
            return {"status": "signed"}

    def _to_publish(self, claims, draft_id):
        _, _, row = self._open(claims, draft_id)
        landed = self._landed(row.draft, self._index(row.draft.country))
        if landed:
            _check(landed[0] == "published", "PP-021")
            return row, (), landed[1]
        standing = self._standing(row)
        self.pub.check_publish(row.draft, [s.record for s in standing], _actor(claims))
        self._different_people(*(s.record["signerId"] for s in standing))
        return row, standing, None

    def publish(self, claims, draft_id, digest, ticket) -> dict:
        """Publishes the draft both people signed. One of the two asks, with a ticket of their own."""
        spent = []
        with self._noted("publish", claims, draft_id, ticket, spent):
            row, standing, done = self._to_publish(claims, draft_id)
            if done:  # a retry, or the other signer was first
                return {"status": "published", "publishId": done, "replayed": True}
            binding = publish_binding(row, standing)
            _check(digest == binding[2], "PP-020")
            ref = self._spend(claims, ticket, binding, spent)["assertionRef"]
            _check(self._to_publish(claims, draft_id) == (row, standing, None), "PP-025")
            try:
                # one ticket is one try: its own request id, so its own audit entry and publish id
                out = self.pub.publish("packs.publish:" + ref, row.draft, [s.record for s in standing],
                                       _actor(claims), step_up_ref=ref)
                return {"status": "published", "publishId": out["record"]["publishId"], "replayed": False}
            except PublishError as e:
                if e.code != "PP-041":
                    raise
            # the commit gave no clear answer (or the other signer won): the index knows
            try:
                landed = self._landed(row.draft, self._index(row.draft.country))
            except Exception:
                landed = None
            _check(landed and landed[0] == "published", "PP-041")
            return {"status": "published", "publishId": landed[1], "replayed": True}

    def save_draft(self, claims, draft_id, *, expected_seq: int, notes: dict, **proposal) -> int:
        """Prepares a draft or replaces the one at `expected_seq`, which drops its sign-offs. `proposal` goes to
        `PackPublisher.draft`, so the diff people sign is always computed here. No route calls this (ADR-0150 item 8)."""
        with self._noted("save_draft", claims, draft_id, None, []):
            staff = self._person(claims)
            draft = self.pub.draft(**proposal)
            _check(self._role(draft.country, staff) is not None, "PP-010")
            _check(isinstance(draft_id, str) and DRAFT_ID.fullmatch(draft_id) and type(expected_seq) is int
                   and expected_seq >= 0 and isinstance(notes, dict) and all(map(_note_ok, notes.values()))
                   and set(notes) == {e["id"] for e in draft.evidence_refs}, "PP-001")
            old = _port("PP-031", self.drafts.get, draft_id)
            if old is not None:
                _check(old.draft.country == draft.country and old.draft.pack_id == draft.pack_id, "PP-001")
                _check(self._landed(old.draft, self._index(draft.country)) is None, "PP-024")
            _check((old.seq if old else 0) == expected_seq, "PP-025")
            row = DraftRow(draft_id, expected_seq + 1, draft, tuple(sorted(notes.items())), ())
            self._audit("draft_saved", f"{draft_id}:{row.seq}:{claims.token_id}:{shown_digest(row)}", claims, row,
                        contentDigest=draft.content_digest, statementDigest=draft.statement_digest,
                        signOffsDropped=len(old.sign_offs) if old else 0)
            self._save(expected_seq, row)
            return row.seq

    # --- writing, paying, noting --------------------------------------------------------------------------------------
    def _spend(self, claims, ticket, binding, spent) -> dict:
        try:
            mfa = self.step_up.spend(claims, ticket, binding)
        except IdentityError as e:
            raise PublishError(_TICKET_REFUSED.get(e.code, "PP-017")) from None
        except Exception:
            raise PublishError("PP-032") from None
        spent.append(True)
        return mfa

    def _audit(self, action, key, claims, row, **more) -> None:
        """Written before the change it names; without it there is no change."""
        d = row.draft
        entry = {"action": f"country_pack.{action}", "at": _stamp(self.pub.clock()), "draftId": row.draft_id,
                 "countryCode": d.country, "packId": d.pack_id, "version": d.version, **more,
                 "actor": {"kind": "staff", "subject": claims.subject, "tokenId": _actor(claims).token_id}}
        _port("PP-030", self.pub.audit.write, "audit:" + _derive_id(key, action), entry)

    def _save(self, expected_seq, row) -> None:
        try:
            self.drafts.put(expected_seq, row)
        except DraftConflict:
            raise PublishError("PP-025") from None
        except Exception:  # it may have landed without its answer: the stored row says
            _check(_port("PP-041", self.drafts.get, row.draft_id) == row, "PP-041")

    @contextlib.contextmanager
    def _noted(self, action, claims, draft_id, ticket, spent):
        """Every refusal leaves one note with the ticket's reference and whether it was spent. An error nobody expected
        is refused as an unknown outcome."""
        try:
            yield
        except Exception as e:
            err = e if isinstance(e, PublishError) else PublishError("PP-041")
            subject = getattr(claims, "subject", None)
            with contextlib.suppress(Exception):
                self.refusals({"at": self.pub.clock(), "action": action, "code": err.code,
                               "subject": subject if isinstance(subject, str) and SUBJECT_RE.match(subject) else None,
                               "draftId": draft_id if isinstance(draft_id, str) and DRAFT_ID.fullmatch(draft_id) else None,
                               "stepUpRef": ticket_ref(ticket), "stepUpSpent": bool(spent)})
            raise err from None
