# TV3 Distributed-System Evaluation (Local / Pre-Cross-Team)

## 1. Purpose and boundary

This document records the TV3 evaluation work that can be completed before real cross-team partners are connected.

It covers the Inventory Agent's own communication layer: Registry discovery boundary, Direct HTTP invocation, Broker request/response handling, bounded retry, duplicate delivery behavior, and observability.

This is **not** evidence of real cross-team interoperability. MockRegistry, MockTransport, AsyncMock, and local test doubles are test fixtures only. The final acceptance requirement of three real Agents from three teams remains BLOCKED until partner integration is performed.

## 2. Evaluation questions

1. Does Direct HTTP invocation propagate the workflow Trace ID and stable business Idempotency-Key?
2. Are retries bounded and restricted to operations carrying an Idempotency-Key?
3. Does each retry preserve conversation_id, trace_id and idempotency_key while creating a new message_id?
4. Are terminal HTTP, transport, Registry and response-validation failures classified without leaking remote payloads or credentials?
5. Does Broker processing ACK only after the response path is handled, and leave transient failures unACKed for redelivery?
6. Can Broker redelivery be correlated and safely replayed using the business idempotency key?
7. Can logs reconstruct an Agent hop using trace_id, conversation_id, message_id and agent_path?

## 3. Existing automated evidence

The following are code-level automated tests already present in the repository. They are not production measurements.

| Area | Existing test coverage | Evidence type |
|---|---|---|
| Direct HTTP trace and idempotency propagation | `tests/unit/test_agent_client.py::test_invoke_success_and_propagates_trace_and_idempotency` | MockTransport unit test |
| Retry identity and bounded attempts | `test_invoke_retries_503_with_same_operation_identity_and_new_message_id`, `test_invoke_stops_after_two_retries_and_preserves_idempotency_key` | MockTransport unit tests |
| No retry without key / terminal 4xx | `test_invoke_timeout_without_key_is_not_retried`, `test_invoke_does_not_retry_503_without_idempotency_key`, `test_invoke_does_not_retry_terminal_4xx_even_with_idempotency_key` | MockTransport unit tests |
| Direct HTTP failure classification | Registry unavailable, timeout and invalid JSON failure-log tests in the same module | MockTransport / FakeRegistry unit tests |
| Direct HTTP completion observability | `test_invoke_success_emits_correlated_completion_log` | Log-capture unit test |
| Broker send/receive/ACK observability | `tests/unit/test_broker_observability.py` | MockTransport and log-capture unit tests |
| Broker worker failure / no-ACK behavior | `tests/test_broker_worker.py` | Broker AsyncMock unit tests |
| Broker duplicate delivery | `test_duplicate_delivery_reuses_business_idempotency_key` and `tests/integration/test_tv4_api_integration.py::test_broker_redelivery_replays_tv4_idempotent_reservation` | Worker test / local DB integration test |
| Trace propagation through Broker ACK | Worker tests assert ACK receives the message trace_id | Broker AsyncMock unit tests |

Run the relevant test set:

```bash
pytest -q tests/unit/test_agent_client.py tests/unit/test_broker_observability.py tests/test_broker_agent_client.py tests/test_broker_worker.py
```

Run the full suite (including database-backed tests where the environment is configured):

```bash
pytest -q
```

## 4. Controlled experiment matrix

Use the following matrix for repeatable evaluation. Record actual output; do not infer a PASS from implementation alone.

| ID | Experiment | Controlled condition | Expected observation | Status |
|---|---|---|---|---|
| TV3-E01 | Direct HTTP success | One discovered provider returns a valid correlated envelope | One completion event; same trace and conversation IDs | Automated test exists |
| TV3-E02 | Direct HTTP timeout without key | Provider times out; no Idempotency-Key | One attempt; terminal unavailable error; failure event | Automated test exists |
| TV3-E03 | Retry transient 503 | Provider returns 503 then valid response; key supplied | At most two retries; same key/trace/conversation; new message_id per attempt | Automated test exists |
| TV3-E04 | Retry exhaustion | Provider returns 503 for all attempts; key supplied | Three total attempts; bounded backoff; terminal failure | Automated test exists |
| TV3-E05 | Terminal HTTP rejection | Provider returns non-retryable 4xx | No retry; protocol error | Automated test exists |
| TV3-E06 | Invalid response | Provider returns invalid JSON or mismatched correlation fields | Reject response; failure event; do not log response body | Automated correlation tests cover invalid JSON and mismatched reply_to, conversation_id, trace_id, sender and recipient |
| TV3-E07 | Registry unavailable | Discovery raises RegistryError | Invocation fails safely; failure event | Automated test exists |
| TV3-E08 | Broker duplicate delivery | First ACK fails; same request is delivered again | Receiver reprocesses transport message; TV4 durable idempotency prevents duplicate business side effect | Worker test and local DB integration test exist |
| TV3-E09 | Broker transient send failure | Response send fails | No ACK; message remains eligible for redelivery | Worker unit test exists |
| TV3-E10 | Trace reconstruction | Correlate Direct HTTP and Broker events by trace_id/conversation_id | Agent path and message lifecycle can be reconstructed | Log field tests exist; end-to-end external trace not yet evidenced |
| TV3-E11 | Real partner offline/timeout | Real partner Agent is unavailable | Bounded timeout/retry and useful error/partial result | BLOCKED: requires partner |
| TV3-E12 | Three-Agent workflow | Inventory Agent + two real Agents from other teams | One task completes with trace evidence across all three | BLOCKED: requires partners |

## 5. Metrics to collect

For each actual run, record:

- total invocation latency (ms);
- per-attempt latency (ms);
- retry_count;
- HTTP status or safe error category;
- number of Broker deliveries;
- number of ACK attempts and successful ACKs;
- number of response messages;
- Trace ID and Agent path.

Do not invent numerical results. Latency values must come from actual run output or logs. Compare median and p95 only after collecting a sufficient sample; report sample size and environment alongside each statistic.

Suggested evidence table:

| Run ID | Test ID | Environment | Sample size | Median latency | p95 latency | Retries | Outcome | Evidence |
|---|---|---|---:|---:|---:|---:|---|---|
| Pending | TV3-E01 | Local | — | — | — | — | Not measured | — |

## 6. Interpretation and known limitations

- Unit tests validate client behavior against controlled doubles; they do not validate partner interoperability, DNS, TLS, firewall, Registry lifecycle or remote service availability.
- A timeout is an uncertain remote outcome. It does not prove that the remote Agent did not perform a side effect.
- Retry is enabled only when an Idempotency-Key is supplied. TV3 preserves the key; TV4 owns durable deduplication and side-effect protection.
- Broker HTTP 202 means message accepted by Broker, not processed by the recipient.
- Missing ACK can cause redelivery. Transport message_id and business idempotency_key serve different purposes.
- Registry is used for discovery/lifecycle, not as a business request proxy.
- `https://pull.invalid` is a Broker Pull marker and must never be called as an HTTP business endpoint.
- Circuit Breaker, distributed lock, replication and full monitoring dashboard remain out of core scope.

## 7. Current conclusion

The repository contains automated local evidence for important TV3 communication and failure-handling behaviors. This supports a **pre-cross-team implementation evaluation**, not final distributed-network acceptance.

Real partner interoperability, end-to-end multi-Agent trace reconstruction and partner-offline experiments remain **BLOCKED** until two partner Agents are available. Report these as pending rather than passed.


## 8. Additional correlation tests (PR #40 follow-up)

The test suite now explicitly exercises the Direct HTTP response correlation guards:

- wrong `reply_to`;
- wrong `conversation_id`;
- wrong `trace_id`;
- wrong sender;
- wrong recipient.

Each case must raise `AgentProtocolError`, emit exactly one safe `agent_invocation_failed` event with the expected error category, and never emit a success event.

Broker response correlation tests now cover:

- sender and recipient mismatch;
- conversation and trace mismatch;
- unsupported message type;
- missing response message_id;
- rejected response completing the pending Future with `ResponseProtocolError`, not a successful result.

These are deterministic unit tests. They verify protocol guards and correlation behavior but do not establish network-level trace continuity across independent deployed Agents.


## 9. Broker response ACK fault-injection tests (PR #40 follow-up)

Additional worker tests cover the response-consumer boundary:

- If the response handler raises a transient exception, the worker does not ACK the Broker message. This leaves the message eligible for Broker redelivery.
- If the response handler completes successfully, ACK is invoked only after the handler has finished processing.
- The ACK call carries the original message Trace ID.
- If no response handler is configured, the current worker terminally ACKs and discards the response. A deployment that needs request/response correlation must inject the PendingRequestManager response handler.
- If response handling succeeds but ACK fails, a redelivery may invoke the handler again; response handling must be replay-tolerant.

These tests use AsyncMock and deterministic scheduling. They validate ACK ordering and failure semantics, not the Broker service's actual redelivery timing or delivery guarantees.


## 10. Reproducible local Direct HTTP benchmark

A standalone benchmark runner is available at `scripts/benchmark_direct_http.py`.

Run from the repository root:

```bash
python scripts/benchmark_direct_http.py --samples 500 --concurrency 1
python scripts/benchmark_direct_http.py --samples 1000 --concurrency 10
```

The script reports sample size, concurrency, wall-clock duration, throughput, minimum, mean, median (p50), p95 (nearest-rank) and maximum invocation latency.

**Measurement boundary:** the benchmark uses `httpx.MockTransport` and an in-memory Registry stub. It measures local Python/AgentClient validation and scheduling overhead only. It excludes sockets, DNS, TLS, actual Registry discovery, remote Agent execution, Broker delivery and database work. Therefore these values must be labeled *local MockTransport benchmark*, never end-to-end Agent/network latency.

For a meaningful comparison, record Python version, OS/CPU, dependency versions, sample size and concurrency. Run multiple independent trials and compare distributions; do not treat one run as a stable performance claim. A future real-network benchmark requires an authorized reachable test Agent and must be reported separately.


### Benchmark runner automated checks

`tests/test_direct_http_benchmark.py` covers nearest-rank percentile behavior, empty-sample rejection and a small concurrent benchmark smoke run. The smoke test validates output shape and basic metric invariants; it is not a statistically meaningful performance sample and must not be cited as a performance result.


## 11. Additional Broker cancellation and redelivery fault tests

The follow-up worker tests exercise three at-least-once edge cases:

- Cancellation while a synchronous request handler is running through `asyncio.to_thread`: the coroutine propagates cancellation and does not ACK, while the already-running thread may continue. The test confirms the business `idempotency_key` reaches the handler. It does **not** prove durable deduplication; that remains TV4's responsibility.
- Receive and stop complete in the same scheduling window: shutdown wins, the received batch is not processed or ACKed, and it remains dependent on Broker redelivery semantics.
- Response handling succeeds but ACK fails: replaying the same Broker response invokes the response handler again. The response consumer must therefore be idempotent; `PendingRequestManager` ignores a response when its Future has already completed.

These are deterministic local tests. They do not establish the Broker service's visibility timeout, lease, or redelivery timing. No production behavior or external Broker guarantee is inferred from AsyncMock.


## 12. Runtime smoke evidence (2026-12-30)

The following observations were supplied from an actual local Windows runtime session. They are kept separate from automated unit/integration tests and from real cross-team acceptance.

| Check | Observed result | Evidence boundary |
|---|---|---|
| Local Agent health | `GET http://127.0.0.1:8010/health` returned HTTP 200 with `status=healthy` and `agent_id=inventory-agent-` | Local process health only |
| Public tunnel health | Quick Tunnel `GET /health` returned HTTP 200 with the same healthy status and Agent ID | Public reachability at the time of the run; Quick Tunnel URL is ephemeral |
| Registry lifecycle | Dashboard showed the Agent ONLINE and Companion logs reported heartbeat accepted | Registry registration/lease evidence at the time of the run |
| Identity | Client Credentials authentication succeeded; token was received and scopes included `broker:send`, `broker:receive`, `broker:ack` | Identity authentication and scope grant; token value is intentionally not recorded |
| Broker Send | Broker accepted a message addressed to `tin_tuc` and returned a message ID | Broker acceptance only; does not prove recipient processing |
| Broker Receive | Authenticated receive returned an empty message list for `inventory-agent-` | Receive endpoint/auth path succeeded; no inbound delivery was observed |
| Broker Worker polling | Runtime logs showed successful long-poll receive responses with zero messages and continued polling | Worker poll loop is active; no request/response round trip was demonstrated |

### Interpretation

- The local service, public health route, Registry lifecycle, Identity authentication and Broker send/receive access paths have runtime smoke evidence.
- The Broker Send check targeted another Agent ID. The empty receive result for `inventory-agent-` is therefore not a failed delivery test and does not prove that another Agent can reach this Agent.
- No Broker request was observed arriving at Inventory Agent, so request processing, response send, and receiver ACK have not been verified end-to-end against the deployed Broker.
- No real partner Agent workflow or three-Agent trace has been executed. TV3-E11 and TV3-E12 remain BLOCKED until two partner Agents are online and their contracts are confirmed.
- No Observability Infra collector/export has been demonstrated. The current evidence is structured application logs and trace-correlation fields, not centralized telemetry export.

Do not publish credential contents, JWTs, Authorization headers, Registry ownership credentials, or client secrets in runtime evidence.
