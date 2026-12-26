"""The shared counters in Valkey (SEC-009, ADR-0156): `CounterStore` as one script the server runs in one step.
Design: docs/security/chat-rate-limits.md section 7.

No host uses this yet: `ValkeySettings.enabled` is off, and there is no default address. The `valkey` package
(services/operate/requirements-limit-store.txt) is imported when the store is built, so `runtime` works without it.

- One counter is one sorted set, hit id -> time in microseconds on the server's own clock. The keys of one tenant share
  a hash tag, so a server that is spread over machines keeps them together.
- One more key says since when this server has forgotten nothing. It names the server's run id, the id of its replication
  history and the number of keys it ever threw out. When one of them differs, or the server's clock was set back, the
  memory starts again at 0. That covers a restart (with or without saved data), a copy that took over, a primary that
  was a copy for a while, a restored backup and an emptied store.
- A server that may throw out counters to save memory (any policy but `noeviction`), or that has no memory limit and so
  can never say that it is full, is refused on every call.
- A fault leaves here as `StoreFault` with one fixed word: the client library's own errors name the address."""
from __future__ import annotations

import json
import math
import os
import time
from dataclasses import dataclass
from typing import Callable

from .sharedlimit import MAX_STORE_WAIT_S, StoreFault, StoreReply, Window, _Slots

LOOPBACK = frozenset({"127.0.0.1", "::1"})  # addresses only: where a name such as "localhost" leads, nobody checks
IDLE_S = 60.0  # a connection without work for longer is replaced: a network may drop it and tell nobody (section 7)
REFUSALS = {b"evicts": "evicts", b"no_memory_limit": "no_memory_limit",  # what the script says instead of numbers
            b"unknown_server": "unknown_server"}
# What `check` counts on. A tenant part of zeros is no company's (theirs are digests), and the counter ends by itself.
PROBE = Window("0" * 32 + "." + "0" * 32, 1.0, 2)

# KEYS: the memory key, then one sorted set per counter. ARGV[1]: {hit, spans (window of each counter), limits (of the
# first #limits counters, the ones asked about), owed ({counter, hit id, age})}, times in microseconds.
# The first line makes the server refuse the whole script on a copy, or when memory is full, before it writes anything.
SCRIPT = """#!lua
local call = cjson.decode(ARGV[1])
local info = redis.call('INFO', 'server', 'memory', 'stats', 'replication')
local function field(name) return string.match(info, '\\n' .. name .. ':([^\\r\\n]+)') end
local function text(number) return string.format('%.0f', number) end

if field('maxmemory_policy') ~= 'noeviction' then
  redis.call('DEL', KEYS[1])
  return {'evicts'}
end
local run, history, evicted = field('run_id'), field('master_replid'), field('evicted_keys')
local memory = field('maxmemory')
if not (run and history and evicted and memory) then return {'unknown_server'} end
if memory == '0' then return {'no_memory_limit'} end

local clock = redis.call('TIME')
local now, life = clock[1] * 1000000 + clock[2], run .. ' ' .. history .. ' ' .. evicted
local known = redis.call('HMGET', KEYS[1], 'life', 'since', 'last')
local since, last = tonumber(known[2]), tonumber(known[3])
if known[1] ~= life or not since or not last or last - now > 5000000 then
  since = now
elseif last > now then
  now = last
end
redis.call('HSET', KEYS[1], 'life', life, 'since', text(since), 'last', text(now))

for _, owed in ipairs(call.owed) do  -- one whose window is over goes again below
  redis.call('ZADD', KEYS[owed[1] + 1], 'NX', text(now - owed[3]), owed[2])
end
local free, held = true, {}
for i, span in ipairs(call.spans) do
  redis.call('ZREMRANGEBYSCORE', KEYS[i + 1], '-inf', text(now - span))
  redis.call('ZREMRANGEBYSCORE', KEYS[i + 1], '(' .. text(now), '+inf')
  held[i] = redis.call('ZCARD', KEYS[i + 1])
  if call.limits[i] and held[i] >= call.limits[i] then free = false end
end

local reply = {free and 1 or 0, now - since}
for i, span in ipairs(call.spans) do
  local key, limit, wait = KEYS[i + 1], call.limits[i], 0
  if limit and free then
    held[i] = held[i] + redis.call('ZADD', key, 'NX', text(now), call.hit)
  elseif limit and held[i] >= limit then
    wait = redis.call('ZRANGE', key, held[i] - limit, held[i] - limit, 'WITHSCORES')[2] + span - now
  end
  local newest = redis.call('ZRANGE', key, -1, -1, 'WITHSCORES')[2]
  if newest then redis.call('PEXPIREAT', key, text(math.ceil((newest + span) / 1000))) end
  if limit then
    reply[#reply + 1] = held[i]
    reply[#reply + 1] = wait
  end
end
return reply
"""


@dataclass(frozen=True, repr=False)  # no repr: it would put the address into a log
class ValkeySettings:
    """All of it from the deploy settings. `credentials` returns (user, password) and is asked for each new connection,
    so a short-lived token works. It must return at once, from a value that the host refreshes outside this call:
    nothing here limits its time, and until it returns it keeps a thread and a place that other calls need. Without TLS
    only a server on this machine is accepted, by its address 127.0.0.1 or ::1."""
    host: str
    port: int
    credentials: Callable[[], tuple]
    enabled: bool = False
    tls: bool = True
    ca_file: str | None = None


class ValkeyCounterStore:
    """At most `STORE_WORKERS` connections, and `TENANT_WORKERS` of them for one tenant, for all limiters that share it.
    Nothing is sent when it is built: `check` asks once, so that a host finds a wrong setup at its start."""

    def __init__(self, settings: ValkeySettings):
        if settings.enabled is not True:
            raise StoreFault("off")
        if not (settings.host and settings.port and callable(settings.credentials)):
            raise StoreFault("setup")
        if settings.tls is not True and settings.host not in LOOPBACK:
            raise StoreFault("needs_tls")
        from valkey.connection import Connection, SSLConnection
        from valkey.credentials import CredentialProvider

        class Credentials(CredentialProvider):
            def get_credentials(self):
                return settings.credentials()
        # The library checks the certificate but not the name in it unless told to. No library name is sent: that
        # would be two more questions for each new connection.
        class Limited(SSLConnection if settings.tls else Connection):
            def _connect(self):
                self.reads = _Reads(super()._connect(), self.socket_timeout)
                return self.reads
        self._make = Limited
        self._given = {"host": settings.host, "port": settings.port, "credential_provider": Credentials(),
                       "lib_name": None, "lib_version": None, "socket_keepalive": True}
        if settings.tls:
            self._given |= {"ssl_cert_reqs": "required", "ssl_check_hostname": True, "ssl_ca_certs": settings.ca_file}
        self._idle: list = []  # (connection, when it had its last answer)
        self._slots, self._closed = _Slots(), False

    def check(self) -> None:
        """Raises `StoreFault` unless the server answers and is set up as it must be. It counts one hit on `PROBE`:
        that runs every command counting needs, and with the memory key it touches two parts of a server that is split."""
        self.take((PROBE,), "check", (), MAX_STORE_WAIT_S)

    def take(self, windows: tuple, hit: str, owed: tuple, timeout_s: float) -> StoreReply:
        if self._closed:
            raise StoreFault("closed")
        end = time.monotonic() + timeout_s
        spans = {w.key: w.window_s for w in (*windows, *owed)}  # the windows first
        place = {key: i for i, key in enumerate(spans, 1)}
        tenant = next(iter(spans), "").split(".")[0]
        call = json.dumps({"hit": hit, "spans": [_us(s) for s in spans.values()], "limits": [w.limit for w in windows],
                           "owed": [(place[o.key], o.hit, _us(o.age_s)) for o in owed]})
        if not self._slots.take(tenant, timeout_s):
            raise StoreFault("busy")
        try:
            args = (SCRIPT, len(spans) + 1, "limits:memory", *map(_tagged, spans), call)
            # closed: since this call began to wait for its slot
            reply, fault = (None, "closed") if self._closed else self._ask(args, end, timeout_s)
        finally:
            self._slots.give(tenant)
        if fault:  # raised out here, so that no error with an address hangs on it
            raise StoreFault(fault)
        numbers = reply[2:]
        return StoreReply(reply[0] == 1, reply[1] / 1e6,
                          tuple((n, wait / 1e6) for n, wait in zip(numbers[::2], numbers[1::2])))

    def close(self) -> None:
        """For a host that stops, after the `close` of its limiters. A call that is still out closes its connection
        itself when it is done."""
        self._closed = True
        while self._idle:
            try:
                self._idle.pop()[0].disconnect()
            except IndexError:  # another thread took the last one
                break

    # ---- the connection --------------------------------------------------------------------------------------
    def _ask(self, args, end, timeout_s) -> tuple:
        """(reply, None) or (None, why not). A connection with a fault is closed: a late answer to one call must never
        be read as the answer to the next."""
        conn = None
        try:
            conn = self._connection(timeout_s)
            conn.send_command("EVAL", *args)
            conn.reads.end = time.monotonic() + _left(end)
            if not conn.can_read(_left(end)):
                raise TimeoutError
            reply = conn.read_response()
            conn.reads.end = math.inf
            if reply and reply[0] in REFUSALS:
                raise StoreFault(REFUSALS[reply[0]])
        except Exception as exc:
            if conn is not None:
                conn.disconnect()
            return None, _word(exc)
        self._idle.append((conn, time.monotonic()))
        if self._closed:
            self.close()
        return reply, None

    def _connection(self, timeout_s):
        """An open connection of this process, or a new one. Each step of a new one (connect, TLS, sign in) has the
        time limit for itself: it stays the limit of this connection, so it must not be what one call had left. A call
        takes no connection with a longer limit than its own: half an answer would hold it that long."""
        while True:
            try:
                conn, since = self._idle.pop()
            except IndexError:
                break
            try:
                if (conn.pid == os.getpid() and time.monotonic() - since < IDLE_S and conn.socket_timeout <= timeout_s
                        and not conn.can_read(0)):  # something to read: closed, or out of step
                    return conn
            except Exception:
                pass
            conn.disconnect()
        conn = self._make(**self._given, socket_timeout=timeout_s, socket_connect_timeout=timeout_s)
        try:
            conn.connect()
        except BaseException:
            conn.disconnect()
            raise
        return conn


class _Reads:
    """The socket of a connection, on which no read starts after `end`: first the end of the sign-in, then that of each
    question. The library limits every read by itself, so an answer in small pieces could go on for ever."""

    def __init__(self, sock, timeout_s: float):
        self._sock, self.end = sock, time.monotonic() + timeout_s

    def __getattr__(self, name):
        return getattr(self._sock, name)

    def recv(self, size: int) -> bytes:
        if time.monotonic() > self.end:
            raise TimeoutError
        return self._sock.recv(size)


def _us(seconds: float) -> int:
    return round(seconds * 1e6)


def _left(end: float) -> float:
    return max(0.001, end - time.monotonic())


def _tagged(key: str) -> str:
    tenant, _, counter = key.partition(".")
    return f"{{{tenant}}}.{counter}"


def _word(exc: Exception) -> str:
    from valkey import exceptions as ex
    if isinstance(exc, StoreFault):
        return exc.reason
    for kinds, word in (((TimeoutError, ex.TimeoutError), "timeout"),
                        ((ex.AuthenticationError, ex.AuthorizationError, ex.NoPermissionError), "sign_in"),
                        (ex.ReadOnlyError, "not_primary"), (ex.OutOfMemoryError, "full"),
                        ((ex.ConnectionError, OSError), "unreachable")):
        if isinstance(exc, kinds):
            return word
    return "error"
