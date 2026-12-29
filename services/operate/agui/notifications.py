"""Notification and live-update model for boards, the inbox, HR and agents (OPR-027; agents: OPR-013, ADR-0169).

A notification is DATA that tools and customers produced (a contact name, a card title). It never carries
markup, colours or engine names: a closed `kind`, an i18n key, string params that are cleaned and escaped, and
our own resource ids. Text comes only from the bilingual catalog in `i18n/notifications.json`.

Escaping happens in ONE place, at render time in the client: params and `message` are plain JSON text and clients
must render them as text (never as HTML). The server does not HTML-escape, so a name like "A & B" is shown as
typed. It still drops control and bidi characters and newlines, and the wire gate drops engine words.

NotificationFeed contract for `cursor=None` (a connection with no cursor): return the newest items, oldest
first; the stream keeps only the last `initial_backlog` of them, so a user newly given a role never receives the
full history."""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Protocol

from .ports import Principal

ITEM_KINDS = ("item_created", "item_updated", "item_removed", "mention", "approval_needed")
AGENT_KINDS = ("run_done", "run_drafts", "run_failed", "run_capped", "run_off", "run_not_allowed", "run_not_in_country",
               "run_cost_unknown", "paused_permission", "paused_budget", "paused_failures")
KINDS_OF = dict.fromkeys(("board", "inbox", "hr"), ITEM_KINDS) | {"agents": AGENT_KINDS}
SURFACES, KINDS = tuple(KINDS_OF), ITEM_KINDS + AGENT_KINDS
CHANGES = ("created", "updated", "removed")
SEVERITIES = ("info", "attention", "urgent")  # token names; the client maps them to theme tokens
REF_TYPES = ("card", "thread", "task", "leave_request", "employee", "expense", "agent")  # our names, never engine ones
ALLOWED_PARAMS = frozenset({"name", "count", "label"})
MAX_PARAM_CHARS = 200
_REF_ID = re.compile(r"^[a-z]{1,8}_[A-Za-z0-9]{1,48}$")
_ID = re.compile(r"^[A-Za-z0-9_\-:.]{1,128}$")
NOTIFICATION_KEYS = frozenset(f"notifications.{s}.{k}" for s in SURFACES for k in KINDS_OF[s])
_CATALOG: dict | None = None


@dataclass(frozen=True)
class Notification:
    id: str
    tenant_id: str
    surface: str
    kind: str
    ref_type: str
    ref_id: str
    seq: int
    change: str = "updated"
    severity: str = "info"
    params: dict = field(default_factory=dict)
    audience_subjects: tuple = ()
    audience_roles: tuple = ()
    entity: str = ""  # the Blueprint entity of the record, for the authorizer; never sent


@dataclass(frozen=True)
class Unresolved:
    """Stands in a feed's answer for an event whose content could not be looked up. It carries the position only:
    whose it is and what it says are not known. The stream shows nothing for it and asks again (ADR-0097 item 4).
    `asked`: False when nobody was asked, because calls of others hang; that does not count as a try."""
    seq: int
    asked: bool = True


class NameChanged(Exception):
    """Raised by the authorizer: this person may read the record and its name, but the record has another name than the
    one the item was looked up with. No fault and not a no: the next poll looks the item up again."""


class NotificationFeed(Protocol):
    """Read-only, scoped by the principal it is given. Real feeds sit on the outbox events (ADR-0076 item 7).

    Requirements (ADR-0097): a feed returns only this principal's tenant; `seq` is an integer from 1 to
    `updates.MAX_SEQ` (30 digits), strictly increasing; the feed is a coarse pre-filter only. The service ALWAYS
    applies `UpdatesConfig.authorize(principal, notification)` per item with the roles in force at that moment
    (record scope and visible fields), so two users with the same role but different record scopes see different
    items. A feed must never be the only place record or field access is decided.

    A feed that skips events (see `outbox.py`) may also offer `read_page(principal, surfaces, cursor, limit) ->
    (items, scanned_to)`, used instead of `read`: with no cursor it returns at most the newest `limit` items, and
    the stream continues from `scanned_to`. Such a feed puts an `Unresolved` in the place of an event it could not
    look up, with `scanned_to` before it."""

    def read(self, principal: Principal, surfaces: Iterable[str], cursor: str | None, limit: int) -> Iterable[Notification]:
        """Return notifications with seq greater than the cursor, oldest first."""


def _catalog() -> dict:
    global _CATALOG
    if _CATALOG is None:
        _CATALOG = json.loads((Path(__file__).parent / "i18n" / "notifications.json").read_text(encoding="utf-8"))
    return _CATALOG


def clean_text(v: str) -> str:
    """Drop control, format (bidi override), surrogate, private-use and unassigned characters and newlines.
    A lone surrogate cannot be encoded as UTF-8 and would end the stream. No markup escaping: see module docstring."""
    return "".join(c for c in v if unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"))


def message_for(key: str, locale: str, params: dict) -> str:
    text = _catalog().get("ar" if locale == "ar" else "en", {}).get(key, "")
    if not params.get("name"):  # hidden from this person, or a removal: no empty brackets, no colon with nothing after
        text = text.replace(": {name}", "").replace(" ({name})", "")
    # one pass over the template, so a param value that looks like "{count}" is never substituted again
    text = re.sub(r"\{(\w+)\}", lambda m: str(params.get(m.group(1), "")) if m.group(1) in ALLOWED_PARAMS else "", text)
    return text.replace("{", "").replace("}", "")


def check(n, tenant_id: str, requested: frozenset) -> tuple[str, dict | None]:
    """Return ("ok", wire value without cursor) or (reason_code, None). Fail closed on any doubt."""
    if not isinstance(n, Notification):
        return "malformed", None
    if n.tenant_id != tenant_id:
        return "tenant_mismatch", None
    if not isinstance(n.surface, str):
        return "malformed", None
    if n.surface not in requested:
        return "surface_not_requested", None
    if (n.kind not in KINDS_OF.get(n.surface, ()) or (n.surface == "agents") != (n.ref_type == "agent")
            or n.change not in CHANGES or n.severity not in SEVERITIES
            or n.ref_type not in REF_TYPES or not isinstance(n.ref_id, str) or not _REF_ID.match(n.ref_id)
            or not isinstance(n.id, str) or not _ID.match(n.id) or not isinstance(n.params, dict)):
        return "malformed", None
    for aud in (n.audience_subjects, n.audience_roles):  # a bare string would make `in` a substring test
        if not isinstance(aud, (tuple, frozenset, list)) or not all(isinstance(x, str) for x in aud):
            return "malformed", None
    params = {}
    for k, v in n.params.items():
        if k not in ALLOWED_PARAMS or not isinstance(v, str) or len(v) > MAX_PARAM_CHARS:
            return "malformed", None
        params[k] = clean_text(v)
    return "ok", {"id": n.id, "surface": n.surface, "kind": n.kind,
                  "titleKey": f"notifications.{n.surface}.{n.kind}", "severity": n.severity, "change": n.change,
                  "refType": n.ref_type, "refId": n.ref_id, "params": params}
