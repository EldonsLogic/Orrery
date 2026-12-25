"""connector-messaging 0.3.0 (contracts/connector-messaging.md): schema, hashes and time handling.

Everything here is deterministic platform code. Times are parsed as UTC instants and compared as instants, never as
text (validator rule 32). Regexes use [0-9] and re.fullmatch, so Arabic-Indic digits and a trailing newline never pass.
"""
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[3]
SCHEMA = json.loads((ROOT / "contracts" / "connector-messaging.schema.json").read_text(encoding="utf-8"))
CONTRACT_VERSION = "0.3.0"
_V = Draft202012Validator(SCHEMA, format_checker=Draft202012Validator.FORMAT_CHECKER)
HASH_EXCLUDED = ("payloadHash", "confirmationId", "approvalId", "sentBy", "batch")
COUNTRIES = tuple(SCHEMA["$defs"]["country"]["enum"])
PURPOSES = tuple(SCHEMA["$defs"]["consentRecord"]["properties"]["purpose"]["enum"])
CHANNELS = tuple(SCHEMA["$defs"]["channel"]["enum"])
FUTURE_MARKETING_CHANNELS = ("email",)  # DSC-025 honours the cross-channel marketing revoke (Q-725)
TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?Z")
FUTURE_SKEW_SECONDS = 300


class Refused(Exception):
    """A refusal. ``code`` is an MSG catalog code or a fixed internal code; no cause text leaves the connector."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _require_formats():
    # rule 32: format date-time must be enforced; without rfc3339-validator every object is refused (fail closed)
    if "date-time" not in Draft202012Validator.FORMAT_CHECKER.checkers:
        raise Refused("schema_unchecked")


def schema_ok(obj):
    _require_formats()
    return _V.is_valid(obj)


def require_schema(obj):
    if not schema_ok(obj):
        raise Refused("schema_invalid")


def sha(text):
    # surrogatepass: a lone surrogate from a JSON body still hashes (and distinctly) instead of raising
    return "sha256:" + hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def instant(t):
    if not isinstance(t, str) or not TIME.fullmatch(t):
        raise Refused("bad_time")
    return datetime.fromisoformat(t.replace("Z", "+00:00"))


def iso(dt):
    dt = dt.astimezone(timezone.utc)
    text = dt.strftime("%Y-%m-%dT%H:%M:%S")
    if dt.microsecond:
        text += (".%06d" % dt.microsecond).rstrip("0")
    return text + "Z"


def canonical(obj):
    """UTF-8 JSON, sorted keys, no whitespace (rule 20)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def payload_hash(send):
    return sha(canonical({k: v for k, v in send.items() if k not in HASH_EXCLUDED}))


def manifest_hash(payload_hashes):
    """rule 40: sha256 of the sorted payloadHash values joined by newlines."""
    return sha("\n".join(sorted(payload_hashes)))


def inbound_dedup_key(connector_id, channel_account_ref, provider_event_id):
    """Section 8 item 2: hash of provider, account and providerEventId (matches the contract fixtures)."""
    return sha("|".join([connector_id.removeprefix("msg."), channel_account_ref, provider_event_id]))


def withdrawal_mark(channel_account_ref, provider_message_id, sender):
    """rule 50 (0.3.0): one hash of account, message id and sender, so the mark names none of the three."""
    return sha("|".join(["withdrawn", channel_account_ref, provider_message_id, sender]))


def status_dedup_key(channel, channel_account_ref, provider_message_id, status, raw):
    """rule 34: hash of channel, channelAccountRef, providerMessageId, status and providerTimestampRaw."""
    return sha("|".join([channel, channel_account_ref, provider_message_id, status, str(raw)]))


def parse_provider_time(raw, fmt):
    """rule 27: the raw value must match the capability's format exactly, or the event fails closed.

    Returns the UTC instant, or None for an SMS provider that reports no time (format ``none``). Raises
    Refused("bad_timestamp") for anything else. A bool is never an integer here. The 10-digit unit is read as unix
    seconds and the 13-digit as milliseconds (both UNVERIFIED in the contract, section 8)."""
    if fmt == "none":
        if raw is not None:
            raise Refused("bad_timestamp")
        return None
    if fmt == "string_10_or_13_digits":
        if type(raw) is not str or not re.fullmatch(r"[0-9]{10}|[0-9]{13}", raw):
            raise Refused("bad_timestamp")
        value = int(raw)
        seconds = value if len(raw) == 10 else value / 1000
    elif fmt == "integer_13_digits":
        if type(raw) is not int or not 1000000000000 <= raw <= 9999999999999:
            raise Refused("bad_timestamp")
        seconds = raw / 1000
    else:
        raise Refused("bad_timestamp")
    return datetime.fromtimestamp(seconds, tz=timezone.utc)
