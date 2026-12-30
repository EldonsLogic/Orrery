"""In-memory fakes for tests only. Never import from production code."""
from __future__ import annotations

import base64
import copy
import json
import threading

from .canon import signoff_challenge
from .ports import DraftConflict


class FakeTrustedSigners:
    def __init__(self, accountants: dict, founders: dict):
        self.accountants, self.founders = accountants, founders  # {(market, id): name}, {id: login}

    def accountant_name(self, market, signer_id):
        return self.accountants.get((market, signer_id))

    def founder_login(self, signer_id):
        return self.founders.get(signer_id)


def _client_data(statement_digest: str) -> str:
    cd = {"type": "webauthn.get", "challenge": signoff_challenge(statement_digest), "origin": "https://staff.example.test"}
    return base64.urlsafe_b64encode(json.dumps(cd, sort_keys=True).encode()).rstrip(b"=").decode()


def fake_signature(signer_id: str, statement_digest: str) -> dict:
    return {"format": "webauthn.get.v1", "credentialId": "cred-" + signer_id.replace(":", "-").ljust(16, "x"),
            "authenticatorData": "A" * 49, "clientDataJSON": _client_data(statement_digest), "signature": "fake" + signer_id.replace(":", "-") + statement_digest[7:]}


class FakeSignerVerifier:
    def verify(self, signer_id, statement_digest, signature, key_env):
        if signature is None:
            return key_env != "production"  # Q-652: only the publisher key alone, and only outside production
        return signature == fake_signature(signer_id, statement_digest)


class FakeAuditStore:
    def __init__(self):
        self.entries, self.fail = {}, False

    def write(self, audit_id, entry):
        if self.fail:
            raise OSError("audit down")
        if {**self.entries.setdefault(audit_id, copy.deepcopy(entry)), "at": None} != {**entry, "at": None}:
            raise ValueError("same audit id, another body")


def _atomic(fn):
    """The compare and the write are one step, as the ports ask."""
    def locked(self, *a):
        with self.lock:
            return fn(self, *a)
    return locked


class FakePackStore:
    def __init__(self):
        self.lock = threading.Lock()
        self.indexes, self.records, self.requests, self.change_records = {}, {}, {}, {}
        self.bindings = {}

    def latest_index(self, country):
        return self.indexes.get(country)

    def get_request(self, request_id):
        r = self.requests.get(request_id)
        return None if r is None else (r[0], copy.deepcopy(r[1]))

    def draft_binding(self, statement_digest):
        return copy.deepcopy(self.bindings.get(statement_digest))

    @_atomic
    def bind_draft(self, statement_digest, binding):
        self.bindings.setdefault(statement_digest, {"binding": copy.deepcopy(binding), "signers": []})
        return self.draft_binding(statement_digest)

    @_atomic
    def count_signer(self, statement_digest, binding, signer_id):
        held = self.bindings.get(statement_digest)
        if held is not None and held["binding"] == binding and signer_id not in held["signers"]:
            held["signers"].append(signer_id)
        return self.draft_binding(statement_digest)

    def get_record(self, publish_id):
        return copy.deepcopy(self.records.get(publish_id))

    @_atomic
    def commit_publish(self, country, expected_seq, record, index_bytes, request_id, fingerprint, result):
        cur = self.indexes.get(country)
        if (json.loads(cur)["indexSeq"] if cur else 0) != expected_seq or request_id in self.requests:
            raise RuntimeError("conflict")
        self.records[record["publishId"]] = copy.deepcopy(record)  # before the index: reads take no lock here
        self.indexes[country] = index_bytes
        self.requests[request_id] = (fingerprint, copy.deepcopy(result))

    @_atomic
    def commit_change(self, country, expected_seq, change_record, index_bytes, request_id, fingerprint, result):
        cur = self.indexes.get(country)
        if (json.loads(cur)["indexSeq"] if cur else 0) != expected_seq or request_id in self.requests:
            raise RuntimeError("conflict")
        self.indexes[country] = index_bytes
        self.change_records[change_record["id"]] = copy.deepcopy(change_record)
        self.requests[request_id] = (fingerprint, copy.deepcopy(result))


class FakeDraftStore:
    def __init__(self):
        self.lock = threading.Lock()
        self.rows = {}

    def get(self, draft_id):
        return copy.deepcopy(self.rows.get(draft_id))

    def all(self):
        return [copy.deepcopy(r) for r in self.rows.values()]

    @_atomic
    def put(self, expected_seq, row):
        cur = self.rows.get(row.draft_id)
        if (cur.seq if cur else 0) != expected_seq:
            raise DraftConflict
        self.rows[row.draft_id] = copy.deepcopy(row)
