"""The signed HTTP route of the public pages (WEB-061; wire rules in web/public/README.md, "Gateway wire rules").

A WSGI application. Nothing here listens or reads a setting. In this order: the shape of the request, the key id and the
time, the body, the signature over its bytes as they came, and only then the adapter, which spends the request id before
it looks at a field. A refusal has a status and an empty body; its reason and the request id are in one log line, which
names no ref, link number or secret.

Before anything hosts it, every box of "Before anything hosts the route" in docs/runbooks/public-gateway-keys.md is
ticked. In short, the host:
- puts it at the root of an https origin and passes path, body and the four headers on as they came;
- keeps its clock in step;
- ends a read in which nothing arrives after 5 seconds. The route ends a body that takes longer than that in all, but
  cannot interrupt a single read;
- closes a connection whose body was not read, so the rest of it is never taken for the next request;
- limits how many calls an address may make. The route reads no body before the key id and the time fit and limits its
  own log lines, and limits no calls;
- serves more calls at once in each process than may wait for payments (`most_waiting` of the adapter, 8), and ends a
  call that hangs;
- brings the alerts of the adapter to a person.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import threading
import time
from typing import Any, Callable, Iterable, Mapping

from .adapter import OPERATIONS, PublicLinks, RequestRefused
from .store import PublicLinksUnavailable

_log = logging.getLogger(__name__)
MAX_BODY = 2048
WINDOW_S = 60
READ_S = 5.0  # for the whole body; the page gives up after as long
LINES_A_MINUTE = 60  # for calls nobody has signed, per process: so many with status 401 and so many with any other
LEAST_CHARACTERS = 16  # different ones in a secret; 32 random bytes as base64url have about 31 and practically never under 16
_PUBLISHED = "gateway-port-test-vector-secret-not-a-real-key0"  # gateway-port.vectors.json: anyone can read it
_PATH = re.compile(r"/public-links/v1/([a-z-]{1,32})")
_JSON = re.compile(r"application/json(\s*;\s*charset=\"?utf-8\"?)?", re.IGNORECASE)
_KEY_ID = re.compile(r"[A-Za-z0-9_-]{1,16}")
_SECRET = re.compile(r"[A-Za-z0-9_-]{43,}")
_REQUEST_ID = re.compile(r"[A-Za-z0-9_-]{22}")
_REASONS = {200: "OK", 400: "Bad Request", 401: "Unauthorized", 404: "Not Found", 405: "Method Not Allowed",
            408: "Request Timeout", 411: "Length Required", 413: "Content Too Large", 415: "Unsupported Media Type",
            503: "Service Unavailable"}


class _Refused(Exception):
    """Before the signature was found good, so the caller may be anyone."""

    def __init__(self, status: int, reason: str) -> None:
        super().__init__(reason)
        self.status, self.reason = status, reason


def _once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    found = dict(pairs)
    if len(found) != len(pairs):  # `json` keeps the last one and says nothing
        raise ValueError("a name twice")
    return found


def _parsed(text: str | bytes) -> Any:
    """None for anything that is not JSON in UTF-8 with every name once."""
    try:
        return json.loads(text if isinstance(text, str) else text.decode("utf-8"), object_pairs_hook=_once)
    except (ValueError, RecursionError):
        return None


class GatewayKeys:
    """The secrets the pages of one environment may sign with, by key id: `{"prod-1": "<secret>"}`, two of them while a
    key is being changed (docs/runbooks/public-gateway-keys.md). Every id is the environment's name, a hyphen and a number,
    so a key set of another environment is refused at the start, and so is a secret that is no random value."""

    def __init__(self, text: str, *, environment: str) -> None:
        named = isinstance(environment, str) and re.fullmatch(r"[a-z0-9]{1,12}", environment)
        found = _parsed(text)
        if not (named and isinstance(found, dict) and found and len(set(map(str, found.values()))) == len(found) and all(
                _KEY_ID.fullmatch(key_id) and re.fullmatch(rf"{environment}-[1-9][0-9]*", key_id)
                and isinstance(secret, str) and _SECRET.fullmatch(secret)
                and secret != _PUBLISHED and len(set(secret)) >= LEAST_CHARACTERS for key_id, secret in found.items())):
            raise ValueError("the gateway keys of the public pages are not set up as the runbook says")
        self._secrets: Mapping[str, str] = found

    def secret(self, key_id: str) -> str | None:
        return self._secrets.get(key_id)


def signature(secret: str, *, key_id: str, path: str, time: str, request_id: str, body: bytes) -> str:
    lines = ("seshna-public-port-v1", key_id, "POST", path, time, request_id, hashlib.sha256(body).hexdigest())
    made = hmac.new(secret.encode(), "\n".join(lines).encode(), hashlib.sha256).digest()
    return "v1=" + base64.urlsafe_b64encode(made).decode().rstrip("=")


class PublicLinksRoute:
    def __init__(self, links: PublicLinks, keys: GatewayKeys, *, clock: Callable[[], float] = time.time,
                 ticks: Callable[[], float] = time.monotonic) -> None:
        self._links, self._keys, self._clock, self._ticks = links, keys, clock, ticks
        self._lock = threading.Lock()
        self._unsigned = {kind: (ticks(), 0) for kind in ("status 401", "other statuses")}  # its minute, its calls

    def __call__(self, environ: Mapping[str, Any], start_response: Callable[..., Any]) -> Iterable[bytes]:
        key_id, request_id = environ.get("HTTP_X_SESHNA_KEY_ID", ""), environ.get("HTTP_X_SESHNA_REQUEST_ID", "")
        path = environ.get("SCRIPT_NAME", "") + environ.get("PATH_INFO", "")
        named = _PATH.fullmatch(path)
        status, reason, body, written = 200, "", b"", True
        try:
            if not named:
                raise _Refused(404, "path")
            answer = self._answer(environ, path, named[1], key_id, request_id)
            body = json.dumps({"request_id": request_id, **answer}).encode()
        except _Refused as exc:
            status, reason, written = exc.status, exc.reason, self._one_more_unsigned(exc.status)
        except RequestRefused:  # why is in the audit
            status, reason = 400, "refused"
        except PublicLinksUnavailable:
            status, reason = 503, "unavailable"
        except Exception as exc:  # the type only: its text can hold a value
            status, reason = 503, f"internal_{type(exc).__name__}"
        if status != 200 and written:
            _log.log(logging.ERROR if status == 503 else logging.WARNING,
                     "public_links_route status=%d reason=%s operation=%s key_id=%s request_id=%s", status, reason,
                     named[1] if named and named[1] in OPERATIONS else "other",
                     key_id if _KEY_ID.fullmatch(key_id) else "none",
                     request_id if _REQUEST_ID.fullmatch(request_id) else "none")
        headers = [("Content-Type", "application/json"), ("Content-Length", str(len(body))),
                   ("Cache-Control", "no-store")]
        start_response(f"{status} {_REASONS[status]}", headers + ([("Allow", "POST")] if status == 405 else []))
        return [body]

    def _one_more_unsigned(self, status: int) -> bool:
        """Whether this call still gets a line of its own. Anyone can make such calls, and they must not fill the log. The
        lines of 401 tell of a wrong or a removed key, so calls with any other status do not use them up."""
        kind = "status 401" if status == 401 else "other statuses"
        with self._lock:
            now, left_out = self._ticks(), 0
            minute, count = self._unsigned[kind]
            if now - minute >= 60:
                left_out, minute, count = max(0, count - LINES_A_MINUTE), now, 0
            count += 1
            self._unsigned[kind] = minute, count
        if left_out:
            _log.warning("public_links_route unsigned calls with %s not written in the last minute: %d", kind, left_out)
        if count == LINES_A_MINUTE + 1:
            _log.warning("public_links_route unsigned calls with %s are not written one by one for the rest of this "
                         "minute", kind)
        return count <= LINES_A_MINUTE

    def _body(self, stream: Any, length: int) -> bytes:
        """Byte by byte: a read of all of it would wait as long as the caller likes."""
        end, body = self._ticks() + READ_S, bytearray()
        try:
            while len(body) < length and (piece := stream.read(1)):
                body += piece
                if self._ticks() > end:
                    raise _Refused(408, "slow")
        except OSError:  # the caller went away, or the host's own limit for one read
            pass
        if len(body) != length:
            raise _Refused(400, "cut_off")
        return bytes(body)

    def _answer(self, environ: Mapping[str, Any], path: str, operation: str, key_id: str,
                request_id: str) -> dict[str, str]:
        if environ.get("REQUEST_METHOD") != "POST":
            raise _Refused(405, "method")
        if environ.get("QUERY_STRING"):
            raise _Refused(400, "query")
        if not _JSON.fullmatch(environ.get("CONTENT_TYPE") or ""):
            raise _Refused(415, "content_type")
        length = environ.get("CONTENT_LENGTH") or ""
        if "HTTP_TRANSFER_ENCODING" in environ or not re.fullmatch(r"[0-9]{1,9}", length):
            raise _Refused(411, "length")
        if int(length) > MAX_BODY:
            raise _Refused(413, "size")
        at, signed = environ.get("HTTP_X_SESHNA_TIME", ""), environ.get("HTTP_X_SESHNA_SIGNATURE", "")
        # A header sent twice comes joined by a comma, which none of these takes.
        if not (_KEY_ID.fullmatch(key_id) and _REQUEST_ID.fullmatch(request_id) and re.fullmatch(r"[0-9]{1,12}", at)
                and re.fullmatch(r"v1=[A-Za-z0-9_-]{43}", signed)):
            raise _Refused(401, "bad_header")
        secret = self._keys.secret(key_id)
        if secret is None:
            raise _Refused(401, "unknown_key")
        if abs(self._clock() - int(at)) > WINDOW_S:
            raise _Refused(401, "bad_time")
        body = self._body(environ["wsgi.input"], int(length))
        good = signature(secret, key_id=key_id, path=path, time=at, request_id=request_id, body=body)
        if not hmac.compare_digest(good.encode(), signed.encode()):  # the text, so spare bits cannot vary
            raise _Refused(401, "bad_signature")
        return self._links.call(operation, _parsed(body), request_id=request_id, key_id=key_id)
