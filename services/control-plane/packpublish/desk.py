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
import secrets
import unicodedata
from dataclasses import replace

from identity import IdentityError, PrincipalKind, Realm

from .canon import SUBJECT_RE
from .errors import PublishError
from .ports import DraftConflict, DraftRow, Signed
from .stepup import publish_binding, shown_changes, shown_digest, sign_off_binding, ticket_ref
from .workflow import Actor, PackPublisher, _check, _derive_id, _port, _stamp

COUNTRIES = ("SA", "AE", "EG", "QA")
# contracts/pack-publish-routes.json `formats` and `limits`: the screen refuses anything else, so it is not saved
_PART = "(0|[1-9][0-9]{0,8})"
FORMATS = {"country": re.compile(f"^({'|'.join(COUNTRIES)})$"), "draftId": re.compile("^[A-Za-z0-9_-]{1,64}$"),
           "packId": re.compile("^[a-z]{2}(_[a-z0-9]+)?$"), "version": re.compile(rf"^{_PART}\.{_PART}\.{_PART}$")}
MAX_NOTE, MAX_EVIDENCE, MAX_CHANGES = 200, 100, 10_000
_TICKET_REFUSED = {"IDN-065": "PP-013", "IDN-064": "PP-032"}  # any other identity code: the session itself


def _fits(name, v) -> bool:
    return isinstance(v, str) and FORMATS[name].fullmatch(v) is not None


def _note_ok(v) -> bool:
    return (isinstance(v, str) and 0 < len(v) <= MAX_NOTE and v == v.strip()
            and not any(unicodedata.category(c)[0] == "C" or unicodedata.category(c) in ("Zl", "Zp") for c in v))


def _actor(claims) -> Actor:
    return Actor(claims.subject, claims.token_id)


class PackDesk:
    def __init__(self, *, publisher: PackPublisher, drafts, identity, step_up, refusals, viewer_role: str | None = None):
        """`identity` is the IdentityService, `refusals(dict)` the platform security stream (best effort).
        `viewer_role` names the staff role that may read every draft and do nothing else, each read logged first; None
        (the default, until both founders have said yes to `platform_admin`, ADR-0150 item 3) lets only signers read."""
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

    def _different_people(self, signers: dict) -> None:
        """The accountant among `signers` (role -> staff id) is no founder under another account: not the one who signs
        here and not any other. By identity's own rule (links, shared verified channels), not by comparing two ids."""
        if "market_accountant" in signers:
            founders = {*_port("PP-032", self.idn.repo.founder_ids), *(i for r, i in signers.items() if r == "founder")}
            same = _port("PP-032", self.idn.same_human_as_any, signers["market_accountant"], founders)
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
        """The sign-offs that still count: made for exactly this draft, on record in the store, by a signer who still is one."""
        if not row.sign_offs:
            return ()
        try:
            shown, counted = shown_digest(row), self.pub.signers_on_record(row.draft)
        except PublishError as e:
            if e.code != "PP-023":
                raise
            return ()  # the first sign-off was for other evidence or another review
        return tuple(s for s in row.sign_offs if s.shown == shown and s.record["signerId"] in counted
                     and self._still_signs(row.draft.country, s))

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

    def _record(self, d, publish_id):
        """The stored record, or None when it is of another draft: one version and content can be proposed twice, with
        another kind of change, review, evidence or list of changes, and only one of the two went out."""
        def read():
            r = self.pub.store.get_record(publish_id)
            return r, (r["changeKind"], r["followUp"].get("reviewRef"), r["evidenceRefs"], r["diffDigest"]) == (
                d.change_kind, d.review_ref, [dict(e) for e in d.evidence_refs], d.diff_digest)
        record, ours = _port("PP-031", read)  # no record, or one that cannot be read, is no answer
        return record if ours else None

    # --- the acts ---------------------------------------------------------------------------------------------------
    def list_drafts(self, claims) -> dict:
        with self.noted("list", claims, None, None, []):
            staff = self._person(claims)
            reads_all, out, indexes = self._reads_all(staff), [], {}
            rows = _port("PP-031", self.drafts.all)
            if reads_all:
                read = [{"draftId": r.draft_id, "seq": r.seq} for r in rows]
                self._audit("drafts_read", secrets.token_hex(16), claims, drafts=read)  # each read is an entry of its own
            for row in rows:
                country = row.draft.country
                role = self._role(country, staff)
                if role or reads_all:
                    if country not in indexes:
                        indexes[country] = self._index(country)
                    out.append(self._view(row, role, indexes[country]))
            return {"me": {"staffId": staff.staff_id}, "drafts": sorted(out, key=lambda v: v["id"])}

    def _view(self, row, role, index) -> dict:
        d, landed = row.draft, self._landed(row.draft, index)
        record = self._record(d, landed[1]) if landed and landed[0] == "published" else None
        if landed and landed[0] == "published" and record is None:
            landed = None  # another draft went out: this one is still a draft, and every act on it is refused (PP-024)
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
        self.pub.signers_on_record(row.draft)  # PP-023: a corrected reference needs a new version, and costs no ticket
        standing = self._standing(row)
        others = {s.record["role"]: s.record["signerId"] for s in standing if s.record["signerId"] != staff.staff_id}
        _check(role not in others, "PP-016")
        self._different_people({**others, role: staff.staff_id})
        return staff, role, row, standing

    def sign_off(self, claims, draft_id, digest, ticket, signature: dict | None = None) -> dict:
        """One person's sign-off, in the role the roster gives them. `digest` is the one the browser made its ticket
        for: a draft that changed since is refused before the ticket is spent."""
        spent = []
        with self.noted("sign_off", claims, draft_id, ticket, spent):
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
            # writes the audit entries of this sign-off, and refuses without them
            record = self.pub.sign_off(row.draft, role=role, signer_id=staff.staff_id, mfa=mfa, signature=signature,
                                       actor=_actor(claims), draft_id=draft_id)
            signed = Signed(record, shown_digest(row), staff.session_version)
            self._save(row.seq, replace(row, seq=row.seq + 1, sign_offs=(*again[3], signed)))
            return {"status": "signed"}

    def _to_publish(self, claims, draft_id):
        _, _, row = self._open(claims, draft_id)
        done = self._published(row.draft)
        if done:
            return row, (), done
        standing = self._standing(row)
        try:
            self.pub.check_publish(row.draft, [s.record for s in standing], _actor(claims))
        except PublishError:
            done = self._published(row.draft)  # the other signer's publish can land between the two looks
            if done:
                return row, (), done
            raise
        self._different_people({s.record["role"]: s.record["signerId"] for s in standing})
        return row, standing, None

    def _published(self, d):
        """The publish id of exactly this draft, or None; PP-024 when its version and content went out from another
        one. A withdrawn version has none; `check_publish` refuses it."""
        landed = self._landed(d, self._index(d.country))
        if landed is None or landed[0] != "published":
            return None
        _check(self._record(d, landed[1]) is not None, "PP-024")
        return landed[1]

    def publish(self, claims, draft_id, digest, ticket) -> dict:
        """Publishes the draft both people signed. One of the two asks, with a ticket of their own."""
        spent = []
        with self.noted("publish", claims, draft_id, ticket, spent):
            row, standing, done = self._to_publish(claims, draft_id)
            if not done:
                binding = publish_binding(row, standing)
                _check(digest == binding[2], "PP-020")
                ref = self._spend(claims, ticket, binding, spent)["assertionRef"]
                again = self._to_publish(claims, draft_id)
                done = again[2]
                _check(again == (row, () if done else standing, done), "PP-025")
            if done:  # a retry, or the other signer was first
                return {"status": "published", "publishId": done, "replayed": True}
            try:
                # one ticket is one try: its own request id, so its own audit entry and publish id
                out = self.pub.publish("packs.publish:" + ref, row.draft, [s.record for s in standing],
                                       _actor(claims), draft_id=draft_id, step_up_ref=ref)
                return {"status": "published", "publishId": out["record"]["publishId"], "replayed": False}
            except PublishError as e:
                refused = e
            # the commit gave no clear answer, or the other signer was first: the index knows
            try:
                done = self._published(row.draft)
            except Exception as e:  # PP-024 is a clear answer: another draft with this content went out
                raise PublishError("PP-024" if getattr(e, "code", None) == "PP-024" else "PP-041") from None
            if done:
                return {"status": "published", "publishId": done, "replayed": True}
            raise refused

    def save_draft(self, claims, draft_id, *, expected_seq: int, notes: dict, **proposal) -> int:
        """Prepares a draft or replaces the one at `expected_seq`, which drops its sign-offs. `proposal` goes to
        `PackPublisher.draft`, so the diff people sign is always computed here. No route calls this (ADR-0150 item 9)."""
        with self.noted("save_draft", claims, draft_id, None, []):
            staff = self._person(claims)
            draft = self.pub.draft(**proposal)
            _check(self._role(draft.country, staff) is not None, "PP-010")
            _check(all(_fits(k, v) for k, v in (("draftId", draft_id), ("country", draft.country), ("packId", draft.pack_id),
                                                ("version", draft.version), ("version", draft.base_version))), "PP-001")
            _check(type(expected_seq) is int and expected_seq >= 0 and isinstance(notes, dict) and all(map(_note_ok, notes.values()))
                   and set(notes) == {e["id"] for e in draft.evidence_refs} and len(draft.evidence_refs) <= MAX_EVIDENCE
                   and len(draft.changes) <= MAX_CHANGES, "PP-001")
            old, index = _port("PP-031", self.drafts.get, draft_id), self._index(draft.country)
            if old is not None:
                _check(old.draft.country == draft.country and old.draft.pack_id == draft.pack_id, "PP-001")
                _check(self._landed(old.draft, index) is None, "PP-024")
            _check((old.seq if old else 0) == expected_seq, "PP-025")
            # One version and content is proposed once: the index could not say which of two drafts went out.
            _check(self._landed(draft, index) is None, "PP-024")
            _check(not any(r.draft_id != draft_id and r.draft.content_digest == draft.content_digest
                           for r in _port("PP-031", self.drafts.all)), "PP-001")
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

    def _audit(self, action, key, claims, row=None, **more) -> None:
        """Written before the change or the read it names; without it there is neither."""
        about = {} if row is None else {"draftId": row.draft_id, "countryCode": row.draft.country,
                                        "packId": row.draft.pack_id, "version": row.draft.version}
        entry = {"action": f"country_pack.{action}", "at": _stamp(self.pub.clock()), **about, **more,
                 "actor": {"kind": "staff", "subject": claims.subject, "tokenId": _actor(claims).token_ref}}
        _port("PP-030", self.pub.audit.write, "audit:" + _derive_id(key, action), entry)

    def _save(self, expected_seq, row) -> None:
        try:
            self.drafts.put(expected_seq, row)
        except DraftConflict:
            raise PublishError("PP-025") from None
        except Exception:  # it may have landed without its answer: the stored row says
            _check(_port("PP-041", self.drafts.get, row.draft_id) == row, "PP-041")

    @contextlib.contextmanager
    def noted(self, action, claims, draft_id, ticket, spent):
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
                               "draftId": draft_id if _fits("draftId", draft_id) else None,
                               "stepUpRef": ticket_ref(ticket), "stepUpSpent": bool(spent)})
            raise err from None
