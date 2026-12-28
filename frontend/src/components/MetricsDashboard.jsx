import { useEffect, useState } from 'react'

import { getMetrics, getSession, listSessions } from '../api/client.js'
import { LANGUAGES, STATUS_LABELS } from '../utils/languages.js'

const COLUMNS = [
  { key: 'order_id', label: 'Order' },
  { key: 'customer_name', label: 'Customer' },
  { key: 'rider_name', label: 'Rider' },
  { key: 'customer_language', label: 'Languages' },
  { key: 'status', label: 'Status' },
  { key: 'repeat_count', label: 'Repeats' },
  { key: 'created_at', label: 'Created' },
]

const STATUS_STYLES = {
  CREATED: 'border border-neutral-300 text-neutral-600',
  READY_FOR_RIDER: 'border border-black',
  COMPLETED: 'border border-black bg-black text-white',
  CLOSED: 'border border-neutral-300 bg-white text-neutral-600',
}
const ACTIVE_STATUS_STYLE = 'border border-black bg-neutral-200'

function Kpi({ label, value, detail }) {
  return (
    <div className="card">
      <p className="text-sm text-neutral-600">{label}</p>
      <p className="mt-2 text-3xl font-bold">{value}</p>
      <p className="mt-1 text-sm text-neutral-600">{detail}</p>
    </div>
  )
}

function LanguagePair({ from, to }) {
  return (
    <span className="whitespace-nowrap rounded bg-neutral-100 px-2 py-1 text-xs">
      {LANGUAGES[from]} to {LANGUAGES[to]}
    </span>
  )
}

export default function MetricsDashboard({ session, run, openSession, goTo }) {
  const [metrics, setMetrics] = useState(null)
  const [sessions, setSessions] = useState([])
  const [sort, setSort] = useState({ key: 'created_at', ascending: false })

  // Reload on open and whenever the active session changes.
  useEffect(() => {
    let ignore = false
    run(() => Promise.all([getMetrics(), listSessions()])).then((result) => {
      if (ignore || !result) return
      setMetrics(result[0])
      setSessions(result[1])
    })
    return () => {
      ignore = true
    }
  }, [run, session?.id, session?.revision])

  if (!metrics) return <p className="text-neutral-600">Loading metrics</p>

  const sorted = [...sessions].sort((a, b) => {
    const order =
      typeof a[sort.key] === 'number'
        ? a[sort.key] - b[sort.key]
        : a[sort.key].localeCompare(b[sort.key])
    return sort.ascending ? order : -order
  })

  const changeSort = (key) =>
    setSort({ key, ascending: sort.key === key ? !sort.ascending : true })

  async function inspect(id) {
    const detail = await run(() => getSession(id))
    if (detail) {
      openSession(detail)
      goTo('dispatch')
    }
  }

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Kpi
          label="Deliveries navigated"
          value={metrics.deliveries_navigated}
          detail={`of ${metrics.total_sessions} sessions`}
        />
        <Kpi
          label="Help requests"
          value={metrics.clarify_count}
          detail="during navigation"
        />
        <Kpi
          label="Cue repeat rate"
          value={`${Math.round(metrics.cue_repeat_rate * 100)}%`}
          detail={`${metrics.cue_repeat_count} repeats, ${metrics.clarify_count} help requests`}
        />
        <Kpi
          label="Languages covered"
          value={metrics.languages_covered.length}
          detail={metrics.languages_covered.map((code) => LANGUAGES[code]).join(', ') || 'None yet'}
        />
      </div>

      {metrics.language_pairs.length > 0 && (
        <section className="card">
          <h2 className="font-semibold">Language pairs, customer to rider</h2>
          <ul className="mt-3 flex flex-wrap gap-3">
            {metrics.language_pairs.map((pair) => (
              <li
                key={`${pair.customer_language}-${pair.rider_language}`}
                className="flex items-center gap-2 text-sm"
              >
                <LanguagePair from={pair.customer_language} to={pair.rider_language} />
                {pair.count}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="card overflow-x-auto">
        <h2 className="mb-3 font-semibold">Sessions</h2>
        {sessions.length === 0 ? (
          <div className="py-8 text-center">
            <p className="text-sm text-neutral-600">Deliveries appear here once you create one.</p>
            <button type="button" className="btn-primary mt-4" onClick={() => goTo('dispatch')}>
              Go to dispatch
            </button>
          </div>
        ) : (
          <table className="w-full min-w-[820px] text-left text-sm">
            <thead>
              <tr className="border-b border-neutral-200 text-neutral-600">
                {COLUMNS.map(({ key, label }) => {
                  const active = sort.key === key
                  const direction = sort.ascending ? 'ascending' : 'descending'
                  return (
                    <th key={key} aria-sort={active ? direction : 'none'} className="py-2 pr-4 font-medium">
                      <button type="button" className="hover:text-black" onClick={() => changeSort(key)}>
                        {label} {active && (sort.ascending ? '↑' : '↓')}
                      </button>
                    </th>
                  )
                })}
                <th className="py-2">
                  <span className="sr-only">Inspect</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {sorted.map((item) => (
                <tr key={item.id} className="border-b border-neutral-200 last:border-0">
                  <td className="py-3 pr-4 font-medium">{item.order_id}</td>
                  <td className="py-3 pr-4">{item.customer_name}</td>
                  <td className="py-3 pr-4">{item.rider_name}</td>
                  <td className="py-3 pr-4">
                    <LanguagePair from={item.customer_language} to={item.rider_language} />
                  </td>
                  <td className="py-3 pr-4">
                    <span
                      className={`whitespace-nowrap rounded px-2 py-1 text-xs ${
                        STATUS_STYLES[item.status] ?? ACTIVE_STATUS_STYLE
                      }`}
                    >
                      {STATUS_LABELS[item.status]}
                    </span>
                  </td>
                  <td className="py-3 pr-4 tabular-nums">{item.repeat_count}</td>
                  <td className="whitespace-nowrap py-3 pr-4 text-neutral-600">
                    {new Date(item.created_at).toLocaleString()}
                  </td>
                  <td className="py-3">
                    <button
                      type="button"
                      className="btn-secondary"
                      aria-label={`Inspect ${item.order_id}`}
                      onClick={() => inspect(item.id)}
                    >
                      Inspect
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  )
}
