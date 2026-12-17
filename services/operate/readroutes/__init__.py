"""Report and department read routes (OPR-046, ADR-0126, contracts/report-routes.md).

Stdlib core (`handle_request`); FastAPI is imported lazily by `create_app`. Needs `services/operate` and
`services/blueprint/events` (evstream) on the import path. Off unless the server-side setting turns it on, and it
stays off in deployed environments until every switch-on condition of ADR-0126 item 15 exists."""
from .app import create_app
from .core import RULES, Dependencies, Session, default_limiter, handle_request
from .guards import Deadline, SecurityCounter, SlotPool
from .wire import Response

__all__ = ["RULES", "Deadline", "Dependencies", "Response", "SecurityCounter", "Session", "SlotPool", "create_app",
           "default_limiter", "handle_request"]
