import { useCallback, useEffect, useState } from 'react'

import { getSession } from '../api/client.js'

const WS_BASE_URL = import.meta.env.VITE_WS_BASE_URL ??
  (import.meta.env.VITE_API_BASE_URL || window.location.origin).replace(/^http/, 'ws')
const SESSION_NOT_FOUND_CODE = 4404
const POLL_INTERVAL_MS = 2000
const MAX_RECONNECT_DELAY_MS = 10000

/**
 * Keeps one session in sync with the backend.
 * connection: 'idle' | 'connecting' | 'live' | 'polling' | 'offline'
 */
export function useSessionSocket(sessionId) {
  const [session, setSession] = useState(null)
  const [connection, setConnection] = useState('idle')

  // Socket messages, polls and POST responses can arrive out of order: keep the newest.
  const applySession = useCallback((incoming) => {
    setSession((current) =>
      current?.id === incoming.id && current.revision > incoming.revision ? current : incoming,
    )
  }, [])

  useEffect(() => {
    if (!sessionId) {
      setConnection('idle')
      return undefined
    }

    let stopped = false
    let socket
    let reconnectTimer
    let pollTimer
    let attempts = 0

    async function poll() {
      try {
        const latest = await getSession(sessionId)
        if (stopped || !pollTimer) return
        applySession(latest)
        setConnection('polling')
      } catch {
        if (!stopped && pollTimer) setConnection('offline')
      }
    }

    function startPolling() {
      if (pollTimer) return
      pollTimer = setInterval(poll, POLL_INTERVAL_MS)
      poll()
    }

    function stopPolling() {
      clearInterval(pollTimer)
      pollTimer = undefined
    }

    function connect() {
      socket = new WebSocket(`${WS_BASE_URL}/ws/sessions/${sessionId}`)
      socket.onopen = () => {
        if (stopped) return
        attempts = 0
        stopPolling()
        setConnection('live')
      }
      socket.onmessage = (event) => {
        if (stopped) return
        const message = JSON.parse(event.data)
        if (message.type === 'session') applySession(message.session)
      }
      socket.onclose = (event) => {
        if (stopped) return
        if (event.code === SESSION_NOT_FOUND_CODE) {
          setConnection('offline')
          return
        }
        startPolling()
        const delay = Math.min(1000 * 2 ** attempts, MAX_RECONNECT_DELAY_MS)
        attempts += 1
        reconnectTimer = setTimeout(connect, delay)
      }
    }

    setConnection('connecting')
    connect()

    return () => {
      stopped = true
      clearTimeout(reconnectTimer)
      stopPolling()
      socket.close()
    }
  }, [sessionId, applySession])

  return { session: session?.id === sessionId ? session : null, connection, applySession }
}
