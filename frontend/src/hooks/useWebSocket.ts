import { useEffect, useRef } from 'react'
import { useIMSStore } from '../store/ims'
import type { WSEvent } from '../lib/types'

const WS_URL = `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`

export function useWebSocket() {
  const { setWsConnected, pushEvent, setMetrics } = useIMSStore()
  const wsRef = useRef<WebSocket | null>(null)
  const retryRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  const connect = () => {
    const ws = new WebSocket(WS_URL)
    wsRef.current = ws

    ws.onopen = () => {
      setWsConnected(true)
    }

    ws.onmessage = (e) => {
      try {
        const event: WSEvent = JSON.parse(e.data)
        pushEvent(event)
        if (event.event === 'metrics') {
          setMetrics(event.payload as any)
        }
      } catch {}
    }

    ws.onclose = () => {
      setWsConnected(false)
      // Reconnect after 2s
      retryRef.current = setTimeout(connect, 2000)
    }

    ws.onerror = () => {
      ws.close()
    }
  }

  useEffect(() => {
    connect()
    return () => {
      wsRef.current?.close()
      if (retryRef.current) clearTimeout(retryRef.current)
    }
  }, [])
}
