import type { NavTab } from '../types/agent'
import { NavIcon } from './Icons'

interface SidebarProps {
  activeTab: NavTab
  onSelect: (tab: NavTab) => void
  heldCount: number
  traceCount: number
}

const ITEMS: { id: NavTab; label: string }[] = [
  { id: 'nl-client', label: 'Natural Language Client' },
  { id: 'inventory', label: 'Inventory & Products' },
  { id: 'reservations', label: 'Reservations (HELD)' },
  { id: 'procurement', label: 'Procurement Plans' },
  { id: 'load-generator', label: 'Load Generator' },
  { id: 'fault-harness', label: 'Fault Harness' },
  { id: 'traces', label: 'Observability Traces' },
]

export function Sidebar({
  activeTab,
  onSelect,
  heldCount,
  traceCount,
}: SidebarProps) {
  return (
    <aside className="sidebar">
      <nav className="sidebar-nav">
        {ITEMS.map((item) => {
          const active = activeTab === item.id
          const badge =
            item.id === 'reservations' && heldCount > 0
              ? heldCount
              : item.id === 'traces' && traceCount > 0
                ? traceCount
                : null

          return (
            <button
              key={item.id}
              type="button"
              className={`nav-item ${active ? 'nav-item-active' : ''}`}
              onClick={() => onSelect(item.id)}
            >
              <span className="nav-icon">
                <NavIcon name={item.id} />
              </span>
              <span className="nav-label">{item.label}</span>
              {badge !== null && <span className="nav-badge">{badge}</span>}
            </button>
          )
        })}
      </nav>

      <div className="sidebar-footer">
        <div className="avatar-dot">TV1</div>
        <span>TV1 - Frontend &amp; Test Support</span>
      </div>
    </aside>
  )
}