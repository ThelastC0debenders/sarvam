import { useCallback, useEffect, useRef, useState } from 'react'
import { WaveArt } from './Guidance'
import {
  ArrowLeft,
  ArrowRight,
  AudioLines,
  CheckCircle,
  LocateFixed,
  MapPin,
  Minus,
  Plus,
  ShoppingBag,
  Star,
  Volume2,
} from 'lucide-react'
import VoiceRecorder from '../components/VoiceRecorder'
import { useSessionSocket } from '../hooks/useSessionSocket'
import { clipUrl, confirmRoute, simulateCall } from '../api/client'
import { cancelSpeech, speak } from '../utils/speech'
import { measureSnr } from '../utils/audioQuality'
import { isDraft, isPipelineRunning, LANGUAGES } from '../utils/languages'
import RouteMap from './Map'
import {
  asking,
  code,
  demo,
  distance,
  driver,
  finished,
  Language,
  reasons,
  stages,
  Timeline,
  useLocation,
} from './shared'

const SAMPLES = {
  'ta-IN':
    'Anna, bus stop la irundhu straight ah vaanga. Green medical shop thaandi second left edunga. Right side la blue gate irukkum.',
  'en-IN':
    'Turn left at the red gate. Go straight past the temple. Stop opposite the medical shop under the street light.',
}
// The mock extractor only matches keywords, so it cannot check a numbered turn.
const MOCK_TAMIL =
  'Red gate pakkathula left edunga. Temple thaandi nera ponga. Medical shop ethirla street light keezha nillunga.'

/** The incoming question: read aloud once, and again on request. */
function VoiceRequest({ order, session, quiet }) {
  const event = session.events.findLast((e) => e.event_type === 'DIRECTIONS_REQUESTED')
  const { prompt, audio_url: audioUrl } = event?.detail || {}
  const [speaking, setSpeaking] = useState(false)
  const played = useRef(false)
  const play = useCallback(() => {
    speak({
      audioUrl: clipUrl(audioUrl),
      text: prompt,
      englishText: 'Your rider is close. Please say how to reach your door.',
      language: session.customer_language,
      onStart: () => setSpeaking(true),
      onEnd: () => setSpeaking(false),
      onNotice: () => {},
    })
  }, [audioUrl, prompt, session.customer_language])
  useEffect(() => {
    if (!prompt || played.current || quiet) return
    played.current = true
    navigator.vibrate?.([300, 150, 300])
    play()
  }, [prompt, play, quiet])
  useEffect(() => {
    if (quiet) {
      cancelSpeech()
      setSpeaking(false)
    }
  }, [quiet])
  useEffect(
    () => () => {
      cancelSpeech()
      played.current = false
    },
    [],
  )
  return (
    <div className={'voiceRequest' + (speaking ? ' speaking' : '')} role="alert">
      <i>
        <AudioLines size={24} />
      </i>
      <div>
        <h2>{session.rider_name} is almost there</h2>
        <p>
          {session.help_requested
            ? 'Your rider cannot find a landmark. Please describe the way again.'
            : 'Tell GaliGuide how to reach your door. Speak the way you normally would.'}
        </p>
        {prompt && !session.help_requested && (
          <>
            <p lang={session.customer_language}>{prompt}</p>
            <button className="link" type="button" disabled={quiet} onClick={play}>
              <Volume2 size={16} /> Hear it again
            </button>
          </>
        )}
      </div>
      <span className="visuallyHidden">Order {code(order.id)}</span>
    </div>
  )
}

function Directions({ order, run, mode, radius }) {
  const { session: s, applySession } = useSessionSocket(order.session)
  const [text, write] = useState('')
  const [file, setFile] = useState(null)
  const [working, setWorking] = useState(false)
  const [recording, setRecording] = useState(false)
  const [early, setEarly] = useState(false)
  if (!s) return <p>Connecting…</p>
  const draft = isDraft(s.status)
  const review = s.status === 'AWAITING_CONFIRMATION'
  const ready = s.cues.length === 3 && !s.help_requested
  const waiting = working || isPipelineRunning(s.status)
  const sample =
    mode?.mock && s.customer_language === 'ta-IN' ? MOCK_TAMIL : SAMPLES[s.customer_language]
  if (s.status === 'CREATED' && !order.last_mile && !early)
    return (
      <section className="panel blockPart stack">
        <h2>
          <AudioLines size={21} /> Directions to your door
        </h2>
        <p>We’ll ask when your rider is about {radius} m away. You can also tell them now.</p>
        <button className="outlineBtn" onClick={() => setEarly(true)}>
          Give directions now
        </button>
      </section>
    )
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
      {!waiting && !draft && asking({ ...order, voice: s.status, help: s.help_requested }) && (
        <VoiceRequest order={order} session={s} quiet={recording || !!file} />
      )}
      <div className="between">
        <h2>
          <AudioLines size={21} /> Directions to your door
        </h2>
        <small>
          {LANGUAGES[s.customer_language]} → {LANGUAGES[s.rider_language]}
        </small>
      </div>
      {ready ? (
        <div className="success">
          <CheckCircle size={19} />
          {s.cache_hit
            ? 'We used your saved directions. Nothing for you to do.'
            : s.rider_name + ' has your directions.'}
        </div>
      ) : waiting ? (
        <p aria-live="polite">
          {s.status === 'TRANSLATING_CUES'
            ? 'Preparing your directions for ' + s.rider_name + '…'
            : 'Listening to your directions…'}
        </p>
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
              <p>Is this right?</p>
              <strong>{s.trace.LANDMARK_EXTRACTION?.output?.readback || s.transcript}</strong>
              <button
                className="primary"
                disabled={recording || !!file || !!text.trim()}
                onClick={() => send(true)}
              >
                Yes, that’s right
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
              {!draft && sample && (
                <button className="link" disabled={recording} onClick={() => write(sample)}>
                  Use a sample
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
  const over = finished(o)
  const done = o.state === 'delivered'
  const early = ['placed', 'assigned', 'accepted'].includes(o.state)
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
            {!done && over && (
              <p className="warning">
                {o.reason ? reasons[o.reason] : 'You cancelled this order'}. No payment was taken.
              </p>
            )}
          </div>
          {!over && <RouteMap data={data} order={o} position={p} />}
          <div className="blockPart stack">
            <h4>
              <MapPin size={17} />
              {o.address}
            </h4>
            <p>
              {r ? r.name + ' · ' + LANGUAGES[r.language] : over ? '' : 'Looking for a rider'}
              {o.state === 'accepted' ? ' · Going to the restaurant' : ''}
              {o.state === 'enroute'
                ? ' · ' +
                  distance(p.remaining) +
                  ' left, ' +
                  (o.gps
                    ? p.stale
                      ? 'last GPS fix'
                      : 'by GPS'
                    : o.source === 'OSRM'
                      ? 'by road, simulated'
                      : 'direct estimate')
                : ''}
            </p>
          </div>
        </section>
        <div className="stack">
          {o.session && !over && (
            <Directions key={o.session} order={o} radius={data.limits.radius} {...app} />
          )}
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
            {over ? 'Order again' : 'Browse restaurants'}
          </button>
          {early && (
            <button
              className="outlineBtn danger"
              disabled={pending}
              onClick={() => {
                if (window.confirm('Cancel ' + code(o.id) + '?')) act(o, 'cancel')
              }}
            >
              Cancel order
            </button>
          )}
        </div>
      </div>
    </main>
  )
}

export default function Customer(app) {
  const { data, post, pending, setError } = app
  const [historyIds, setHistory] = useState(() => JSON.parse(sessionStorage.getItem('ggOrders') || '[]'))
  const [orderId, track] = useState(() =>
    Number(new URLSearchParams(location.search).get('order') || sessionStorage.getItem('ggTracking')),
  )
  const [showHistory, toggleHistory] = useState(false)
  const [key, pick] = useState(null)
  const [cart, setCart] = useState({})
  const [checkout, setCheckout] = useState(false)
  const [info, setInfo] = useState({ ...demo, reuse: false, phone: "", call_consent: false })
  const [pin, setPin] = useState(data.pin)
  const [locating, setLocating] = useState(false)
  const attempt = useRef(null)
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
  function locateMe() {
    if (!navigator.geolocation || !window.isSecureContext) {
      setError('Location needs HTTPS or localhost. Tap the map to set the pin instead.')
      return
    }
    setLocating(true)
    navigator.geolocation.getCurrentPosition(
      ({ coords: { latitude, longitude } }) => {
        setLocating(false)
        if (latitude < 12.9 || latitude > 13.2 || longitude < 80.1 || longitude > 80.32)
          setError('You are outside the Chennai delivery area. Tap the map to set the pin instead.')
        else setPin([latitude, longitude])
      },
      () => {
        setLocating(false)
        setError('Could not find your location. Tap the map to set the pin instead.')
      },
      { enableHighAccuracy: true, timeout: 12000 },
    )
  }
  async function place(e) {
    e.preventDefault()
    // The same checkout keeps its key, so pressing the button again after a lost reply is safe.
    const details = { ...info, pin, items: cart, restaurant: key }
    const contents = JSON.stringify(details)
    if (attempt.current?.contents !== contents)
      attempt.current = { contents, key: Date.now() + '-' + Math.random().toString(36).slice(2) }
    const result = await post('orders', { ...details, key: attempt.current.key })
    if (result) {
      attempt.current = null
      const ids = [result.id, ...historyIds].slice(0, 10)
      setHistory(ids)
      sessionStorage.setItem('ggOrders', JSON.stringify(ids))
      setCart({})
      pick(null)
      setCheckout(false)
      open(result.id)
    }
  }
  const needsReply = recent.find((o) => o.id !== orderId && asking(o))
  const alert = needsReply && (
    <button className="replyNow" onClick={() => open(needsReply.id)}>
      <AudioLines size={19} /> Your rider needs directions for {code(needsReply.id)}
      <ArrowRight size={17} />
    </button>
  )
  if (order)
    return (
      <>
        {alert}
        <Tracking key={order.id} {...app} order={order} back={() => open(null)} />
      </>
    )
  if (!shop)
    return (
      <main className="market page stack">
        {alert}
        <div className="marketHead">
          <WaveArt />
          <div className="row">
            <MapPin size={16} />
            Mylapore, Chennai
          </div>
          <h1>Order from your neighbourhood</h1>
          <p>Tell your rider the way in your own language.</p>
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
          .filter((o) => showHistory || !finished(o))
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
      {alert}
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
            <button type="button" className="outlineBtn" disabled={locating} onClick={locateMe}>
              <LocateFixed size={16} /> {locating ? 'Finding you…' : 'Use my current location'}
            </button>
            <RouteMap data={data} pin={pin} onPin={setPin} />
            <small>
              Moving the pin sends its position to a public routing service. Use fictional details
              for the name and address.
            </small>
            <label className="row">
              <input type="checkbox" checked={info.call_consent} onChange={(e) => setInfo({ ...info, call_consent: e.target.checked })} />
              I agree to a call for delivery directions
            </label>
            {info.call_consent && (
              <label>
                Phone number with country code
                <input type="tel" required maxLength="32" value={info.phone} onChange={(e) => setInfo({ ...info, phone: e.target.value })} placeholder="+91..." />
              </label>
            )}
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
              Save my directions, so riders need not ask next time
            </label>
            <button className="primary" disabled={pending}>
              Place demo order · ₹{total + data.fee}
            </button>
            <small>
              No payment. Everyone using this demo can see its orders. If you opt in, the number is sent to the calling provider when calling is configured; otherwise use the directions form.
              {app.mode && !app.mode.mock && ' Your name and directions go to Sarvam to make the voice messages.'}
            </small>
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
