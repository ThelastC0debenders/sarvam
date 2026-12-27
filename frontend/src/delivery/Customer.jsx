import { useState } from 'react'
import { WaveArt } from './Guidance'
import {
  ArrowLeft,
  ArrowRight,
  AudioLines,
  CheckCircle,
  MapPin,
  Minus,
  Plus,
  ShoppingBag,
  Star,
} from 'lucide-react'
import VoiceRecorder from '../components/VoiceRecorder'
import { useSessionSocket } from '../hooks/useSessionSocket'
import { confirmRoute, simulateCall } from '../api/client'
import { measureSnr } from '../utils/audioQuality'
import { isDraft, isPipelineRunning, LANGUAGES, STATUS_LABELS } from '../utils/languages'
import RouteMap from './Map'
import { code, demo, distance, driver, Language, stages, Timeline, useLocation } from './shared'

function Directions({ order, run, mode }) {
  const { session: s, applySession } = useSessionSocket(order.session)
  const [text, write] = useState('')
  const [file, setFile] = useState(null)
  const [working, setWorking] = useState(false)
  const [recording, setRecording] = useState(false)
  if (!s) return <p>Connecting to voice session…</p>
  const draft = isDraft(s.status)
  const review = s.status === 'AWAITING_CONFIRMATION'
  const ready = s.cues.length === 3 && !s.help_requested
  const waiting = working || isPipelineRunning(s.status)
  const sample =
    s.customer_language === 'ta-IN'
      ? 'Red gate pakkathula left edunga. Temple thaandi nera ponga. Medical shop ethirla street light keezha nillunga.'
      : 'Turn left at the red gate. Go straight past the temple. Stop opposite the medical shop under the street light.'
  async function send(confirm) {
    setWorking(true)
    const res = await run(async () =>
      confirm
        ? confirmRoute(s.id, s.revision)
        : simulateCall(s.id, {
            transcript: text,
            audio: file,
            snrDb: file ? await measureSnr(file) : null,
            replyTo: draft ? s.revision : null,
          }),
    )
    if (res) {
      applySession(res)
      write('')
      setFile(null)
    }
    setWorking(false)
  }
  return (
    <section className="panel blockPart stack">
      <div className="between">
        <h2>
          <AudioLines size={21} /> Gate directions
        </h2>
        <small>
          {LANGUAGES[s.customer_language]} → {LANGUAGES[s.rider_language]}
        </small>
      </div>
      {ready ? (
        <div className="success">
          <CheckCircle size={19} />
          {s.cache_hit ? 'Saved route ready' : 'Three cues ready'} for {s.rider_name}
        </div>
      ) : waiting ? (
        <p aria-live="polite">{STATUS_LABELS[s.status]}…</p>
      ) : (
        <>
          <p>
            {s.follow_up_question ||
              s.fallback_reason ||
              (s.customer_language === 'ta-IN'
                ? 'வழியில் தெரியும் மூன்று அடையாளங்கள், திரும்ப வேண்டிய இடம், வாசல் பற்றி சொல்லுங்கள்.'
                : 'Describe three landmarks in order, including the turn and the entrance.')}
          </p>
          {review && (
            <>
              <strong>{s.trace.LANDMARK_EXTRACTION?.output?.readback || s.transcript}</strong>
              <button
                className="primary"
                disabled={recording || !!file || !!text.trim()}
                onClick={() => send(true)}
              >
                Confirm route & prepare audio
              </button>
            </>
          )}
          <small>
            {mode?.mock
              ? 'Mock voice uses sample transcription.'
              : 'Sending directions shares your input with Sarvam.'}{' '}
            No phone call is placed.
          </small>
          {file ? (
            <button className="outlineBtn" onClick={() => setFile(null)}>
              Remove recording
            </button>
          ) : (
            <VoiceRecorder onBusy={setRecording} onRecorded={setFile} />
          )}
          {!file && (
            <>
              <textarea
                disabled={recording}
                placeholder={draft ? 'Add a correction' : 'Or type your directions'}
                value={text}
                onChange={(e) => write(e.target.value)}
              />
              {!draft && ['ta-IN', 'en-IN'].includes(s.customer_language) && (
                <button className="link" disabled={recording} onClick={() => write(sample)}>
                  Use sample directions
                </button>
              )}
            </>
          )}
          <button
            className="dark"
            disabled={recording || (!file && !text.trim())}
            onClick={() => send(false)}
          >
            {draft ? 'Submit update' : 'Send directions'}
          </button>
        </>
      )}
      {s.transcript && (
        <details>
          <summary>What we heard</summary>
          <p>{s.transcript}</p>
        </details>
      )}
    </section>
  )
}

function Tracking({ order: o, back, ...app }) {
  const { data, pending, act } = app
  const r = driver(data, o)
  const p = useLocation(o, data.skew)
  const done = o.state === 'delivered'
  return (
    <main className="phone page stack tracking">
      <div className="between">
        <button className="link" onClick={back}>
          <ArrowLeft size={16} /> Restaurants
        </button>
        <b>{code(o.id)}</b>
      </div>
      <div className="trackGrid">
        <section className="panel">
          <div className="blockPart">
            <h1>{stages[o.state]}</h1>
            <p>
              {data.shops[o.restaurant].name} · ₹{o.total} · Demo order
            </p>
          </div>
          {!done && <RouteMap data={data} order={o} position={p} />}
          <div className="blockPart stack">
            <h4>
              <MapPin size={17} />
              {o.address}
            </h4>
            <p>
              {r ? r.name + ' · ' + LANGUAGES[r.language] : 'Looking for a rider'}
              {o.state === 'enroute'
                ? ' · ' +
                  distance(p.remaining) +
                  ' left · ' +
                  (o.gps
                    ? p.stale
                      ? 'Last GPS fix'
                      : 'GPS'
                    : o.source === 'OSRM'
                      ? 'Simulated'
                      : 'Direct estimate')
                : ''}
            </p>
            {!o.session && <p>You can share gate directions when a rider accepts.</p>}
          </div>
        </section>
        <div className="stack">
          {o.session && !done && <Directions key={o.session} order={o} {...app} />}
          {done && (
            <section className="panel blockPart stack">
              <h2>{o.rating ? 'Thanks for your feedback' : 'How was your delivery?'}</h2>
              <div className="row">
                {[1, 2, 3, 4, 5].map((n) => (
                  <button
                    key={n}
                    disabled={pending || !!o.rating}
                    aria-label={n + ' stars'}
                    onClick={() => act(o, 'rate', { rating: n })}
                  >
                    <Star size={30} color="#e58f10" fill={n <= o.rating ? '#fbb132' : 'none'} />
                  </button>
                ))}
              </div>
            </section>
          )}
          <section className="panel blockPart stack">
            <h3>Order timeline</h3>
            <Timeline order={o} />
          </section>
          <button className="dark" onClick={back}>
            {done ? 'Order again' : 'Browse restaurants'}
          </button>
        </div>
      </div>
    </main>
  )
}

export default function Customer(app) {
  const { data, post, pending } = app
  const [historyIds, setHistory] = useState(() => JSON.parse(sessionStorage.getItem('ggOrders') || '[]'))
  const [orderId, track] = useState(() =>
    Number(new URLSearchParams(location.search).get('order') || sessionStorage.getItem('ggTracking')),
  )
  const [showHistory, toggleHistory] = useState(false)
  const [key, pick] = useState(null)
  const [cart, setCart] = useState({})
  const [checkout, setCheckout] = useState(false)
  const [info, setInfo] = useState({ ...demo, reuse: false })
  const [pin, setPin] = useState(data.pin)
  const shop = data.shops[key]
  const count = Object.values(cart).reduce((a, b) => a + b, 0)
  const total = Object.entries(cart).reduce((sum, [dish, n]) => sum + shop.menu[dish] * n, 0)
  const order = data.orders.find((o) => o.id === orderId)
  const recent = data.orders.filter((o) => historyIds.includes(o.id))
  function update(dish, n) {
    const next = { ...cart, [dish]: n }
    if (!n) delete next[dish]
    setCart(next)
  }
  function open(id) {
    track(id)
    sessionStorage.setItem('ggTracking', String(id || ''))
    window.history.replaceState(null, '', id ? '/customer?order=' + id : '/customer')
    window.scrollTo(0, 0)
  }
  async function place(e) {
    e.preventDefault()
    const result = await post('orders', { ...info, pin, items: cart, restaurant: key })
    if (result) {
      const ids = [result.id, ...historyIds].slice(0, 10)
      setHistory(ids)
      sessionStorage.setItem('ggOrders', JSON.stringify(ids))
      setCart({})
      pick(null)
      setCheckout(false)
      open(result.id)
    }
  }
  if (order) return <Tracking {...app} order={order} back={() => open(null)} />
  if (!shop)
    return (
      <main className="market page stack">
        <div className="marketHead">
          <WaveArt />
          <div className="row">
            <MapPin size={16} />
            Mylapore, Chennai
          </div>
          <h1>Order from your neighbourhood</h1>
          <p>Share gate directions by voice once a rider accepts.</p>
        </div>
        <div className="between">
          <h2>Nearby restaurants</h2>
          {recent.length ? (
            <button className="link" onClick={() => toggleHistory(!showHistory)}>
              {showHistory ? 'Hide orders' : 'My orders (' + recent.length + ')'}
            </button>
          ) : (
            <small>Demo checkout</small>
          )}
        </div>
        {recent
          .filter((o) => showHistory || o.state !== 'delivered')
          .map((o) => (
            <button key={o.id} className="panel blockPart between" onClick={() => open(o.id)}>
              <b>
                {code(o.id)} · {data.shops[o.restaurant].name}
              </b>
              {stages[o.state]} <ArrowRight size={16} />
            </button>
          ))}
        <div className="shops">
          {Object.entries(data.shops).map(([id, s]) => (
            <button
              key={id}
              className="panel shopCard"
              onClick={() => {
                pick(id)
                window.scrollTo(0, 0)
              }}
            >
              <img alt="" src={'/food/' + id + '.jpg'} />
              <div className="blockPart">
                <div className="between">
                  <h3>{s.name}</h3>
                  <span className="badge accepted">
                    <Star size={12} fill="currentColor" />
                    {s.stars}
                  </span>
                </div>
                <div className="between">
                  <p>
                    {s.style} · {s.area}
                  </p>
                  <b>From ₹{Math.min(...Object.values(s.menu))}</b>
                </div>
              </div>
            </button>
          ))}
        </div>
      </main>
    )
  return (
    <main className={'phone page stack ' + (checkout ? 'checkout' : 'menuPage')}>
      <button
        className="link"
        onClick={() => {
          if (checkout) setCheckout(false)
          else {
            pick(null)
            setCart({})
          }
        }}
      >
        <ArrowLeft size={16} />
        {checkout ? 'Edit cart' : 'Restaurants'}
      </button>
      {!checkout ? (
        <section className="panel">
          <img className="hero" src={'/food/' + key + '.jpg'} alt="" />
          <div className="blockPart">
            <h1>{shop.name}</h1>
            <p>
              {shop.style} · {shop.area}
            </p>
          </div>
          {Object.entries(shop.menu).map(([name, price]) => (
            <div className="between blockPart" key={name}>
              <div>
                <h3>{name}</h3>
                <p>₹{price}</p>
              </div>
              <div className="quantity row">
                {cart[name] > 0 && (
                  <>
                    <button aria-label={'Remove ' + name} onClick={() => update(name, cart[name] - 1)}>
                      <Minus size={16} />
                    </button>
                    {cart[name]}
                  </>
                )}
                <button
                  disabled={cart[name] === 10}
                  aria-label={'Add ' + name}
                  onClick={() => update(name, (cart[name] || 0) + 1)}
                >
                  {!cart[name] && 'Add'}
                  <Plus size={16} />
                </button>
              </div>
            </div>
          ))}
        </section>
      ) : (
        <form id="place" onSubmit={place}>
          <div className="panel blockPart stack">
            <h1>Checkout</h1>
            <div className="row receipt">
              <img alt="" src={'/food/' + key + '.jpg'} />
              <div>
                <h3>{shop.name}</h3>
                <small>{shop.area}</small>
              </div>
            </div>
            {Object.entries(cart).map(([dish, n]) => (
              <div key={dish} className="between">
                {n} × {dish}
                <b>₹{n * shop.menu[dish]}</b>
              </div>
            ))}
            <div className="between">
              Delivery fee<b>₹{data.fee}</b>
            </div>
            <label>
              Name
              <input
                required
                maxLength="120"
                value={info.customer}
                onChange={(e) => setInfo({ ...info, customer: e.target.value })}
              />
            </label>
            <label>
              Delivery address
              <input
                required
                maxLength="120"
                value={info.address}
                onChange={(e) => setInfo({ ...info, address: e.target.value })}
              />
            </label>
          </div>
          <div className="panel blockPart stack">
            <h2>Delivery location</h2>
            <div className="between">
              <b>Tap map to set the drop pin</b>
              <button type="button" className="link" onClick={() => setPin([...data.pin])}>
                Reset pin
              </button>
            </div>
            <RouteMap data={data} pin={pin} onPin={setPin} />
            <small>
              {pin.map((x) => x.toFixed(5)).join(', ')} · Custom pins use public OSRM routing. Use
              fictional details.
            </small>
            <label>
              Directions language
              <Language value={info.language} onChange={(language) => setInfo({ ...info, language })} />
            </label>
            <label className="row">
              <input
                type="checkbox"
                checked={info.reuse}
                onChange={(e) => setInfo({ ...info, reuse: e.target.checked })}
              />
              Save and reuse confirmed directions for this address
            </label>
            <button className="primary" disabled={pending}>
              Place demo order · ₹{total + data.fee}
            </button>
            <small>No payment or phone call. Orders are visible across this sandbox.</small>
          </div>
        </form>
      )}
      {!checkout && (
        <button
          className="primary"
          disabled={!count}
          onClick={() => {
            setCheckout(true)
            window.scrollTo(0, 0)
          }}
        >
          <ShoppingBag size={18} />
          Checkout · {count} {count === 1 ? 'item' : 'items'} · ₹{total}
        </button>
      )}
    </main>
  )
}
