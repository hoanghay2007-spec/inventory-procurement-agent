import { useState } from 'react'
import { PipelineTraceCard } from '../components/PipelineTraceCard'
import { Sidebar } from '../components/Sidebar'
import { TestToolsCard } from '../components/TestToolsCard'
import { TopBar } from '../components/TopBar'
import {
  buildSamplePreviewRecord,
  callCapability,
  checkHealth,
  runBrowserLoadTest,
  type ClientConfig,
} from '../services/agentClient'
import { newId } from '../services/envelope'
import type {
  AgentCallRecord,
  Capability,
  FaultSimulationOptions,
  HealthResponse,
  LoadTestSummary,
  NavTab,
  ReservationData,
} from '../types/agent'

const DEFAULT_NL_TEXT =
  'Tôi cần 30 quyển PHY-LAB-01 trước ngày 15/12/2026, ngân sách 2.000.000 VND, yêu cầu giữ hàng (require_reservation). Nếu thiếu, cho phép tìm nhà cung cấp thay thế.'

const SAMPLE_PRODUCTS = [
  { id: 'PHY-LAB-01', name: 'Tài liệu thí nghiệm Vật lý đại cương 1', category: 'lab_manual' },
  { id: 'TXT-MATH-01', name: 'Giáo trình Giải tích 1 (tái bản 2024)', category: 'textbook' },
  { id: 'CALC-570VN', name: 'Máy tính Casio fx-570VN Plus', category: 'calculator' },
  { id: 'USB-32-A', name: 'USB Kingston 32GB', category: 'accessory' },
]

export function WorkspacePage() {
  const [activeTab, setActiveTab] = useState<NavTab>('nl-client')
  const [previewMode, setPreviewMode] = useState(false)

  const [config, setConfig] = useState<ClientConfig>({
    baseUrl: '/api',
    agentId: 'inventory-agent',
    clientId: 'web-client',
    timeoutMs: 10000,
    maxRetries: 3,
  })

  const [health, setHealth] = useState<{
    loading: boolean
    data: HealthResponse | null
    error: string | null
    latencyMs: number | null
  }>({ loading: false, data: null, error: null, latencyMs: null })

  const [nlText, setNlText] = useState(DEFAULT_NL_TEXT)
  const [requireReservation, setRequireReservation] = useState(true)
  const [allowSubstitute, setAllowSubstitute] = useState(true)
  const [deadline, setDeadline] = useState('2026-12-15')
  const [budget, setBudget] = useState('2000000')
  const [conversationId, setConversationId] = useState(() => newId('conv'))
  const [pinnedIdempotencyKey, setPinnedIdempotencyKey] = useState('')

  const [skuProduct, setSkuProduct] = useState('PHY-LAB-01')
  const [skuQty, setSkuQty] = useState('10')
  const [reservationIdInput, setReservationIdInput] = useState('')

  const [faults, setFaults] = useState<FaultSimulationOptions>({
    simulateTimeout: false,
    simulateNetworkDrop: false,
  })

  const [sending, setSending] = useState(false)
  const [history, setHistory] = useState<AgentCallRecord[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [loadSummary, setLoadSummary] = useState<LoadTestSummary | null>(null)
  const [loadCap, setLoadCap] = useState<Capability>('reserve_stock')
  const [loadConcurrency, setLoadConcurrency] = useState(20)
  const [loadTotal, setLoadTotal] = useState(100)
  const [loadMode, setLoadMode] = useState<'unique' | 'shared'>('unique')
  const [loadRunning, setLoadRunning] = useState(false)

  const currentRecord =
    history.find((item) => item.id === selectedId) ?? history[0] ?? null

  const heldReservations: ReservationData[] = history
    .map((r) => r.responseEnvelope?.payload.reservation)
    .filter((res): res is ReservationData => Boolean(res && res.reservation_id))

  const handleCheckHealth = async () => {
    setHealth((prev) => ({ ...prev, loading: true, error: null }))
    try {
      const { data, latencyMs } = await checkHealth(config)
      setHealth({ loading: false, data, error: null, latencyMs })
    } catch (err) {
      setHealth({
        loading: false,
        data: null,
        error: err instanceof Error ? err.message : 'Health check failed',
        latencyMs: null,
      })
    }
  }

  const pushRecord = (record: AgentCallRecord) => {
    setHistory((prev) => [record, ...prev])
    setSelectedId(record.id)
  }

  const sendLiveOrPreview = async (
    capability: Capability,
    input: Record<string, unknown>,
    customKey?: string,
  ) => {
    if (previewMode && capability === 'process_inventory_request') {
      const scenario =
        nlText.includes('10') || !nlText.includes('30')
          ? 'sufficient_reserve'
          : 'shortage_procurement'
      pushRecord(
        buildSamplePreviewRecord({
          scenario,
          text: nlText,
          config,
          conversationId,
        }),
      )
      return
    }

    setSending(true)
    try {
      const rec = await callCapability({
        config,
        capability,
        input,
        conversationId,
        idempotencyKey: customKey ?? (pinnedIdempotencyKey.trim() || undefined),
        faults,
      })
      pushRecord(rec)
    } finally {
      setSending(false)
    }
  }

  const handleSendNL = (e: React.FormEvent) => {
    e.preventDefault()
    if (!nlText.trim()) return
    const input: Record<string, unknown> = {
      text: nlText.trim(),
      require_reservation: requireReservation,
      allow_substitute: allowSubstitute,
    }
    if (deadline.trim()) input.deadline = deadline.trim()
    if (budget.trim() && Number.isFinite(Number(budget))) {
      input.budget = Number(budget)
      input.currency = 'VND'
    }
    void sendLiveOrPreview('process_inventory_request', input)
  }

  const payload =
    currentRecord?.responseEnvelope?.payload ?? currentRecord?.preservedPayload ?? {}
  const structured = payload.structured_request ?? (payload.input as Record<string, unknown> | undefined)
  const isMock = payload.result === 'MOCK'

  const renderMainClientView = () => (
    <>
      <section className="panel">
        <div className="panel-title-row">
          <h2 className="panel-heading">
            NHẬP YÊU CẦU TỰ NHIÊN / NATURAL LANGUAGE REQUEST
          </h2>
          {previewMode && (
            <span className="tag tag-indigo">
              Contract Preview Mode (giả lập dữ liệu mẫu TV2/TV4)
            </span>
          )}
        </div>

        <form onSubmit={handleSendNL}>
          <textarea
            className="nl-textarea"
            rows={3}
            value={nlText}
            onChange={(e) => setNlText(e.target.value)}
            placeholder="Nhập yêu cầu tiếng Việt tự nhiên..."
          />

          <div className="nl-controls-bar">
            <div className="nl-fields">
              <label className="check-item">
                <input
                  type="checkbox"
                  checked={requireReservation}
                  onChange={(e) => setRequireReservation(e.target.checked)}
                />
                <span>Require Reservation</span>
              </label>

              <label className="check-item">
                <input
                  type="checkbox"
                  checked={allowSubstitute}
                  onChange={(e) => setAllowSubstitute(e.target.checked)}
                />
                <span>Allow Substitute</span>
              </label>

              <label className="inline-meta-input">
                <span>Deadline:</span>
                <input
                  type="text"
                  value={deadline}
                  onChange={(e) => setDeadline(e.target.value)}
                />
              </label>

              <label className="inline-meta-input">
                <span>Budget (VND):</span>
                <input
                  type="number"
                  min={0}
                  step={1000}
                  value={budget}
                  onChange={(e) => setBudget(e.target.value)}
                />
              </label>
            </div>

            <button type="submit" className="btn btn-primary" disabled={sending}>
              {sending ? 'ĐANG GỬI...' : 'GỬI YÊU CẦU AGENT (Send Request)'}
            </button>
          </div>
        </form>
      </section>

      <div className="two-col-cards">
        {/* Card 1: AI & Inventory Check */}
        <section className="panel">
          <h3 className="panel-heading">1. PHÂN TÍCH AI &amp; TRUY VẤN TỒN KHO</h3>

          <div className="subbox">
            <div className="subbox-head">
              <strong>AI NLU Structured Output</strong>
              <span
                className={`tag ${
                  isMock ? 'tag-amber' : structured ? 'tag-green' : 'tag-slate'
                }`}
              >
                {isMock ? 'MOCK SHELL' : structured ? 'VALIDATED' : 'WAITING'}
              </span>
            </div>

            <div className="subbox-grid">
              <div>
                <span className="meta-k">SKU:</span>{' '}
                <strong>{String(structured?.product ?? '—')}</strong>
              </div>
              <div>
                <span className="meta-k">Quantity:</span>{' '}
                <strong>{String(structured?.quantity ?? '—')}</strong>
              </div>
              <div>
                <span className="meta-k">Require Reservation:</span>{' '}
                <strong>{String(structured?.require_reservation ?? requireReservation)}</strong>
              </div>
              <div>
                <span className="meta-k">Allow Substitute:</span>{' '}
                <strong>{String(structured?.allow_substitute ?? allowSubstitute)}</strong>
              </div>
              <div>
                <span className="meta-k">Deadline:</span>{' '}
                <strong>{String(structured?.deadline ?? (deadline || '—'))}</strong>
              </div>
              <div>
                <span className="meta-k">Budget:</span>{' '}
                <strong>
                  {structured?.budget !== undefined && structured?.budget !== null
                    ? `${Number(structured.budget).toLocaleString('vi-VN')} VND`
                    : budget
                      ? `${Number(budget).toLocaleString('vi-VN')} VND`
                      : '—'}
                </strong>
              </div>
            </div>
          </div>

          <div className="subbox">
            <div className="subbox-head">
              <strong>Tình Trạng Tồn Kho (TV4 Inventory Check)</strong>
              {payload.availability && (
                <span
                  className={`tag ${
                    (payload.availability.shortage ?? 0) > 0 ? 'tag-amber' : 'tag-green'
                  }`}
                >
                  {(payload.availability.shortage ?? 0) > 0
                    ? `SHORTAGE: ${payload.availability.shortage} units required`
                    : 'SUFFICIENT'}
                </span>
              )}
            </div>

            <div className="subbox-grid four-col">
              <div>
                <span className="meta-k">SKU:</span>{' '}
                <strong>{payload.availability?.product_id ?? '—'}</strong>
              </div>
              <div>
                <span className="meta-k">On-Hand:</span>{' '}
                <strong>{payload.availability?.on_hand ?? '—'}</strong>
              </div>
              <div>
                <span className="meta-k">Reserved:</span>{' '}
                <strong>{payload.availability?.reserved ?? '—'}</strong>
              </div>
              <div>
                <span className="meta-k">Available:</span>{' '}
                <strong>{payload.availability?.available ?? '—'}</strong>
              </div>
            </div>
          </div>
        </section>

        {/* Card 2: Agent Result */}
        <section className="panel">
          <div className="panel-title-row">
            <h3 className="panel-heading">2. KẾT QUẢ XỬ LÝ AGENT (RESPONSE ENVELOPE)</h3>
            {currentRecord && (
              <span
                className={`tag ${
                  currentRecord.envelopeStatus === 'SUCCESS'
                    ? 'tag-green'
                    : currentRecord.envelopeStatus === 'PARTIAL'
                      ? 'tag-amber'
                      : 'tag-red'
                }`}
              >
                STATUS: {currentRecord.envelopeStatus}
              </span>
            )}
          </div>

          {isMock && (
            <div className="notice-banner">
              <strong>API Shell (MOCK):</strong> TV3 đã nhận và phản hồi đúng Message Envelope.
              Chuyển sang <em>Contract Preview Mode</em> ở góc phải trên nếu bạn muốn xem thử layout
              dữ liệu đầy đủ khi TV2/TV4 tích hợp xong.
            </div>
          )}

          {currentRecord?.errorCode && (
            <div className="error-banner">
              <strong>[{currentRecord.errorCode}]</strong> {currentRecord.errorMessage}
            </div>
          )}

          <div className="subbox">
            <div className="subbox-head">
              <strong>Giữ Chỗ Tồn Kho (Reservation)</strong>
              <span
                className={`tag ${
                  payload.reservation?.status === 'HELD' ? 'tag-green' : 'tag-slate'
                }`}
              >
                Status: {payload.reservation?.status ?? 'NONE'}
              </span>
            </div>

            {payload.reservation ? (
              <div className="res-row">
                <div className="subbox-grid">
                  <div>
                    <span className="meta-k">Res ID:</span>{' '}
                    <strong>{payload.reservation.reservation_id}</strong>
                  </div>
                  <div>
                    <span className="meta-k">Quantity:</span>{' '}
                    <strong>{payload.reservation.quantity ?? '—'} units</strong>
                  </div>
                  <div>
                    <span className="meta-k">Expires At:</span>{' '}
                    <strong>{payload.reservation.timestamps?.expires_at ?? '—'}</strong>
                  </div>
                </div>

                {payload.reservation.status === 'HELD' && (
                  <div className="res-actions">
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() =>
                        void sendLiveOrPreview(
                          'fulfill_reservation',
                          { reservation_id: payload.reservation!.reservation_id },
                          newId('idem'),
                        )
                      }
                    >
                      Fulfill Reservation
                    </button>
                    <button
                      type="button"
                      className="btn btn-outline btn-sm"
                      onClick={() =>
                        void sendLiveOrPreview(
                          'cancel_reservation',
                          { reservation_id: payload.reservation!.reservation_id },
                          newId('idem'),
                        )
                      }
                    >
                      Cancel Reservation
                    </button>
                  </div>
                )}
              </div>
            ) : (
              <div className="muted-sm">
                Không tạo Reservation (chỉ kiểm tra hoặc thiếu hàng — không hỗ trợ Partial
                Reservation).
              </div>
            )}
          </div>

          <div className="subbox">
            <div className="subbox-head">
              <strong>Kế Hoạch Mua Sắm (Procurement Plan)</strong>
              {payload.procurement_plan && (
                <span
                  className={`tag ${
                    payload.procurement_plan.feasible ? 'tag-green' : 'tag-red'
                  }`}
                >
                  Feasible: {payload.procurement_plan.feasible ? 'YES' : 'NO'}
                </span>
              )}
            </div>

            {payload.procurement_plan ? (
              <div className="subbox-grid">
                <div>
                  <span className="meta-k">Selected:</span>{' '}
                  <strong>
                    {payload.procurement_plan.selected_supplier?.supplier_id ?? 'None'}
                  </strong>
                </div>
                <div>
                  <span className="meta-k">Quantity:</span>{' '}
                  <strong>{payload.procurement_plan.shortage ?? '—'} units</strong>
                </div>
                <div>
                  <span className="meta-k">Unit Price:</span>{' '}
                  <strong>
                    {(
                      payload.procurement_plan.selected_supplier?.unit_price ??
                      payload.procurement_plan.selected_supplier?.price ??
                      0
                    ).toLocaleString('vi-VN')}{' '}
                    VND
                  </strong>
                </div>
                <div>
                  <span className="meta-k">Total:</span>{' '}
                  <strong>
                    {(
                      payload.procurement_plan.selected_supplier?.total_cost ??
                      payload.procurement_plan.total_cost ??
                      0
                    ).toLocaleString('vi-VN')}{' '}
                    VND
                  </strong>
                </div>
                <div>
                  <span className="meta-k">Delivery:</span>{' '}
                  <strong>
                    {payload.procurement_plan.selected_supplier?.lead_time_days ??
                      payload.procurement_plan.selected_supplier?.lead_time ??
                      '—'}{' '}
                    days
                  </strong>
                </div>
                <div>
                  <span className="meta-k">Reason:</span>{' '}
                  <strong>{payload.procurement_plan.reason ?? '—'}</strong>
                </div>
              </div>
            ) : (
              <div className="muted-sm">Chưa có kế hoạch thu mua cho request hiện tại.</div>
            )}
          </div>
        </section>
      </div>

      <div className="two-col-cards">
        <PipelineTraceCard record={currentRecord} />
        <TestToolsCard
          config={config}
          faults={faults}
          onFaultsChange={setFaults}
          lastSummary={loadSummary}
          onSummaryChange={setLoadSummary}
        />
      </div>
    </>
  )

  const renderInventoryTab = () => (
    <section className="panel">
      <h2 className="panel-heading">INVENTORY &amp; PRODUCTS (search_product / check_availability)</h2>
      <div className="tab-form-row">
        <input
          type="text"
          value={skuProduct}
          onChange={(e) => setSkuProduct(e.target.value)}
          placeholder="SKU hoặc tên sản phẩm"
        />
        <input
          type="number"
          min={1}
          value={skuQty}
          onChange={(e) => setSkuQty(e.target.value)}
          style={{ width: '110px' }}
        />
        <button
          type="button"
          className="btn btn-outline"
          onClick={() => void sendLiveOrPreview('search_product', { product: skuProduct.trim() })}
        >
          Search Product
        </button>
        <button
          type="button"
          className="btn btn-primary"
          onClick={() =>
            void sendLiveOrPreview('check_availability', {
              product: skuProduct.trim(),
              quantity: Math.max(1, Number(skuQty) || 1),
            })
          }
        >
          Check Availability
        </button>
      </div>

      <div className="preset-grid">
        {SAMPLE_PRODUCTS.map((p) => (
          <button
            key={p.id}
            type="button"
            className="subbox clickable"
            onClick={() => setSkuProduct(p.id)}
          >
            <strong>{p.id}</strong>
            <div className="muted-sm">{p.name}</div>
          </button>
        ))}
      </div>

      <PipelineTraceCard record={currentRecord} />
    </section>
  )

  const renderReservationsTab = () => (
    <section className="panel">
      <h2 className="panel-heading">RESERVATIONS (reserve_stock / fulfill / cancel)</h2>
      <div className="tab-form-row">
        <input
          type="text"
          value={skuProduct}
          onChange={(e) => setSkuProduct(e.target.value)}
          placeholder="Product SKU"
        />
        <input
          type="number"
          min={1}
          value={skuQty}
          onChange={(e) => setSkuQty(e.target.value)}
          style={{ width: '100px' }}
        />
        <input
          type="text"
          value={pinnedIdempotencyKey}
          onChange={(e) => setPinnedIdempotencyKey(e.target.value)}
          placeholder="Pin Idempotency-Key (để trống = tự sinh)"
        />
        <button
          type="button"
          className="btn btn-primary"
          onClick={() =>
            void sendLiveOrPreview('reserve_stock', {
              product: skuProduct.trim(),
              quantity: Math.max(1, Number(skuQty) || 1),
              require_reservation: true,
            })
          }
        >
          Reserve Stock
        </button>
      </div>

      <div className="tab-form-row">
        <input
          type="text"
          value={reservationIdInput}
          onChange={(e) => setReservationIdInput(e.target.value)}
          placeholder="Reservation ID (vd: res-held-48a2)"
        />
        <button
          type="button"
          className="btn btn-primary"
          disabled={!reservationIdInput.trim()}
          onClick={() =>
            void sendLiveOrPreview('fulfill_reservation', {
              reservation_id: reservationIdInput.trim(),
            })
          }
        >
          Fulfill
        </button>
        <button
          type="button"
          className="btn btn-outline"
          disabled={!reservationIdInput.trim()}
          onClick={() =>
            void sendLiveOrPreview('cancel_reservation', {
              reservation_id: reservationIdInput.trim(),
            })
          }
        >
          Cancel
        </button>
      </div>

      {heldReservations.length > 0 && (
        <div className="subbox">
          <strong>Reservations trong phiên ({heldReservations.length})</strong>
          {heldReservations.map((r) => (
            <div key={r.reservation_id} className="muted-sm">
              {r.reservation_id} · {r.product?.product_id ?? '—'} · qty {r.quantity ?? '—'} ·{' '}
              <strong>{r.status}</strong>
            </div>
          ))}
        </div>
      )}

      <PipelineTraceCard record={currentRecord} />
    </section>
  )

  const renderProcurementTab = () => (
    <section className="panel">
      <h2 className="panel-heading">PROCUREMENT &amp; SUBSTITUTION (suggest_substitute / build_procurement_plan)</h2>
      <div className="tab-form-row">
        <input
          type="text"
          value={skuProduct}
          onChange={(e) => setSkuProduct(e.target.value)}
          placeholder="Product SKU"
        />
        <input
          type="number"
          min={1}
          value={skuQty}
          onChange={(e) => setSkuQty(e.target.value)}
          style={{ width: '100px' }}
        />
        <button
          type="button"
          className="btn btn-outline"
          onClick={() =>
            void sendLiveOrPreview('suggest_substitute', {
              product: skuProduct.trim(),
              quantity: Math.max(1, Number(skuQty) || 1),
              allow_substitute: true,
            })
          }
        >
          Suggest Substitute
        </button>
        <button
          type="button"
          className="btn btn-primary"
          onClick={() =>
            void sendLiveOrPreview('build_procurement_plan', {
              product: skuProduct.trim(),
              quantity: Math.max(1, Number(skuQty) || 1),
              deadline: deadline || undefined,
              budget: budget ? Number(budget) : undefined,
              currency: 'VND',
            })
          }
        >
          Build Procurement Plan
        </button>
      </div>
      <PipelineTraceCard record={currentRecord} />
    </section>
  )

  const renderLoadGeneratorTab = () => (
    <section className="panel">
      <h2 className="panel-heading">LOAD GENERATOR (HTTP Concurrency &amp; Idempotency Test)</h2>
      <p className="muted-sm">
        Gửi N request đồng thời qua POST /agent để đo phân bố status và latency. Kiểm tra bất biến
        Database (0 ≤ reserved ≤ on_hand) thuộc trách nhiệm TV4.
      </p>
      <div className="tab-form-row">
        <select value={loadCap} onChange={(e) => setLoadCap(e.target.value as Capability)}>
          <option value="reserve_stock">reserve_stock</option>
          <option value="check_availability">check_availability</option>
        </select>
        <input
          type="number"
          min={1}
          max={50}
          value={loadConcurrency}
          onChange={(e) => setLoadConcurrency(Math.max(1, Number(e.target.value) || 1))}
          title="Concurrency"
        />
        <input
          type="number"
          min={1}
          max={500}
          value={loadTotal}
          onChange={(e) => setLoadTotal(Math.max(1, Number(e.target.value) || 1))}
          title="Total Requests"
        />
        <select
          value={loadMode}
          onChange={(e) => setLoadMode(e.target.value as 'unique' | 'shared')}
        >
          <option value="unique">unique Idempotency-Key</option>
          <option value="shared">shared Idempotency-Key</option>
        </select>
        <button
          type="button"
          className="btn btn-primary"
          disabled={loadRunning}
          onClick={async () => {
            setLoadRunning(true)
            try {
              const summary = await runBrowserLoadTest({
                config,
                capability: loadCap,
                input: {
                  product: skuProduct.trim() || 'PHY-LAB-01',
                  quantity: Math.max(1, Number(skuQty) || 1),
                  require_reservation: loadCap === 'reserve_stock',
                },
                totalRequests: loadTotal,
                concurrency: loadConcurrency,
                idempotencyMode: loadMode,
              })
              setLoadSummary(summary)
            } finally {
              setLoadRunning(false)
            }
          }}
        >
          {loadRunning ? 'Running...' : 'Run Load Test'}
        </button>
      </div>

      {loadSummary && (
        <pre className="json-dark">{JSON.stringify(loadSummary, null, 2)}</pre>
      )}
    </section>
  )

  const renderFaultHarnessTab = () => (
    <section className="panel">
      <h2 className="panel-heading">FAULT HARNESS (Offline / Timeout / Duplicate Key)</h2>
      <div className="tab-form-row">
        <button
          type="button"
          className="btn btn-outline"
          onClick={async () => {
            const rec = await callCapability({
              config: { ...config, baseUrl: 'http://127.0.0.1:59999', maxRetries: 1 },
              capability: 'check_availability',
              input: { product: 'PHY-LAB-01', quantity: 1 },
            })
            pushRecord(rec)
          }}
        >
          Test Offline Port (59999)
        </button>

        <button
          type="button"
          className="btn btn-outline"
          onClick={async () => {
            const rec = await callCapability({
              config,
              capability: 'check_availability',
              input: { product: 'PHY-LAB-01', quantity: 1 },
              faults: { simulateTimeout: true, simulateNetworkDrop: false },
            })
            pushRecord(rec)
          }}
        >
          Test Timeout Simulation
        </button>

        <button
          type="button"
          className="btn btn-primary"
          onClick={async () => {
            const key = newId('idem')
            const first = await callCapability({
              config,
              capability: 'reserve_stock',
              input: { product: 'PHY-LAB-01', quantity: 1, require_reservation: true },
              idempotencyKey: key,
            })
            const second = await callCapability({
              config,
              capability: 'reserve_stock',
              input: { product: 'PHY-LAB-01', quantity: 1, require_reservation: true },
              idempotencyKey: key,
            })
            pushRecord(first)
            pushRecord(second)
          }}
        >
          Test Duplicate Idempotency-Key (2x)
        </button>
      </div>

      <PipelineTraceCard record={currentRecord} />
    </section>
  )

  const renderTracesTab = () => (
    <section className="panel">
      <div className="panel-title-row">
        <h2 className="panel-heading">OBSERVABILITY TRACES ({history.length})</h2>
        <button
          type="button"
          className="btn btn-outline btn-sm"
          onClick={() => setConversationId(newId('conv'))}
        >
          New Conversation ID
        </button>
      </div>

      <div className="trace-table">
        {history.map((item) => (
          <button
            key={item.id}
            type="button"
            className={`trace-row ${item.id === currentRecord?.id ? 'trace-row-active' : ''}`}
            onClick={() => setSelectedId(item.id)}
          >
            <span>{item.capability}</span>
            <span>{item.requestEnvelope.trace_id}</span>
            <span>HTTP {item.httpStatus ?? 'NET'}</span>
            <span>{item.envelopeStatus}</span>
            <span>{item.latencyMs}ms</span>
          </button>
        ))}
      </div>

      {currentRecord && (
        <div className="two-col-cards" style={{ marginTop: '12px' }}>
          <div>
            <h4>Request Envelope</h4>
            <pre className="json-dark">
              {JSON.stringify(currentRecord.requestEnvelope, null, 2)}
            </pre>
          </div>
          <div>
            <h4>Response Envelope</h4>
            <pre className="json-dark">
              {JSON.stringify(
                currentRecord.responseEnvelope ?? currentRecord.preservedPayload,
                null,
                2,
              )}
            </pre>
          </div>
        </div>
      )}
    </section>
  )

  return (
    <div className="app-frame">
      <TopBar
        config={config}
        onConfigChange={setConfig}
        health={health}
        onCheckHealth={() => void handleCheckHealth()}
        lastLatencyMs={currentRecord?.latencyMs ?? null}
        previewMode={previewMode}
        onTogglePreviewMode={() => setPreviewMode((prev) => !prev)}
      />

      <div className="app-body">
        <Sidebar
          activeTab={activeTab}
          onSelect={setActiveTab}
          heldCount={heldReservations.filter((r) => r.status === 'HELD').length}
          traceCount={history.length}
        />

        <main className="main-workspace">
          {activeTab === 'nl-client' && renderMainClientView()}
          {activeTab === 'inventory' && renderInventoryTab()}
          {activeTab === 'reservations' && renderReservationsTab()}
          {activeTab === 'procurement' && renderProcurementTab()}
          {activeTab === 'load-generator' && renderLoadGeneratorTab()}
          {activeTab === 'fault-harness' && renderFaultHarnessTab()}
          {activeTab === 'traces' && renderTracesTab()}
        </main>
      </div>
    </div>
  )
}