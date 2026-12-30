# TV3 Distributed Integration Status

This document separates implemented TV3 code from integrations that cannot be completed without an authoritative external contract or another module's business handler.

## Implemented in this branch

- Direct HTTP `POST /agent` and `GET /health`.
- Shared Request Dispatcher used by both HTTP ingress and Broker Pull ingress.
- Contract capability-name recognition with explicit mock responses only for capabilities that have no registered business handler.
- Broker Pull send/receive/ACK client and worker.
- Identity Client Credentials flow using the documented Identity endpoint, HTTP Basic agent_id/client_secret, resource and scopes.
- Identity response validation for Bearer token type, positive expiry and all requested scopes.
- Trace ID propagation in HTTP responses and Broker requests; structured request/worker logs.
- Bounded long-poll wait and reconnect delay; no blind retry of ambiguous Broker send operations.
- Graceful worker shutdown.

## Not implemented / integration pending

### Registry Discovery and lifecycle

- Implemented a public read-only Registry v1 client: `GET /v1/agents?capability=...` and `GET /v1/agents/{agent_id}/status`.
- Discovery requires no Join Token or ownership credential. It validates the response schema, returns an empty list for no match, filters non-ONLINE providers, and distinguishes Registry/network failures from no providers.
- Registry registration, re-registration and heartbeat are performed by the official Registry Dashboard + Lifecycle Companion workflow. TV3 must provision the Agent Card and run exactly one Companion/lifecycle manager for the Agent ID; no custom heartbeat implementation is added.
- Keep the Dashboard JSON and ownership credential outside Git. The Companion checks the local Health URL and maintains the Registry lease.
- The default Registry base URL is configurable with `REGISTRY_URL`.

### Identity deployment configuration

Identity is conditionally integrated because the course infrastructure provides the Identity Gateway and Broker scopes. Runtime operation still requires a valid credential file supplied outside the repository.

### Business capabilities

Current runtime wiring (main, after PR #48 / S11):

- TV4 registers inventory and reservation handlers when `DATABASE_URL` is configured.
- TV2 registers `process_inventory_request`, `suggest_substitute`, and `build_procurement_plan` after TV4 registration under the same condition.
- TV2 obtains availability and creates reservations through the shared Dispatcher; it does not access the Inventory database directly.
- Unregistered capabilities may still return the explicit `MOCK` fallback. A passing local test suite proves the in-process registration and handler contracts, not real cross-team Agent communication.
- TV2 currently uses `DatasetOfferSource` for deterministic demo/test supplier offers. `RemoteAgentOfferSource` is intentionally not implemented until a real Supplier Agent contract and partner access are confirmed.

TV2 owns AI, substitution and procurement business logic; TV4 owns inventory, reservation, transaction and persistent idempotency. TV3 owns transport and distributed integration, not those business rules or persistence.

### Broker duplicate delivery

The worker sends the response before ACK, as required by the Broker contract. If response send succeeds but ACK fails, the Broker may redeliver and a duplicate response may be emitted. TV4 owns durable business idempotency and side-effect protection; durable response replay requires a cross-owner integration decision and is not simulated in TV3 memory.

## Operational caveats

- Broker HTTP 202 means the Broker accepted a message; it does not prove recipient processing.

- A response message is passed to the injected response handler when one is configured; the worker ACKs only after that handler completes successfully.
- If the response handler raises, the worker does not ACK, leaving the message eligible for Broker redelivery.
- If no response handler is configured, the current worker treats the response as a terminal discard and ACKs it successfully. Deployments that expect request/response correlation must inject the PendingRequestManager response handler; otherwise the response is lost to that consumer after ACK.
- ACK failure after successful response handling can cause the response handler to run again on redelivery. The response handler must tolerate replay.
- A Broker `failed` ACK and unacknowledged-message redelivery behavior must follow the deployed Broker policy.
- Registry availability and stale Agent Cards remain runtime risks; discovery does not guarantee the remote endpoint remains reachable. The caller must still use bounded HTTP timeouts and handle provider unavailability.
