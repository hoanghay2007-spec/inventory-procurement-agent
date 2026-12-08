import type { AgentCallRecord } from '../types/agent'

interface PipelineTraceCardProps {
  record: AgentCallRecord | null
}

type StepState = 'done' | 'mock' | 'error' | 'idle'

export function PipelineTraceCard({ record }: PipelineTraceCardProps) {
  const payload = record?.responseEnvelope?.payload ?? record?.preservedPayload ?? {}
  const isMock = payload.result === 'MOCK'
  const isError =
    record?.envelopeStatus === 'ERROR' ||
    record?.envelopeStatus === 'PROTOCOL_ERROR' ||
    record?.envelopeStatus === 'TRANSPORT_ERROR'

  const getStates = (): StepState[] => {
    if (!record) return ['idle', 'idle', 'idle', 'idle', 'idle', 'idle']
    if (record.envelopeStatus === 'TRANSPORT_ERROR') {
      return ['done', 'error', 'idle', 'idle', 'idle', 'error']
    }
    if (isMock) {
      return ['done', 'done', 'mock', 'mock', 'idle', 'done']
    }
    const hasAi = Boolean(payload.structured_request) || record.capability === 'process_inventory_request'
    const hasInv = Boolean(payload.availability || payload.reservation || payload.product || payload.products)
    const hasSup = Boolean(payload.procurement_plan)
    return [
      'done',
      'done',
      hasAi ? 'done' : 'idle',
      hasInv ? 'done' : 'idle',
      hasSup ? 'done' : 'idle',
      isError ? 'error' : 'done',
    ]
  }

  const states = getStates()
  const steps = [
    { title: 'Client', sub: '(TV1)' },
    { title: 'Agent API', sub: '(TV3)' },
    { title: 'AI NLU', sub: '(TV2)' },
    { title: 'Inventory DB', sub: '(TV4)' },
    { title: 'Supplier Agent', sub: '(External)' },
    {
      title: 'Response',
      sub: record ? `(${record.envelopeStatus})` : '(Pending)',
    },
  ]

  return (
    <section className="panel">
      <div className="panel-title-row">
        <h3 className="panel-heading">ĐỊNH TUYẾN &amp; TRACING (TV1 ↔ TV3 ↔ TV4)</h3>
        {record?.sourceMode === 'preview' && (
          <span className="tag tag-indigo">SAMPLE PREVIEW</span>
        )}
      </div>

      <div className="stepper">
        {steps.map((step, i) => (
          <div key={step.title} className="step-wrap">
            <div className="step-node">
              <span className={`step-circle step-${states[i]}`} />
              <div className="step-title">{step.title}</div>
              <div className="step-sub">{step.sub}</div>
            </div>
            {i < steps.length - 1 && (
              <div
                className={`step-line ${
                  states[i] === 'done' && states[i + 1] !== 'idle' ? 'step-line-active' : ''
                }`}
              />
            )}
          </div>
        ))}
      </div>

      <div className="trace-meta-grid">
        <div>
          <span className="meta-k">Trace ID</span>
          <strong className="meta-v">{record?.requestEnvelope.trace_id ?? '—'}</strong>
        </div>
        <div>
          <span className="meta-k">Conversation ID</span>
          <strong className="meta-v">{record?.requestEnvelope.conversation_id ?? '—'}</strong>
        </div>
        <div>
          <span className="meta-k">Message ID</span>
          <strong className="meta-v">
            {record?.responseEnvelope?.message_id ?? record?.requestEnvelope.message_id ?? '—'}
          </strong>
        </div>
        <div>
          <span className="meta-k">HTTP Status</span>
          <strong className="meta-v">{record?.httpStatus ?? '—'}</strong>
        </div>
        <div>
          <span className="meta-k">Envelope Status</span>
          <strong className="meta-v">{record?.envelopeStatus ?? '—'}</strong>
        </div>
        <div>
          <span className="meta-k">Total Latency</span>
          <strong className="meta-v">{record ? `${record.latencyMs}ms` : '—'}</strong>
        </div>
        <div>
          <span className="meta-k">Idempotency Key</span>
          <strong className="meta-v">{record?.idempotencyKey ?? 'N/A (read-only)'}</strong>
        </div>
      </div>
    </section>
  )
}