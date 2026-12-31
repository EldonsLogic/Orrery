"""ERP-025 slice 7c: the render slot store of ADR-0145 3.3, on the site's Redis cache.

At most `TENANT_SLOTS` renders at once per tenant site and `HOST_SLOTS` per engine host. Each slot is a lease: a
member of two sorted sets, one per site and one per host, scored by its expiry on the Redis server's own clock, so a
crashed worker's slot frees itself after `LEASE_SECONDS`. One Lua script drops expired members, checks both caps and
adds to both sets, atomically; `release` removes the member from both (ZREM, so a second call changes nothing).
The keys are not site-prefixed: the host key must be shared by every site this host serves. Every fault raises,
so the method answers `other` (ADR-0145 5): there is no fallback to rendering without a slot.
"""
from __future__ import annotations

import secrets
import socket
from typing import Any

TENANT_SLOTS = 2  # (P) ADR-0145 3.3, per tenant site
HOST_SLOTS = 4  # (P) per engine host
LEASE_SECONDS = 40  # (P) a little past the gateway's 30 s request cap
KEY_PREFIX = "seshna_render_lease"
ACQUIRE = """
local now = redis.call('TIME')
now = tonumber(now[1]) + tonumber(now[2]) / 1000000
for i = 1, 2 do redis.call('ZREMRANGEBYSCORE', KEYS[i], '-inf', now) end
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[2]) or redis.call('ZCARD', KEYS[2]) >= tonumber(ARGV[3]) then
  return 0
end
for i = 1, 2 do
  redis.call('ZADD', KEYS[i], now + tonumber(ARGV[4]), ARGV[1])
  redis.call('EXPIRE', KEYS[i], tonumber(ARGV[4]) + 1)
end
return 1
"""


class RedisLeases:
    """`acquire(site)` gives a lease, or None when either cap is full; `release(lease)` gives it back."""

    def __init__(self, redis: Any = None, host: str | None = None) -> None:
        self._redis, self._host = redis, host

    def _client(self) -> Any:
        if self._redis is not None:
            return self._redis
        import frappe  # type: ignore[import-not-found]

        cache = frappe.cache
        return cache if hasattr(cache, "eval") else cache()

    def keys(self, site: str) -> tuple[str, str]:
        if not isinstance(site, str) or not site:
            raise ValueError("no site")
        return f"{KEY_PREFIX}:site:{site}", f"{KEY_PREFIX}:host:{self._host or socket.gethostname()}"

    def acquire(self, site: str) -> tuple[str, str, str] | None:
        keys, lease = self.keys(site), secrets.token_hex(16)
        taken = self._client().eval(ACQUIRE, 2, *keys, lease, TENANT_SLOTS, HOST_SLOTS, LEASE_SECONDS)
        if taken not in (0, 1):
            raise RuntimeError("unexpected answer from the lease store")
        return (*keys, lease) if taken == 1 else None

    def release(self, lease: tuple[str, str, str]) -> None:
        site_key, host_key, member = lease
        pipe = self._client().pipeline()
        pipe.zrem(site_key, member)
        pipe.zrem(host_key, member)
        pipe.execute()
