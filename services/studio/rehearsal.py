"""Before the first visitor is let in, the online judge demo goes a judge's whole way once by itself (WEB-062, ADR-0141): on a store in
memory, with the stand-in in place of the AI. So whatever is loaded when it is first used is there, and no judge is the first to need it,
nor two of them at one moment. It also shows in the log, before `started`, whether a judge can get through at all."""
from __future__ import annotations

import io
import json
import time
from pathlib import Path

from .demo_ai import ProviderResponse
from .load_check import Judge, Stopped
from .online import App, Limits, Store, _request
from .stand_in_ai import reply_to

ORIGIN = "http://localhost"
# Examples, no secrets: they open a store in memory that nobody can reach and that is gone when the rehearsal ends.
PASSCODE, SECRET = "example that opens nothing", "an example key, for a store in memory"


class _Here(Judge):
    """The judge of the load run, inside this process."""

    def __init__(self, app: App):
        super().__init__(ORIGIN, PASSCODE, [], ())
        self._app = app

    def _once(self, method: str, path: str, body) -> tuple:
        raw, got = b"" if body is None else json.dumps(body).encode(), {}
        out = self._app({"REQUEST_METHOD": method, "PATH_INFO": path, "HTTP_HOST": self._app.host, "HTTP_ORIGIN": ORIGIN, "HTTP_COOKIE": self.cookie,
                         "REMOTE_ADDR": "127.0.0.1", "CONTENT_TYPE": "application/json", "CONTENT_LENGTH": str(len(raw)), "wsgi.input": io.BytesIO(raw)},
                        lambda status, headers: got.update(status=int(status[:3]), **{"cookie": v.split(";")[0] for k, v in headers if k == "Set-Cookie"}))
        answer = b"".join(out)
        self.cookie = got.get("cookie", self.cookie)
        return got["status"], answer


def _said(route, request, _ctx) -> ProviderResponse:
    return ProviderResponse(output=reply_to({"messages": [{"content": request.payload["user"]}]}), model_id=route.model_id, input_tokens=1, output_tokens=1)


def rehearse(static: Path) -> dict:
    """What the log says about it. A judge who is stopped does not stop the start: the pages that work are better than none."""
    began, stopped = time.monotonic(), ""
    store, _request.rehearsal = Store(":memory:", Limits()), True
    try:
        judge = _Here(App(origin=ORIGIN, passcode=PASSCODE, secret=SECRET, end_day="9999-12-31", store=store, static=static, send=_said))
        for step in (judge.to_plan, judge.approve, judge.company):
            step()
    except Stopped as exc:
        stopped = str(exc).split(":")[0]
    except Exception as exc:  # an answer of another shape, or a part that is missing
        stopped = type(exc).__name__
    finally:
        _request.rehearsal = False
        store.close()
    return {"ok": not stopped, "ms": round((time.monotonic() - began) * 1000), **({"stopped": stopped} if stopped else {})}
