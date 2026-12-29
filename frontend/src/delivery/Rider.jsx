import { useEffect, useRef, useState } from 'react'
import {
  ArrowLeft,
  Headphones,
  MapPin,
  Mic,
  Motorbike,
  Navigation,
  Pause,
  Play,
  Radio,
  Store,
} from 'lucide-react'
import { useSessionSocket } from '../hooks/useSessionSocket'
import RiderEarbudMode from '../components/RiderEarbudMode'
import { startNavigation } from '../api/client'
import { LANGUAGES } from '../utils/languages'
import RouteMap from './Map'
import {
  asking,
  busy,
  code,
  distance,
  finished,
  guided,
  Language,
  moving,
  postJson,
  reasons,
  stages,
  Status,
  useLocation,
} from './shared'

/** Send this phone's position while `on`. Survives lost signal and short network drops. */
function useGps(order, on, stop) {
  const { id, rider } = order
  const [note, setNote] = useState('')
  const latest = useRef(stop)
  useEffect(() => {
    latest.current = stop
  })
  useEffect(() => {
    if (!on) return undefined
    let closed = false
    let timer
    if (!navigator.geolocation || !window.isSecureContext) {
      latest.current('GPS needs HTTPS or localhost. Use the simulation, or open the secure address.')
      return undefined
    }
    setNote('Finding your location…')
    // Ask again after each reply. A watch can go quiet when the rider stops, which would look
    // the same to dispatch as a lost signal.
    const again = () => {
      if (!closed) timer = setTimeout(locate, 3000)
    }
    async function send({ coords }) {
      if (closed) return
      try {
        await postJson('orders/' + id, {
          action: 'gps',
          rider,
          point: [coords.latitude, coords.longitude],
          accuracy: coords.accuracy,
        })
        if (!closed) setNote('Accurate to about ' + distance(coords.accuracy))
      } catch (error) {
        if (closed) return
        // The order moved on without us. Anything else may be a brief network drop.
        if ([404, 409].includes(error.status)) {
          latest.current(error.message)
          return
        }
        setNote('No connection. Trying again…')
      }
      again()
    }
    function fail(error) {
      if (closed) return
      if (error.code === error.PERMISSION_DENIED) {
        latest.current('Location permission is off. Allow it in the browser, or use the simulation.')
        return
      }
      setNote('Weak GPS signal. Still trying…')
      again()
    }
    function locate() {
      navigator.geolocation.getCurrentPosition(send, fail, {
        enableHighAccuracy: true,
        timeout: 15000,
        maximumAge: 2000,
      })
    }
    locate()
    return () => {
      closed = true
      clearTimeout(timer)
    }
  }, [on, id, rider])
  return note
}

/** Keep the screen on during a ride. Phones stop GPS and audio when the page sleeps. */
function useWakeLock(on) {
  useEffect(() => {
    if (!on || !navigator.wakeLock) return undefined
    let lock
    let closed = false
    async function hold() {
      if (document.visibilityState !== 'visible') return
      try {
        lock = await navigator.wakeLock.request('screen')
        if (closed) lock.release()
      } catch {
        // Low battery mode can refuse it. The ride still works.
      }
    }
    hold()
    document.addEventListener('visibilitychange', hold)
    return () => {
      closed = true
      document.removeEventListener('visibilitychange', hold)
      lock?.release()
    }
  }, [on])
}

function Ride({ order: o, position, act, pending, live, setLive, gpsNote }) {
  const arrived = position.remaining <= 0
  const playing = Boolean(o.started && !arrived)
  const goal = o.state === 'accepted' ? 'restaurant' : 'customer'
  return (
    <div className="ride stack">
      <div className="segments" role="group" aria-label="Location source">
        <button
          aria-pressed={!live}
          disabled={pending}
          onClick={() => {
            setLive(false)
            if (o.gps) act(o, 'pause')
          }}
        >
          <Radio size={15} /> Simulation
        </button>
        <button aria-pressed={live} disabled={pending} onClick={() => setLive(true)}>
          <Navigation size={15} /> Live GPS
        </button>
      </div>
      {live ? (
        <small role="status">
          {position.stale ? 'Signal lost. Showing your last position. ' : gpsNote + '. '}
          Your position is visible to dispatch and the customer until you switch it off or finish.
        </small>
      ) : (
        <>
          <button
            className="outlineBtn"
            disabled={pending || arrived}
            onClick={() => act(o, playing ? 'pause' : 'play', { speed: 5 })}
          >
            {playing ? <Pause size={16} /> : <Play size={16} />}
            {arrived
              ? 'Arrived at the ' + goal
              : playing
                ? 'Pause simulated ride'
                : 'Ride to the ' + goal + ' (simulated)'}
          </button>
          <small>
            {o.held
              ? 'The simulated rider is waiting here. It moves again when your directions start.'
              : 'A virtual rider follows the route. Your real location is not used.'}
          </small>
        </>
      )}
    </div>
  )
}

function Problem({ order: o, act, pending }) {
  const [reason, choose] = useState('')
  return (
    <details>
      <summary>Can’t complete this delivery?</summary>
      <div className="stack problem">
        {o.state === 'accepted' && (
          <button className="outlineBtn" disabled={pending} onClick={() => act(o, 'release')}>
            Give this order to another rider
          </button>
        )}
        <select aria-label="Reason" value={reason} onChange={(e) => choose(e.target.value)}>
          <option value="">Choose what went wrong</option>
          {Object.entries(reasons).map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </select>
        <button
          className="outlineBtn danger"
          disabled={pending || !reason}
          onClick={() => {
            if (window.confirm('End ' + code(o.id) + ' as not delivered? This cannot be undone.'))
              act(o, 'fail', { reason })
          }}
        >
          Report failed delivery
        </button>
      </div>
    </details>
  )
}

function Job({ order: o, r, handsFree, ...app }) {
  const { data, act, pending, run, setError } = app
  const shop = data.shops[o.restaurant]
  const { session, applySession } = useSessionSocket(o.session)
  const [ear, setEar] = useState(false)
  const [live, setLive] = useState(!!o.gps)
  const position = useLocation(o, data.skew)
  const riding = o.state === 'enroute'
  const ready = riding && guided({ voice: session?.status })
  const { limits } = data
  const gpsNote = useGps(o, live && moving(o), (message) => {
    setLive(false)
    setError(message)
  })
  useWakeLock(moving(o))

  // Inside the radius, prepared audio starts by itself. The rider already tapped this page,
  // so browsers allow the sound. If one refuses, earbud mode asks for a tap on Repeat.
  const voice = session?.status
  useEffect(() => {
    if (!o.last_mile || !session?.id) return
    if (voice === 'READY_FOR_RIDER')
      run(() => startNavigation(session.id)).then((next) => next && applySession(next))
    if (voice === 'READY_FOR_RIDER' || voice === 'NAVIGATING') {
      setEar(true)
      window.scrollTo(0, 0)
    }
  }, [o.last_mile, voice, session?.id, run, applySession])

  function deliver() {
    const far = position.remaining > limits.radius
    if (
      !far ||
      window.confirm('You are ' + distance(position.remaining) + ' from the drop-off. Mark as delivered anyway?')
    )
      act(o, 'deliver')
  }

  if (ear && ready)
    return (
      <>
        <button className="link" onClick={() => setEar(false)}>
          <ArrowLeft size={17} /> Back to delivery
        </button>
        <RiderEarbudMode
          mode={app.mode}
          run={run}
          session={session}
          applySession={applySession}
          goTo={() => setEar(false)}
          handsFree={handsFree}
        />
      </>
    )

  const goingToShop = o.state === 'accepted'
  return (
    <section className="panel offer">
      <div className="between blockPart">
        <h2>{code(o.id)}</h2>
        <Status order={o} data={data} />
      </div>
      <RouteMap data={data} order={o} position={position} />
      <div className="blockPart stack">
        <div className="between">
          <b>
            {distance(position.remaining)} to {goingToShop ? shop.name : 'drop-off'}
          </b>
          <small>
            {o.gps
              ? position.stale
                ? 'Last GPS fix'
                : 'GPS, straight line'
              : moving(o)
                ? 'By road, simulated'
                : o.source === 'OSRM'
                  ? 'Road route'
                  : 'Direct estimate'}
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
          <>
            <button
              className="primary"
              disabled={pending}
              onClick={() => act(o, 'accept', { rider: r.id })}
            >
              Accept delivery
            </button>
            {o.state === 'assigned' && (
              <button className="outlineBtn" disabled={pending} onClick={() => act(o, 'release')}>
                Decline
              </button>
            )}
          </>
        )}
        {moving(o) && (
          <Ride {...{ order: o, position, act, pending, live, setLive, gpsNote }} />
        )}
        {goingToShop && (
          <>
            {(ready || asking(o)) && (
              <div className="lastMile" role="status">
                <Headphones size={20} />
                <p>
                  {ready
                    ? 'Your directions are ready. Hear them before you arrive.'
                    : 'Calling ' + o.customer + ' for directions…'}
                </p>
              </div>
            )}
            {ready && (
              <button
                className="outlineBtn"
                onClick={() => {
                  setEar(true)
                  window.scrollTo(0, 0)
                }}
              >
                <Headphones size={17} /> Hear cues now
              </button>
            )}
            <button className="primary" disabled={pending} onClick={() => act(o, 'pickup')}>
              Confirm pickup
            </button>
          </>
        )}
        {riding && (
          <>
            <div className={'lastMile' + (o.last_mile ? ' active' : '')} role="status">
              <Headphones size={20} />
              <p>
                {ready
                  ? 'Your directions are ready.'
                  : !o.last_mile
                    ? 'Voice guidance starts by itself ' + limits.radius + ' m from the customer.'
                    : asking(o)
                      ? 'Asking ' + o.customer + ' for directions. Stop somewhere safe.'
                      : 'Preparing your directions…'}
              </p>
            </div>
            {ready ? (
              <button
                className="primary"
                onClick={() => {
                  setEar(true)
                  window.scrollTo(0, 0)
                }}
              >
                <Headphones size={17} /> Open voice guidance
              </button>
            ) : (
              !o.last_mile && (
                <button className="outlineBtn" disabled={pending} onClick={() => act(o, 'activate')}>
                  Start voice guidance now
                </button>
              )
            )}
            <button className="dark" disabled={pending} onClick={deliver}>
              Mark delivered
            </button>
          </>
        )}
        {moving(o) && <Problem {...{ order: o, act, pending }} />}
      </div>
    </section>
  )
}

/** Ask for the microphone before the ride, so nothing needs a tap at the 200 m mark. */
function HandsFree({ mode, on, set, setError }) {
  const available = mode && !mode.mock && mode.configured
  async function toggle() {
    if (on) return set(false)
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      stream.getTracks().forEach((track) => track.stop())
      set(true)
    } catch {
      setError('Microphone unavailable. Allow it in the browser and use HTTPS or localhost.')
    }
    return undefined
  }
  return (
    <div className="panel blockPart between handsFree">
      <div>
        <h3>
          <Mic size={17} /> Voice commands
        </h3>
        <small>
          {available
            ? 'Say “next”, “repeat” or “help” while riding. Short sounds are sent to Sarvam.'
            : 'Needs Sarvam mode. Use the large buttons instead.'}
        </small>
      </div>
      <button className={'switch ' + (on && available ? 'on' : '')} disabled={!available} onClick={toggle}>
        <b />
        {on && available ? 'On' : 'Off'}
      </button>
    </div>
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
  const recent = data.orders.find((o) => o.rider === r.id && finished(o))
  const [handsFree, setHandsFree] = useState(false)
  function update(fields) {
    post('riders/' + r.id, { online: !!r.online, language: r.language, ...fields })
  }
  return (
    <main className="page phone stack riderPage">
      <div className="between">
        <h1>{current ? 'Current delivery' : 'New orders'}</h1>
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
          {code(recent.id)} · {stages[recent.state]}
          {recent.state === 'delivered' &&
            ' · ' + (recent.rating ? recent.rating + '/5 stars' : 'Awaiting rating')}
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
        </section>
      ) : (
        <>
          <HandsFree mode={app.mode} on={handsFree} set={setHandsFree} setError={app.setError} />
          {offers.map((o) => (
            <Job key={o.id} order={o} r={r} handsFree={handsFree} {...app} />
          ))}
        </>
      )}
    </main>
  )
}
