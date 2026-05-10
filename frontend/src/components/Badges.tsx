import type { Severity, WorkItemStatus } from '../lib/types'

const SEV_CONFIG: Record<Severity, { label: string; cls: string }> = {
  P0: { label: 'P0 CRITICAL', cls: 'sev-p0' },
  P1: { label: 'P1 HIGH', cls: 'sev-p1' },
  P2: { label: 'P2 MEDIUM', cls: 'sev-p2' },
  P3: { label: 'P3 LOW', cls: 'sev-p3' },
}

const STATUS_CONFIG: Record<WorkItemStatus, { label: string; cls: string }> = {
  OPEN: { label: 'OPEN', cls: 'status-open' },
  INVESTIGATING: { label: 'INVESTIGATING', cls: 'status-investigating' },
  RESOLVED: { label: 'RESOLVED', cls: 'status-resolved' },
  CLOSED: { label: 'CLOSED', cls: 'status-closed' },
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  const cfg = SEV_CONFIG[severity]
  return <span className={`badge ${cfg.cls}`}>{cfg.label}</span>
}

export function StatusBadge({ status }: { status: WorkItemStatus }) {
  const cfg = STATUS_CONFIG[status]
  return <span className={`badge ${cfg.cls}`}>{cfg.label}</span>
}
