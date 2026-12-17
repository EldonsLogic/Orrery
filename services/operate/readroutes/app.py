"""ASGI app factory. FastAPI is imported only here, only when `create_app` is called. Every path and method is
handed to the core, which answers 404 for anything that is not one of the four routes (OPTIONS included)."""
from agui.app import read_capped

from .core import handle_request
from .wire import MAX_BODY_BYTES

# No `from __future__ import annotations`: FastAPI reads the handler annotation to pass the Request object.


def create_app(deps):
    from fastapi import FastAPI, Request
    from fastapi.responses import Response
    from starlette.concurrency import run_in_threadpool

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"])
    async def route(request: Request):
        body = await read_capped(request, MAX_BODY_BYTES) if request.method == "POST" else b""
        host = (request.headers.get("host") or "").split(":")[0]
        res = await run_in_threadpool(handle_request, deps, method=request.method, path=request.url.path,
                                      query=request.url.query, headers=dict(request.headers), host=host, body=body)
        headers = dict(res.headers)
        media = headers.pop("content-type", None)
        return Response(res.body, status_code=res.status, media_type=media, headers=headers)

    return app
