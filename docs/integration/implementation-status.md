# TV3 Distributed Integration Status

This document separates implemented TV3 code from integrations that cannot be completed without an authoritative external contract or another module's business handler.

## Implemented in this branch

- Direct HTTP `POST /agent` and `GET /health`.
- Shared Request Dispatcher used by both HTTP ingress and Broker Pull ingress.
- Contract capability-name recognition with explicit mock responses until TV2/TV4 register business handlers.
- Broker Pull send/receive/ACK client and worker.
- Identity Client Credentials flow using the documented Identity endpoint, HTTP Basic agent_id/client_secret, resource and scopes.
- Identity response validation for Bearer token type, positive expiry and all requested scopes.
- Trace ID propagation in HTTP responses and Broker requests; structured request/worker logs.
- Bounded long-poll wait and reconnect delay; no blind retry of ambiguous Broker send operations.
- Graceful worker shutdown.

## Not implemented / integration pending

### Registry Discovery and lifecycle

TV3 owns Registry registration, lookup by capability, status and endpoint resolution. The Registry guide available to this project documents Dashboard registration and Companion lifecycle, but does not provide a stable HTTP API request/response contract for a custom Registry client. Therefore this branch does not invent Registry endpoints or payloads and does not claim programmatic discovery is implemented.

Required next step: integrate the official Registry Companion/SDK or the current Registry API contract supplied by Registry Infra. Keep ownership credential/configuration outside Git. Do not implement a replacement heartbeat service.

### Identity deployment configuration

Identity is conditionally integrated because the course infrastructure provides the Identity Gateway and Broker scopes. Runtime operation still requires a valid credential file supplied outside the repository.

### Business capabilities

The dispatcher currently returns `MOCK` for recognized capability names. TV2 owns AI, substitution and procurement handlers; TV4 owns inventory, reservation, transaction and persistent idempotency handlers. TV3 must not implement those business rules or persistence.

### Broker duplicate delivery

The worker sends the response before ACK, as required by the Broker contract. If response send succeeds but ACK fails, the Broker may redeliver and a duplicate response may be emitted. TV4 owns durable business idempotency and side-effect protection; durable response replay requires a cross-owner integration decision and is not simulated in TV3 memory.

## Operational caveats

- Broker Pull response messages require an injected response handler. Without one, they remain unacknowledged rather than being silently discarded.
- A Broker `failed` ACK and unacknowledged-message redelivery behavior must follow the deployed Broker policy.
- Registry availability and stale Agent Cards must be handled by the future Registry client; discovery does not guarantee the remote endpoint remains reachable.
