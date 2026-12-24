# Chat rate limits and budget guard (SEC-009, chat side)

Status: draft
Owner: eldon
Approved by: pending (partner review with a different model)

Plan ID: SEC-009. Threats: T9 (cost abuse) and T16 (denial of service) in [threat-model.md](threat-model.md). Code: `services/operate/runtime/ratelimit.py` (one server) and `runtime/sharedlimit.py` (one count for all servers, section 7), wired in `services/operate/chat/service.py` and `chat/runner.py`. Budget source: the model-call contract [model-call.md](../../contracts/model-call.md) section 6 (PLT-026). The gateway side of SEC-009 (edge rate limits, WAF, per-tenant HTTP quotas) is not here; see section 8.

## 1. Rules
1. Keys are (tenant, user) and (tenant) from the verified principal (`Principal.tenant_id`, `Principal.subject`; for tools the `ToolRequest` the loop builds from the verified `Caller`). No session id, login token, message id, tool argument or model output selects a key, so a new session or a second login does not reset a user's quota.
2. Fail closed. Not retryable, never shown as "too quick": a missing or blank tenant or user id (`identity_missing`); a kind with no rule, or a rule set with any invalid rule (`policy_missing`: limit must be an `int` from 1 to 1,000,000, window a finite number from 1 s to 7 days, scope `user` or `tenant`, no duplicate kind, scope and window); a clock value that is not a finite number from 0 to 1e10 s, or any store error in the in-process limiter (`store_error`; the shared one of section 7 goes on with this server's share instead). Retryable: over a limit (`user_limit`, `tenant_limit`) with `retry_after_s`.
3. A refused event is not recorded, and every rule is checked before any is recorded. A bad clock value records nothing, so the limiter recovers when the clock does.
4. The clock must be monotonic seconds (`time.monotonic` in a host, `TickClock` in tests). A backwards step of up to 5 s is clamped to the last good value. A larger one is treated as a clock reset: hits stamped after the new value are moved to it (counts kept, windows restart), so one spurious high reading cannot freeze the limiter. The cost: a spurious forward jump expires the windows that were open before it, once.
5. Over a limit uses the Tool API code `rate_limited` (contracts/tool-api.md section 7); the model-call contract has no rate code and none is added.
6. Refusals are logged (logger `ratelimit`: kind, tenant, user, reason, `retry_after_s`; no message text) once per key and reason until that key is admitted again; the repeats are counted and logged as one line then, so a flood cannot multiply log lines. Chat refusals are audited as `chat.rate_limited` (kind, reason, `retry_after_s`) on the same first-refusal rule, after the chat lock is released, through the same audit port as `chat.message_received`. The type is not registered yet (Q-262). Tool refusals are in the run trace (span `error_code: rate_limited`).
7. Memory: every 1,024 admits (`sweep_every`, a positive `int`, else every check is `policy_missing`), keys whose newest hit is outside their window are dropped; the log-suppression table is cleared at 10,000 entries.

## 2. Where the checks sit
| Check | Where | Counts | Refusal seen by |
|---|---|---|---|
| Chat turn | `ChatService._send`, after message validation and after the one-run check accepted the run. The limiter is asked outside the chat lock, so a slow store holds up one session only; until it answers, another message in that session gets `chat_run_in_progress`, and a refusal releases the run | Each accepted new message. A send refused as `chat_run_in_progress` costs nothing | Client: `RUN_ERROR` `chat_rate_limited` with the wait in minutes (`errors.chat_rate_limited`, en and ar), or `chat_limit_unavailable` for a fault (`errors.chat_limit_unavailable`, not retryable) |
| New session | `ChatService.open_session`, only when it creates a session | Each created session; resuming one is free | Caller: `ChatFailure` with the same two codes |
| Tool call | `RateLimitedTools` around the Tool API port; `loop_runtime_factory` always wraps (its `limiter`, else defaults on its clock) | Each dispatched call, proposals included | Model: Tool API error `rate_limited` (with `retry_after_s` when retryable); the call is never sent and the run stops (`stop_reason: rate_limited`, code `budget_exceeded`) instead of spending model steps |
| Budget | `BudgetGuard` around a model-call contract port | The port's reserve-then-commit check | Loop: `BudgetStop(reason)`, the run ends with `budget_exceeded` |

The chat service and the runtime factory turn limits on by default. Pass the same `RateLimiter` to both so one instance holds every counter.

Replays of a finished message id are free on purpose: they start no run, no model call and no tool call, and the client retries them after a dropped connection. They are bounded by the gateway-side request limits (section 8).

## 3. Proposed defaults (not facts)
`DEFAULT_RULES` in `ratelimit.py`. These are proposed starting values chosen to sit well above one person typing and well below scripted flooding; they are not measured on real traffic. Eldon accepted them as the starting values on 2026-11-22 (Q-561): the same on every plan, changed per tenant only by the platform team, and revisited with pilot metering (PLT-025).

| Kind | Scope | Window | Limit |
|---|---|---|---|
| turn | user | 60 s | 20 |
| turn | user | 3600 s | 300 |
| turn | tenant | 60 s | 200 |
| session | user | 3600 s | 30 |
| tool | user | 60 s | 60 |
| tool | tenant | 60 s | 600 |

Per-run caps (`runtime.Limits`: steps, tool calls, tokens, cost) stay as they are; these limits bound how many runs and calls a user or tenant starts across runs. Test and eval harnesses that run more than 20 turns for one user on a frozen clock must pass their own rules.

## 4. Budget guard
The model-call port reserves the worst-case cost against every budget layer before dispatch and refuses with `budget_refused` when any layer would cross its cap, has no policy, has no id, or the meter store is unreachable (contract section 6, ALP-032). `BudgetGuard` turns every `budget_refused` refusal, raised or returned, into `BudgetStop(reason)` with the reason limited to the contract's set (`exceeded`, `policy_missing`, `meter_unavailable`, `layer_unbound`; anything else is `unknown`). Another raised refusal is re-raised; another returned result that is not a reply raises `RuntimeError`; the loop maps both to `internal_error`. It is tested against the PLT-026 fake port; nothing in production builds a contract port yet, so the guard is wired when the gateway client exists (PLT-009).

## 5. Client text
Pre-run refusals render in the service's default locale, as other pre-run chat errors do. `web/app` now maps `chat_rate_limited` and `chat_limit_unavailable` to its own rate-limit and unavailable texts (Q-261). A 429 with a whole-second `Retry-After` (1 to 300) holds every send path, the send button, Enter and the suggestion chips, for that wait, and a polite status line names the wait and says when sending is possible again. A refusal that arrives inside the stream carries no machine-readable wait, so the client shows the text only and does not hold; the server still enforces the limit.

## 6. Known behaviour (accepted for now)
1. A tool `rate_limited`, including a limiter fault, ends the run as `budget_exceeded` with `budget_kind: rate_limited`, so the user reads the budget text for a rate limit.
2. A host that passes custom rules without a `session` rule gets `chat_limit_unavailable` on every new session (fail closed).
3. If `end_run` raises while releasing a refused turn, the user gets `internal_error` and the session stays blocked until the run TTL.
4. The time limit of section 7 is per question to the store, not per request: a chat turn and each tool call ask once, a report call asks twice and can hold its thread for up to 0.5 s.

## 7. One count for all servers (Q-562)
Decided by both founders on 2026-11-23: counters go in the platform's shared cache, and if that cache is down each server counts on its own with every limit divided by the number of servers during the outage, so the effective limit does not multiply and chat keeps working. `SharedRateLimiter` in `runtime/sharedlimit.py` does this behind the same `admit`, so callers, refusal codes and texts stay as they are. The cache is Valkey ([ADR-0156](../decisions/ADR-0156-valkey-for-the-shared-chat-limits.md), Proposed), reached through `runtime/valkeystore.py`, which is off by default. No host builds this limiter yet: until one does, `RateLimiter` counts per process.

1. **The store** is a port, `CounterStore.take`: one atomic step on the store's own clock that adds what is owed, drops expired hits and counts the new hit in every window or in none. Each hit has a random id and counts once, however often it is sent. The contract is written as tests in `tests/runtime/counter_store_contract.py`. They take any adapter through four hooks, and run on the fake store, on the same store in another process with its own clock, and on a real Valkey in CI (`.github/workflows/limit-store.yml`).
2. **Keys** are `<tenant digest>.<counter digest>`, HMAC-SHA256 under a server secret, cut to 128 bits. The store sees no tenant id, user id, kind or text. A call names only keys of its own tenant. For a store that is split over machines, the adapter must mark the tenant digest as the part that decides the machine (the hash tag), or one step over all keys of a call is not possible.
3. **Time limit.** A call waits at most `STORE_WAIT_S` (0.25 s, proposed, not measured) for the store and holds no lock meanwhile. At most eight store calls are in flight per server, so a store that hangs cannot use up threads, and at most two of them are for one tenant. A free slot goes to the waiting tenant that was served longest ago, so no tenant, and no number of busy ones, can use up the way to the store for another. A refusal the store gave holds on that server until the time the store named: a flood of refused calls does not reach the store. A call that finds no slot in time gets this server's share. When the share is used and the caller is not over the real limit, the refusal is `store_error` ("cannot be accepted right now"), because the fault is ours. A store that failed three calls in a row (`REST_AFTER`) is left alone for a second (`REST_S`): calls get the share at once, without waiting. Then one call tries it, and the others return when that one had an answer. A call that only found no slot, or too little time after it, is no failure when the store answered anybody meanwhile, so a busy tenant cannot bring this about.
4. **Share.** Without a usable answer, a server admits at most `limit // servers` hits per window, counting everything it admitted itself in that window, before the outage too. The check and the record are one step under the server's lock, and a refused call takes no place. A server that knows from the store that a limit is reached gives no share until a place is free there.
5. **Server count.** A server here is a process: a host that runs four of them counts as four. `servers` is the most that can run at once, deploys included. Too high is safe up to the smallest limit of the rule set. Above it a share would be nothing, so that is a wrong setup: at most 20 servers with the chat defaults and with the report rules; more servers need higher limits first. Too low is not safe, and no server can notice it alone. A wrong setup (count, rules, store, secret or wait) is logged as `rate limit setup refused` when the limiter is built and refuses every call with `policy_missing`, so it shows on the first day and not in the first outage.
6. **An answer that cannot be true is no answer:** wrong types, negative, huge or past values, a verdict its own counts contradict, or fewer hits than this server put there itself (a counter dropped to save memory).
7. **After an outage** each server hands over the hits it admitted alone, at their real age: those of the calling user and tenant with their next call, all others without any call. That starts within about two seconds (`SYNC_EVERY_S` and the rest of point 3) and goes tenant by tenant. One pass makes one call of about 1,000 hits for each tenant, so with thousands of tenants it takes as long as that many calls to the store. The next pass starts about a second later: a tenant that is owed 100,000 hits needs about 100 seconds. A tenant that is busy or gets no answer in time is passed over until then, and the others go on. A store that restarted empty says how long it has remembered; until that covers a window, servers keep to their share for that window as well.
8. **Clocks.** Server clocks are never compared with each other or with the store's. The rules of section 1.4 hold for the server's own hits.
9. An unusable store is logged as an error (`rate limit store not usable`, reason and server count, no ids, no raw error) at most once a minute per server.
10. **Memory and shutdown.** Old counters are dropped 256 at a time, one slice with each call, so no call holds the lock for all of them. `close()` ends the timer and all questions to the store; a store that hangs does not keep the process from ending.
11. **The Valkey adapter** sends one script per question. The server runs it as one step, on its own clock.
    - A counter is one sorted set and ends with its window. The keys of one tenant share a hash tag. The store sees digests, random ids and numbers only.
    - One more key holds since when this server has forgotten nothing, together with the server's run id and the number of keys it ever threw out. When either differs, or the server's clock was set back by more than 5 seconds, `memory_s` starts at 0. This covers a restart with or without saved data, a copy that took over, a restored backup and an emptied store.
    - Every call checks the policy. A server that may throw keys out (anything but `noeviction`) is refused, and so is a copy, a full server and one that is split over several machines. The host calls `check()` once at its start, to find this on the first day.
    - At most eight connections for all limiters that share the adapter, at most two for one tenant, with the same turns as in point 3. A connection with a fault is closed, so a late answer is never read as the answer to another call. `close()` ends them all; a host calls it after the limiters' own `close()`.
    - TLS with a checked certificate and name, except for a server on the same machine. The password is asked for at each new connection. The log gets one fixed word (`timeout`, `unreachable`, `sign_in`, `not_primary`, `evicts`, `unknown_server`, `full`, `busy`, `closed`, `error`), never an address, a key or the server's own text.
    - The user the adapter signs in with needs only the commands of the script; CI runs it with exactly these: `eval info time hmget hset del zadd zremrangebyscore zcard zrange pexpireat`.
    - The time limit covers each step of a new connection (connect, TLS, sign in) by itself, and does not cover looking up the server's name. The caller still waits no longer than point 3 says; only the thread behind it can take longer.

What it does not promise:
- In a window that spans the moment an outage starts, or a store restarts empty, a user or tenant who moves to servers that have not seen them can get those servers' shares on top of what they had: less than two limits in all.
- A store that comes back with older data (a failover to a copy that was behind, a restored backup) but still claims its long memory gives a second allowance to a user who moves to a server that did not admit the lost hits. The adapter must start `memory_s` at 0 in these cases; then point 7 applies. The Valkey adapter does.
- A store whose clock jumps forward drops hits early and does not notice. Its machine must keep its clock in step.
- An old primary that is cut off and still takes writes counts apart from the copy that replaced it, until it learns of it.
- While a tenant has more calls waiting than its two slots serve in the time limit (a burst, or a slow store), the others of its calls get this server's share and the store does not see them until they are handed over, although nothing is down. Measured: a limit of 10, two servers and a store that takes 0.12 s gave one user 15 (partner's review of #1005); a limit of 200 and a burst of 150 on the second server, with 20 ms more on the way to the store, gave a tenant 250 (CI run of #1040). Less than two limits in all, and only for that tenant: others keep their way to the store. Refusing instead would stop chat in an outage, against Q-562.
- If only some servers lose the store, their shares come on top of the shared count until they hand over.
- A server with another key secret counts apart, and no server can notice it.
- A server that restarts during an outage forgets what it admitted and starts with a new share.
- A call this server refuses alone can still be counted in the store: its answer was lost, not believed, or was the first one after a restart. The error is on the strict side and ends with the window.

Needed when the host exists: a Valkey instance of its own in the approved region, with one primary, `noeviction`, a memory limit, a synchronised clock and a private connection with TLS, that answers well within the time limit; proof there that a script may read the run id with `INFO`; a host that switches the adapter on, calls `check()` at its start, and builds one `SharedRateLimiter` per rule set for the chat service, the tool runtime and the report routes; the largest number of servers from the deploy settings; one key secret of at least 32 bytes on all servers; an alert on both log lines; and the load measurement repeated there. CI measures the store and one tenant's burst on one small machine (`tests/runtime/measure_limit_store.py`).

## 8. Not covered here
1. The host that uses the shared count, and its cache instance (section 7, last paragraph).
2. Gateway side (partner lane, `services/gateway/`): edge and per-IP limits, WAF and CDN, per-tenant HTTP quotas covering the free paths here (replays, validation failures, history reads), OTP limits (T12), and the budget layers and reservation of the real model-call implementation (PLT-009, PLT-021).
3. Per-tool limits and external-send limits (prompt-injection-defence section 5.5) stay with SEC-020 and OPR-004.
