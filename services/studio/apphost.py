"""Loopback demo host for the app's chat and Blueprint screens (WEB-062). Synthetic data only, no model calls.

`python3 -m services.studio.apphost` from the repo root. It serves the OPR-020 agent stream over the Discovery interview and the
resulting Blueprint draft and its read-only owner review to one synthetic owner who holds the token printed at start. It is a developer tool: it is
not the gateway, it has no real sign-in, and it refuses to bind beyond loopback."""
from __future__ import annotations

import argparse
import hmac
import json
import os
import re
import secrets
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from . import _paths as P
from .server import ENGINE_NAME, LOOPBACK, StudioConfigError

for _sub in ("services/discovery", "services/discovery/templates", "services/operate", "services/blueprint/events"):
    if str(P.REPO / _sub) not in sys.path:
        sys.path.append(str(P.REPO / _sub))

from agui.audit import Auditor  # noqa: E402
from agui.core import Dependencies, authenticate, handle_request  # noqa: E402
from agui.errors import AuthFailure  # noqa: E402
from agui.ports import Principal  # noqa: E402
from agui.request import MAX_BODY_BYTES  # noqa: E402
from instantiate import MAX_NAME, InstantiationError, instantiate  # noqa: E402
from interview import Interviewer, load_catalog  # noqa: E402

from .review import owner_view  # noqa: E402

DEFAULT_PORT = 8766
APP_ORIGIN = "http://localhost:3000"
TENANT, SUBJECT, OWNER = "tnt_demo_synthetic", "usr_demo_owner", "owner"
TEMPLATE = P.REPO / "services/discovery/templates/trading-distribution/blueprint.template.json"
LABELS = json.loads((Path(__file__).parent / "apphost_labels.json").read_text(encoding="utf-8"))
MIN_TOKEN = 24


class NamePort:
    """Stands in for the extraction model: it only splits the company name "English / Arabic". Every other value is
    left to the deterministic parser. Synthetic demo only."""

    def extract(self, request: dict):
        if request.get("question", {}).get("id") != "q_company_name":
            return None
        text = request.get("untrusted_text", "")
        parts = [x.strip() for x in text.split("/", 1)]
        en, ar = (parts[0], parts[-1]) if len(parts) == 2 else (text.strip(), text.strip())
        return {"values": {"name_en": en, "name_ar": ar}, "confidence": 1.0}


class DiscoveryRuntime:
    """One interview per (tenant, user), held in memory. Only the owner role may run it."""

    model_id = "demo-deterministic"  # no model is called; the audit event requires a trace
    prompt_version = "none"
    reports_approvals = True

    def __init__(self):
        self.interviewer = Interviewer(load_catalog(), NamePort())
        self._sessions: dict = {}  # (tenant, subject) -> (Session, thread_id)
        self._lock = threading.Lock()

    def run(self, ctx):
        p = ctx.principal
        if OWNER not in p.role_ids:
            raise AuthFailure(403)
        lang = "ar" if ctx.locale == "ar" else "en"
        words = LABELS[lang]
        with self._lock:
            key = (p.tenant_id, p.subject)
            session, thread = self._sessions.get(key, (None, None))
            parts = []
            if session is None:
                session = self.interviewer.start(uuid.uuid4().hex, lang)
            if thread != ctx.thread_id:  # first message of a chat is a greeting, never an answer
                parts.append(words["resume"])
            elif session.state != "complete":
                asked = session.current
                if asked not in self.interviewer.answer(session, ctx.user_text).accepted and session.current == asked:
                    parts.append(words["retry"])
            self._sessions[key] = (session, ctx.thread_id)
            session.language = lang  # the screen language decides, not the language of one answer
            prompt = self.interviewer.prompt(session)
            if prompt is None:
                blueprint, refused, error = self._build(session)
                if refused:  # ask that question again rather than promise a draft that cannot be built
                    session.answers.pop(refused, None)
                    session.retries.pop(refused, None)
                    session.current, session.state = refused, "asking"
                    prompt = self.interviewer.prompt(session)
                    parts.append(words["refused"])
                    if refused == "q_company_name" and "longer than" in error:
                        parts.append(words["refused_name_length"].format(max=MAX_NAME))
                else:
                    parts.append(words["done" if blueprint else "incomplete"])
            if prompt is not None:
                parts.append(words["question"].format(number=prompt.index, total=prompt.total, text=prompt.text))
                if prompt.options:
                    parts.append(words["options"].format(options=" · ".join(label for _, label in prompt.options)))
        mid = f"m-{ctx.run_id}"[:128]
        yield {"type": "TEXT_MESSAGE_START", "messageId": mid, "role": "assistant"}
        yield {"type": "TEXT_MESSAGE_CONTENT", "messageId": mid, "delta": "\n\n".join(parts)}
        yield {"type": "TEXT_MESSAGE_END", "messageId": mid}

    def _build(self, session) -> tuple:
        """(blueprint, question, error): (draft, None, "") when it builds; (None, question to ask again, the refusal
        text) when an answer is refused; (None, None, "") when it cannot be built and no question is named."""
        data = self.interviewer.draft_input(session)
        if not data["ready"]:  # an answer the interview took but the instantiator refuses (e.g. a 150-character name)
            named = [(q, e) for e in data["validation_errors"] if (q := self._question_for(e))]
            return (None, *named[0]) if named else (None, None, "")
        try:
            blueprint = instantiate(TEMPLATE, data["answers"])
        except InstantiationError as exc:
            question = self._question_for(str(exc))
            return None, question, str(exc) if question else ""
        text = json.dumps(blueprint, ensure_ascii=False)
        # The company name is the only free text in the draft: no engine name (ADR-0016), and it must encode (no lone
        # surrogate), or the draft could never be sent.
        if ENGINE_NAME.search(text) or any("\ud800" <= ch <= "\udfff" for ch in text):
            return None, "q_company_name", ""
        return blueprint, None, ""

    def _question_for(self, error: str):
        """The question whose answer key an instantiator error names, or None."""
        named = re.search(r"answer '(\w+)'", error)
        return next((q.id for q in self.interviewer.catalog.questions if named and named.group(1) in q.keys), None)

    def draft(self, p: Principal) -> dict:
        with self._lock:
            session, _ = self._sessions.get((p.tenant_id, p.subject), (None, None))
            if session is None or session.state != "complete":
                return {"status": "incomplete"}
            blueprint, _refused, _error = self._build(session)
        return {"status": "draft", "blueprint": blueprint} if blueprint else {"status": "incomplete"}

    def review(self, p: Principal) -> dict:
        draft = self.draft(p)
        if draft["status"] != "draft":
            return draft
        return {"status": "review", "view": owner_view(draft["blueprint"], p)}


class _Verifier:
    def __init__(self, token: str):
        self._token = token

    def verify(self, token: str, tenant_id: str) -> Principal:
        if tenant_id != TENANT or not hmac.compare_digest(token.encode(), self._token.encode()):
            raise PermissionError("invalid token")
        return Principal(tenant_id=TENANT, subject=SUBJECT, role_ids=(OWNER,))


class _Approvals:
    def pending(self, principal):
        return ()

    def get(self, principal, approval_id):
        return None


class Handler(BaseHTTPRequestHandler):
    server_version = "apphost"
    sys_version = ""
    timeout = 15

    def log_message(self, fmt, *args):  # no bodies, no headers
        pass

    def version_string(self):
        return "apphost"

    def _head(self, status: int, headers) -> None:
        self.send_response(status)
        for k, v in headers:
            self.send_header(k, v)
        if self.headers.get("Origin") == self.server.origin:
            self.send_header("Access-Control-Allow-Origin", self.server.origin)
        self.send_header("Vary", "Origin")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()

    def _json(self, status: int, payload: dict) -> None:
        text = json.dumps(payload, ensure_ascii=False, allow_nan=False)
        if ENGINE_NAME.search(text):  # fail closed: the engine is invisible
            status, text = 500, '{"error": {"code": "internal_error"}}'
        try:  # before the status line: a lone surrogate from a JSON answer cannot be sent
            data = text.encode("utf-8")
        except UnicodeEncodeError:
            status, data = 500, b'{"error": {"code": "internal_error"}}'
        self._head(status, (("Content-Type", "application/json; charset=utf-8"),))
        self.wfile.write(data)

    def _host(self):
        """The synthetic tenant for a loopback Host from the app's own origin; otherwise the request is answered."""
        raw = (self.headers.get("Host") or "").strip()
        name = raw[1:raw.index("]")] if raw.startswith("[") and "]" in raw else raw.rsplit(":", 1)[0]
        if name not in LOOPBACK:
            self._json(421, {"error": {"code": "invalid_request"}})
            return None
        if self.headers.get("Origin") not in (None, self.server.origin):
            self._json(403, {"error": {"code": "forbidden"}})
            return None
        return name

    def do_OPTIONS(self):
        if self._host() is None:
            return
        self._head(204, (("Access-Control-Allow-Methods", "GET, POST"),
                         ("Access-Control-Allow-Headers", "authorization, content-type, accept, accept-language")))

    def do_GET(self):
        host = self._host()
        if host is None:
            return
        route = {"/v1/discovery/draft": "draft", "/v1/discovery/review": "review"}.get(urlsplit(self.path).path)
        if route is None:
            return self._json(404, {"error": {"code": "not_found"}})
        try:
            headers = {k.lower(): v for k, v in self.headers.items()}
            principal = authenticate(self.server.deps, headers, host)
            if OWNER not in principal.role_ids:
                raise AuthFailure(403)
            payload = getattr(self.server.deps.runtime, route)(principal)
        except AuthFailure as exc:  # same code as the stream route (agui.errors.to_error): 401 and 403 alike, no detail
            return self._json(exc.status, {"error": {"code": "permission_denied"}})
        except Exception:  # fail closed, no detail on the wire
            return self._json(500, {"error": {"code": "internal_error"}})
        self._json(200, payload)

    def do_POST(self):
        host = self._host()
        if host is None:
            return
        if urlsplit(self.path).path != "/v1/agent/stream":
            return self._json(404, {"error": {"code": "not_found"}})
        length = (self.headers.get("Content-Length") or "").strip()
        # ASCII digits only and a bounded length: isdigit() alone accepts a superscript two, which int() rejects.
        if not (length.isascii() and length.isdigit() and len(length) <= 8) or int(length) > MAX_BODY_BYTES:
            self.close_connection = True
            return self._json(413, {"error": {"code": "invalid_request"}})
        res = handle_request(self.server.deps, method="POST", headers=dict(self.headers.items()), host=host,
                             body=self.rfile.read(int(length)))
        self._head(res.status, [(k.title(), v) for k, v in res.headers])
        for chunk in res.body:
            self.wfile.write(chunk)


def make_server(host: str = "127.0.0.1", port: int = DEFAULT_PORT, token: str = "", origin: str = APP_ORIGIN):
    if host not in ("127.0.0.1", "localhost"):
        raise StudioConfigError("refusing to bind beyond loopback")
    if len(token) < MIN_TOKEN:
        raise StudioConfigError("the demo token is too short")
    if urlsplit(origin).hostname not in LOOPBACK:
        raise StudioConfigError("the app origin must be a loopback address")
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads, srv.origin = True, origin
    runtime = DiscoveryRuntime()
    srv.deps = Dependencies(verifier=_Verifier(token), runtime=runtime, approvals=_Approvals(),
                            auditor=Auditor([], runtime),
                            resolve_tenant=lambda h: TENANT if h in LOOPBACK else None)
    return srv


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="services.studio.apphost", description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--origin", default=APP_ORIGIN, help="origin of the running web app")
    args = ap.parse_args(argv)
    token = os.environ.get("DEMO_TOKEN") or secrets.token_urlsafe(32)
    srv = make_server(port=args.port, token=token, origin=args.origin)
    print(f"Demo host on http://127.0.0.1:{srv.server_address[1]} (synthetic data only).")
    print(f"Start the app with:\n  NEXT_PUBLIC_SERVICES_URL=http://127.0.0.1:{srv.server_address[1]} "
          f"NEXT_PUBLIC_DEMO_TOKEN={token} pnpm dev")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
