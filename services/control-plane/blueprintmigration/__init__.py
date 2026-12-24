"""Control-plane verifier for migrating a frozen Blueprint revision (BPL-047, Q-87). The real store is SEC-008."""
from .fakes import InMemoryDocumentStore, InMemoryGrantRecords
from .service import (MIGRATOR_ROLE, SUPPORT_SCOPE, GrantRecord, MigrationGrantError, MigrationGrantService)
from .stepup import issue_binding

__all__ = ["MIGRATOR_ROLE", "SUPPORT_SCOPE", "GrantRecord", "InMemoryDocumentStore", "InMemoryGrantRecords",
           "MigrationGrantError", "MigrationGrantService", "issue_binding"]
