import { useCallback, useEffect, useRef, useState } from 'react'
import { getMode, request } from '../api/client'
import { LANGUAGES } from '../utils/languages'

export const stages = {
  placed: 'Order placed',
  assigned: 'Assigned',
  accepted: 'Accepted',
  enroute: 'On the way',
  delivered: 'Delivered',
  failed: 'Delivery failed',
  cancelled: 'Cancelled',
}
export const reasons = {
  unreachable: 'Customer could not be reached',
  address: 'Could not find the address',
  refused: 'Customer refused the order',
  vehicle: 'Vehicle problem',
  other: 'Something else',
}
export const code = (id) => 'GG-' + String(id).padStart(4, '0')
export const distance = (m) => (m >= 1000 ? (m / 1000).toFixed(1) + ' km' : Math.ceil(m) + ' m')
export const time = (stamp) =>
  new Date(stamp).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })
export const driver = (data, order) => data.riders.find((r) => r.id === order?.rider)
export const busy = (data, r) => data.orders.find((o) => o.rider === r.id && !finished(o))
export const finished = (o) => ['delivered', 'failed', 'cancelled'].includes(o.state)
export const moving = (o) => ['accepted', 'enroute'].includes(o?.state)
export const guided = (o) => ['READY_FOR_RIDER', 'NAVIGATING'].includes(o.voice)
export const clock = (data) => Date.now() / 1000 + data.skew
const since = (stamp, now) => now - Date.parse(stamp) / 1000

// The customer is the one holding things up.
export const asking = (o) =>
  o.state === 'enroute' &&
  (!!o.help ||
    (!!o.last_mile &&
      ['CREATED', 'AWAITING_VOICE_NOTE', 'NEEDS_CLARIFICATION', 'AWAITING_CONFIRMATION'].includes(o.voice)))

export const late = (o, now) => !finished(o) && now > o.due

/** Everything dispatch should look at on this order, most urgent first. */
export function issues(o, data) {
  if (finished(o)) return []
  const now = clock(data)
  const { limits } = data
  const queued = o.queued || o.events[0][1]
  return [
    o.help && 'Rider cannot find a landmark',
    !o.help &&
      asking(o) &&
      since(o.last_mile, now) > limits.request &&
      (o.voice === 'AWAITING_CONFIRMATION'
        ? 'Customer has not confirmed the directions'
        : 'Customer has not given directions'),
    o.gps && now - o.gps.at > limits.stale && 'Rider GPS signal lost',
    o.state === 'placed' && since(queued, now) > limits.assign && 'No rider yet',
    o.state === 'assigned' &&
      since(o.events.at(-1)[1], now) > limits.assign &&
      'Rider has not accepted',
    late(o, now) && 'Running late',
  ].filter(Boolean)
}
export const demo = {
  customer: 'Priya Raman',
  address: '14, Kaveri Apartments, Mylapore, Chennai',
  language: 'ta-IN',
}
const wsBase =
  import.meta.env.VITE_WS_BASE_URL ??
  (import.meta.env.VITE_API_BASE_URL || window.location.origin).replace(/^http/, 'ws')

export const postJson = (path, body) =>
  request('/v1/' + path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })

/** Re-render on a timer, for anything that depends on how long ago something happened. */
export function useTick(ms) {
  const [, tick] = useState(0)
  useEffect(() => {
    const timer = setInterval(() => tick((t) => t + 1), ms)
    return () => clearInterval(timer)
  }, [ms])
}

export function Language({ value, onChange, disabled }) {
  return (
    <select
      aria-label="Preferred language"
      disabled={disabled}
      value={value}
      onChange={(e) => onChange(e.target.value)}
    >
      {Object.entries(LANGUAGES).map(([id, label]) => (
        <option key={id} value={id}>
          {label}
        </option>
      ))}
    </select>
  )
}

export function useDispatch() {
  const [data, setData] = useState(null)
  const [mode, setMode] = useState(null)
  const [connection, setConnection] = useState('Connecting')
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  const sequence = useRef(0)
  const refresh = useCallback(async () => {
    const n = ++sequence.current
    try {
      const next = await request('/v1/dispatch')
      if (n === sequence.current) {
        next.skew = next.clock - Date.now() / 1000
        setData(next)
        setConnection((c) => (c === 'Live' ? c : 'Polling'))
      }
    } catch {
      if (n === sequence.current) setConnection('Offline')
    }
  }, [])
  useEffect(() => {
    let socket,
      retry,
      stopped = false
    function connect() {
      getMode()
        .then(setMode)
        .catch(() => setMode(null))
      socket = new WebSocket(wsBase + '/ws/deliveries')
      socket.onopen = () => {
        if (!stopped) setConnection('Live')
      }
      socket.onmessage = () => {
        if (!stopped) refresh()
      }
      socket.onclose = () => {
        if (stopped) return
        setConnection('Polling')
        refresh()
        retry = setTimeout(connect, 3500)
      }
    }
    connect()
    refresh()
    const timer = setInterval(() => {
      if (socket.readyState !== 1) refresh()
    }, 2500)
    return () => {
      stopped = true
      clearTimeout(retry)
      clearInterval(timer)
      socket.close()
    }
  }, [refresh])
  const run = useCallback(async (action) => {
    setError('')
    try {
      return await action()
    } catch (e) {
      setError(e.message)
      return null
    }
  }, [])
  const post = useCallback(
    (path, body) =>
      run(async () => {
        setPending(true)
        try {
          const res = await postJson(path, body)
          await refresh()
          return res
        } finally {
          setPending(false)
        }
      }),
    [run, refresh],
  )
  const act = useCallback(
    (order, action, fields = {}) =>
      post('orders/' + order.id, { action, rider: order.rider, ...fields }),
    [post],
  )
  return { data, connection, mode, run, post, act, error, setError, pending }
}

export function locate(o, now) {
  if (o.gps) return { ...o.gps, stale: now - o.gps.at > 20 }
  if (o.length === 0) return { point: o.path[0], remaining: 0 }
  const elapsed = o.started ? Math.max(0, now - o.started) : 0
  const offset = Math.min(o.length, o.offset + elapsed * 8 * o.speed)
  const i = Math.max(
    1,
    o.metres.findIndex((m) => m >= offset),
  )
  const a = o.path[i - 1],
    b = o.path[i]
  const t = (offset - o.metres[i - 1]) / (o.metres[i] - o.metres[i - 1] || 1)
  return { point: a.map((v, j) => v + (b[j] - v) * t), remaining: o.length - offset }
}

export function useLocation(order, skew) {
  const [, tick] = useState(0)
  useEffect(() => {
    if (!order?.started && !order?.gps) return
    const timer = setInterval(() => tick((t) => t + 1), order.gps ? 1000 : 180)
    return () => clearInterval(timer)
  }, [order?.started, order?.gps])
  return order && locate(order, Date.now() / 1000 + skew)
}

/** What has happened, what is happening now and what is still to come. */
export function Timeline({ order: o }) {
  const at = Object.fromEntries(o.events)
  const steps = [
    ['Order placed', at.placed],
    ['Rider accepted', at.accepted],
    ['Order picked up', at.enroute],
    ['Voice directions', o.cues_ready_at, o.help ? 'Asking again' : o.last_mile && 'Collecting'],
    ['Navigating to the door', o.guided_at],
    ['Delivered', at.delivered],
  ]
  const over = finished(o)
  // A delivery can finish without voice guidance, so skipped steps stay unticked.
  // Navigating has a start time but is still going on until the order closes.
  const current = over ? -1 : o.guided_at ? 4 : steps.findLastIndex(([, stamp]) => stamp) + 1
  return (
    <ol className="timeline">
      {steps
        .filter(([, stamp]) => !over || stamp)
        .map(([label, stamp, note], i) => (
          <li
            className={'between ' + (i === current ? 'now' : stamp ? 'past' : 'next')}
            aria-current={i === current ? 'step' : undefined}
            key={label}
          >
            <span>{label}</span>
            <small>{stamp ? time(stamp) : i === current && note}</small>
          </li>
        ))}
      {['failed', 'cancelled'].includes(o.state) && (
        <li className="between stopped">
          <span>
            {stages[o.state]}
            {o.reason && ' · ' + reasons[o.reason]}
          </span>
          <small>{time(at[o.state])}</small>
        </li>
      )}
    </ol>
  )
}

export function Status({ order, data }) {
  const alert = data && issues(order, data).length > 0
  return (
    <span className={'badge ' + (order.help || alert ? 'alert' : order.state)}>
      {order.help
        ? 'Needs help'
        : order.last_mile && order.state === 'enroute'
          ? order.activate
            ? 'Voice guidance'
            : 'Last ' + (data?.limits.radius ?? 200) + ' m'
          : stages[order.state]}
    </span>
  )
}
