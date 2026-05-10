export type Severity = 'P0' | 'P1' | 'P2' | 'P3'
export type WorkItemStatus = 'OPEN' | 'INVESTIGATING' | 'RESOLVED' | 'CLOSED'
export type ComponentType = 'API' | 'MCP_HOST' | 'DISTRIBUTED_CACHE' | 'ASYNC_QUEUE' | 'RDBMS' | 'NOSQL'
export type SignalType = 'ERROR' | 'LATENCY_SPIKE' | 'TIMEOUT' | 'CRASH' | 'DEGRADED'
export type RootCauseCategory = 'INFRASTRUCTURE' | 'APPLICATION_BUG' | 'CONFIGURATION' | 'CAPACITY' | 'DEPENDENCY' | 'HUMAN_ERROR' | 'UNKNOWN'

export interface RCA {
  incident_start: string
  incident_end: string
  root_cause_category: RootCauseCategory
  root_cause_description: string
  fix_applied: string
  prevention_steps: string
  submitted_by: string
  submitted_at: string
  mttr_seconds: number
}

export interface WorkItem {
  id: string
  component_id: string
  component_type: ComponentType
  severity: Severity
  title: string
  status: WorkItemStatus
  signal_count: number
  assigned_to: string | null
  notes: string | null
  rca: RCA | null
  mttr_seconds: number | null
  created_at: string
  updated_at: string
}

export interface Signal {
  _id: string
  work_item_id: string
  component_id: string
  component_type: string
  signal_type: string
  message: string
  timestamp: string
  ingested_at: string
  metadata?: Record<string, unknown>
}

export interface DashboardData {
  active_incidents: WorkItem[]
  timeseries: { minute: string; count: number }[]
}

export interface Metrics {
  queue_size: number
  queue_capacity: number
  total_received: number
  total_dropped: number
  total_work_items_triggered: number
  signals_per_second: number
  active_debounce_windows: number
  ws_connections?: number
}

export interface WSEvent {
  event: string
  payload: Record<string, unknown>
  ts: string
}
