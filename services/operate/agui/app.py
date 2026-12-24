"""ASGI app factory. FastAPI is imported only here, only when `create_app` is called, so the core and its
tests run without the web server. The gateway (PLT-024) must pass the SSE response through unbuffered."""
import asyncio
from functools import partial

from .core import Dependencies, handle_request
from .updates import MAX_BODY_BYTES, PATH as UPDATES_PATH, handle_updates_request

PATH = "/v1/agent/stream"
# No `from __future__ import annotations` in this module: FastAPI reads the handler annotations to decide that
# `request` is the Request object. Postponed annotations cannot see the Request imported inside `create_app`,
# so the route would treat it as a query parameter and answer 422.


async def read_capped(request, limit: int) -> bytes:
    """Read the body but stop as soon as it passes `limit`; return limit + 1 bytes so the handler answers 413.
    Enforced while reading, so a request with no or a false content-length is never fully buffered."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        return b"\0" * (limit + 1)
    buf = bytearray()
    async for chunk in request.stream():
        if append_capped(buf, chunk, limit):
            return bytes(buf)
    return bytes(buf)


def append_capped(buf: bytearray, chunk: bytes, limit: int) -> bool:
    """Append at most enough of `chunk` to make `buf` limit + 1 bytes; True once over `limit`. One oversize chunk
    is never copied whole, so the buffer never holds more than limit + 1 bytes."""
    room = limit + 1 - len(buf)
    if room > 0:
        buf += memoryview(chunk)[:room]
    return len(buf) > limit


def create_app(deps: Dependencies):
    from fastapi import FastAPI, Request
    from fastapi.responses import Response, StreamingResponse

    class UpdatesResponse(StreamingResponse):
        """Gives the stream's slot back however the response ends: a disconnect must not wait for the garbage
        collector, and a client that vanishes before the first frame never starts the iterator at all."""

        def __init__(self, stream, **kw):
            super().__init__(stream.aiter(), **kw)
            self._updates_stream = stream

        async def __call__(self, scope, receive, send):
            try:
                await super().__call__(scope, receive, send)
            finally:
                self._updates_stream.close()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.api_route(PATH, methods=["POST", "GET", "PUT", "DELETE", "PATCH"])
    async def stream(request: Request):
        body = await request.body() if request.method == "POST" else b""
        host = (request.headers.get("host") or "").split(":")[0]
        res = handle_request(deps, method=request.method, headers=dict(request.headers), host=host, body=body)
        headers = dict(res.headers)
        media = headers.pop("content-type", "application/json")
        if res.status == 200:
            return StreamingResponse(res.body, media_type=media, headers=headers)
        return Response(b"".join(res.body), status_code=res.status, media_type=media, headers=headers)

    @app.api_route(UPDATES_PATH, methods=["POST", "GET", "PUT", "DELETE", "PATCH"])
    async def updates(request: Request):
        body = await read_capped(request, MAX_BODY_BYTES) if request.method == "POST" else b""
        host = (request.headers.get("host") or "").split(":")[0]
        answer = partial(handle_updates_request, deps, method=request.method, headers=dict(request.headers), host=host,
                         body=body)
        # it asks the identity service: off the event loop, where a slow answer would hold up every other request
        res = await asyncio.get_running_loop().run_in_executor(deps.updates.executor(), answer) if deps.updates else answer()
        headers = dict(res.headers)
        media = headers.pop("content-type", "application/json")
        if res.status == 200:
            return UpdatesResponse(res.body, media_type=media, headers=headers)
        return Response(b"".join(res.body), status_code=res.status, media_type=media, headers=headers)

    return app
