import { useIMSStore } from '../store/ims'
import { Activity, Zap, AlertTriangle, Wifi, WifiOff } from 'lucide-react'

export function MetricsBar() {
  const { metrics, wsConnected } = useIMSStore()

  return (
    <div className="metrics-bar">
      <div className="metric-item">
        {wsConnected
          ? <Wifi size={12} className="metric-icon connected" />
          : <WifiOff size={12} className="metric-icon disconnected" />}
        <span className={wsConnected ? 'metric-val connected' : 'metric-val disconnected'}>
          {wsConnected ? 'LIVE' : 'OFFLINE'}
        </span>
      </div>
      {metrics && (
        <>
          <div className="metric-sep">|</div>
          <div className="metric-item">
            <Zap size={12} className="metric-icon" />
            <span className="metric-val">{metrics.signals_per_second.toFixed(1)}</span>
            <span className="metric-label">sig/s</span>
          </div>
          <div className="metric-sep">|</div>
          <div className="metric-item">
            <Activity size={12} className="metric-icon" />
            <span className="metric-val">{metrics.queue_size}</span>
            <span className="metric-label">queued</span>
          </div>
          <div className="metric-sep">|</div>
          <div className="metric-item">
            <AlertTriangle size={12} className="metric-icon warn" />
            <span className="metric-val warn">{metrics.total_dropped}</span>
            <span className="metric-label">dropped</span>
          </div>
          <div className="metric-sep">|</div>
          <div className="metric-item">
            <span className="metric-val">{metrics.total_work_items_triggered}</span>
            <span className="metric-label">work items created</span>
          </div>
        </>
      )}
    </div>
  )
}
