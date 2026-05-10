import { useEffect, useState } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { ArrowLeft, Sparkles, ChevronRight, Clock, User, MessageSquare } from 'lucide-react'
import { api } from '../lib/api'
import { SeverityBadge, StatusBadge } from '../components/Badges'
import type { WorkItem, Signal, RootCauseCategory } from '../lib/types'
import toast from 'react-hot-toast'
import { format, formatDistanceToNow } from 'date-fns'

const STATUS_TRANSITIONS: Record<string, string> = {
  OPEN: 'INVESTIGATING',
  INVESTIGATING: 'RESOLVED',
  RESOLVED: 'CLOSED',
}

const ROOT_CAUSE_CATEGORIES: RootCauseCategory[] = [
  'INFRASTRUCTURE', 'APPLICATION_BUG', 'CONFIGURATION',
  'CAPACITY', 'DEPENDENCY', 'HUMAN_ERROR', 'UNKNOWN',
]

function formatMTTR(seconds: number): string {
  if (seconds < 60) return `${seconds.toFixed(0)}s`
  if (seconds < 3600) return `${(seconds / 60).toFixed(1)}m`
  return `${(seconds / 3600).toFixed(2)}h`
}

export function IncidentDetail() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const [wi, setWI] = useState<WorkItem | null>(null)
  const [signals, setSignals] = useState<Signal[]>([])
  const [loading, setLoading] = useState(true)
  const [transitioning, setTransitioning] = useState(false)
  const [aiLoading, setAILoading] = useState(false)
  const [activeTab, setActiveTab] = useState<'signals' | 'rca'>('signals')

  // RCA form state
  const [rcaForm, setRcaForm] = useState({
    incident_start: '',
    incident_end: '',
    root_cause_category: 'UNKNOWN' as RootCauseCategory,
    root_cause_description: '',
    fix_applied: '',
    prevention_steps: '',
    submitted_by: 'operator',
  })

  useEffect(() => {
    if (!id) return
    Promise.all([api.getWorkItem(id), api.getSignals(id)])
      .then(([w, s]) => {
        setWI(w)
        setSignals(s.signals)
        if (w.rca) {
          setRcaForm({
            incident_start: w.rca.incident_start.slice(0, 16),
            incident_end: w.rca.incident_end.slice(0, 16),
            root_cause_category: w.rca.root_cause_category,
            root_cause_description: w.rca.root_cause_description,
            fix_applied: w.rca.fix_applied,
            prevention_steps: w.rca.prevention_steps,
            submitted_by: w.rca.submitted_by,
          })
        } else {
          setRcaForm(f => ({
            ...f,
            incident_start: w.created_at.slice(0, 16),
          }))
        }
      })
      .catch(e => toast.error(e.message))
      .finally(() => setLoading(false))
  }, [id])

  const handleTransition = async () => {
    if (!wi) return
    const next = STATUS_TRANSITIONS[wi.status]
    if (!next) return

    if (next === 'CLOSED' && !wi.rca) {
      toast.error('Cannot close without a complete RCA. Submit RCA first.')
      setActiveTab('rca')
      return
    }

    setTransitioning(true)
    try {
      const updated = await api.updateWorkItem(wi.id, { status: next })
      setWI(updated)
      toast.success(`Status → ${next}`)
    } catch (e: any) {
      toast.error(e.message)
    } finally {
      setTransitioning(false)
    }
  }

  const handleAISuggest = async () => {
    if (!wi) return
    setAILoading(true)
    try {
      const r = await api.getAISuggestion(wi.id)
      const s = r.suggestion
      setRcaForm(f => ({
        ...f,
        root_cause_category: (s.root_cause_category as RootCauseCategory) || f.root_cause_category,
        root_cause_description: s.root_cause_description || f.root_cause_description,
        fix_applied: s.fix_applied || f.fix_applied,
        prevention_steps: s.prevention_steps || f.prevention_steps,
      }))
      toast.success('AI draft applied — review before submitting')
      setActiveTab('rca')
    } catch (e: any) {
      toast.error(`AI suggestion failed: ${e.message}`)
    } finally {
      setAILoading(false)
    }
  }

  const handleSubmitRCA = async () => {
    if (!wi) return
    try {
      const updated = await api.submitRCA(wi.id, {
        ...rcaForm,
        incident_start: new Date(rcaForm.incident_start).toISOString(),
        incident_end: new Date(rcaForm.incident_end).toISOString(),
      } as any)
      setWI(updated)
      toast.success('RCA submitted successfully')
    } catch (e: any) {
      toast.error(e.message)
    }
  }

  if (loading) return <div className="page"><div className="loading-state">Loading incident…</div></div>
  if (!wi) return <div className="page"><div className="empty-state">Incident not found.</div></div>

  const nextStatus = STATUS_TRANSITIONS[wi.status]

  return (
    <div className="page">
      {/* Header */}
      <div className="detail-header">
        <button className="btn btn-ghost" onClick={() => navigate('/')}>
          <ArrowLeft size={16} /> Back
        </button>
        <div className="detail-title-row">
          <SeverityBadge severity={wi.severity} />
          <h1 className="detail-title">{wi.title}</h1>
        </div>
        <div className="detail-meta-row">
          <StatusBadge status={wi.status} />
          <span className="meta-chip"><Clock size={12} /> {formatDistanceToNow(new Date(wi.created_at), { addSuffix: true })}</span>
          {wi.assigned_to && <span className="meta-chip"><User size={12} /> {wi.assigned_to}</span>}
          <span className="meta-chip">{wi.signal_count} signals</span>
          {wi.mttr_seconds && (
            <span className="meta-chip mttr">MTTR: {formatMTTR(wi.mttr_seconds)}</span>
          )}
        </div>

        {/* Action buttons */}
        <div className="detail-actions">
          {nextStatus && wi.status !== 'CLOSED' && (
            <button className="btn btn-accent" onClick={handleTransition} disabled={transitioning}>
              <ChevronRight size={14} />
              Move to {nextStatus}
            </button>
          )}
          <button className="btn btn-ai" onClick={handleAISuggest} disabled={aiLoading}>
            <Sparkles size={14} />
            {aiLoading ? 'Thinking…' : 'AI Draft RCA'}
          </button>
        </div>
      </div>

      {/* Tabs */}
      <div className="tabs">
        <button className={`tab ${activeTab === 'signals' ? 'active' : ''}`} onClick={() => setActiveTab('signals')}>
          Raw Signals ({signals.length})
        </button>
        <button className={`tab ${activeTab === 'rca' ? 'active' : ''}`} onClick={() => setActiveTab('rca')}>
          Root Cause Analysis {wi.rca ? '✓' : ''}
        </button>
      </div>

      {/* Signals tab */}
      {activeTab === 'signals' && (
        <div className="panel">
          {signals.length === 0 ? (
            <div className="empty-state">No signals yet.</div>
          ) : (
            <div className="signal-list">
              {signals.map(sig => (
                <div key={sig._id} className="signal-row">
                  <div className="signal-type-badge">{sig.signal_type}</div>
                  <div className="signal-body">
                    <div className="signal-message">{sig.message}</div>
                    <div className="signal-meta">
                      <span>{sig.component_id}</span>
                      <span className="meta-sep">·</span>
                      <span>{sig.component_type}</span>
                      <span className="meta-sep">·</span>
                      <span>{sig.ingested_at ? format(new Date(sig.ingested_at), 'HH:mm:ss.SSS') : '—'}</span>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* RCA tab */}
      {activeTab === 'rca' && (
        <div className="panel">
          <div className="rca-form">
            <div className="form-row-2">
              <div className="form-group">
                <label>Incident Start</label>
                <input type="datetime-local" className="input-field"
                  value={rcaForm.incident_start}
                  onChange={e => setRcaForm(f => ({ ...f, incident_start: e.target.value }))} />
              </div>
              <div className="form-group">
                <label>Incident End</label>
                <input type="datetime-local" className="input-field"
                  value={rcaForm.incident_end}
                  onChange={e => setRcaForm(f => ({ ...f, incident_end: e.target.value }))} />
              </div>
            </div>

            <div className="form-row-2">
              <div className="form-group">
                <label>Root Cause Category</label>
                <select className="input-field" value={rcaForm.root_cause_category}
                  onChange={e => setRcaForm(f => ({ ...f, root_cause_category: e.target.value as RootCauseCategory }))}>
                  {ROOT_CAUSE_CATEGORIES.map(c => <option key={c}>{c}</option>)}
                </select>
              </div>
              <div className="form-group">
                <label>Submitted By</label>
                <input type="text" className="input-field" value={rcaForm.submitted_by}
                  onChange={e => setRcaForm(f => ({ ...f, submitted_by: e.target.value }))} />
              </div>
            </div>

            <div className="form-group">
              <label>Root Cause Description</label>
              <textarea className="input-field textarea" rows={3} value={rcaForm.root_cause_description}
                onChange={e => setRcaForm(f => ({ ...f, root_cause_description: e.target.value }))}
                placeholder="Describe the root cause in detail…" />
            </div>

            <div className="form-group">
              <label>Fix Applied</label>
              <textarea className="input-field textarea" rows={3} value={rcaForm.fix_applied}
                onChange={e => setRcaForm(f => ({ ...f, fix_applied: e.target.value }))}
                placeholder="What was done to resolve the incident…" />
            </div>

            <div className="form-group">
              <label>Prevention Steps</label>
              <textarea className="input-field textarea" rows={3} value={rcaForm.prevention_steps}
                onChange={e => setRcaForm(f => ({ ...f, prevention_steps: e.target.value }))}
                placeholder="How to prevent recurrence…" />
            </div>

            <div className="form-actions">
              <button className="btn btn-accent" onClick={handleSubmitRCA}>
                <MessageSquare size={14} />
                {wi.rca ? 'Update RCA' : 'Submit RCA'}
              </button>
            </div>

            {wi.rca && (
              <div className="rca-submitted-notice">
                ✓ RCA submitted {formatDistanceToNow(new Date(wi.rca.submitted_at), { addSuffix: true })}
                {wi.rca.mttr_seconds && ` · MTTR: ${formatMTTR(wi.rca.mttr_seconds)}`}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
