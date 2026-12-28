# Phase 3 – Resilience (TV3 scope)

## 1. Phase definition

The course roadmap defines Phase 3 as **Resilient**: health checks, failure detection, replication and failover.

The agreed project scope narrows what this team may implement in the core:
- Required: Inventory Agent `GET /health`, external Agent availability through Registry/status where available, bounded timeout/retry, safe unavailable/partial outcomes and logs/traces.
- Explicitly out of core: replication.
- Circuit Breaker is explicitly out of core.
- Do not introduce a second Registry, custom heartbeat, distributed lock, multi-supplier behavior or a monitoring dashboard.

TV3 implements the existing service health contract and client-side failure detection. Replication and automatic provider failover are not implemented in the core. Do not silently switch providers for a pinned target or side-effecting request. Retrying the same selected provider remains bounded and requires a stable Idempotency-Key; TV4 owns receiver-side durable deduplication.

## 2. Existing implementation observed on main

- FastAPI exposes `GET /health` returning `{status: "healthy", agent_id: ...}`.
- RegistryClient discovery filters non-ONLINE Agent Cards.
- RegistryClient exposes `get_status(agent_id)`.
- AgentClient currently discovers one provider, rejects zero providers and rejects multiple providers unless `target_agent_id` is specified.
- Direct HTTP has bounded timeout/retry; retry is only enabled when Idempotency-Key is supplied.
- BrokerWorker reconnects after polling exceptions using `broker_reconnect_seconds`.
- Registry Companion owns registration/heartbeat; application must not implement a competing heartbeat loop.

These are code observations, not proof of runtime deployment health.

## 3. Phase 3 work packages

### P3.1 Health endpoint contract
- Preserve the existing `GET /health` endpoint and its simple 2xx contract required by Registry Companion.
- Verify it returns 2xx and the configured Agent ID.
- Do not make liveness depend on optional Broker/Registry availability; otherwise a temporary dependency outage can cause the orchestrator/Companion to mark a healthy process dead.
- If a separate readiness endpoint is considered, first confirm it is accepted by the class Registry/Companion contract. Do not replace or change `/health` semantics unilaterally.

### P3.2 Failure detection
- Treat Registry ONLINE status as discovery information, not a guarantee that the next network call will succeed.
- Treat connection errors, timeout and retryable 502/503/504 as invocation failures; report safe categories and preserve Trace ID.
- Registry status lookup can be used for diagnosis, but it must not be inserted as an extra mandatory network round trip before every invocation.
- No custom heartbeat or circuit breaker.

### P3.3 Safe provider selection boundary
- A pinned `target_agent_id` must never be silently replaced.
- If no target is pinned, the current contract rejects ambiguous multiple providers. Do not add automatic provider rotation without a team-level policy.
- The current AgentClient does not automatically fail over to another provider after the selected provider becomes unavailable.
- Retrying the same provider is already bounded and requires Idempotency-Key.
- Any future provider failover for a side-effecting operation requires receiver-side durable idempotency and explicit approval of cross-provider key semantics. Otherwise fail with a clear unavailable/partial result.
- Registry is not a proxy and cannot perform failover on behalf of the caller.

### P3.4 Replication
- **Not implemented / out of core**, per `phạm vi báo cáo.docx`.
- Inventory DB replication, multi-primary, replica promotion and state synchronization belong outside TV3's current scope. TV3 must not create a local substitute or modify TV4 persistence.

## 4. Failure scenario matrix

| ID | Scenario | Expected behavior | Evidence required |
|---|---|---|---|
| P3-H01 | Agent process starts | `GET /health` returns 2xx and correct Agent ID | API test |
| P3-H02 | Registry returns OFFLINE card | Discovery excludes provider | RegistryClient unit test |
| P3-H03 | Registry status says OFFLINE | Diagnostic status is preserved; no invocation to that target | Registry status test |
| P3-F01 | Provider goes offline after discovery | Direct call times out/fails safely; bounded retry only with key | MockTransport fault test |
| P3-F02 | Registry unavailable | Invocation returns safe AgentUnavailableError and failure log | Existing test |
| P3-F03 | Multiple ONLINE providers, no target | AmbiguousProviderError; no arbitrary selection | Existing test |
| P3-F04 | Pinned provider unavailable | Fail for that provider; do not silently switch target | Unit test |
| P3-R01 | Broker endpoint temporarily unavailable | Worker reconnects after configured delay; cancellation remains responsive | Worker tests |
| P3-R02 | Shutdown requested during reconnect backoff | Stop event interrupts backoff promptly | Worker test |
| P3-R03 | Worker task cancelled during reconnect backoff | `CancelledError` propagates; no hidden retry task remains | Worker test |
| P3-FO01 | Provider failover to alternate Agent | Not enabled without explicit team policy and idempotency guarantees | BLOCKED / design decision |
| P3-REP01 | Inventory DB replication | Out of core | Not implemented |

## 5. Acceptance criteria for TV3 Phase 3

- `GET /health` behavior is covered by automated test and remains Companion-compatible.
- Discovery does not return OFFLINE providers.
- Registry ONLINE is not treated as proof of reachability.
- Timeout/offline errors are bounded, traceable and do not leak secrets.
- A pinned Agent target is never silently switched.
- Broker worker can reconnect and stop cleanly.
- No replication, circuit breaker, custom heartbeat or out-of-scope HA mechanism is introduced.

## 6. Current status

Current test coverage added on the TV3 branch:
- Health endpoint 2xx + configured Agent ID.
- Discovery filters OFFLINE/unknown states; status lookup preserves OFFLINE diagnostics.
- Stale discovery (provider goes unreachable after ONLINE discovery) fails with `AgentUnavailableError`; no retry without idempotency key.
- Pinned target does not silently fail over.
- Broker polling reconnect, stop during reconnect backoff, and cancellation during reconnect backoff.

These are automated tests using ASGI/MockTransport/fakes. They do not establish real deployed multi-Agent availability or real network failover. CI status must be checked against the exact current head.
