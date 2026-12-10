"""In-memory store for tests and the sandbox (synthetic data only).

Every read goes through ``get`` or ``rows``; ``fail = True`` makes them raise,
so tests can show that a store outage refuses the send (fail closed).
Keys are always (tenantId, ref): a ref of another tenant is simply not found.
"""


class StoreUnavailable(Exception):
    pass


class MemoryStore:
    TABLES = ("capabilities", "domains", "contacts", "allowlists", "segments", "templates",
              "documents", "users", "confirmations", "approvals", "sends", "hash_keys")

    def __init__(self):
        self.fail = False
        for name in self.TABLES:
            setattr(self, name, {})
        self.consents = []
        self.suppressions = []
        self.unsubscribe_token_hashes = []

    def _check(self):
        if self.fail:
            raise StoreUnavailable("store unavailable")

    def get(self, table, key):
        self._check()
        return getattr(self, table).get(key)

    def rows(self, table):
        self._check()
        return list(getattr(self, table))

    def put(self, table, key, value):
        self._check()
        getattr(self, table)[key] = value

    def append(self, table, value):
        self._check()
        getattr(self, table).append(value)
