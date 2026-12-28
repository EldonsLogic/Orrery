# ADR-0156: The shared chat limits are counted in Valkey

Status: Proposed
Owner: eldon
Approved by: Eldon: yes, 2026-12-26 and 2026-12-27 (both below), as far as the two questions name it. Partner: yes to "SEC-009 on Valkey 9.1 with an instance of its own", reported by the partner's coordinator on 2026-12-24, 22:52Z ([#924](https://github.com/EldonsLogic/Orrery/pull/924#issuecomment-8048723027)), given in general words together with other points. Partner, 2026-12-26, about 10:52Z, reported by the partner's coordinator ([#1040](https://github.com/EldonsLogic/Orrery/pull/1040#issuecomment-8091286576)): "go on, proceed with the recommendations", an answer to the list of open cards, which by that report covers the client `valkey-py`, one primary, `noeviction`, the changed shared files (licence list and test workflow) and point 6; the GitHub setting of point 6 needs both founders when the time comes. Partner, 2026-12-27, about 21:02Z: A, the recommended answer, on each of a list of eleven cards, which the partner's coordinator reports for #1040 as ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8130412228)): "yes to the fifth setting, Google runs the store for the counts. Switching it on, and its cost, comes back to both founders first." A security review by a different model (RULES 42) is due before this is accepted.

> Eldon, 2026-12-26, about 23:09Z, asked "Do these nine points stand as they are?", answered "Yes to all 9" ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8105903731)). Point 1 of that table: "All our servers count the chat limits together, in Valkey, a free database that runs on its own server." What it means: "Still off. Before it's switched on, its test has to be required on GitHub." The table names one shared count, Valkey, a server of its own and the required test. It does not name version 9.1, the client `valkey-py`, one primary, `noeviction` or the managed service at Google; the next answer does.

> Eldon, 2026-12-27, about 22:20 Cairo time, asked "#1040: approve the five recommended settings for the chat limits?", with the answers "Yes, all five" and "Not Google's service" offered, answered "Yes, all five" ([#1040](https://github.com/EldonsLogic/Orrery/pull/1040#issuecomment-8129615626)). The five, as the message with the question put them: (1) "Valkey 9.1, the small database that keeps the counts." (2) "Its standard Python client." (`valkey-py`) (3) "One main server." (4) "When it is full, it refuses new entries and never deletes old counts." (`noeviction`) (5) "Google runs it for us." (the managed service). The message also said that the partner had said yes to the first four, that the limit stays off and nothing is switched on or paid for now, that Google's service will cost money each month once it is on and Eldon is asked again before that, and that without Google we would have to run that server ourselves. This answers that question only: it is no read and no approval of #1040.

Switching the limit on and its monthly cost still need the word of both founders.

Plan ID: SEC-009. Tier 3 (it decides where a security control keeps its count).

## Context
- Q-562 (both founders, 2026-11-23): the chat limits are counted in the platform's shared cache, and each server counts alone with its share while the cache is out. The limiter for that exists behind a port, `CounterStore` ([chat-rate-limits](../security/chat-rate-limits.md) section 7). The port needs one step over several counters that happens as a whole or not at all, on the store's own clock.
- Q-15 (both founders) already asks us to try Valkey before any staging or production cache of the engine.
- [ADR-0129](ADR-0129-hosting-provider-google-cloud-primary-azure-uae-and-fallback.md) (Proposed) names Google Cloud as the primary host and Azure for the UAE.

All links were read on 2026-12-24, the licences of the two versions we use on 2026-12-25.

## Decision
1. **Server: Valkey 9.1**, BSD-3-Clause ([licence](https://github.com/valkey-io/valkey/blob/9.1.5/COPYING), twice: Valkey contributors since 2024, Redis Ltd. 2006 to 2020). It runs a [script as one step](https://valkey.io/topics/eval-intro/). 9.1 gets security fixes until [2031-05-19](https://valkey.io/topics/releases/) and is the [default version at Google](https://docs.cloud.google.com/memorystore/docs/valkey/supported-versions).
2. **Client: `valkey-py` 6.2.0**, MIT ([licence](https://github.com/valkey-io/valkey-py/blob/v6.2.0/LICENSE)), kept by the [Valkey project](https://valkey.io/clients/), with no further package on our Python.
3. **An instance of its own**, apart from the engine's cache and queue: one primary, not split over machines, policy `noeviction`, with a memory limit. The policy counts for a whole instance, and an ordinary cache is allowed to throw keys out.
4. **Where.** On Google, the managed service, which exists in [Dammam, Doha and Frankfurt](https://docs.cloud.google.com/memorystore/docs/valkey/locations), may run [scripts](https://docs.cloud.google.com/memorystore/docs/valkey/supported-commands) and is reached over a [private network only](https://docs.cloud.google.com/memorystore/docs/valkey/networking). On Azure, the same server in a container of ours; we found no managed Valkey there (UNVERIFIED).
5. **The adapter** (`services/operate/runtime/valkeystore.py`) refuses a server with any other policy or without a memory limit, accepts a server elsewhere only over TLS with a checked name, and starts the store's memory at 0 after a restart, a takeover by a copy, a time as a copy, a restored backup or an emptied store. It is off by default and has no default address. No host uses it yet.
6. **Condition before any host switches the adapter on:** the check `Limit store on Valkey 9.1` (`.github/workflows/limit-store.yml`) is a required check for `main`. It is the only place where the adapter meets real servers. It runs on every pull request, without a path filter or a condition, so it can be required and is never reported as passed without having run ([GitHub](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/collaborating-on-repositories-with-code-quality-features/troubleshooting-required-status-checks), read 2026-12-25: a workflow left out by a path filter leaves its check pending, a job left out by a condition reports success). Today it is not required: that is a setting on GitHub, and it needs both founders. A new name of the check, for example with a later Valkey, must be changed there too.

## Alternatives rejected
- **Redis 8:** licence [RSALv2, SSPLv1 or AGPLv3](https://redis.io/legal/licenses/). Our allow-list (`scripts/licence_policy.json`) blocks AGPL and SSPL, also as one of several options.
- **Redis 7.2:** BSD-3-Clause, but an old line with fixes only [until 7.4 ends](https://github.com/redis/redis/blob/unstable/SECURITY.md).
- **KeyDB:** last [release](https://github.com/Snapchat/KeyDB/releases) 2023-10-30.
- **Dragonfly:** its [own licence](https://github.com/dragonflydb/dragonfly/blob/main/LICENSE.md) with a limit on use; not open source.
- **Apache Kvrocks** (Apache-2.0) and **Microsoft Garnet** (MIT): whether a script is one step there is UNVERIFIED; Garnet has scripts [off by default](https://github.com/microsoft/garnet/blob/main/libs/host/defaults.conf).
- **Azure Managed Redis:** Redis Ltd.'s commercial software, [7.4 by default](https://learn.microsoft.com/en-us/azure/redis/overview).
- **`redis-py`** (MIT): made for Redis, its support for Valkey is UNVERIFIED. **Valkey GLIDE** (Apache-2.0): brings `cffi` and `protobuf`, more than one script needs.

## What would change it
- We host on Azure alone: compare Azure Managed Redis with a Valkey container of our own.
- Valkey fails the contract tests, or is too slow for the 0.25 s limit on a real host.
- The founders allow AGPL for a server we run unchanged: Redis 8 becomes possible; we found nothing in it that this job needs.

## Consequences
- Whenever another server takes over, planned maintenance included, the memory starts at 0. For up to an hour each of our servers then keeps to its share of the hourly limits. That is strict, and safe.
- Google's own default policy throws out keys that have an end time when memory is full ([settings](https://docs.cloud.google.com/memorystore/docs/valkey/supported-instance-configurations)). All our counters have one, so the policy must be set when the instance is made; until then every server counts alone.
- An instance split over several machines is refused, because the one memory key cannot sit next to every tenant's counters. Our need is small: a hit took 80 bytes in a counter of 300 or 600 hits (measured in CI, 2026-12-24), so a company of 100 people at every limit for a full hour needs about 1.3 MB for 16,600 hits. The sum: 12,000 turns of the last hour (the company's 200 a minute) and 3,000 new sessions (30 for each person), then the last minute, counted once for the person and once for the company: 2 x 200 turns and 2 x 600 tool calls.
- Google's sign-in tokens last [one hour by default](https://docs.cloud.google.com/memorystore/docs/valkey/about-iam-auth). The adapter asks for a password for each new connection, so the host refreshes the token outside that call.
- Still to do under SEC-009: the host wiring, the number of servers, the key secret, the alert and the load test on a host. What else is inside the server's container image is for counsel, as in Q-15.
- Prices were not compared.

## Supersedes
none. It carries out Q-562 and fits Q-15.
