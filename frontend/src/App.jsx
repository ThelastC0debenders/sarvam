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
  const [sessionId, setSessionId] = useState(null)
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
    <div className="min-h-screen">
      <header className="sticky top-0 z-10 border-b border-neutral-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
          <h1 className="text-lg font-bold">
            GaliGuide
            <span className="ml-2 text-xs font-normal text-neutral-600">
              {mode && (mode.mock ? 'Mock demo' : mode.configured ? 'Sarvam API' : 'API key missing')}
            </span>
          </h1>
          <nav aria-label="Views" className="order-last flex w-full gap-1 overflow-x-auto md:order-none md:w-auto">
            {TABS.map(({ id, label }) => (
              <button
                key={id}
                type="button"
                aria-current={tab === id ? 'page' : undefined}
                onClick={() => setTab(id)}
                className={`whitespace-nowrap rounded-lg px-3 py-1.5 text-sm transition-colors ${
                  tab === id
                    ? 'bg-black font-semibold text-white'
                    : 'text-neutral-600 hover:text-black'
                }`}
              >
                {label}
              </button>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3 text-sm">
            {session && (
              <span className="rounded-full border border-neutral-300 px-3 py-1">
                {session.order_id}
                <span className="hidden sm:inline">, {STATUS_LABELS[session.status]}</span>
              </span>
            )}
            <span className="flex items-center gap-2 text-neutral-600" role="status">
              <span className={`h-2.5 w-2.5 rounded-full ${status.dot}`} />
              {status.label}
            </span>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-6">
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
