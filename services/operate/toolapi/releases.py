"""Published tool sets: the store, and the only way back out of it (OPR-021; Q-140; ADR-0116 items 5 and 8, Proposed).

A release is one checked plan revision of one tenant: the Blueprint, its compiled artifact, the registry and manifests its
tools were made with, and the signed tool set (`signing.py`). Nothing in the store is trusted. `Releases.open` needs the
pin `{revision, blueprintHash, artifactHash, inputsHash, setDigest}` that the build state machine sealed in its own log,
and gives nothing unless all parts match it, with the artifact's id and whole `integrity` block, and the signature is one
of a trusted key, for this tenant, revision and set. A changed or missing part, another key, tenant or revision, no trusted key and a store
or key service that is down all raise `PlanRefused("stored")`. Asked before every use; nothing is kept."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import sys
from pathlib import Path

_BLUEPRINT = Path(__file__).resolve().parents[2] / "blueprint"
for _p in (str(_BLUEPRINT), str(_BLUEPRINT / "diff")):
    if _p not in sys.path:
        sys.path.append(_p)  # last: that folder has a `metrics` package too, and this service's own must win

from bpdiff.model import blueprint_hash  # type: ignore  # noqa: E402
from compiler.artifact import ALGORITHM, content_hash  # type: ignore  # noqa: E402

from .result import canonical  # noqa: E402
from .signing import load_signed_set  # noqa: E402

PARTS = {"blueprint", "artifact", "registry", "manifests", "toolSet"}


class PlanRefused(Exception):
    """`reason`: assistant_tools, assistant_instructions, tools or stored. `assistants`: the ids meant. `codes`: rule codes
    and pointers for our own log, never text of the plan."""

    def __init__(self, reason: str, codes=(), assistants=()):
        super().__init__(reason)
        self.reason, self.codes, self.assistants = reason, tuple(codes), tuple(assistants)


def codes_of(issues) -> list:
    return sorted({f"{i.code} {getattr(i, 'path', None) or getattr(i, 'pointer', '')}".strip() for i in issues})


def _inputs_hash(release: dict) -> str:
    """Of the registry and the manifests: the signed set records only what they say about risk classes."""
    text = canonical({"registry": release["registry"], "manifests": release["manifests"]})
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def pin_of(release: dict) -> dict:
    header = release["toolSet"]["header"]
    return {"revision": header["blueprintRevision"], "blueprintHash": blueprint_hash(release["blueprint"]),
            "artifactHash": content_hash(release["artifact"]), "inputsHash": _inputs_hash(release), "setDigest": header["setDigest"]}


class ReleaseStore:
    """One sqlite file, one row per tenant and pin; each call opens its own connection. Like `dedup.py` a local store: in
    production this is a table in the tenant's database (the plan is business data at rest). Rows are only added: the host
    removes old ones, but never the row of the live plan or of an apply that is not settled."""

    def __init__(self, path: str):
        self._path = str(path)
        os.close(os.open(self._path, os.O_CREAT | os.O_RDWR, 0o600))
        os.chmod(self._path, 0o600)
        self._run("CREATE TABLE IF NOT EXISTS releases (tenant TEXT NOT NULL, pin TEXT NOT NULL, body TEXT NOT NULL, "
                  "PRIMARY KEY (tenant, pin))")

    def _run(self, sql: str, args=()):
        c = sqlite3.connect(self._path, timeout=10, isolation_level=None)
        try:
            c.execute("PRAGMA synchronous=FULL")
            return c.execute(sql, args).fetchone()
        finally:
            c.close()

    def put(self, tenant_id: str, pin: str, body: str) -> None:
        self._run("INSERT OR REPLACE INTO releases VALUES (?,?,?)", (tenant_id, pin, body))

    def get(self, tenant_id: str, pin: str):
        row = self._run("SELECT body FROM releases WHERE tenant=? AND pin=?", (tenant_id, pin))
        return row[0] if row else None


class Releases:
    def __init__(self, store, verifier, trusted_keys: frozenset, *, live_pin=None, audit=None):
        """`trusted_keys`: from reviewed configuration, never from a record. `live_pin(tenant_id)`:
        `BuildStateMachine.live_release`. `audit(record)` gets every refusal."""
        self._store, self._verifier, self._trusted, self._live_pin = store, verifier, trusted_keys, live_pin
        self._audit = audit

    def record(self, action: str, tenant_id, **more) -> None:
        if self._audit is not None:
            try:
                self._audit({"action": action, "tenant": tenant_id, **more})
            except Exception:  # noqa: BLE001 - an audit that fails never turns a refusal into a yes
                pass

    def put(self, tenant_id: str, release: dict) -> dict:
        """Store a release, read it back through every check, and return its pin."""
        pin = pin_of(release)
        self._store.put(tenant_id, _name(pin), json.dumps(release, ensure_ascii=False, allow_nan=False))
        self.open(tenant_id, pin)
        return pin

    def open(self, tenant_id: str, pin: dict) -> dict:
        """The stored release behind `pin`, or `PlanRefused("stored")`."""
        try:
            found = self._open(tenant_id, pin)
        except PlanRefused as e:
            codes = e.codes
        except Exception as e:  # noqa: BLE001 - whatever cannot be read or checked is refused
            codes = (f"unreadable {type(e).__name__}",)
        else:
            return found
        self.record("toolset.stored_refused", tenant_id, codes=list(codes))
        raise PlanRefused("stored", codes)

    def _open(self, tenant_id, pin):
        body = self._store.get(tenant_id, _name(pin))
        if body is None:
            raise PlanRefused("stored", ["missing"])
        release = json.loads(body)
        if set(release) != PARTS:
            raise PlanRefused("stored", ["parts"])
        if blueprint_hash(release["blueprint"]) != pin["blueprintHash"]:
            raise PlanRefused("stored", ["blueprint"])
        # `content_hash` leaves out these two, so they are compared whole. The full check ran at publish (`publish.py`).
        artifact, own = release["artifact"], pin["artifactHash"]
        if content_hash(artifact) != own or artifact.get("artifactId") != "art_" + own[7:39] \
                or artifact.get("integrity") != {"algorithm": ALGORITHM, "contentHash": own, "signature": None}:
            raise PlanRefused("stored", ["artifact"])
        if _inputs_hash(release) != pin["inputsHash"]:
            raise PlanRefused("stored", ["inputs"])
        _, issues = load_signed_set(release["toolSet"], self._verifier, tenant_id=tenant_id, blueprint_revision=pin["revision"],
                                    expected_digest=pin["setDigest"], trusted_keys=self._trusted, registry=release["registry"],
                                    manifests=release["manifests"], compiled=release["artifact"])
        if issues:
            raise PlanRefused("stored", codes_of(issues))
        return release

    def live(self, tenant_id: str) -> dict:
        """`{"tools", "locations"}` of the tenant's live plan: what `ToolCallService` and the authorizer may work with."""
        try:
            pin = self._live_pin(tenant_id)
        except Exception as e:  # noqa: BLE001 - no live plan, a log that fails its check, no source at all
            self.record("toolset.stored_refused", tenant_id, codes=["no_live_release"])
            raise PlanRefused("stored", ["no_live_release"]) from e
        release = self.open(tenant_id, pin)
        return {"tools": release["toolSet"]["set"]["tools"], "locations": release["blueprint"].get("locations") or []}


def _name(pin: dict) -> str:
    return hashlib.sha256(canonical(pin).encode("utf-8")).hexdigest()
