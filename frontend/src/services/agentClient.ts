import type {
  AgentCallRecord,
  Capability,
  FaultSimulationOptions,
  HealthResponse,
  LoadTestSummary,
  RequestEnvelope,
  ResponseEnvelope,
  ResponsePayload,
} from '../types/agent'
import {
  ProtocolValidationError,
  buildRequestEnvelope,
  newId,
  parseAndValidateResponseEnvelope,
} from './envelope'

export const SIDE_EFFECT_CAPABILITIES = new Set<string>([
  'reserve_stock',
  'fulfill_reservation',
  'cancel_reservation',
])

const RETRYABLE_ERROR_CODES = new Set(['TIMEOUT', 'AGENT_UNAVAILABLE'])
const RETRYABLE_HTTP_STATUSES = new Set([502, 503, 504])
const BACKOFF_MS = [500, 1000, 2000]

export interface ClientConfig {
  baseUrl: string
  agentId: string
  clientId: string
  timeoutMs?: number
  maxRetries?: number
}

function normalizeBaseUrl(baseUrl: string): string {
  return baseUrl.trim().replace(/\/+$/, '') || '/api'
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms))
}

async function fetchWithTimeout(
  url: string,
  init: RequestInit,
  timeoutMs: number,
): Promise<Response> {
  const controller = new AbortController()
  const timer = window.setTimeout(() => controller.abort(), timeoutMs)
  try {
    return await fetch(url, { ...init, signal: controller.signal })
  } finally {
    window.clearTimeout(timer)
  }
}

export async function checkHealth(
  config: ClientConfig,
): Promise<{ data: HealthResponse; latencyMs: number }> {
  const baseUrl = normalizeBaseUrl(config.baseUrl)
  const timeoutMs = config.timeoutMs ?? 5000
  const started = performance.now()

  let response: Response
  try {
    response = await fetchWithTimeout(`${baseUrl}/health`, { method: 'GET' }, timeoutMs)
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new Error(`TIMEOUT: Health check timed out after ${timeoutMs}ms`)
    }
    throw new Error(
      `AGENT_UNAVAILABLE: Cannot reach ${baseUrl}/health (${err instanceof Error ? err.message : 'network error'})`,
    )
  }

  const latencyMs = Math.max(1, Math.round(performance.now() - started))

  let body: unknown
  try {
    body = await response.json()
  } catch {
    throw new Error(`PROTOCOL_ERROR: Non-JSON health response (HTTP ${response.status})`)
  }

  if (typeof body !== 'object' || body === null || Array.isArray(body)) {
    throw new Error(`PROTOCOL_ERROR: Health response must be a JSON object (HTTP ${response.status})`)
  }

  const record = body as Record<string, unknown>
  if (!response.ok) {
    throw new Error(`HTTP ${response.status}: Health check failed`)
  }

  if (typeof record.status !== 'string' || !record.status.trim()) {
    throw new Error("PROTOCOL_ERROR: Health response missing non-empty 'status'")
  }

  return { data: record as HealthResponse, latencyMs }
}

interface AttemptOutcome {
  ok: boolean
  retryable: boolean
  record: AgentCallRecord
}

async function sendOnce(
  config: ClientConfig,
  requestEnvelope: RequestEnvelope,
  idempotencyKey: string | null,
  attempt: number,
  faults?: FaultSimulationOptions,
): Promise<AttemptOutcome> {
  const baseUrl = normalizeBaseUrl(config.baseUrl)
  const timeoutMs = config.timeoutMs ?? 10000
  const started = performance.now()

  const makeRecord = (
    partial: Omit<
      AgentCallRecord,
      'id' | 'timestamp' | 'capability' | 'sourceMode' | 'attempts' | 'idempotencyKey' | 'requestEnvelope'
    >,
  ): AgentCallRecord => ({
    id: newId('call'),
    timestamp: new Date().toISOString(),
    capability: String(requestEnvelope.payload.capability),
    sourceMode: 'live',
    attempts: attempt + 1,
    idempotencyKey,
    requestEnvelope,
    ...partial,
  })

  if (faults?.simulateNetworkDrop) {
    await sleep(30)
    return {
      ok: false,
      retryable: true,
      record: makeRecord({
        httpStatus: null,
        envelopeStatus: 'TRANSPORT_ERROR',
        latencyMs: Math.round(performance.now() - started),
        responseEnvelope: null,
        errorCode: 'AGENT_UNAVAILABLE',
        errorMessage: 'Simulated Network Drop: Inventory Agent unreachable',
        errorDetails: { simulated: true, scenario: 'network_drop' },
        preservedPayload: null,
      }),
    }
  }

  if (faults?.simulateTimeout) {
    await sleep(60)
    return {
      ok: false,
      retryable: true,
      record: makeRecord({
        httpStatus: null,
        envelopeStatus: 'TRANSPORT_ERROR',
        latencyMs: Math.round(performance.now() - started),
        responseEnvelope: null,
        errorCode: 'TIMEOUT',
        errorMessage: `Simulated Client Timeout after ${timeoutMs}ms (remote outcome unknown)`,
        errorDetails: { simulated: true, scenario: 'timeout' },
        preservedPayload: null,
      }),
    }
  }

  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    'X-Trace-Id': requestEnvelope.trace_id,
  }
  if (idempotencyKey) {
    headers['Idempotency-Key'] = idempotencyKey
  }

  let httpResponse: Response
  try {
    httpResponse = await fetchWithTimeout(
      `${baseUrl}/agent`,
      {
        method: 'POST',
        headers,
        body: JSON.stringify(requestEnvelope),
      },
      timeoutMs,
    )
  } catch (err) {
    const latencyMs = Math.max(1, Math.round(performance.now() - started))
    const isTimeout = err instanceof DOMException && err.name === 'AbortError'
    return {
      ok: false,
      retryable: true,
      record: makeRecord({
        httpStatus: null,
        envelopeStatus: 'TRANSPORT_ERROR',
        latencyMs,
        responseEnvelope: null,
        errorCode: isTimeout ? 'TIMEOUT' : 'AGENT_UNAVAILABLE',
        errorMessage: isTimeout
          ? `Request timed out after ${timeoutMs}ms`
          : `Inventory Agent unreachable (${err instanceof Error ? err.message : 'network error'})`,
        errorDetails: null,
        preservedPayload: null,
      }),
    }
  }

  const latencyMs = Math.max(1, Math.round(performance.now() - started))
  const httpStatus = httpResponse.status

  let rawBody: unknown
  try {
    rawBody = await httpResponse.json()
  } catch {
    if (RETRYABLE_HTTP_STATUSES.has(httpStatus)) {
      return {
        ok: false,
        retryable: true,
        record: makeRecord({
          httpStatus,
          envelopeStatus: 'TRANSPORT_ERROR',
          latencyMs,
          responseEnvelope: null,
          errorCode: httpStatus === 504 ? 'TIMEOUT' : 'AGENT_UNAVAILABLE',
          errorMessage: `Transient HTTP error (HTTP ${httpStatus})`,
          errorDetails: null,
          preservedPayload: null,
        }),
      }
    }
    return {
      ok: false,
      retryable: false,
      record: makeRecord({
        httpStatus,
        envelopeStatus: 'PROTOCOL_ERROR',
        latencyMs,
        responseEnvelope: null,
        errorCode: 'INTERNAL_ERROR',
        errorMessage: `Non-JSON response (HTTP ${httpStatus})`,
        errorDetails: { reason: 'PROTOCOL_ERROR' },
        preservedPayload: null,
      }),
    }
  }

  if (
    httpStatus === 422 &&
    typeof rawBody === 'object' &&
    rawBody !== null &&
    'detail' in rawBody &&
    !('type' in rawBody)
  ) {
    return {
      ok: false,
      retryable: false,
      record: makeRecord({
        httpStatus,
        envelopeStatus: 'ERROR',
        latencyMs,
        responseEnvelope: null,
        errorCode: 'INVALID_REQUEST',
        errorMessage: 'Request failed schema validation (HTTP 422)',
        errorDetails: { detail: (rawBody as { detail: unknown }).detail },
        preservedPayload: null,
      }),
    }
  }

  if (
    RETRYABLE_HTTP_STATUSES.has(httpStatus) &&
    !(typeof rawBody === 'object' && rawBody !== null && 'type' in rawBody)
  ) {
    return {
      ok: false,
      retryable: true,
      record: makeRecord({
        httpStatus,
        envelopeStatus: 'TRANSPORT_ERROR',
        latencyMs,
        responseEnvelope: null,
        errorCode: httpStatus === 504 ? 'TIMEOUT' : 'AGENT_UNAVAILABLE',
        errorMessage: `Transient gateway error (HTTP ${httpStatus})`,
        errorDetails: null,
        preservedPayload: null,
      }),
    }
  }

  let responseEnvelope: ResponseEnvelope
  try {
    responseEnvelope = parseAndValidateResponseEnvelope(rawBody, requestEnvelope)
  } catch (err) {
    const details = err instanceof ProtocolValidationError ? err.details : {}
    return {
      ok: false,
      retryable: false,
      record: makeRecord({
        httpStatus,
        envelopeStatus: 'PROTOCOL_ERROR',
        latencyMs,
        responseEnvelope: null,
        errorCode: 'INTERNAL_ERROR',
        errorMessage: err instanceof Error ? err.message : 'Invalid response envelope',
        errorDetails: { reason: 'PROTOCOL_ERROR', ...details },
        preservedPayload: null,
      }),
    }
  }

  if (httpStatus >= 200 && httpStatus < 300) {
    if (responseEnvelope.status === 'SUCCESS' || responseEnvelope.status === 'PARTIAL') {
      return {
        ok: true,
        retryable: false,
        record: makeRecord({
          httpStatus,
          envelopeStatus: responseEnvelope.status,
          latencyMs,
          responseEnvelope,
          errorCode: null,
          errorMessage: null,
          errorDetails: null,
          preservedPayload: null,
        }),
      }
    }

    const { errorCode, errorMessage, errorDetails } = extractError(responseEnvelope.payload)
    return {
      ok: false,
      // A business ERROR returned over 2xx is not retried automatically.
      retryable: false,
      record: makeRecord({
        httpStatus,
        envelopeStatus: 'ERROR',
        latencyMs,
        responseEnvelope,
        errorCode,
        errorMessage,
        errorDetails,
        preservedPayload: responseEnvelope.payload,
      }),
    }
  }

  if (httpStatus >= 400) {
    if (responseEnvelope.status !== 'ERROR') {
      return {
        ok: false,
        retryable: false,
        record: makeRecord({
          httpStatus,
          envelopeStatus: 'PROTOCOL_ERROR',
          latencyMs,
          responseEnvelope,
          errorCode: 'INTERNAL_ERROR',
          errorMessage: `HTTP ${httpStatus} cannot carry envelope status '${responseEnvelope.status}'`,
          errorDetails: { reason: 'PROTOCOL_ERROR' },
          preservedPayload: responseEnvelope.payload,
        }),
      }
    }

    const { errorCode, errorMessage, errorDetails } = extractError(responseEnvelope.payload)
    const retryable =
      RETRYABLE_HTTP_STATUSES.has(httpStatus) && RETRYABLE_ERROR_CODES.has(errorCode)

    return {
      ok: false,
      retryable,
      record: makeRecord({
        httpStatus,
        envelopeStatus: 'ERROR',
        latencyMs,
        responseEnvelope,
        errorCode,
        errorMessage,
        errorDetails,
        preservedPayload: responseEnvelope.payload,
      }),
    }
  }

  return {
    ok: false,
    retryable: false,
    record: makeRecord({
      httpStatus,
      envelopeStatus: 'PROTOCOL_ERROR',
      latencyMs,
      responseEnvelope,
      errorCode: 'INTERNAL_ERROR',
      errorMessage: `Unexpected HTTP status ${httpStatus}`,
      errorDetails: { reason: 'PROTOCOL_ERROR' },
      preservedPayload: responseEnvelope.payload,
    }),
  }
}

function extractError(payload: ResponsePayload): {
  errorCode: string
  errorMessage: string
  errorDetails: Record<string, unknown> | null
} {
  const err = payload.error ?? {}
  const errorCode =
    (typeof err.error_code === 'string' && err.error_code.trim()) ||
    (typeof err.code === 'string' && err.code.trim()) ||
    'INTERNAL_ERROR'
  const errorMessage =
    typeof err.message === 'string' && err.message.trim() ? err.message : 'Unknown error'
  const errorDetails =
    typeof err.details === 'object' && err.details !== null && !Array.isArray(err.details)
      ? err.details
      : null
  return { errorCode, errorMessage, errorDetails }
}

export async function callCapability(params: {
  config: ClientConfig
  capability: Capability | string
  input: Record<string, unknown>
  conversationId?: string
  traceId?: string
  idempotencyKey?: string | null
  faults?: FaultSimulationOptions
}): Promise<AgentCallRecord> {
  const maxRetries = params.config.maxRetries ?? 3
  const conversationId = params.conversationId?.trim() || newId('conv')
  const traceId = params.traceId?.trim() || newId('trace')
  const needsKey = SIDE_EFFECT_CAPABILITIES.has(params.capability)
  const idempotencyKey =
    params.idempotencyKey !== undefined
      ? params.idempotencyKey?.trim() || null
      : needsKey
        ? newId('idem')
        : null

  let attempt = 0
  while (true) {
    const req = buildRequestEnvelope({
      capability: params.capability,
      input: params.input,
      from: params.config.clientId,
      to: params.config.agentId,
      conversationId,
      traceId,
    })

    const outcome = await sendOnce(
      params.config,
      req,
      idempotencyKey,
      attempt,
      params.faults,
    )
    if (outcome.ok || !outcome.retryable || attempt >= maxRetries) {
      return outcome.record
    }

    const delay =
      params.faults?.simulateTimeout || params.faults?.simulateNetworkDrop
        ? 80
        : BACKOFF_MS[Math.min(attempt, BACKOFF_MS.length - 1)]
    await sleep(delay)
    attempt += 1
  }
}

export async function runBrowserLoadTest(params: {
  config: ClientConfig
  capability: Capability
  input: Record<string, unknown>
  totalRequests: number
  concurrency: number
  idempotencyMode: 'unique' | 'shared'
  onProgress?: (completed: number, total: number) => void
}): Promise<LoadTestSummary> {
  const started = performance.now()
  const sharedKey =
    SIDE_EFFECT_CAPABILITIES.has(params.capability) && params.idempotencyMode === 'shared'
      ? newId('idem')
      : null

  const latencies: number[] = []
  const statusCounts: Record<string, number> = {}
  const errorCodeCounts: Record<string, number> = {}
  let completed = 0
  let nextIndex = 0

  const worker = async () => {
    while (true) {
      const idx = nextIndex
      nextIndex += 1
      if (idx >= params.totalRequests) return

      const key = SIDE_EFFECT_CAPABILITIES.has(params.capability)
        ? sharedKey ?? newId('idem')
        : null

      const rec = await callCapability({
        config: { ...params.config, maxRetries: 0 },
        capability: params.capability,
        input: params.input,
        idempotencyKey: key,
      })

      latencies.push(rec.latencyMs)
      const statusKey = rec.envelopeStatus
      statusCounts[statusKey] = (statusCounts[statusKey] ?? 0) + 1
      if (rec.errorCode) {
        errorCodeCounts[rec.errorCode] = (errorCodeCounts[rec.errorCode] ?? 0) + 1
      }
      completed += 1
      params.onProgress?.(completed, params.totalRequests)
    }
  }

  const workerCount = Math.min(params.concurrency, params.totalRequests)
  await Promise.all(Array.from({ length: workerCount }, () => worker()))

  latencies.sort((a, b) => a - b)
  const p95Idx = Math.max(0, Math.floor(latencies.length * 0.95) - 1)
  const avg =
    latencies.length > 0
      ? Math.round(latencies.reduce((sum, v) => sum + v, 0) / latencies.length)
      : 0

  return {
    totalRequests: params.totalRequests,
    concurrency: params.concurrency,
    capability: params.capability,
    idempotencyMode: params.idempotencyMode,
    statusCounts,
    errorCodeCounts,
    minLatencyMs: latencies[0] ?? 0,
    avgLatencyMs: avg,
    p95LatencyMs: latencies[p95Idx] ?? 0,
    maxLatencyMs: latencies[latencies.length - 1] ?? 0,
    durationMs: Math.round(performance.now() - started),
  }
}

export function buildSamplePreviewRecord(params: {
  scenario: 'shortage_procurement' | 'sufficient_reserve'
  text: string
  config: ClientConfig
  conversationId: string
}): AgentCallRecord {
  const isReserve = params.scenario === 'sufficient_reserve'
  const idempotencyKey = isReserve ? newId('idem') : null
  const req = buildRequestEnvelope({
    capability: 'process_inventory_request',
    input: {
      text: params.text,
      require_reservation: isReserve,
      allow_substitute: !isReserve,
      deadline: '2026-12-15T17:00:00+07:00',
      budget: 2000000,
    },
    from: params.config.clientId,
    to: params.config.agentId,
    conversationId: params.conversationId,
  })

  const payload: ResponsePayload = isReserve
    ? {
        structured_request: {
          product: 'PHY-LAB-01',
          quantity: 10,
          require_reservation: true,
          allow_substitute: false,
          deadline: '2026-12-15',
          budget: 2000000,
          currency: 'VND',
        },
        availability: {
          product_id: 'PHY-LAB-01',
          requested_quantity: 10,
          on_hand: 18,
          reserved: 10,
          available: 8,
          shortage: 0,
          procurement_required: false,
        },
        reservation: {
          reservation_id: 'res-held-48a2',
          product: {
            product_id: 'PHY-LAB-01',
            product_name: 'Tài liệu thí nghiệm Vật lý đại cương 1',
          },
          quantity: 10,
          status: 'HELD',
          timestamps: {
            created_at: '2026-12-08T10:00:00Z',
            expires_at: '2026-12-08T10:15:00Z',
          },
        },
      }
    : {
        structured_request: {
          product: 'PHY-LAB-01',
          quantity: 30,
          require_reservation: true,
          allow_substitute: true,
          deadline: '2026-12-15',
          budget: 2000000,
          currency: 'VND',
        },
        availability: {
          product_id: 'PHY-LAB-01',
          requested_quantity: 30,
          on_hand: 18,
          reserved: 0,
          available: 18,
          shortage: 12,
          procurement_required: true,
        },
        // Contract: NO Partial Reservation when available (18) < requested (30)
        reservation: null,
        procurement_plan: {
          product_id: 'PHY-LAB-01',
          requested_quantity: 30,
          available_quantity: 18,
          shortage: 12,
          feasible: true,
          selected_supplier: {
            supplier_id: 'supplier-A',
            source_agent: 'supplier-agent-A',
            quantity: 12,
            price: 65000,
            total_cost: 780000,
            lead_time: 2,
            estimated_delivery: '2026-12-10T09:00:00Z',
            offer_timestamp: '2026-12-08T08:00:00Z',
          },
          total_cost: 780000,
          currency: 'VND',
          reason: null,
          rejected_offers: [],
        },
      }

  const res: ResponseEnvelope = {
    message_id: newId('msg'),
    conversation_id: req.conversation_id,
    trace_id: req.trace_id,
    reply_to: req.message_id,
    from: req.to,
    to: req.from,
    type: 'response',
    status: 'SUCCESS',
    payload,
  }

  return {
    id: newId('call'),
    timestamp: new Date().toISOString(),
    capability: 'process_inventory_request',
    sourceMode: 'preview',
    httpStatus: 200,
    envelopeStatus: 'SUCCESS',
    latencyMs: 284,
    attempts: 1,
    idempotencyKey,
    requestEnvelope: req,
    responseEnvelope: res,
    errorCode: null,
    errorMessage: null,
    errorDetails: null,
    preservedPayload: null,
  }
}