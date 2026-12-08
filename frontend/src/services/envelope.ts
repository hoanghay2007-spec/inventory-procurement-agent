import type {
  Capability,
  EnvelopeStatus,
  RequestEnvelope,
  ResponseEnvelope,
} from '../types/agent'

const VALID_TYPES = new Set(['request', 'response', 'final'])
const VALID_STATUSES = new Set<EnvelopeStatus>(['SUCCESS', 'PARTIAL', 'ERROR'])
const REQUIRED_FIELDS = [
  'message_id',
  'conversation_id',
  'trace_id',
  'from',
  'to',
  'type',
] as const

export class ProtocolValidationError extends Error {
  readonly details: Record<string, unknown>

  constructor(message: string, details: Record<string, unknown> = {}) {
    super(message)
    this.name = 'ProtocolValidationError'
    this.details = details
  }
}

export function newId(prefix: string): string {
  const random =
    typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID().replace(/-/g, '').slice(0, 12)
      : Math.random().toString(16).slice(2, 14).padEnd(12, '0')
  return `${prefix}-${random}`
}

export function buildRequestEnvelope(params: {
  capability: Capability | string
  input: Record<string, unknown>
  from: string
  to: string
  conversationId?: string
  traceId?: string
  messageId?: string
}): RequestEnvelope {
  return {
    message_id: params.messageId || newId('msg'),
    conversation_id: params.conversationId || newId('conv'),
    trace_id: params.traceId || newId('trace'),
    from: params.from,
    to: params.to,
    type: 'request',
    payload: {
      capability: params.capability,
      input: params.input,
    },
  }
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

export function parseAndValidateResponseEnvelope(
  body: unknown,
  request: RequestEnvelope,
): ResponseEnvelope {
  if (!isPlainObject(body)) {
    throw new ProtocolValidationError('Envelope must be a JSON object')
  }

  for (const field of REQUIRED_FIELDS) {
    const val = body[field]
    if (typeof val !== 'string' || !val.trim()) {
      throw new ProtocolValidationError(
        `Envelope field '${field}' must be a non-empty string`,
        { field },
      )
    }
  }

  const msgType = (body.type as string).trim()
  if (!VALID_TYPES.has(msgType) || msgType !== 'response') {
    throw new ProtocolValidationError(
      `Expected envelope type 'response', got '${msgType}'`,
      { field: 'type', value: msgType },
    )
  }

  const replyTo = body.reply_to
  if (typeof replyTo !== 'string' || !replyTo.trim()) {
    throw new ProtocolValidationError(
      "Response envelope missing non-empty 'reply_to'",
      { field: 'reply_to' },
    )
  }

  const rawStatus = body.status
  if (
    typeof rawStatus !== 'string' ||
    !VALID_STATUSES.has(rawStatus.trim() as EnvelopeStatus)
  ) {
    throw new ProtocolValidationError(
      `Invalid response status: '${String(rawStatus)}'`,
      { field: 'status', value: rawStatus },
    )
  }
  const status = rawStatus.trim() as EnvelopeStatus

  if (!isPlainObject(body.payload)) {
    throw new ProtocolValidationError("Envelope field 'payload' must be a JSON object", {
      field: 'payload',
    })
  }
  const payload = body.payload

  if (status === 'ERROR') {
    const errObj = payload.error
    if (!isPlainObject(errObj)) {
      throw new ProtocolValidationError(
        'ERROR response must include a JSON object at payload.error',
        { field: 'payload.error' },
      )
    }
    const errCode = errObj.error_code ?? errObj.code
    if (typeof errCode !== 'string' || !errCode.trim()) {
      throw new ProtocolValidationError(
        'ERROR response payload.error must include a non-empty error_code',
        { field: 'payload.error.error_code' },
      )
    }
  }

  const envelope: ResponseEnvelope = {
    message_id: (body.message_id as string).trim(),
    conversation_id: (body.conversation_id as string).trim(),
    trace_id: (body.trace_id as string).trim(),
    reply_to: replyTo.trim(),
    from: (body.from as string).trim(),
    to: (body.to as string).trim(),
    type: 'response',
    status,
    payload,
  }

  const mismatches: Record<string, { expected: string; actual: string }> = {}
  if (envelope.conversation_id !== request.conversation_id) {
    mismatches.conversation_id = {
      expected: request.conversation_id,
      actual: envelope.conversation_id,
    }
  }
  if (envelope.trace_id !== request.trace_id) {
    mismatches.trace_id = { expected: request.trace_id, actual: envelope.trace_id }
  }
  if (envelope.reply_to !== request.message_id) {
    mismatches.reply_to = { expected: request.message_id, actual: envelope.reply_to }
  }
  if (envelope.from !== request.to) {
    mismatches.from = { expected: request.to, actual: envelope.from }
  }
  if (envelope.to !== request.from) {
    mismatches.to = { expected: request.from, actual: envelope.to }
  }

  if (Object.keys(mismatches).length > 0) {
    throw new ProtocolValidationError(
      `Response correlation mismatch: ${Object.keys(mismatches).join(', ')}`,
      { mismatches },
    )
  }

  return envelope
}