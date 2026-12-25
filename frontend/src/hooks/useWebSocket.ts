import { useCallback, useEffect, useRef, useState } from 'react'

import type { ScanEvent, WebSocketScanEvent } from '@/types/domain'

export type WebSocketConnectionStatus = 'idle' | 'connecting' | 'connected' | 'disconnected'

interface UseWebSocketOptions {
  path?: string
  enabled?: boolean
  onEnvelope?: (event: WebSocketScanEvent) => void
  onReconnect?: () => void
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

function detachListeners(socket: WebSocket) {
  socket.onopen = null
  socket.onmessage = null
  socket.onclose = null
  socket.onerror = null
}

function buildWsUrl(baseWsUrl: string, path: string): string {
  const cleanBase = baseWsUrl.replace(/\/$/, '')
  if (!path) return cleanBase
  if (cleanBase.endsWith('/api/v1') && path.startsWith('/api/v1')) {
    return `${cleanBase}${path.slice('/api/v1'.length)}`
  }
  return `${cleanBase}${path}`
}

export function useWebSocket({
  path = '',
  enabled = true,
  onEnvelope,
  onReconnect,
}: UseWebSocketOptions = {}) {
  const baseWsUrl = import.meta.env.VITE_RELEASE === 'true'
    ? `${window.location.protocol === 'https:' ? 'wss:' : 'ws:'}//${window.location.host}`
    : import.meta.env.VITE_WS_URL?.trim() ?? ''
  const [status, setStatus] = useState<WebSocketConnectionStatus>('idle')
  const [reconnectAttempt, setReconnectAttempt] = useState(0)
  const [latestEvent, setLatestEvent] = useState<ScanEvent | null>(null)
  const [latestEnvelope, setLatestEnvelope] = useState<WebSocketScanEvent | null>(null)
  const [connectNonce, setConnectNonce] = useState(0)

  const attemptRef = useRef(0)
  const hadDisconnectedRef = useRef(false)
  const timerRef = useRef<number | null>(null)
  const onEnvelopeRef = useRef(onEnvelope)
  const onReconnectRef = useRef(onReconnect)

  useEffect(() => {
    onEnvelopeRef.current = onEnvelope
  }, [onEnvelope])

  useEffect(() => {
    onReconnectRef.current = onReconnect
  }, [onReconnect])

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

      const targetUrl = buildWsUrl(baseWsUrl, path)
      const connection = new WebSocket(targetUrl)
      socket = connection
      if (import.meta.env.VITE_WS_DEBUG === 'true') {
        Object.defineProperty(window, '__wsState', {
          configurable: true,
          get: () => connection.readyState,
        })
      }

      socket.onopen = () => {
        if (cancelled) return
        const wasDisconnected = hadDisconnectedRef.current
        hadDisconnectedRef.current = false
        attemptRef.current = 0
        setReconnectAttempt(0)
        setStatus('connected')
        if (wasDisconnected) {
          onReconnectRef.current?.()
        }
      }

      socket.onmessage = (msg) => {
        if (cancelled) return
        try {
          const parsed: unknown = JSON.parse(String(msg.data))
          if (
            parsed &&
            typeof parsed === 'object' &&
            (parsed as { type?: unknown }).type === 'ping'
          ) {
            socket?.send(JSON.stringify({ type: 'pong' }))
            return
          }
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

      socket.onclose = (event) => {
        detachListeners(connection)
        if (cancelled) return
        setStatus('disconnected')
        // Do not reconnect on authentication/authorization failures (4401/4403/1008)
        if (event.code === 4401 || event.code === 4403 || event.code === 1008) {
          return
        }
        hadDisconnectedRef.current = true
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
      if (socket) {
        detachListeners(socket)
        socket.close()
      }
      if (import.meta.env.VITE_WS_DEBUG === 'true') delete window.__wsState
    }
  }, [baseWsUrl, enabled, path, connectNonce])

  const effectiveStatus: WebSocketConnectionStatus = !enabled || !baseWsUrl ? 'idle' : status

  return {
    status: effectiveStatus,
    isConfigured: Boolean(baseWsUrl),
    reconnectAttempt,
    fallbackToPolling: reconnectAttempt >= 3,
    latestEvent,
    latestEnvelope,
    reconnect,
  }
}
