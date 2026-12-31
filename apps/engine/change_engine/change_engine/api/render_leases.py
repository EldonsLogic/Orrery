"""ERP-025 slice 7c: the render slot store of ADR-0145 3.3, on the site's Redis cache.

At most `TENANT_SLOTS` renders at once per tenant site and `host_slots()` per engine host: `HOST_SLOTS`, but never
more than the processors this process may use (both founders, card 32: "never more PDFs at once than processors").
Each slot is a lease: a
member of two sorted sets, one per site and one per host, scored by its expiry on the Redis server's own clock, so a
crashed worker's slot frees itself after `LEASE_SECONDS`. One Lua script drops expired members, checks both caps and
adds to both sets, atomically; `release` removes the member from both (ZREM, so a second call changes nothing).
The keys are not site-prefixed: the host key must be shared by every site this host serves. Every fault raises,
so the method answers `other` (ADR-0145 5): there is no fallback to rendering without a slot.
"""
from __future__ import annotations

import math
import os
import secrets
import socket
from typing import Any

TENANT_SLOTS = 2  # (P) ADR-0145 3.3, per tenant site
HOST_SLOTS = 4  # (P) per engine host, and never more than its processors (`host_slots`)
_CPU_MAX = "/sys/fs/cgroup/cpu.max"  # cgroup v2: "<quota> <period>" or "max <period>" (a container's --cpus)
_CFS_QUOTA, _CFS_PERIOD = "/sys/fs/cgroup/cpu/cpu.cfs_quota_us", "/sys/fs/cgroup/cpu/cpu.cfs_period_us"  # cgroup v1
_PROC_CGROUP = "/proc/self/cgroup"  # this process's cgroup paths: "/" inside a container's own cgroup namespace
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


def _quota_cpus() -> int | None:
    """Whole processors of the container's CPU quota (rounded down, at least 1); None when no quota is set.

    `os.cpu_count()` and the affinity mask both ignore a quota (Docker's `--cpus`), and the card's numbers were
    measured under one. A file that is there but cannot be read as a quota raises (the caller counts one slot). No
    quota file while this process sits below the root of the cgroup tree it sees (a container sharing the host's
    cgroup namespace, a service under a systemd CPU quota) is a quota we cannot see: that raises too (#1221 review,
    Low 4).
    """
    try:
        with open(_CPU_MAX, encoding="ascii") as handle:
            quota, period = handle.read().split()
    except FileNotFoundError:
        try:
            with open(_CFS_QUOTA, encoding="ascii") as handle:
                quota = handle.read().strip()
            with open(_CFS_PERIOD, encoding="ascii") as handle:
                period = handle.read().strip()
        except FileNotFoundError:
            if _below_the_cgroup_root():
                raise ValueError("a CPU quota that cannot be seen") from None
            return None
        if quota == "-1":
            return None
    if quota == "max":
        return None
    if not quota.isdigit() or not period.isdigit() or int(quota) < 1 or int(period) < 1:
        raise ValueError("unreadable CPU quota")
    return max(1, math.floor(int(quota) / int(period)))


def _below_the_cgroup_root() -> bool:
    """Whether any line of `/proc/self/cgroup` names a path other than the root; a line that is not
    `<id>:<controllers>:<path>`, or no line, counts as below (a missing file raises `OSError`)."""
    with open(_PROC_CGROUP, encoding="ascii") as handle:
        lines = handle.read().splitlines()
    paths = [line.split(":", 2)[2] if line.count(":") >= 2 else "" for line in lines]
    return not paths or any(path != "/" for path in paths)


def host_slots() -> int:
    """`HOST_SLOTS`, the processors this process may run on and the container's CPU quota, the smallest; at least 1.

    Any doubt counts one processor (never more renders than processors, fewer at worst)."""
    try:
        cpus = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1)
        quota = _quota_cpus()
    except (OSError, ValueError):
        return 1
    return max(1, min(HOST_SLOTS, cpus, quota if quota is not None else cpus))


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
        taken = self._client().eval(ACQUIRE, 2, *keys, lease, TENANT_SLOTS, host_slots(), LEASE_SECONDS)
        if taken not in (0, 1):
            raise RuntimeError("unexpected answer from the lease store")
        return (*keys, lease) if taken == 1 else None

    def release(self, lease: tuple[str, str, str]) -> None:
        site_key, host_key, member = lease
        pipe = self._client().pipeline()
        pipe.zrem(site_key, member)
        pipe.zrem(host_key, member)
        pipe.execute()
