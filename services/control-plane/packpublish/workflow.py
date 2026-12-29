"""Staff country-pack publishing workflow for one pack version (CMP-038 slice 2, Tier 3 compliance).

draft -> diff -> two sign-offs -> publish (record plus next index entry), and a one-founder rollback that the pin
registry carries out.
Deterministic and fail closed: any refusal or port error raises `PublishError` and publishes nothing, except that a last
write without a clear answer may have landed (`PP-041`; `PP-031` in `apply_change`). A sign-off that fails after its
audit entry can leave the references of its version fixed, and with `PP-031` its signer may count. The workflow
moves and signs data; it never computes, converts or interprets a tax value (ADR-0031). Contract:
contracts/country-pack-store.md."""
from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from . import canon
from .canon import DIGEST_RE, REF_RE, SUBJECT_RE, TOKEN_ID_RE, canonical, digest
from .changerecord import validate_change_record
from .errors import PublishError

STEP_UP_SECONDS = 300
CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
ROLES = ("market_accountant", "founder")


@dataclass(frozen=True)
class Actor:
    subject: str  # staff-realm subject (never an email)
    token_id: str  # the bare id identity gave the token: URL-safe base64

    @property
    def token_ref(self) -> str:
        """The token id as a contract `ref`: a bare id can begin with `-` or `_` (about one in 32), a `ref` cannot."""
        return "jti:" + self.token_id


@dataclass(frozen=True)
class Draft:
    country: str
    pack_id: str
    component_id: str
    version: str
    base_version: str
    base_digest: str
    base_files: dict  # path -> the exact bytes the changes are counted from
    files: dict  # path -> exact stored bytes
    changes: tuple  # the field-level diff against the base, each classed statutory or product_choice
    diff_digest: str
    content_digest: str
    change_kind: str
    review_ref: str | None
    evidence_refs: tuple
    statement_digest: str


@dataclass(frozen=True)
class Change:
    """A withdrawal, floor raise or follow-up closure, bound to the exact index it was proposed against."""
    country: str
    kind: str
    target: dict
    reason_ref: str
    base_seq: int
    base_index_digest: str
    statement_digest: str


KINDS = ("withdrawal", "floor_raise", "follow_up_closure")
TARGET_KEYS = {"withdrawal": "version", "floor_raise": "version", "follow_up_closure": "publishId"}


def _change_statement(country, kind, target, reason_ref, base_index_digest) -> str:
    return digest(canonical({"op": "pack_change", "countryCode": country, "kind": kind, "target": target,
                             "reasonRef": reason_ref, "baseIndexDigest": base_index_digest}))


def _references(d: Draft) -> dict:
    """What the first sign-off fixes besides the statement: the references, with the content they belong to."""
    return {"contentDigest": d.content_digest, "reviewRef": d.review_ref, "evidenceRefs": [dict(r) for r in d.evidence_refs]}


def _version_key(d: Draft) -> str:
    """Where the store keeps the references of a version, whatever its content and its kind of change."""
    return digest(canonical({"op": "pack_references", "countryCode": d.country, "packId": d.pack_id, "version": d.version}))


def _version_references(d: Draft) -> dict:
    return {"reviewRef": d.review_ref, "evidenceRefs": [dict(r) for r in d.evidence_refs]}


def _t(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _stamp(now: int) -> str:
    return datetime.fromtimestamp(now, tz=__import__("datetime").timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _derive_id(request_id: str, tag: str) -> str:
    n = int.from_bytes(hashlib.sha256(f"seshna.packpublish.{tag}\n{request_id}".encode()).digest()[:16], "big")
    return "".join(CROCKFORD[(n >> (5 * i)) & 31] for i in reversed(range(26)))


def _check(cond, code):
    if not cond:
        raise PublishError(code)


def _port(code, fn, *args):
    try:
        return fn(*args)
    except PublishError:
        raise
    except Exception:
        raise PublishError(code) from None


def _closed(fn):
    """Any unexpected exception from a public call is a refusal, never a crash or a partial result."""
    def wrapper(*a, **k):
        try:
            return fn(*a, **k)
        except PublishError:
            raise
        except Exception:
            raise PublishError("PP-001") from None
    wrapper.__name__, wrapper.__doc__ = fn.__name__, fn.__doc__
    return wrapper


class PackPublisher:
    def __init__(self, *, trusted, verifier, audit, store, clock: Callable[[], int], key_env: str, kid: str,
                 product_choice_paths: dict, rollbacks=None):
        _check(key_env in ("production", "staging", "dev") and isinstance(kid, str) and kid, "PP-001")
        self.trusted, self.verifier, self.audit, self.store, self.clock = trusted, verifier, audit, store, clock
        self.key_env, self.kid = key_env, kid
        self.rollbacks = rollbacks  # `packupgrade.emergency.EmergencyRollback`; without it `rollback_pin` refuses
        self.paths = {k: frozenset(v) for k, v in product_choice_paths.items()}

    # 1. draft -----------------------------------------------------------------------------------------------
    @_closed
    def draft(self, *, base_files: dict, edits: list, evidence_refs: list, new_version: str,
              change_kind: str = "scheduled", review_ref: str | None = None) -> Draft:
        canon.semver(new_version)  # refused before it goes into the files; `_build` checks everything else
        new = canon.parse_files(base_files)
        for e in edits:
            canon.apply_edit(new, e)
        for f in ("pack.json", "manifest.json"):
            if "version" in new[f] or f == "pack.json":
                new[f]["version"] = new_version
        files = {p: canonical(v) + b"\n" for p, v in new.items()}
        return self._build(dict(base_files), files, new_version, change_kind, review_ref, evidence_refs)

    def _evidence(self, refs) -> tuple:
        ok = isinstance(refs, list) and refs and all(
            isinstance(r, dict) and set(r) == {"id", "sha256"} and isinstance(r["id"], str) and REF_RE.match(r["id"])
            and isinstance(r["sha256"], str) and DIGEST_RE.match(r["sha256"]) for r in refs)
        _check(ok and len({canonical(r) for r in refs}) == len(refs), "PP-001")
        return tuple(sorted((dict(r) for r in refs), key=lambda r: r["id"]))

    def _build(self, base_files, files, version, kind, review_ref, evidence_refs) -> Draft:
        """The only way to a draft, for `draft` and for each recheck. Every rule about a draft is here, and everything
        that can be computed from the two sets of bytes is computed."""
        base, new = canon.parse_files(base_files), canon.parse_files(files)
        ident = {k: base["pack.json"].get(k) for k in ("packId", "countryCode", "componentId", "version")}
        _check(all(isinstance(v, str) for v in ident.values()), "PP-002")
        _check(canon.semver(version) > canon.semver(ident["version"]), "PP-021")
        _check(kind in ("scheduled", "urgent") and (review_ref is not None) == (kind == "urgent"), "PP-022")
        _check(review_ref is None or (isinstance(review_ref, str) and REF_RE.match(review_ref)), "PP-022")
        refs = self._evidence(evidence_refs)
        # one form only, so no reader finds another value in the same bytes
        _check(set(new) == set(base) and all(files[f] == canonical(v) + b"\n" for f, v in new.items()), "PP-002")
        for f in ("pack.json", "manifest.json"):
            want = {k: base[f][k] for k in canon.IDENTITY if k in base[f]}
            if "version" in want or f == "pack.json":
                want["version"] = version
            _check({k: new[f][k] for k in canon.IDENTITY if k in new[f]} == want, "PP-002")
        country, pack_id = ident["countryCode"], ident["packId"]
        changes = tuple(canon.diff(base, new, self.paths.get(country, frozenset())))
        cd, dd = canon.content_digest(country, pack_id, version, files), digest(canonical(list(changes)))
        stmt = digest(canonical({"packId": pack_id, "version": version, "contentDigest": cd, "diffDigest": dd,
                                 "changeKind": kind}))
        base_cd = canon.content_digest(country, pack_id, ident["version"], base_files)
        return Draft(country, pack_id, ident["componentId"], version, ident["version"], base_cd, base_files, files,
                     changes, dd, cd, kind, review_ref, refs, stmt)

    def _recheck_draft(self, d: Draft) -> Draft:
        """Make the draft again from its bytes, with every rule of `draft`. Anything else than the same draft is refused:
        one that was changed, one that was put together by hand, or one whose product choices are listed otherwise now.
        Returns the draft made again. It shares nothing with the one that was given, and a step uses only this one."""
        try:
            d = copy.deepcopy(d)
            again = self._build(d.base_files, d.files, d.version, d.change_kind, d.review_ref, list(d.evidence_refs))
            same = type(d) is Draft and again == d and digest(canonical(list(d.changes))) == again.diff_digest
        except Exception:
            raise PublishError("PP-020") from None
        _check(same and d.country in ("SA", "AE", "EG", "QA"), "PP-020")
        return again

    # 2. sign-off --------------------------------------------------------------------------------------------
    @_closed
    def sign_off(self, draft: Draft, *, role: str, signer_id: str, mfa: dict, signature: dict | None = None,
                 actor: Actor | None = None, draft_id: str | None = None) -> dict:
        """One sign-off in the record's format. mfa: {assertionRef, method, authTime} from the step-up. The first one
        fixes the evidence and the review reference of the version; to correct one after that takes a new version. `actor`
        is the signer's own session and `draft_id` the desk's draft: the audit trail names both."""
        draft = self._recheck_draft(draft)
        if actor is not None:
            self._check_actor(actor)
            _check(actor.subject == signer_id, "PP-001")
        so = self._signoff(draft, f"signoff:{draft.pack_id}:{draft.version}:{signer_id}", role, signer_id, mfa, signature)
        self._bind_references(draft, so, actor, draft_id)
        return so

    @_closed
    def signers_on_record(self, draft: Draft) -> list:
        """Whose sign-offs of this draft the store counts, and nothing written. PP-023 when the first sign-off fixed other
        references: nobody can sign this draft any more, and the desk asks before it takes a step-up (ADR-0150)."""
        self._check_open(draft)
        held = _port("PP-031", self.store.draft_binding, draft.statement_digest)
        if held is None:
            return []
        self._check_binding(held, _references(draft), [])
        return held["signers"]

    def _check_open(self, d: Draft) -> None:
        """Refuses `PP-023` when an earlier sign-off fixed other references for this version."""
        held = _port("PP-031", self.store.draft_binding, _version_key(d))
        if held is not None:
            self._check_binding(held, _version_references(d), [])

    def _bind_references(self, d: Draft, so: dict, actor: Actor | None, draft_id: str | None) -> None:
        """Comes after every check of the sign-off, so a refused signer fixes nothing. The writes, in this order: the
        audit trail gets its entry `country_pack.sign_off`, the store fixes the references, for the version and for this
        draft, and only then it counts the signer. So without that entry nothing is fixed and nobody counts, and `publish`
        refuses. What was asked for
        (`.requested`) and why it did not go through (`.refused`, one entry per reason) point to the same request; an entry
        `country_pack.sign_off` with such a refusal counts once the same request has gone through. Who signs again after
        an outage names the same references: the first ones stay fixed. The store counts a person, not each single
        sign-off: who counts for a draft still counts when a later try of the same person fails. The trail alone does not
        always show who counts, because a refusal that could not be written is missing from it: the store's
        `draft_binding` says it."""
        want, sid = _references(d), so["signerId"]
        entry = {"action": "country_pack.sign_off.requested", "countryCode": d.country, "packId": d.pack_id,
                 "version": d.version, "statementDigest": d.statement_digest, **want, "role": so["role"],
                 "stepUpRef": so["mfa"]["assertionRef"], "actor": {"kind": "staff", "subject": sid}}
        if actor is not None:
            entry["actor"]["tokenId"] = actor.token_ref
        if draft_id is not None:
            entry["draftId"] = draft_id
        request = "audit:" + _derive_id(digest(canonical(entry)), "signoff")  # without the time: a retry is one entry

        def outcome(tag, **more):
            self.audit.write("audit:" + _derive_id(request, tag),
                             {**entry, **more, "requestedAuditId": request, "at": _stamp(self.clock())})
        _port("PP-030", self.audit.write, request, {**entry, "at": so["signedAt"]})
        try:
            self._check_open(d)  # before the entry, so that only a sign-off of the same moment gets one and is refused
            _port("PP-030", lambda: outcome("signoff.done", action="country_pack.sign_off"))
            shared = _version_references(d)
            self._check_binding(_port("PP-031", self.store.bind_draft, _version_key(d), shared), shared, [])
            self._check_binding(_port("PP-031", self.store.bind_draft, d.statement_digest, want), want, [])
            self._check_binding(_port("PP-031", self.store.count_signer, d.statement_digest, want, sid), want, [sid])
        except PublishError as e:
            try:
                outcome(f"signoff.refused.{e.code}", action="country_pack.sign_off.refused", reason=e.code)
            except Exception:
                pass  # the refusal stands and says what to do; a request without an outcome does not count
            raise

    def _check_counted(self, d: Draft, sign_offs: list) -> None:
        """Both sign-offs are on record in the store, for exactly the references of this draft and of its version."""
        self._check_binding(_port("PP-031", self.store.draft_binding, _version_key(d)), _version_references(d), [])
        self._check_binding(_port("PP-031", self.store.draft_binding, d.statement_digest), _references(d),
                            [s["signerId"] for s in sign_offs])

    @staticmethod
    def _check_binding(held, want: dict, signers: list) -> None:
        """`held` is what the store has for this draft: the same references, and each of `signers` on record."""
        _check(held is not None, "PP-026")
        _check(isinstance(held, dict) and set(held) == {"binding", "signers"} and isinstance(held["binding"], dict)
               and isinstance(held["signers"], list) and all(isinstance(s, str) for s in held["signers"]), "PP-031")
        _check(held["binding"] == want, "PP-023")
        _check(set(signers) <= set(held["signers"]), "PP-026")

    def _signoff(self, d, ref: str, role: str, signer_id: str, mfa: dict, signature: dict | None) -> dict:
        """`d` is a Draft or a Change: both carry `country` and `statement_digest`."""
        _check(role in ROLES and isinstance(signer_id, str) and SUBJECT_RE.match(signer_id), "PP-001")
        _check(isinstance(mfa, dict) and set(mfa) == {"assertionRef", "method", "authTime"}
               and isinstance(mfa["assertionRef"], str) and REF_RE.match(mfa["assertionRef"])
               and mfa["method"] in ("totp", "webauthn") and isinstance(mfa["authTime"], str), "PP-013")
        so = {"role": role, "signerId": signer_id, "signedAt": _stamp(self.clock()),
              "statementDigest": d.statement_digest,
              "mfa": {**mfa, "boundTo": {"signerId": signer_id, "statementDigest": d.statement_digest}}}
        if role == "market_accountant":
            name = _port("PP-031", self.trusted.accountant_name, d.country, signer_id)
            _check(isinstance(name, str) and name.strip(), "PP-010")
            so.update(name=name, market=d.country, signOffRef=ref)
        else:
            login = _port("PP-031", self.trusted.founder_login, signer_id)
            _check(isinstance(login, str) and login, "PP-010")
            so["founderLogin"] = login
        if signature is not None:
            so["signerSignature"] = copy.deepcopy(signature)
        self._check_signoff(d, so)
        return so

    def _check_signoff(self, d: Draft, so: dict) -> None:
        role, sid = so["role"], so["signerId"]
        if role == "market_accountant":
            _check(so.get("market") == d.country and _port("PP-031", self.trusted.accountant_name, d.country, sid), "PP-010")
            _check(_port("PP-031", self.trusted.founder_login, sid) is None, "PP-010")  # a founder is not the accountant
        else:
            _check(bool(_port("PP-031", self.trusted.founder_login, sid)), "PP-010")
        _check(so["statementDigest"] == d.statement_digest and so["mfa"]["boundTo"] ==
               {"signerId": sid, "statementDigest": d.statement_digest}, "PP-015")
        try:
            gap = (_t(so["signedAt"]) - _t(so["mfa"]["authTime"])).total_seconds()
        except (ValueError, KeyError, TypeError):
            raise PublishError("PP-013") from None
        _check(0 <= gap <= STEP_UP_SECONDS, "PP-013")
        sig = so.get("signerSignature")
        if self.key_env == "production":  # Q-652: each signer's own WebAuthn credential
            _check(sig is not None and so["mfa"]["method"] == "webauthn", "PP-014")
        _check(_port("PP-031", self.verifier.verify, sid, d.statement_digest, sig, self.key_env) is True, "PP-014")

    # 4. publish ---------------------------------------------------------------------------------------------
    @_closed
    def check_publish(self, draft: Draft, sign_offs: list, actor: Actor) -> None:
        """Every refusal `publish` can give before it writes, and nothing written: the desk asks before it takes a
        step-up, so a publish that cannot work costs nobody a code (ADR-0150)."""
        draft = self._recheck_draft(draft)
        now = self._check_pair(draft, sign_offs, actor)
        self._check_counted(draft, sign_offs)
        raw = _port("PP-031", self.store.latest_index, draft.country)
        self._next_index(draft, json.loads(raw) if raw else None, raw, "0" * 26, now)

    @_closed
    def publish(self, request_id: str, draft: Draft, sign_offs: list, actor: Actor, *, draft_id: str | None = None,
                step_up_ref: str | None = None) -> dict:
        """Returns {record, index, auditId, replayed}. Both sign-offs have to be on record in the store for
        exactly these references. Audit is written before the store changes (Q-656) and names the desk's draft and the
        publisher's own step-up when there are any. PP-041 means the commit gave no clear answer: it may have landed."""
        self._check_request_actor(request_id, actor)
        draft, sign_offs = copy.deepcopy((draft, sign_offs))  # one state for the request, the checks and the record
        try:
            references = digest(canonical(_references(draft)))
        except Exception:
            raise PublishError("PP-020") from None
        fp = digest(canonical({"op": "publish", "statement": draft.statement_digest, "references": references,
                               "actor": [actor.subject, actor.token_id], "signOffs": list(sign_offs)}))
        done = self._replay(request_id, fp)
        if done:
            return done
        draft = self._recheck_draft(draft)
        now = self._check_pair(draft, sign_offs, actor)
        self._check_counted(draft, sign_offs)
        raw = _port("PP-031", self.store.latest_index, draft.country)
        prev = json.loads(raw) if raw else None
        publish_id, audit_id = _derive_id(request_id, "publish"), "audit:" + _derive_id(request_id, "audit")
        index, predecessor = self._next_index(draft, prev, raw, publish_id, now)
        record = {
            "v": 1, "typ": "country_pack_version", "kid": self.kid, "keyEnv": self.key_env, "publishId": publish_id,
            "publishedAt": _stamp(now), "publishedBy": actor.subject, "packId": draft.pack_id,
            "countryCode": draft.country, "componentId": draft.component_id, "version": draft.version,
            "contentDigest": draft.content_digest, "files": canon.file_entries(draft.files), "predecessor": predecessor,
            "supersedes": None, "changeKind": draft.change_kind,
            "followUp": {"required": True, "reviewRef": draft.review_ref} if draft.change_kind == "urgent"
            else {"required": False},
            "diffDigest": draft.diff_digest, "evidenceRefs": [dict(r) for r in draft.evidence_refs],
            "signOffs": sorted((copy.deepcopy(s) for s in sign_offs), key=lambda s: s["role"]),
        }
        entry = {"action": "country_pack.publish", "at": record["publishedAt"], "countryCode": draft.country,
                 "packId": draft.pack_id, "version": draft.version, **_references(draft),
                 "publishId": publish_id, "indexSeq": index["indexSeq"],
                 "actor": {"kind": "staff", "subject": actor.subject, "tokenId": actor.token_ref}}
        entry.update({k: v for k, v in (("draftId", draft_id), ("stepUpRef", step_up_ref)) if v is not None})
        _port("PP-030", self.audit.write, audit_id, entry)  # failure: refuse, index untouched
        result = {"record": record, "index": index, "auditId": audit_id, "replayed": False}
        _port("PP-041", self.store.commit_publish, draft.country, index["indexSeq"] - 1, record,
              canonical(index), request_id, fp, result)
        return copy.deepcopy(result)

    def _check_pair(self, d, sign_offs, actor) -> int:
        """Exactly one accountant and one founder, two people, two step-ups, the actor one of them. Returns now."""
        _check(isinstance(sign_offs, list) and len(sign_offs) == 2 and all(isinstance(s, dict) for s in sign_offs)
               and sorted(s.get("role") for s in sign_offs) == sorted(ROLES), "PP-012")
        _check(len({s["signerId"] for s in sign_offs}) == 2, "PP-011")
        _check(len({s["mfa"]["assertionRef"] for s in sign_offs}) == 2, "PP-013")
        _check(actor.subject in {s["signerId"] for s in sign_offs}, "PP-012")
        for s in sign_offs:
            self._check_signoff(d, s)
        now = self.clock()
        _check(all(_t(s["signedAt"]) <= _t(_stamp(now)) for s in sign_offs), "PP-013")
        return now

    def _check_request_actor(self, request_id, actor):
        _check(isinstance(request_id, str) and REF_RE.match(request_id), "PP-001")
        self._check_actor(actor)

    @staticmethod
    def _check_actor(actor):
        _check(isinstance(actor, Actor) and SUBJECT_RE.match(actor.subject) and TOKEN_ID_RE.match(actor.token_id), "PP-001")

    def _replay(self, request_id, fp):
        prior = _port("PP-031", self.store.get_request, request_id)
        if prior is None:
            return None
        _check(prior[0] == fp, "PP-040")
        return {**prior[1], "replayed": True}

    def _next_index(self, d: Draft, prev, raw, publish_id, now):
        pub, wd = (prev["published"], prev["withdrawn"]) if prev else ([], [])
        known = sorted(pub + wd, key=lambda e: canon.semver(e["version"]))
        top = known[-1] if known else None
        open_ids = set(prev["followUpOpen"]) if prev else set()
        # PP-063 first: an open urgent follow-up blocks a republish. After its closure the same version still fails
        # PP-021 below, since there is no supersedes or republish path yet; intended until that path lands
        # (country-pack-store.md assumption 12).
        _check(not any(e["version"] == d.version and e["publishId"] in open_ids for e in pub), "PP-063")
        _check(top is None or canon.semver(d.version) > canon.semver(top["version"]), "PP-021")
        _check(top is None or (top["version"], top["contentDigest"]) == (d.base_version, d.base_digest), "PP-021")
        index = {
            "v": 1, "typ": "country_pack_index", "kid": self.kid, "keyEnv": self.key_env, "countryCode": d.country,
            "indexSeq": prev["indexSeq"] + 1 if prev else 1, "predecessorDigest": digest(raw) if prev else None,
            "issuedAt": _stamp(now),
            "published": [*pub, {"version": d.version, "contentDigest": d.content_digest, "publishId": publish_id}],
            "withdrawn": list(wd), "floor": prev["floor"] if prev else d.version,
            "followUpOpen": [*(prev["followUpOpen"] if prev else []), *([publish_id] if d.change_kind == "urgent" else [])],
            "changeRecords": [],
        }
        pred = {"version": top["version"], "contentDigest": top["contentDigest"]} if top else None
        return index, pred

    # 5. one company goes back to an older version ------------------------------------------------------------
    @_closed
    def rollback_pin(self, request_id: str, *, tenant_id: str, country: str, target_version: str, expected_version: str,
                     actor: Actor, step_up_ref: str, reason_ref: str, approval_ref: str) -> dict:
        """One founder, a fresh step-up spent on exactly this move, and a written reason (Q-655, Q-948). The pin registry
        checks, audits and writes it (`packupgrade/emergency.py`, ADR-0166); nothing here writes a pin. Returns the
        registry's answer as it is: `moved`, `current` or `refused` with its code. PP-041: the answer was lost and the
        pin may have moved; the same request can be sent again and never moves it twice."""
        self._check_request_actor(request_id, actor)
        _check(self.rollbacks is not None, "PP-031")
        return _port("PP-041", lambda: self.rollbacks.roll_back(
            request_id, tenant_id=tenant_id, country=country, to_version=target_version,
            expected_version=expected_version, step_up_ref=step_up_ref, reason_ref=reason_ref, approval_ref=approval_ref,
            actor={"kind": "staff", "subject": actor.subject, "tokenId": actor.token_ref}))

    # 6. change records: withdrawal, floor raise, follow-up closure ----------------------------------------------
    @_closed
    def propose_change(self, *, kind: str, country: str, target: dict, reason_ref: str) -> Change:
        """Validates the change against the latest index and binds it to that index. Per-market only: a change
        names a country and a version or publish id, never a tenant."""
        key = TARGET_KEYS.get(kind)
        _check(key is not None and country in ("SA", "AE", "EG", "QA") and isinstance(target, dict)
               and set(target) == {key} and isinstance(target[key], str)
               and isinstance(reason_ref, str) and REF_RE.match(reason_ref), "PP-001")
        raw = _port("PP-031", self.store.latest_index, country)
        _check(raw is not None, "PP-060")
        self._apply_to_index(json.loads(raw), kind, dict(target), reason_ref)  # refuses a target that is not allowed
        base = digest(raw)
        return Change(country, kind, dict(target), reason_ref, json.loads(raw)["indexSeq"], base,
                      _change_statement(country, kind, target, reason_ref, base))

    @staticmethod
    def _apply_to_index(idx: dict, kind: str, target: dict, reason_ref: str) -> dict:
        """The next index body (without seq, digest or change records). Withdrawals stay forever, the floor only
        goes up, and an open follow-up is closed only by its own change."""
        pub, wd = list(idx["published"]), list(idx["withdrawn"])
        floor, open_fu = idx["floor"], list(idx["followUpOpen"])
        if kind == "follow_up_closure":
            _check(target["publishId"] in open_fu, "PP-060")
            open_fu.remove(target["publishId"])
        else:
            hit = next((e for e in pub if e["version"] == target["version"]), None)
            _check(hit is not None, "PP-060")  # unpublished, unknown or already withdrawn
            if kind == "withdrawal":
                _check(len(pub) > 1, "PP-060")  # never leave a market with nothing to pin to
                pub.remove(hit)
                wd.append({"version": hit["version"], "contentDigest": hit["contentDigest"], "reasonRef": reason_ref})
                open_fu = [p for p in open_fu if p != hit["publishId"]]  # a withdrawn version is no longer reviewable
            else:
                _check(canon.semver(target["version"]) > canon.semver(floor), "PP-060")
                floor = target["version"]
        return {**idx, "published": pub, "withdrawn": wd, "floor": floor, "followUpOpen": open_fu}

    @_closed
    def sign_change(self, change: Change, *, role: str, signer_id: str, mfa: dict, signature: dict | None = None) -> dict:
        self._recheck_change(change)
        return self._signoff(change, f"signoff:{change.statement_digest[7:39]}:{signer_id}", role, signer_id, mfa, signature)

    def _recheck_change(self, c: Change) -> None:
        ok = (isinstance(c, Change) and c.kind in KINDS and c.country in ("SA", "AE", "EG", "QA")
              and isinstance(c.target, dict) and set(c.target) == {TARGET_KEYS[c.kind]}
              and c.statement_digest == _change_statement(c.country, c.kind, c.target, c.reason_ref, c.base_index_digest))
        _check(ok, "PP-020")

    @_closed
    def apply_change(self, request_id: str, change: Change, sign_offs: list, actor: Actor) -> dict:
        """Same two-person rule as a publish. Returns {changeRecord, index, auditId, replayed}; audit first."""
        self._check_request_actor(request_id, actor)
        _check(isinstance(change, Change), "PP-001")
        change, sign_offs = copy.deepcopy((change, sign_offs))  # one state for the request, the checks and the record
        fp = digest(canonical({"op": "change", "statement": change.statement_digest,
                               "actor": [actor.subject, actor.token_id], "signOffs": list(sign_offs)}))
        done = self._replay(request_id, fp)
        if done:
            return done
        self._recheck_change(change)
        now = self._check_pair(change, sign_offs, actor)
        raw = _port("PP-031", self.store.latest_index, change.country)
        _check(raw is not None and digest(raw) == change.base_index_digest, "PP-061")
        idx = json.loads(raw)
        new = self._apply_to_index(idx, change.kind, change.target, change.reason_ref)
        change_id, audit_id = "change:" + _derive_id(request_id, "change"), "audit:" + _derive_id(request_id, "audit")
        rec = {"v": 1, "typ": "country_pack_change_record", "id": change_id, "kind": change.kind,
               "countryCode": change.country, "target": dict(change.target), "reasonRef": change.reason_ref,
               "baseIndexSeq": idx["indexSeq"], "baseIndexDigest": change.base_index_digest,
               "statementDigest": change.statement_digest, "requestedBy": actor.subject, "recordedAt": _stamp(now),
               "signOffs": sorted((copy.deepcopy(s) for s in sign_offs), key=lambda s: s["role"])}
        index = {**new, "indexSeq": idx["indexSeq"] + 1, "predecessorDigest": change.base_index_digest,
                 "issuedAt": _stamp(now), "kid": self.kid, "keyEnv": self.key_env,
                 "changeRecords": [{"id": change_id, "kind": change.kind, "sha256": digest(canonical(rec))}]}
        validate_change_record(rec)  # fail closed before audit or store change
        _port("PP-030", self.audit.write, audit_id, {
            "action": f"country_pack.change.{change.kind}", "at": rec["recordedAt"], "countryCode": change.country,
            "changeId": change_id, "target": dict(change.target), "indexSeq": index["indexSeq"],
            "actor": {"kind": "staff", "subject": actor.subject, "tokenId": actor.token_ref}})
        result = {"changeRecord": rec, "index": index, "auditId": audit_id, "replayed": False}
        _port("PP-031", self.store.commit_change, change.country, idx["indexSeq"], rec, canonical(index),
              request_id, fp, result)
        return copy.deepcopy(result)
