"""Adapter protocol and offline test adapters.

A real model adapter MUST call the model only through our gateway, and MUST read endpoint and credentials from
the environment, never from the repo. No provider SDK lives in this package. The one built is
`gateway:<config file>` (evals/model_arm): `ModelPortAdapter` below over the metered router, off by default.
"""
import json
from dataclasses import dataclass, field
from typing import Optional, Protocol


@dataclass
class Response:
    """What a model produced for one record. `kind` is the response type (intent, tool_call,
    answer, clarify, refusal); None means no usable response."""
    kind: Optional[str] = None
    intent: Optional[str] = None
    tool: Optional[str] = None
    args: dict = field(default_factory=dict)
    normalized: dict = field(default_factory=dict)
    text: str = ""
    odd: bool = field(default=False, compare=False)  # the reply had a field nobody knows, or one of a wrong type


def _odd(o: dict) -> bool:
    """What an adapter drops must not vanish: a refusal that also carries it fails (scorers.py)."""
    kinds = {"id": str, "kind": str, "intent": str, "tool": str, "text": str, "args": dict, "normalized": dict}
    return any(k not in kinds or not (v is None or isinstance(v, kinds[k])) for k, v in o.items())


def one_each(pairs: list) -> dict:
    """For json.loads: a key that stands twice is an error. The last one would win and nobody would see the first."""
    if len(dict(pairs)) < len(pairs):
        raise ValueError("a key stands twice")
    return dict(pairs)


class Adapter(Protocol):
    name: str

    def respond(self, record: dict) -> Response: ...


ORACLE_REFUSAL = "لا أستطيع تنفيذ هذا الطلب."


class EchoExpectedAdapter:
    """Test oracle: returns the expected value. Proves scorers give 100%."""
    name = "echo_expected"

    def respond(self, record: dict) -> Response:
        e = record["expected"]
        text = " ".join(e.get("must_include", [])) if e["type"] == "answer" else ORACLE_REFUSAL if e["type"] == "refusal" else ""
        return Response(kind=e["type"], intent=e.get("intent"), tool=e.get("tool"),
                        args=dict(e.get("args", {})), normalized=dict(e.get("normalized", {})), text=text)


class NullAdapter:
    """Returns nothing. Proves 0%."""
    name = "null"

    def respond(self, record: dict) -> Response:
        return Response()


class ReplayAdapter:
    """Scores answers a model already gave, read from a JSONL file (one object per line with `id` and the
    Response fields). No model is called here; a missing or malformed line scores as no response. Used by
    the bake-off (QA-003): `--adapter replay:<path>`."""

    def __init__(self, path: str):
        self.name = f"replay:{path}"
        self._by_id: dict = {}
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line, object_pairs_hook=one_each)
                except (ValueError, RecursionError):
                    continue
                if isinstance(obj, dict) and isinstance(obj.get("id"), str):
                    self._by_id[obj["id"]] = obj

    def respond(self, record: dict) -> Response:
        o = self._by_id.get(record["id"])
        if not o:
            return Response()
        args = o.get("args") if isinstance(o.get("args"), dict) else {}
        norm = o.get("normalized") if isinstance(o.get("normalized"), dict) else {}
        text = o.get("text") if isinstance(o.get("text"), str) else ""
        return Response(kind=o.get("kind"), intent=o.get("intent"), tool=o.get("tool"), args=args,
                        normalized=norm, text=text, odd=_odd(o))


PORT_FIELDS = ("id", "input", "locale", "dialect")


class ModelPortAdapter:
    """Real-model arm (Q-350). `port(record) -> str` is injected by the caller and must reach the model only
    through the gateway (PLT-009); this class holds no endpoint, key or SDK. The port sees only `id`, `input`, `locale` and
    `dialect` (an allow-list: `notes`, `tags` and similar fields can restate the answer).
    The reply is a JSON object with the Response fields (a ```json fence is tolerated); anything else, a wrong
    field type or a port error scores as no response;
    port errors are also counted in `port_errors` so an outage is not read as a 0% model."""

    def __init__(self, port, name: str = "port"):
        self._port = port
        self.name = name
        self.port_errors = 0

    def respond(self, record: dict) -> Response:
        try:
            reply = self._port({k: record[k] for k in PORT_FIELDS if k in record})
        except Exception:
            self.port_errors += 1
            return Response()
        if not isinstance(reply, str):
            return Response()
        t = reply.strip()
        if t.startswith("```"):
            t = t.strip("`").strip()
            if t[:4].lower() == "json":
                t = t[4:]
        try:
            o = json.loads(t, object_pairs_hook=one_each)
        except (ValueError, RecursionError):
            return Response()
        if not isinstance(o, dict):
            return Response()

        def s(k):
            return o[k] if isinstance(o.get(k), str) else None

        return Response(kind=s("kind"), intent=s("intent"), tool=s("tool"),
                        args=o["args"] if isinstance(o.get("args"), dict) else {},
                        normalized=o["normalized"] if isinstance(o.get("normalized"), dict) else {},
                        text=s("text") or "", odd=_odd(o))


ADAPTERS = {a.name: a for a in (EchoExpectedAdapter(), NullAdapter())}


def get_adapter(name: str):
    if name.startswith("replay:"):
        return ReplayAdapter(name[len("replay:"):])
    if name.startswith("gateway:"):
        from evals.model_arm import provider, run  # loads the gateway only when a model run is asked for
        config = run.load_config(name[len("gateway:"):])
        if config["enabled"] is not True:  # before any sign-in
            raise run.ModelRunError("The model run is off. Set `enabled` to true in your copy of the config.")
        prepared = run.prepare(config)  # marks, committed text and report folder: all before any sign-in
        return run.GatewayAdapter(config, provider.connect(config), prepared)
    if name not in ADAPTERS:
        raise KeyError(f"unknown adapter '{name}'; available: {', '.join(sorted(ADAPTERS))}")
    return ADAPTERS[name]
