import { useCallback, useEffect, useRef, useState } from 'react'

import type { ScanEvent, WebSocketScanEvent } from '@/types/domain'

export type WebSocketConnectionStatus = 'idle' | 'connecting' | 'connected' | 'disconnected'

interface UseWebSocketOptions {
  path?: string
  enabled?: boolean
  onEnvelope?: (event: WebSocketScanEvent) => void
}

const VALID_EVENT_TYPES = new Set<WebSocketScanEvent['type']>([
  'scan.stage',
  'scan.log',
  'scan.finding',
  'scan.completed',
])

function isWebSocketScanEvent(value: unknown): value is WebSocketScanEvent {
  if (!value || typeof value !== 'object') return false
  const candidate = value as { type?: unknown; payload?: unknown }
  return (
    typeof candidate.type === 'string' &&
    VALID_EVENT_TYPES.has(candidate.type as WebSocketScanEvent['type']) &&
    candidate.payload !== undefined &&
    candidate.payload !== null
  )
}

export function useWebSocket({ path = '', enabled = true, onEnvelope }: UseWebSocketOptions = {}) {
  const baseWsUrl = import.meta.env.VITE_WS_URL?.trim() ?? ''
  const [status, setStatus] = useState<WebSocketConnectionStatus>('idle')
  const [reconnectAttempt, setReconnectAttempt] = useState(0)
  const [latestEvent, setLatestEvent] = useState<ScanEvent | null>(null)
  const [latestEnvelope, setLatestEnvelope] = useState<WebSocketScanEvent | null>(null)
  const [connectNonce, setConnectNonce] = useState(0)

  const attemptRef = useRef(0)
  const timerRef = useRef<number | null>(null)
  const onEnvelopeRef = useRef(onEnvelope)

  useEffect(() => {
    onEnvelopeRef.current = onEnvelope
  }, [onEnvelope])

  const reconnect = useCallback(() => {
    attemptRef.current = 0
    setReconnectAttempt(0)
    setConnectNonce((n) => n + 1)
  }, [])

  useEffect(() => {
    if (!enabled || !baseWsUrl) {
      return
    }

    let cancelled = false
    let socket: WebSocket | null = null

    const clearTimer = () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current)
        timerRef.current = null
      }
    }

    const connect = () => {
      if (cancelled) return
      setStatus('connecting')

      const targetUrl = path ? `${baseWsUrl.replace(/\/$/, '')}${path}` : baseWsUrl
      socket = new WebSocket(targetUrl)

      socket.onopen = () => {
        if (cancelled) return
        attemptRef.current = 0
        setReconnectAttempt(0)
        setStatus('connected')
      }

      socket.onmessage = (msg) => {
        if (cancelled) return
        try {
          const parsed: unknown = JSON.parse(String(msg.data))
          if (!isWebSocketScanEvent(parsed)) return

          setLatestEnvelope(parsed)
          if (parsed.type === 'scan.log') {
            setLatestEvent(parsed.payload)
          }
          onEnvelopeRef.current?.(parsed)
        } catch {
          // Ignore malformed frames
        }
      }

      socket.onclose = () => {
        if (cancelled) return
        setStatus('disconnected')
        const delayMs = Math.min(1000 * 2 ** attemptRef.current, 30_000)
        attemptRef.current += 1
        setReconnectAttempt(attemptRef.current)
        clearTimer()
        timerRef.current = window.setTimeout(connect, delayMs)
      }

      socket.onerror = () => {
        socket?.close()
      }
    }

    connect()

    return () => {
      cancelled = true
      clearTimer()
      socket?.close()
    }
  }, [baseWsUrl, enabled, path, connectNonce])

  return {
    status: !enabled || !baseWsUrl ? 'idle' : status,
    reconnectAttempt,
    latestEvent,
    latestEnvelope,
    isConfigured: Boolean(baseWsUrl),
    reconnect,
  }
}
