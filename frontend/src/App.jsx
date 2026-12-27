import Header from './delivery/Header'
import { useCallback, useEffect, useState } from 'react'

import { getMode, listScenarios } from './api/client.js'
import CustomerCallSimulator from './components/CustomerCallSimulator.jsx'
import DispatchPipeline from './components/DispatchPipeline.jsx'
import JourneyBar from './components/JourneyBar.jsx'
import MetricsDashboard from './components/MetricsDashboard.jsx'
import RiderEarbudMode from './components/RiderEarbudMode.jsx'
import { useSessionSocket } from './hooks/useSessionSocket.js'
import { STATUS_LABELS } from './utils/languages.js'

const TABS = [
  { id: 'dispatch', label: 'Dispatch' },
  { id: 'call', label: 'Directions' },
  { id: 'rider', label: 'Rider earbud' },
  { id: 'metrics', label: 'Sessions & metrics' },
]

const CONNECTIONS = {
  idle: { label: 'No session', dot: 'bg-neutral-300' },
  connecting: { label: 'Connecting', dot: 'bg-neutral-400 animate-pulse' },
  live: { label: 'Live', dot: 'bg-black' },
  polling: { label: 'Polling', dot: 'bg-neutral-400' },
  offline: { label: 'Offline', dot: 'border-2 border-black bg-white' },
}

export default function App() {
  const [tab, setTab] = useState('dispatch')
  const [sessionId, setSessionId] = useState(() => new URLSearchParams(location.search).get('session'))
  const [mode, setMode] = useState(null)
  const [scenarios, setScenarios] = useState([])
  const [error, setError] = useState(null)
  const { session, connection, applySession } = useSessionSocket(sessionId)

  const loadScenarios = useCallback(() => {
    Promise.all([listScenarios(), getMode()])
      .then(([items, config]) => {
        setMode(config)
        setScenarios(items)
        setError(null)
      })
      .catch((reason) => setError(reason.message))
  }, [])

  useEffect(loadScenarios, [loadScenarios])

  // Run an API action and show any failure in the banner. Resolves to null on failure.
  const run = useCallback(async (action) => {
    setError(null)
    try {
      return await action()
    } catch (reason) {
      setError(reason.message)
      return null
    }
  }, [])

  const openSession = useCallback(
    (next) => {
      applySession(next)
      setSessionId(next.id)
    },
    [applySession],
  )

  const status = CONNECTIONS[connection]
  const shared = { mode, session, scenarios, run, applySession, openSession, goTo: setTab }

  return (
    <div className="studio">
      <div className="gg navOnly">
        <Header path="studio" mode={mode} connection={session ? status.label : null} />
      </div>
      <main className="mx-auto max-w-6xl px-4 py-6">
        <div className="studioTitle">
          <h1>Voice studio</h1>
          {session && (
            <span>
              {session.order_id} · {STATUS_LABELS[session.status]}
            </span>
          )}
        </div>
        <nav aria-label="Voice tools">
          {TABS.map(({ id, label }) => (
            <button
              key={id}
              type="button"
              aria-current={tab === id ? 'page' : undefined}
              onClick={() => setTab(id)}
            >
              {label}
            </button>
          ))}
        </nav>
        {error && (
          <div
            role="alert"
            className="mb-5 flex items-center justify-between gap-4 rounded-lg border border-black bg-white px-4 py-3 text-sm font-medium"
          >
            {error}
            <span className="flex gap-4">
              {scenarios.length === 0 && (
                <button type="button" className="font-semibold underline" onClick={loadScenarios}>
                  Retry
                </button>
              )}
              <button type="button" className="font-semibold underline" onClick={() => setError(null)}>
                Dismiss
              </button>
            </span>
          </div>
        )}
        {session && tab !== 'metrics' && (
          <JourneyBar session={session} baseline={mode?.baseline_call_seconds} />
        )}
        <div key={tab} className="animate-rise">
          {tab === 'dispatch' && <DispatchPipeline {...shared} />}
          {tab === 'call' && <CustomerCallSimulator key={session?.id} {...shared} />}
          {tab === 'rider' && <RiderEarbudMode key={session?.id} {...shared} />}
          {tab === 'metrics' && <MetricsDashboard {...shared} />}
        </div>
      </main>
    </div>
  )
}
