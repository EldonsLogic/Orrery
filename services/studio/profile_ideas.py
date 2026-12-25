"""Ideas for ten judges on one slow core, as switches, to measure what each would bring (WEB-062). On this branch only: a measurement and no part of the
service; nothing of it has been reviewed. The service starts with `services.studio.profile_ideas:create_app()` and IDEAS="once,order,process".

    whole     as `once`, but a decision takes nothing from earlier: it reads the whole plan and works out each digest itself, once
    once      what one visit works out again and again is worked out once for the same content: the digest of a plan, its tool list, parts of a document
              that a contract schema accepted before; the parts library is read, checked and joined once; no recovery codes for the test phone
    light     copies of plain data in one go, and the colours of a theme once for the same two colour codes
    order     no company is made while an approval waits, also when that takes longer than 8 seconds
    early     a company is worked out while its judge still reads the plan, and handed out only after the approval of exactly that plan
    process   companies are made in a second process"""
from __future__ import annotations

import copy
import functools
import hashlib
import json
import marshal
import os
import pickle
import sys
import threading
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


def digests(whole: bool = False) -> None:
    from build_state import canon
    from .digests import deciding
    real, known, mine = canon.content_digest, Known(), threading.local()

    def once(content):
        if whole and deciding():  # a decision knows only what it worked out itself
            if getattr(mine, "of", None) is not deciding():
                mine.of, mine.known = deciding(), Known()
            return mine.known.of(content, lambda: real(content))
        return known.of(content, lambda: real(content))
    everywhere(real, functools.wraps(real)(once))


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


def copies() -> None:
    """A copy of plain data in one go. What is no plain data goes the old way."""
    real = copy.deepcopy

    def quick(x, memo=None, *rest):
        if memo is None and type(x) in (dict, list):
            try:
                return marshal.loads(marshal.dumps(x, 2))
            except ValueError:
                pass
        return real(x, memo, *rest)
    everywhere(real, quick)


def colours() -> None:
    """The colours of a theme come from two colour codes and nothing else."""
    from tokens import brand_tools
    real, known = brand_tools.derive_colours, Known(200)
    everywhere(real, functools.wraps(real)(lambda *two: pickle.loads(known.of(two, lambda: pickle.dumps(real(*two))))))


def light() -> None:
    copies()
    colours()


def once(whole: bool = False) -> None:
    schemas(whole)
    digests(whole)
    for part in (tools, parts, phone):
        part()


def whole() -> None:
    once(whole=True)


def order() -> None:
    online_practice.YIELDS = 600.0


class Early(str):
    """The id of a space whose plan nobody has approved yet: its company comes after those of approved plans."""


def early() -> None:
    """The company is worked out while the judge reads the plan. It stays in the memory of that space, and nobody gets it before this judge has
    approved a plan with exactly its digest."""
    from .digests import content_digest
    App, Space, make_practice, draft = online.App, online.Space, online.Space.make_practice, online.App._draft
    online_practice.Ahead._in_turn = lambda self: sorted(self._waits, key=lambda p: (type(p.sid) is Early, not p.asked))

    def before(app, space, plan):
        with app._making.mine(Early(space.sid), app._approvals.quiet), app._line.turn:
            if space.closed or space.given:
                return
            digest = content_digest(plan)
            answer, refused = online_practice.make(plan, digest)
            space.early = None if refused else (digest, answer)

    def _draft(self, env):
        space, answer = self._space(env), draft(self, env)
        seen = space.draft(space.principal)
        if seen["status"] == "draft" and getattr(space, "begun", None) != content_digest(seen["blueprint"]):
            space.begun = content_digest(seen["blueprint"])
            self._later(functools.partial(before, self, space, seen["blueprint"]))
        return answer

    def made(self, plan):
        kept, given = getattr(self, "early", None), self._given(plan)  # "" when this judge did not approve this plan
        if kept and given and kept[0] == given and not self._kept_approvals(plan):
            return self._keep_practice(plan, kept[1], []), ""
        return make_practice(self, plan)
    App._draft, Space.make_practice = _draft, made


def _warm(ideas: str) -> None:
    from pathlib import Path
    from .rehearsal import rehearse
    if "light" in ideas:
        light()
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


IDEAS = {"light": light, "once": once, "whole": whole, "order": order, "early": early, "process": process}


def create_app():
    app = online.create_app()  # with the rehearsal, so everything is loaded
    for idea in filter(None, os.environ.get("IDEAS", "").split(",")):
        IDEAS[idea]()
    print(json.dumps({"event": "ideas", "on": os.environ.get("IDEAS", "")}), flush=True)
    return app
