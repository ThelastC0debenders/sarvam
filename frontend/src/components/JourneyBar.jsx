import { useEffect, useState } from 'react'

import { isDraft, isPipelineRunning } from '../utils/languages.js'

const NODES = ['Pin Drop', 'Landmark 1', 'Landmark 2', 'Doorstep']

// The rider starts at the pin. Cue 1 leads to landmark 1, cue 2 to landmark 2, cue 3 to the door.
function currentNode({ status, current_cue_index: cueIndex }) {
  if (status === 'COMPLETED') return NODES.length
  return status === 'NAVIGATING' ? cueIndex + 1 : 0
}

function formatDuration(seconds) {
  const whole = Math.round(seconds)
  return `${Math.floor(whole / 60)}m ${whole % 60}s`
}

function RouteStrip({ session }) {
  const current = currentNode(session)
  return (
    <ol className="flex" aria-label="Route progress">
      {NODES.map((label, index) => {
        const done = index < current
        const active = index === current
        return (
          <li
            key={label}
            aria-current={active ? 'step' : undefined}
            className="relative flex min-w-0 flex-1 flex-col items-center px-1 text-center"
          >
            {index > 0 && (
              <span
                className={`absolute right-1/2 top-2.5 h-0.5 w-full transition-colors duration-500 ${
                  done || active ? 'bg-black' : 'bg-neutral-200'
                }`}
              />
            )}
            <span
              className={`relative z-[1] h-5 w-5 rounded-full border-2 transition-all duration-500 ${
                done || active ? 'border-black' : 'border-neutral-300'
              } ${done ? 'bg-black' : 'bg-white'} ${active ? 'ring-4 ring-neutral-300' : ''}`}
            >
              {active && <span className="absolute inset-1 rounded-full bg-black" />}
            </span>
            <span className={`mt-2 text-xs sm:text-sm ${active ? 'font-bold' : 'text-neutral-600'}`}>
              {label}
            </span>
            <span className="w-full truncate text-xs text-neutral-600">
              {session.landmarks[index - 1]?.name}
            </span>
          </li>
        )
      })}
    </ol>
  )
}

function TimeSaved({ session, baseline }) {
  const { directions_started_at: started, cues_ready_at: ready, status } = session
  const running = Boolean(started) && !ready && (isPipelineRunning(status) || isDraft(status))
  const [now, setNow] = useState(Date.now)

  useEffect(() => {
    if (!running) return undefined
    setNow(Date.now())
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [running])

  if (!baseline || !(ready || running)) return null
  const waited = ((ready ? Date.parse(ready) : now) - Date.parse(started)) / 1000
  const elapsed = Math.max(0, waited) + session.call_duration_seconds
  const saved = baseline - elapsed
  return (
    <p className="text-sm tabular-nums">
      <span className="font-semibold">
        {saved > 0 ? `Time saved: ~${formatDuration(saved)}` : 'No time saved'}
      </span>
      <span className="text-neutral-600">
        {' '}
        · {formatDuration(elapsed)} vs an assumed {Math.round(baseline / 60)}-minute call
      </span>
    </p>
  )
}

export default function JourneyBar({ session, baseline }) {
  return (
    <section className="card mb-6" aria-label="Delivery progress">
      <RouteStrip session={session} />
      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 empty:hidden">
        {session.cache_hit && (
          <span className="rounded-full bg-black px-3 py-1 text-xs font-semibold text-white">
            0 calls needed • Cached Landmark • {session.light === 'night' ? 'Night' : 'Day'} verified
          </span>
        )}
        <TimeSaved session={session} baseline={baseline} />
      </div>
    </section>
  )
}
