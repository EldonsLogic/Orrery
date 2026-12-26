"""Saved document template settings and the check before a tax invoice is printed (WEB-009, ADR-0162,
contracts/document-templates.md).

Stdlib core (`handle_request`); FastAPI is imported lazily by `create_app`. Needs `services/operate` and
`services/blueprint/events` (evstream) on the import path. Off unless the server-side setting turns it on, and it stays
off in deployed environments until the switch-on list of ADR-0162 is done."""
from .app import create_app
from .core import RULES, Dependencies, default_limiter, handle_request
from .print_gate import OPEN_COUNTRIES, PRINTABLE, PrintRefused, print_invoice, verdict
from .settings import SettingsRefused
from .store import StoreUnavailable, TemplateStore, VersionConflict

__all__ = ["OPEN_COUNTRIES", "PRINTABLE", "RULES", "Dependencies", "PrintRefused", "SettingsRefused", "StoreUnavailable",
           "TemplateStore", "VersionConflict", "create_app", "default_limiter", "handle_request", "print_invoice",
           "verdict"]
