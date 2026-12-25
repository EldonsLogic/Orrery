"""Ideas for ten judges on one slow core, as switches, to measure what each would bring (WEB-062). On this branch only: a measurement and no part of the
service; nothing of it has been reviewed. The service starts with `services.studio.profile_ideas:create_app()` and IDEAS="once,order,process".

    whole     as `once`, and a decision still reads the whole plan itself
    once      what one visit works out again and again is worked out once for the same content: the digest of a plan, its tool list, parts of a document
              that a contract schema accepted before; the parts library is read, checked and joined once; no recovery codes for the test phone
    order     no company is made while an approval waits, also when that takes longer than 8 seconds
    process   companies are made in a second process"""
from __future__ import annotations

import functools
import hashlib
import json
import marshal
import os
import sys
from collections import OrderedDict
from types import SimpleNamespace

from jsonschema import Draft202012Validator
from jsonschema.validators import extend

from . import online, online_practice
from .practice import build


class Known:
    """What was worked out for exactly this content before. The key is a SHA-256 over all of the content, made anew at each look."""

    def __init__(self, most: int = 2000):
        self.most, self.kept = most, OrderedDict()

    def of(self, content, work):
        key = hashlib.sha256(marshal.dumps(content, 2)).digest()
        if key not in self.kept:
            made = work()
            self.kept[key] = made
            while len(self.kept) > self.most:
                self.kept.popitem(last=False)
            return made
        return self.kept[key]


def everywhere(old, new) -> None:
    for module in list(sys.modules.values()):
        for name, value in list(getattr(module, "__dict__", {}).items()):
            if value is old:
                setattr(module, name, new)


def digests() -> None:
    from build_state import canon
    real, known = canon.content_digest, Known()
    everywhere(real, functools.wraps(real)(lambda content: known.of(content, lambda: real(content))))


def tools() -> None:
    real, known = build.make_tools, Known(200)
    everywhere(real, functools.wraps(real)(lambda plan: marshal.loads(known.of(plan, lambda: marshal.dumps(real(plan))))))


def schemas(whole: bool = False) -> None:
    """A part of a document that a `$ref` of a contract accepted once is accepted. A `$ref` says yes or no from this part alone. `whole`: in the
    moment of a decision the plan is read from its first to its last word all the same, as now."""
    from compiler import artifact, mapping
    from registry import admission
    from validator import accepted, schema_step
    follow, ready = Draft202012Validator.VALIDATORS["$ref"], {}

    def remembering(schema, **more):
        if id(schema) not in ready:
            taken: OrderedDict = OrderedDict()

            def ref(validator, name, instance, within):
                if type(instance) not in (dict, list):
                    return follow(validator, name, instance, within)
                key = hashlib.sha256(name.encode() + b"\n" + marshal.dumps(instance, 2)).digest()
                if key in taken:
                    return ()
                found = list(follow(validator, name, instance, within))
                if not found:
                    taken[key] = None
                    while len(taken) > 20_000:
                        taken.popitem(last=False)
                return found
            ready[id(schema)] = schema, extend(Draft202012Validator, {"$ref": ref})(schema, **more)
        return ready[id(schema)][1]
    schema_step.Draft202012Validator = lambda schema, **more: (Draft202012Validator if whole and getattr(accepted._moment, "mode", "") == "note" else remembering)(schema, **more)
    for module in (artifact, mapping, admission):
        module._validator = functools.lru_cache(maxsize=4)(lambda *a, real=module._validator: remembering(
            real(*a).schema, **({"format_checker": real(*a).format_checker} if real(*a).format_checker else {})))


def parts() -> None:
    library = build.library()
    joined, text, dumps = build.Registry.from_manifests(library), json.dumps(library, sort_keys=True), json.dumps
    build.library, build.Registry = (lambda: library), SimpleNamespace(from_manifests=lambda manifests: joined)
    build.json = SimpleNamespace(loads=json.loads, dumps=lambda x, *a, **k: text if x is library else dumps(x, *a, **k))


def phone() -> None:
    from identity.mfa import service
    service.MfaService._new_recovery = lambda self, realm, subject: ()


def once(whole: bool = False) -> None:
    schemas(whole)
    for part in (digests, tools, parts, phone):
        part()


def whole() -> None:
    once(whole=True)


def order() -> None:
    online_practice.YIELDS = 600.0


def _warm(ideas: str) -> None:
    from pathlib import Path
    from .rehearsal import rehearse
    if "once" in ideas or "whole" in ideas:
        once("whole" in ideas)
    rehearse(Path(os.environ["DEMO_STATIC"]))


_real = online_practice.make


def _made(*what):
    return online_practice.make(*what)


def process() -> None:
    from concurrent.futures import ProcessPoolExecutor
    from multiprocessing import get_context
    pool = ProcessPoolExecutor(1, get_context("spawn"), _warm, (os.environ.get("IDEAS", ""),))
    pool.submit(int).result()
    online_practice.make = lambda *what: pool.submit(_made, *what).result()


IDEAS = {"once": once, "whole": whole, "order": order, "process": process}


def create_app():
    app = online.create_app()  # with the rehearsal, so everything is loaded
    for idea in filter(None, os.environ.get("IDEAS", "").split(",")):
        IDEAS[idea]()
    print(json.dumps({"event": "ideas", "on": os.environ.get("IDEAS", "")}), flush=True)
    return app
