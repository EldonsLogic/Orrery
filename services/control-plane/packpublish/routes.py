"""What a staff route of pack publishing hands to the desk and answers (ADR-0150 item 7). Not a server: the gateway
checks the token (`verify_staff_human_token`), registers the routes and passes the verified claims and the raw body.

A body is `{digest, ticket}`, for a sign-off also `signature`. Any other field, such as a role, a signer or a country, is
not read. An answer is `(status, body)`; a refusal carries the code alone and the screen has the sentence for it."""
from __future__ import annotations

import json

from .errors import PublishError

MAX_BODY = 16_384
_STATUS = {"PP-001": 400, "PP-010": 403, "PP-013": 403, "PP-014": 403, "PP-017": 403,
           "PP-030": 503, "PP-031": 503, "PP-032": 503, "PP-041": 503}


def _once(pairs) -> dict:
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("a field appears twice")
    return out


def _read(raw) -> tuple:
    try:
        if not isinstance(raw, bytes) or len(raw) > MAX_BODY:
            raise ValueError
        body = json.loads(raw.decode("utf-8"), object_pairs_hook=_once)
        digest, ticket, signature = body["digest"], body["ticket"], body.get("signature")
        if not isinstance(digest, str) or not isinstance(ticket, str) or not isinstance(signature, (dict, type(None))):
            raise ValueError
    except Exception:
        raise PublishError("PP-001") from None
    return digest, ticket, signature


def _answer(fn) -> tuple:
    try:
        return 200, fn()
    except PublishError as e:
        return _STATUS.get(e.code, 409), {"code": e.code}


class PackRoutes:
    def __init__(self, desk):
        self.desk = desk

    def list(self, claims) -> tuple:
        return _answer(lambda: self.desk.list_drafts(claims))

    def _body(self, action, claims, draft_id, raw) -> tuple:
        with self.desk.noted(action, claims, draft_id, None, []):  # a body that cannot be read leaves a note, too
            return _read(raw)

    def sign_off(self, claims, draft_id, raw) -> tuple:
        return _answer(lambda: self.desk.sign_off(claims, draft_id, *self._body("sign_off", claims, draft_id, raw)))

    def publish(self, claims, draft_id, raw) -> tuple:
        return _answer(lambda: self.desk.publish(claims, draft_id, *self._body("publish", claims, draft_id, raw)[:2]))
