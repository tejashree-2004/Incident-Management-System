import { create } from 'zustand'
import type { WorkItem, Metrics, WSEvent } from '../lib/types'

interface IMSStore {
  workItems: WorkItem[]
  metrics: Metrics | null
  wsConnected: boolean
  lastEvent: WSEvent | null
  liveEvents: WSEvent[]

  setWorkItems: (items: WorkItem[]) => void
  upsertWorkItem: (item: WorkItem) => void
  setMetrics: (m: Metrics) => void
  setWsConnected: (v: boolean) => void
  pushEvent: (e: WSEvent) => void
}

export const useIMSStore = create<IMSStore>((set, get) => ({
  workItems: [],
  metrics: null,
  wsConnected: false,
  lastEvent: null,
  liveEvents: [],

  setWorkItems: (items) => set({ workItems: items }),
  upsertWorkItem: (item) => {
    const existing = get().workItems
    const idx = existing.findIndex(w => w.id === item.id)
    if (idx >= 0) {
      const updated = [...existing]
      updated[idx] = item
      set({ workItems: updated })
    } else {
      set({ workItems: [item, ...existing] })
    }
  },
  setMetrics: (m) => set({ metrics: m }),
  setWsConnected: (v) => set({ wsConnected: v }),
  pushEvent: (e) => set(s => ({
    lastEvent: e,
    liveEvents: [e, ...s.liveEvents].slice(0, 50),
  })),
}))
