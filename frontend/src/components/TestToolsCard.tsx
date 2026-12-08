import { useState } from 'react'
import { runBrowserLoadTest, type ClientConfig } from '../services/agentClient'
import type {
  Capability,
  FaultSimulationOptions,
  LoadTestSummary,
} from '../types/agent'

interface TestToolsCardProps {
  config: ClientConfig
  faults: FaultSimulationOptions
  onFaultsChange: (next: FaultSimulationOptions) => void
  lastSummary: LoadTestSummary | null
  onSummaryChange: (summary: LoadTestSummary) => void
}

export function TestToolsCard({
  config,
  faults,
  onFaultsChange,
  lastSummary,
  onSummaryChange,
}: TestToolsCardProps) {
  const [concurrency, setConcurrency] = useState(10)
  const [totalRequests, setTotalRequests] = useState(50)
  const [capability, setCapability] = useState<Capability>('reserve_stock')
  const [running, setRunning] = useState(false)
  const [progress, setProgress] = useState({ done: 0, total: 0 })

  const handleRunLoad = async () => {
    setRunning(true)
    setProgress({ done: 0, total: totalRequests })
    try {
      const summary = await runBrowserLoadTest({
        config,
        capability,
        input: { product: 'PHY-LAB-01', quantity: 1, require_reservation: true },
        totalRequests,
        concurrency,
        idempotencyMode: 'unique',
        onProgress: (done, total) => setProgress({ done, total }),
      })
      onSummaryChange(summary)
    } finally {
      setRunning(false)
    }
  }

  return (
    <section className="panel">
      <div className="panel-title-row">
        <h3 className="panel-heading">TV1 TEST TOOLS (Load Generator &amp; Fault Harness)</h3>
      </div>

      <div className="load-strip">
        <div>
          <span className="meta-k">Load test status</span>
          <strong className="meta-v">
            {running
              ? `RUNNING (${progress.done}/${progress.total})`
              : lastSummary
                ? `DONE (${lastSummary.avgLatencyMs}ms avg)`
                : 'IDLE'}
          </strong>
        </div>

        <label className="mini-input">
          <span className="meta-k">Concurrency</span>
          <input
            type="number"
            min={1}
            max={50}
            value={concurrency}
            onChange={(e) => setConcurrency(Math.max(1, Number(e.target.value) || 1))}
          />
        </label>

        <label className="mini-input">
          <span className="meta-k">Total Requests</span>
          <input
            type="number"
            min={1}
            max={500}
            value={totalRequests}
            onChange={(e) => setTotalRequests(Math.max(1, Number(e.target.value) || 1))}
          />
        </label>

        <label className="mini-input">
          <span className="meta-k">Capability</span>
          <select
            value={capability}
            onChange={(e) => setCapability(e.target.value as Capability)}
          >
            <option value="reserve_stock">reserve_stock</option>
            <option value="check_availability">check_availability</option>
          </select>
        </label>

        <button
          type="button"
          className="btn btn-primary"
          disabled={running}
          onClick={() => void handleRunLoad()}
        >
          {running ? 'RUNNING...' : 'START LOAD TEST'}
        </button>
      </div>

      {lastSummary && (
        <div className="load-summary-bar">
          <span>Statuses: {JSON.stringify(lastSummary.statusCounts)}</span>
          <span>
            Latency min/avg/p95/max: {lastSummary.minLatencyMs}/{lastSummary.avgLatencyMs}/
            {lastSummary.p95LatencyMs}/{lastSummary.maxLatencyMs} ms
          </span>
        </div>
      )}

      <div className="fault-box">
        <div className="fault-title">Fault Injection (áp dụng cho request kế tiếp)</div>
        <div className="fault-toggles">
          <label className="toggle-pill">
            <span>Simulate Timeout</span>
            <input
              type="checkbox"
              checked={faults.simulateTimeout}
              onChange={(e) =>
                onFaultsChange({ ...faults, simulateTimeout: e.target.checked })
              }
            />
            <span className={`toggle-tag ${faults.simulateTimeout ? 'tag-on' : ''}`}>
              {faults.simulateTimeout ? 'ON' : 'OFF'}
            </span>
          </label>

          <label className="toggle-pill">
            <span>Simulate Network Drop</span>
            <input
              type="checkbox"
              checked={faults.simulateNetworkDrop}
              onChange={(e) =>
                onFaultsChange({ ...faults, simulateNetworkDrop: e.target.checked })
              }
            />
            <span className={`toggle-tag ${faults.simulateNetworkDrop ? 'tag-on' : ''}`}>
              {faults.simulateNetworkDrop ? 'ON' : 'OFF'}
            </span>
          </label>
        </div>
      </div>
    </section>
  )
}