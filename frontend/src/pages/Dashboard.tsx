import { useEffect, useState, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import { AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer } from 'recharts'
import { RefreshCw, Play, Cpu, Database, Server, Zap, HardDrive, Box } from 'lucide-react'
import { api } from '../lib/api'
import { useIMSStore } from '../store/ims'
import { SeverityBadge, StatusBadge } from '../components/Badges'
import type { WorkItem } from '../lib/types'
import toast from 'react-hot-toast'
import { formatDistanceToNow } from 'date-fns'

const COMPONENT_ICONS: Record<string, React.ReactNode> = {
  API: <Zap size={14} />,
  MCP_HOST: <Cpu size={14} />,
  DISTRIBUTED_CACHE: <HardDrive size={14} />,
  ASYNC_QUEUE: <Server size={14} />,
  RDBMS: <Database size={14} />,
  NOSQL: <Box size={14} />,
}

export function Dashboard() {
  const [workItems, setWorkItems] = useState<WorkItem[]>([])
  const [timeseries, setTimeseries] = useState<{ minute: string; count: number }[]>([])
  const [loading, setLoading] = useState(true)
  const [statusFilter, setStatusFilter] = useState<string>('')
  const [severityFilter, setSeverityFilter] = useState<string>('')
  const [scenarios, setScenarios] = useState<Record<string, any>>({})
  const [replayScenario, setReplayScenario] = useState('')
  const { liveEvents } = useIMSStore()
  const navigate = useNavigate()

  const fetchData = useCallback(async () => {
    try {
      const [dashboard, items] = await Promise.all([
        api.getDashboard(),
        api.listWorkItems(statusFilter || undefined, severityFilter || undefined),
      ])
      setTimeseries(dashboard.timeseries)
      setWorkItems(items)
    } catch (e: any) {
      toast.error(`Failed to load: ${e.message}`)
    } finally {
      setLoading(false)
    }
  }, [statusFilter, severityFilter])

  useEffect(() => { fetchData() }, [fetchData])

  useEffect(() => {
    api.listScenarios().then(r => setScenarios(r.scenarios)).catch(() => {})
  }, [])

  // Refresh when new WS events arrive
  useEffect(() => {
    if (liveEvents.length > 0) {
      const latest = liveEvents[0]
      if (['work_item_created', 'work_item_updated', 'signal_ingested'].includes(latest.event)) {
        fetchData()
      }
    }
  }, [liveEvents])

  const handleReplay = async () => {
    if (!replayScenario) return toast.error('Select a scenario first')
    try {
      const r = await api.runReplay(replayScenario)
      toast.success(r.message)
    } catch (e: any) {
      toast.error(e.message)
    }
  }

  const statusCounts = {
    OPEN: workItems.filter(w => w.status === 'OPEN').length,
    INVESTIGATING: workItems.filter(w => w.status === 'INVESTIGATING').length,
    RESOLVED: workItems.filter(w => w.status === 'RESOLVED').length,
    CLOSED: workItems.filter(w => w.status === 'CLOSED').length,
  }

  return (
    <div className="page">
      {/* Summary cards */}
      <div className="summary-grid">
        {[
          { label: 'OPEN', val: statusCounts.OPEN, cls: 'card-open' },
          { label: 'INVESTIGATING', val: statusCounts.INVESTIGATING, cls: 'card-investigating' },
          { label: 'RESOLVED', val: statusCounts.RESOLVED, cls: 'card-resolved' },
          { label: 'CLOSED', val: statusCounts.CLOSED, cls: 'card-closed' },
        ].map(c => (
          <div key={c.label} className={`summary-card ${c.cls}`}>
            <div className="summary-val">{c.val}</div>
            <div className="summary-label">{c.label}</div>
          </div>
        ))}
      </div>

      {/* Signal timeseries chart */}
      <div className="panel">
        <div className="panel-header">
          <span>SIGNAL THROUGHPUT — LAST 60 MIN</span>
        </div>
        <div style={{ height: 140 }}>
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={timeseries} margin={{ top: 8, right: 8, bottom: 0, left: -20 }}>
              <defs>
                <linearGradient id="sigGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="var(--accent)" stopOpacity={0.4} />
                  <stop offset="95%" stopColor="var(--accent)" stopOpacity={0} />
                </linearGradient>
              </defs>
              <XAxis dataKey="minute" tick={{ fill: 'var(--text-muted)', fontSize: 10 }} interval={9} />
              <YAxis tick={{ fill: 'var(--text-muted)', fontSize: 10 }} />
              <Tooltip
                contentStyle={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 4, fontSize: 12 }}
                labelStyle={{ color: 'var(--text-muted)' }}
              />
              <Area type="monotone" dataKey="count" stroke="var(--accent)" fill="url(#sigGrad)" strokeWidth={2} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Replay panel */}
      <div className="panel replay-panel">
        <div className="panel-header"><span>⟳ SIGNAL REPLAY SIMULATOR</span></div>
        <div className="replay-controls">
          <select className="input-field" value={replayScenario} onChange={e => setReplayScenario(e.target.value)}>
            <option value="">— select scenario —</option>
            {Object.entries(scenarios).map(([name, info]: [string, any]) => (
              <option key={name} value={name}>
                {name.replace(/_/g, ' ').toUpperCase()} ({info.signal_count} signals)
              </option>
            ))}
          </select>
          <button className="btn btn-accent" onClick={handleReplay}>
            <Play size={14} /> Run
          </button>
        </div>
        {replayScenario && scenarios[replayScenario] && (
          <div className="replay-components">
            {scenarios[replayScenario].components.map((c: string) => (
              <span key={c} className="component-tag">{COMPONENT_ICONS[c]} {c}</span>
            ))}
          </div>
        )}
      </div>

      {/* Incident feed */}
      <div className="panel">
        <div className="panel-header">
          <span>INCIDENT FEED</span>
          <div className="feed-controls">
            <select className="input-select-sm" value={statusFilter} onChange={e => setStatusFilter(e.target.value)}>
              <option value="">All Status</option>
              {['OPEN', 'INVESTIGATING', 'RESOLVED', 'CLOSED'].map(s => <option key={s}>{s}</option>)}
            </select>
            <select className="input-select-sm" value={severityFilter} onChange={e => setSeverityFilter(e.target.value)}>
              <option value="">All Severity</option>
              {['P0', 'P1', 'P2', 'P3'].map(s => <option key={s}>{s}</option>)}
            </select>
            <button className="btn btn-ghost" onClick={fetchData}>
              <RefreshCw size={14} />
            </button>
          </div>
        </div>

        {loading ? (
          <div className="loading-state">Loading incidents…</div>
        ) : workItems.length === 0 ? (
          <div className="empty-state">
            <span>No incidents found. Try running a replay scenario.</span>
          </div>
        ) : (
          <div className="incident-list">
            {workItems.map(wi => (
              <div key={wi.id} className="incident-row" onClick={() => navigate(`/incident/${wi.id}`)}>
                <div className="incident-left">
                  <SeverityBadge severity={wi.severity} />
                  <div className="incident-info">
                    <div className="incident-title">{wi.title}</div>
                    <div className="incident-meta">
                      <span className="component-tag sm">{COMPONENT_ICONS[wi.component_type]} {wi.component_id}</span>
                      <span className="meta-sep">·</span>
                      <span>{wi.signal_count} signals</span>
                      <span className="meta-sep">·</span>
                      <span>{formatDistanceToNow(new Date(wi.created_at), { addSuffix: true })}</span>
                    </div>
                  </div>
                </div>
                <div className="incident-right">
                  <StatusBadge status={wi.status} />
                  {wi.assigned_to && <span className="assignee">@{wi.assigned_to}</span>}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
