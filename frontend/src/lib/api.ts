import type { DashboardData, RCA, WorkItem, Signal } from './types'

const BASE = '/api/v1'

async function request<T>(path: string, opts?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export const api = {
  // Dashboard
  getDashboard: () => request<DashboardData>('/work-items/dashboard'),

  // Work Items
  listWorkItems: (status?: string, severity?: string) => {
    const params = new URLSearchParams()
    if (status) params.set('status_filter', status)
    if (severity) params.set('severity', severity)
    return request<WorkItem[]>(`/work-items/?${params}`)
  },
  getWorkItem: (id: string) => request<WorkItem>(`/work-items/${id}`),
  updateWorkItem: (id: string, data: { status?: string; assigned_to?: string; notes?: string }) =>
    request<WorkItem>(`/work-items/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  getSignals: (id: string) => request<{ signals: Signal[]; count: number }>(`/work-items/${id}/signals`),
  submitRCA: (id: string, rca: Omit<RCA, 'submitted_at' | 'mttr_seconds'>) =>
    request<WorkItem>(`/work-items/${id}/rca`, { method: 'POST', body: JSON.stringify({ rca }) }),

  // Extras
  getAISuggestion: (id: string) =>
    request<{ suggestion: Partial<RCA>; note: string }>(`/ai/rca-suggest?work_item_id=${id}`),
  listScenarios: () => request<{ scenarios: Record<string, { signal_count: number; components: string[] }> }>('/replay/scenarios'),
  runReplay: (scenario: string, speed: number = 1) =>
    request<{ message: string }>('/replay', { method: 'POST', body: JSON.stringify({ scenario, speed_multiplier: speed }) }),

  // System
  getHealth: () => fetch('/health').then(r => r.json()),
  getMetrics: () => fetch('/metrics').then(r => r.json()),
}
