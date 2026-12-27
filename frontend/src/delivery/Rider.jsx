import { useEffect, useState } from 'react'
import { ArrowLeft, Motorbike, Headphones, MapPin, Navigation, Store } from 'lucide-react'
import { useSessionSocket } from '../hooks/useSessionSocket'
import RiderEarbudMode from '../components/RiderEarbudMode'
import { LANGUAGES, STATUS_LABELS } from '../utils/languages'
import RouteMap from './Map'
import { busy, code, distance, Language, Status, useLocation } from './shared'

function GPS({ order, act, setError }) {
  const [on, toggle] = useState(false)
  const [receiving, received] = useState(false)
  useEffect(() => {
    if (on && order.gps) received(true)
    if (receiving && !order.gps) {
      toggle(false)
      received(false)
    }
  }, [order.gps, receiving, on])
  const { id, rider } = order
  useEffect(() => {
    if (!on) return
    let sending = false,
      closed = false,
      last = 0
    function fail() {
      if (closed) return
      setError('GPS unavailable. Check location permission and use HTTPS or localhost.')
      toggle(false)
    }
    if (!navigator.geolocation) return fail()
    const watch = navigator.geolocation.watchPosition(
      async ({ coords }) => {
        if (closed || sending || Date.now() - last < 3000) return
        sending = true
        last = Date.now()
        const res = await act({ id, rider }, 'gps', { point: [coords.latitude, coords.longitude] })
        if (!res) toggle(false)
        sending = false
      },
      fail,
      { enableHighAccuracy: true, timeout: 15000 },
    )
    return () => {
      closed = true
      navigator.geolocation.clearWatch(watch)
    }
  }, [on, id, rider, act, setError])
  return (
    <div className="stack">
      <button
        className="outlineBtn"
        onClick={() => {
          if (on || order.gps) {
            toggle(false)
            act(order, 'pause')
          } else toggle(true)
        }}
      >
        <Navigation size={16} />
        {on || order.gps ? 'Stop GPS & return to simulation' : 'Share device GPS'}
      </button>
      <small>
        Optional. Coordinates are stored with this demo order and visible in all views until you reset or
        deliver. Use while stationary.
      </small>
    </div>
  )
}

function Job({ order: o, r, ...app }) {
  const { data, act, pending } = app
  const shop = data.shops[o.restaurant]
  const { session, applySession } = useSessionSocket(o.session)
  const [ear, setEar] = useState(false)
  const position = useLocation(o, data.skew)
  const ready = ['READY_FOR_RIDER', 'NAVIGATING'].includes(session?.status)
  const riding = o.state === 'enroute'
  return (
    <>
      {ear && ready ? (
        <>
          <button className="link" onClick={() => setEar(false)}>
            <ArrowLeft size={17} /> Back to delivery
          </button>
          <RiderEarbudMode
            mode={app.mode}
            run={app.run}
            session={session}
            applySession={applySession}
            goTo={() => setEar(false)}
          />
        </>
      ) : (
        <section className="panel offer">
          <div className="between blockPart">
            <h2>{code(o.id)}</h2>
            <Status order={o} />
          </div>
          <RouteMap data={data} order={o} position={position} />
          <div className="blockPart stack">
            <div className="between">
              <b>{distance(position.remaining)} to drop</b>
              <small>
                {o.gps ? (position.stale ? 'Last GPS fix' : 'GPS · direct') : 'Simulation · ' + o.source}
              </small>
            </div>
            <div className="stop">
              <Store />
              <div>
                <h3>
                  {shop.name} · {shop.area}
                </h3>
                <p>
                  {Object.entries(o.items)
                    .map(([k, v]) => v + ' × ' + k)
                    .join(', ')}
                </p>
              </div>
            </div>
            <div className="stop">
              <MapPin />
              <div>
                <h3>
                  {o.customer} · {LANGUAGES[o.language]}
                </h3>
                <p>{o.address}</p>
              </div>
            </div>
            {['placed', 'assigned'].includes(o.state) && (
              <button
                className="primary"
                disabled={pending}
                onClick={() => act(o, 'accept', { rider: r.id })}
              >
                Accept order
              </button>
            )}
            {o.state === 'accepted' && (
              <button className="primary" disabled={pending} onClick={() => act(o, 'pickup')}>
                Confirm pickup
              </button>
            )}
            {riding && (
              <>
                <p>
                  {position.remaining <= 200
                    ? 'Final 200 m'
                    : position.remaining <= 500
                      ? 'Approaching drop-off'
                      : 'En route'}{' '}
                  · {STATUS_LABELS[session?.status] || 'Connecting to voice'}
                </p>
                <button
                  className="primary"
                  disabled={!ready}
                  onClick={() => {
                    setEar(true)
                    window.scrollTo(0, 0)
                  }}
                >
                  <Headphones size={17} />
                  {ready ? 'Open earbud mode' : 'Waiting for directions'}
                </button>
                <button className="dark" disabled={pending} onClick={() => act(o, 'deliver')}>
                  Mark delivered
                </button>
              </>
            )}
          </div>
        </section>
      )}
      {riding && <GPS order={o} {...app} />}
    </>
  )
}

export default function Rider(app) {
  const { data, post, pending } = app
  const [id, choose] = useState(
    () => new URLSearchParams(location.search).get('id') || localStorage.getItem('ggDriver'),
  )
  const r = data.riders.find((d) => d.id === id) || data.riders[0]
  const current = busy(data, r)
  const offers = current ? [current] : data.orders.filter((o) => o.state === 'placed')
  const recent = data.orders.find((o) => o.rider === r.id && o.state === 'delivered')
  function update(fields) {
    post('riders/' + r.id, { online: !!r.online, language: r.language, ...fields })
  }
  return (
    <main className="page phone stack riderPage">
      <div className="between">
        <h1>Rider dashboard</h1>
        <button
          className={'switch ' + (r.online ? 'on' : '')}
          disabled={pending || !!current}
          onClick={() => update({ online: !r.online })}
        >
          <b />
          {r.online ? 'Online' : 'Offline'}
        </button>
      </div>
      <div className="panel blockPart row profile">
        <i className={'avatar ' + r.id}>
          {r.name
            .split(' ')
            .map((s) => s[0])
            .join('')}
        </i>
        <label>
          Rider profile
          <select
            aria-label="Rider profile"
            value={r.id}
            onChange={(e) => {
              choose(e.target.value)
              localStorage.setItem('ggDriver', e.target.value)
              window.history.replaceState(null, '', '/rider?id=' + e.target.value)
            }}
          >
            {data.riders.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Guidance language
          <Language
            value={r.language}
            disabled={pending || !!current}
            onChange={(language) => update({ language })}
          />
        </label>
      </div>
      {!current && recent && (
        <div className="success">
          {code(recent.id)} delivered · {recent.rating ? recent.rating + '/5 stars' : 'Awaiting rating'}
        </div>
      )}
      {!r.online ? (
        <p>Go online to receive orders.</p>
      ) : offers.length === 0 ? (
        <section className="panel empty">
          <div className="waitingBike">
            <Motorbike size={36} />
          </div>
          <h2>Waiting for orders</h2>
          <p>You’re online in Chennai. New orders will appear here.</p>
          <a className="link" href="/customer">
            Place a demo order
          </a>
        </section>
      ) : (
        offers.map((o) => <Job key={o.id} order={o} r={r} {...app} />)
      )}
    </main>
  )
}
