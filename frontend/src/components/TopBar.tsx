import type { ClientConfig } from '../services/agentClient'
import type { HealthResponse } from '../types/agent'
import { BrandLogoIcon } from './Icons'

interface TopBarProps {
  config: ClientConfig
  onConfigChange: (next: ClientConfig) => void
  health: {
    loading: boolean
    data: HealthResponse | null
    error: string | null
    latencyMs: number | null
  }
  onCheckHealth: () => void
  lastLatencyMs: number | null
  previewMode: boolean
  onTogglePreviewMode: () => void
}

export function TopBar({
  config,
  onConfigChange,
  health,
  onCheckHealth,
  lastLatencyMs,
  previewMode,
  onTogglePreviewMode,
}: TopBarProps) {
  const isOnline = health.data?.status?.toLowerCase() === 'healthy'
  const latency = lastLatencyMs ?? health.latencyMs

  return (
    <header className="topbar">
      <div className="topbar-left">
        <div className="brand-logo">
          <BrandLogoIcon />
        </div>
        <div>
          <div className="brand-title">INVENTORY &amp; PROCUREMENT AGENT</div>
          <div className="brand-subtitle">Client Interface &amp; Test Support (TV1)</div>
        </div>
      </div>

      <div className="topbar-pills">
        <button
          type="button"
          className={`status-chip ${
            isOnline ? 'chip-green' : health.error ? 'chip-red' : 'chip-slate'
          }`}
          onClick={onCheckHealth}
          disabled={health.loading}
          title="Bấm để kiểm tra GET /health"
        >
          <span className={`dot ${isOnline ? 'dot-green' : health.error ? 'dot-red' : 'dot-slate'}`} />
          <span>
            Agent API:{' '}
            <strong>
              {health.loading
                ? 'CHECKING...'
                : isOnline
                  ? `ONLINE (${config.baseUrl})`
                  : health.error
                    ? 'OFFLINE'
                    : `READY (${config.baseUrl})`}
            </strong>
          </span>
        </button>

        <div className="status-chip chip-slate">
          <span>
            Agent ID: <strong>{config.agentId}</strong>
          </span>
        </div>

        <div className="status-chip chip-slate">
          <span>
            Latency: <strong>{latency !== null ? `${latency}ms` : '—'}</strong>
          </span>
        </div>

        <div className="status-chip chip-green">
          <span>
            Idempotency: <strong>ACTIVE</strong>
          </span>
        </div>

        <label className="status-chip chip-input" title="Base URL (mặc định /api qua Vite proxy)">
          <span>URL</span>
          <input
            type="text"
            value={config.baseUrl}
            onChange={(e) => onConfigChange({ ...config, baseUrl: e.target.value })}
          />
        </label>

        <button
          type="button"
          className={`mode-btn ${previewMode ? 'mode-btn-preview' : ''}`}
          onClick={onTogglePreviewMode}
          title="Live API gọi POST /agent thật; Contract Preview hiển thị dữ liệu mẫu đúng contract để demo UI"
        >
          {previewMode ? 'Contract Preview Mode' : 'Live Agent Mode'}
        </button>
      </div>
    </header>
  )
}