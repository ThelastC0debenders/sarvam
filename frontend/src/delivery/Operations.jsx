import { useMemo, useRef, useState, useEffect } from 'react'
import {
  ArrowUpRight,
  ChevronRight,
  CircleHelp,
  Headphones,
  MapPin,
  Motorbike,
  Package,
  Pause,
  Play,
  Plus,
  Radio,
  RotateCcw,
  Route,
  Search,
  Store,
  X,
  Users,
  ChartNoAxesColumn,
  CircleCheck,
  TriangleAlert,
  ShoppingBag,
} from 'lucide-react'
import { LANGUAGES } from '../utils/languages'
import RouteMap from './Map'
import Guidance from './Guidance'
import Performance from './Performance'
import {
  busy,
  clock,
  code,
  demo,
  distance,
  driver,
  finished,
  guided,
  issues,
  late,
  locate,
  moving,
  reasons,
  stages,
  Status,
  time,
  Timeline,
  useLocation,
  useTick,
} from './shared'

function Guide() {
  const modal = useRef(null)
  return (
    <>
      <button className="outlineBtn" onClick={() => modal.current.showModal()}>
        <CircleHelp size={17} />
        Demo guide
      </button>
      <dialog
        ref={modal}
        aria-labelledby="demoTitle"
        onClick={(e) => {
          if (e.target === modal.current) modal.current.close()
        }}
      >
        <div className="stack">
          <div className="between">
            <h2 id="demoTitle">Try one delivery</h2>
            <button aria-label="Close guide" onClick={() => modal.current.close()}>
              <X size={19} />
            </button>
          </div>
          <p>
            Open the customer and rider views in separate tabs. Use fictional details and keep the rider
            stationary.
          </p>
          {[
            [
              ShoppingBag,
              'Order a meal',
              'Add a masala dosa, keep the default pin and Tamil, and tick “Save my directions”.',
              '/customer',
            ],
            [
              Motorbike,
              'Accept and pick up',
              'Accept as Meera S, who hears English. Ride to the restaurant and confirm pickup.',
              '/rider?id=r2',
            ],
            [
              Headphones,
              'Let the last 200 m start itself',
              'Start the ride. At 200 m the customer’s phone asks for directions. Record or use the sample, then confirm.',
            ],
            [
              Route,
              'Deliver, then order again',
              'Rider hears each step and says “next”. Mark delivered. A second order to the same address reuses the directions without asking.',
            ],
          ].map(([Icon, title, body, href]) => (
            <div key={title} className="stop">
              <Icon />
              <div>
                {href ? (
                  <a className="link" target="_blank" rel="noreferrer" href={href}>
                    {title}
                    <ArrowUpRight size={16} />
                  </a>
                ) : (
                  <b>{title}</b>
                )}
                <p>{body}</p>
              </div>
            </div>
          ))}
          <small>
            Demo orders use simulated dispatch. No charge or phone call. Live Sarvam requests can use API
            credits.
          </small>
        </div>
      </dialog>
    </>
  )
}

function Clock() {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 15000)
    return () => clearInterval(timer)
  }, [])
  return (
    <div className="location row">
      <MapPin size={14} />
      Chennai, IN <span />{' '}
      {now.toLocaleTimeString('en-IN', {
        hour: '2-digit',
        minute: '2-digit',
        timeZone: 'Asia/Kolkata',
      })}{' '}
      IST
    </div>
  )
}

function Simulator({ order: o, position: p, act, pending }) {
  const playing = Boolean(o.started && p.remaining > 0)
  const [speed, setSpeed] = useState(o.speed)
  return (
    <div className="sim">
      <div className="between">
        <h3>
          <Radio size={17} />
          {o.gps ? 'Live GPS' : 'Simulated rider'}
        </h3>
        <small>
          {p.stale ? 'Stale GPS' : p.remaining === 0 ? 'Arrived' : distance(p.remaining) + (o.gps ? ' left' : ' left by road')} ·{' '}
          {Math.ceil(p.remaining / 480)} min est.
        </small>
      </div>
      <div className="row controls">
        <button
          disabled={pending}
          className="launch"
          aria-label={playing ? 'Pause' : p.remaining === 0 ? 'Replay' : 'Play'}
          title={playing ? 'Pause' : p.remaining === 0 ? 'Replay' : 'Play'}
          onClick={async () => {
            if (p.remaining === 0 && o.id && !(await act(o, 'reset'))) return
            act(o, playing ? 'pause' : 'play', { speed })
          }}
        >
          {playing ? <Pause size={17} fill="currentColor" /> : <Play size={17} fill="currentColor" />}
        </button>
        <progress
          aria-label="Distance covered"
          value={Math.max(0, o.length - p.remaining)}
          max={o.length}
        />
        <select
          aria-label="Simulation speed"
          value={playing ? o.speed : speed}
          onChange={(e) => {
            const value = Number(e.target.value)
            setSpeed(value)
            if (playing) act(o, 'play', { speed: value })
          }}
        >
          {[1, 5, 10].map((n) => (
            <option key={n} value={n}>
              {n}×
            </option>
          ))}
        </select>
        {(o.state === 'accepted' ? [0] : [500, 200, 0]).map((n) => (
          <button
            className="outlineBtn"
            disabled={pending || n > o.length}
            key={n}
            onClick={() => act(o, 'jump', { remaining: n })}
          >
            {n ? n + ' m' : 'Arrive'}
          </button>
        ))}
        <button
          title="Reset simulation"
          disabled={pending}
          className="reset"
          onClick={() => act(o, 'reset')}
        >
          <RotateCcw size={17} />
        </button>
      </div>
      {o.gps && <small>Direct GPS distance. Simulation controls stop sharing.</small>}
      {o.held && <small>The simulated rider is waiting for voice directions. Press play to move on.</small>}
    </div>
  )
}

/** For the times a delivery cannot go to plan. The server decides what each state allows. */
function Intervene({ order: o, act, pending }) {
  const [reason, choose] = useState('')
  const collected = o.state === 'enroute'
  function confirm(question, action, fields) {
    if (window.confirm(question)) act(o, action, fields)
  }
  return (
    <details className="intervene">
      <summary>Change or stop this order</summary>
      <div className="row">
        {['assigned', 'accepted'].includes(o.state) && (
          <button className="outlineBtn" disabled={pending} onClick={() => act(o, 'release')}>
            Unassign rider
          </button>
        )}
        {!collected && (
          <button
            className="outlineBtn danger"
            disabled={pending}
            onClick={() => confirm('Cancel ' + code(o.id) + '?', 'cancel')}
          >
            Cancel order
          </button>
        )}
        {collected && (
          <>
            <select aria-label="Failure reason" value={reason} onChange={(e) => choose(e.target.value)}>
              <option value="">Choose a reason</option>
              {Object.entries(reasons).map(([id, label]) => (
                <option key={id} value={id}>
                  {label}
                </option>
              ))}
            </select>
            <button
              className="outlineBtn danger"
              disabled={pending || !reason}
              onClick={() => confirm('End ' + code(o.id) + ' as not delivered?', 'fail', { reason })}
            >
              Mark failed
            </button>
          </>
        )}
      </div>
    </details>
  )
}

function OrderInfo({ order: o, data, act, pending }) {
  const r = driver(data, o)
  const available = data.riders.filter((d) => d.online && !busy(data, d))
  const [choice, choose] = useState('')
  const selected = available.find((d) => d.id === choice) || available[0]
  const shop = data.shops[o.restaurant]
  return (
    <div className="blockPart stack orderInfo">
      <div className="between">
        <h2>{code(o.id)}</h2>
        <Status order={o} data={data} />
      </div>
      {issues(o, data).length > 0 && (
        <ul className="issues">
          {issues(o, data).map((issue) => (
            <li key={issue}>
              <TriangleAlert size={15} /> {issue}
            </li>
          ))}
        </ul>
      )}
      <div className="stop">
        <Store />
        <div>
          <small>Pickup</small>
          <h4>
            {shop.name} · {shop.area}
          </h4>
        </div>
      </div>
      <div className="stop">
        <MapPin />
        <div>
          <small>Drop-off · {o.customer}</small>
          <h4>{o.address}</h4>
        </div>
      </div>
      <div className="between">
        <h3>
          <Motorbike size={18} /> Rider
        </h3>
        {r && (
          <a className="link" href={'/rider?id=' + r.id}>
            {r.name} · {LANGUAGES[r.language]}
            <ArrowUpRight size={15} />
          </a>
        )}
      </div>
      {!r &&
        !finished(o) &&
        (selected ? (
          <div className="row">
            <select
              aria-label="Assign partner"
              value={selected.id}
              onChange={(e) => choose(e.target.value)}
            >
              {available.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name} · {LANGUAGES[d.language]}
                </option>
              ))}
            </select>
            <button
              className="primary"
              disabled={pending}
              onClick={() => act(o, 'assign', { rider: selected.id })}
            >
              Assign
            </button>
          </div>
        ) : (
          <a className="link" href="/rider">
            Bring a rider online <ArrowUpRight size={15} />
          </a>
        ))}
      <div className="between infoFooter">
        <details>
          <summary>Order details · ₹{o.total}</summary>
          {Object.entries(o.items).map(([k, v]) => (
            <p key={k}>
              {v} × {k}
            </p>
          ))}
          <small>Includes ₹{data.fee} delivery</small>
          {o.releases > 0 && <p>Returned to the queue {o.releases}×</p>}
          {o.rating && <b>Rated {o.rating}/5</b>}
        </details>
        <a className="link" href={'/customer?order=' + o.id}>
          Customer view <ArrowUpRight size={15} />
        </a>
      </div>
      <Timeline order={o} />
      {!finished(o) && <Intervene {...{ order: o, act, pending }} />}
    </div>
  )
}

function Workspace({ order, data, act, pending, focus }) {
  const [preview, setPreview] = useState(() => ({
    ...data.preview,
    state: 'enroute',
    offset: data.preview.length * 0.46,
    speed: 5,
  }))
  const o = order || preview
  const position = useLocation(o, data.skew)
  function simulate(route, action, fields) {
    const now = Date.now() / 1000 + data.skew
    const remaining = locate(route, now).remaining
    const offset =
      action === 'reset'
        ? 0
        : action === 'jump'
          ? route.length - fields.remaining
          : remaining === 0 && action === 'play'
            ? 0
            : route.length - remaining
    setPreview({
      ...route,
      offset,
      started: action === 'play' ? now : null,
      speed: fields?.speed || route.speed,
    })
  }
  const riding = moving(o)
  const now = Math.floor(clock(data))
  const fleet = useMemo(
    () =>
      data.orders
        .filter((x) => moving(x) && x.id !== o.id)
        .map((x) => ({
          id: x.id,
          point: locate(x, now).point,
          label: code(x.id) + ' · ' + driver(data, x)?.name,
        })),
    [data, o.id, now],
  )
  return (
    <div className="dashboard">
      <section className="panel mapPanel">
        <RouteMap data={data} order={o} position={position} overview fleet={fleet} onSelect={focus} />
        {riding ? (
          <Simulator
            key={(o.id || 'sample') + o.state}
            order={o}
            position={position}
            act={order ? act : simulate}
            pending={pending}
          />
        ) : (
          <div className="between blockPart">
            <h3>
              <Route size={18} />
              {finished(o) ? stages[o.state] : 'Route to customer'}
            </h3>
            <small>
              {distance(o.length)} · {o.source}
            </small>
          </div>
        )}
      </section>
      <aside className="panel sidePanel">
        {!order || order.session ? (
          <Guidance key={order?.session || 'sample'} id={order?.session} orderId={order?.id} />
        ) : (
          <>
            <OrderInfo {...{ order, data, act, pending }} />
            <div className="pendingVoice row">
              <Headphones size={21} />
              <p>{finished(order) ? 'Closed before a rider accepted.' : 'Voice directions open when a rider accepts.'}</p>
            </div>
          </>
        )}
      </aside>
      {order?.session && (
        <section className="panel strip">
          <OrderInfo {...{ order, data, act, pending }} />
        </section>
      )}
    </div>
  )
}

function RiderList({ data }) {
  return (
    <div className="people">
      {data.riders.map((r) => {
        const onOrder = busy(data, r)
        return (
          <a href={'/rider?id=' + r.id} className="person row" key={r.id}>
            <i className={'avatar ' + r.id}>
              {r.name
                .split(' ')
                .map((s) => s[0])
                .join('')}
            </i>
            <div>
              <h4>{r.name}</h4>
              <small>
                {LANGUAGES[r.language]} · {onOrder ? 'On order' : r.online ? 'Available' : 'Offline'}
              </small>
            </div>
            <ChevronRight size={15} />
          </a>
        )
      })}
    </div>
  )
}

export default function Operations(app) {
  const { data, post, pending } = app
  const { orders, shops, riders } = data
  const [selected, select] = useState(null)
  const [filter, change] = useState('Active')
  const [term, search] = useState('')
  const [tab, show] = useState('orders')
  const shown = useRef(null)
  useTick(1000)
  const active = orders.filter((o) => !finished(o))
  const attention = active.filter((o) => issues(o, data).length)
  const now = clock(data)
  const groups = {
    Active: active,
    Attention: attention,
    Delayed: active.filter((o) => late(o, now)),
    Delivered: orders.filter((o) => o.state === 'delivered'),
    'Not delivered': orders.filter((o) => ['failed', 'cancelled'].includes(o.state)),
    All: orders,
  }
  const available = riders.filter((r) => r.online && !busy(data, r))
  const readyCount = active.filter(guided).length
  const filtered = groups[filter]
  const listed = filtered.filter((o) =>
    [code(o.id), o.customer, o.address, shops[o.restaurant].name, driver(data, o)?.name]
      .join(' ')
      .toLowerCase()
      .includes(term.toLowerCase()),
  )
  // Keep a chosen order open even when it changes group, such as at the moment of delivery.
  const o =
    orders.find((x) => x.id === selected) ||
    filtered.find((x) => x.help) ||
    filtered[0] ||
    (filter === 'Active' && orders.find((x) => x.id === shown.current)) ||
    undefined
  useEffect(() => {
    shown.current = o?.id
  })
  function focus(id) {
    select(id)
    show('orders')
    window.scrollTo({ top: 0, behavior: 'instant' })
  }
  async function add() {
    const restaurant = Object.keys(shops)[orders.length % Object.keys(shops).length]
    const result = await post('orders', {
      ...demo,
      pin: data.pin,
      restaurant,
      items: { [Object.keys(shops[restaurant].menu)[0]]: 1 },
    })
    if (result) {
      focus(result.id)
      change('Active')
      search('')
    }
  }
  return (
    <main className="wrap page operations">
      <div className="between title">
        <div>
          <h1>Delivery operations</h1>
          <Clock />
        </div>
        <div className="row">
          <Guide />
          <button className="primary" disabled={pending} onClick={add}>
            <Plus size={19} />
            New demo order
          </button>
        </div>
      </div>
      <div className="kpis">
        {[
          ['Active deliveries', active.length, 'Active', Motorbike],
          ['Completed', groups.Delivered.length, 'Delivered', CircleCheck],
          ['Need assistance', attention.length, 'Attention', TriangleAlert],
        ].map(([label, count, group, Icon]) => (
          <button
            key={label}
            className={'panel kpi' + (group === 'Attention' && count ? ' urgent' : '')}
            onClick={() => {
              change(group)
              search('')
              show('orders')
              select(groups[group][0]?.id ?? null)
            }}
          >
            <Icon size={20} />
            <span>{label}</span>
            <b>{count}</b>
          </button>
        ))}
      </div>
      <Workspace key={o?.id || 'preview'} order={o} focus={focus} {...app} />
      <section className="panel dispatchTable">
        <div className="between tableTop">
          <div className="row tableTabs">
            <button aria-pressed={tab === 'orders'} onClick={() => show('orders')}>
              <Package size={17} />
              Orders <b>{orders.length}</b>
            </button>
            <button aria-pressed={tab === 'riders'} onClick={() => show('riders')}>
              <Users size={17} />
              Riders <b>{riders.length}</b>
            </button>
            <button aria-pressed={tab === 'performance'} onClick={() => show('performance')}>
              <ChartNoAxesColumn size={17} />
              Performance
            </button>
          </div>
          <div className="row summaryCounts">
            <span>
              {available.length} {available.length === 1 ? 'rider' : 'riders'} available
            </span>
            <span>
              {readyCount} voice {readyCount === 1 ? 'route' : 'routes'} ready
            </span>
          </div>
        </div>
        {tab === 'riders' ? (
          <RiderList data={data} />
        ) : tab === 'performance' ? (
          <Performance data={data} />
        ) : (
          <>
            <div className="between filters">
              <div className="segments">
                {Object.entries(groups).map(([k, list]) => (
                  <button
                    onClick={() => {
                      change(k)
                      select(null)
                    }}
                    key={k}
                    aria-pressed={k === filter}
                  >
                    {k} {k !== 'All' && list.length > 0 && <b>{list.length}</b>}
                  </button>
                ))}
              </div>
              <label className="search">
                <Search size={17} />
                <input
                  type="search"
                  aria-label="Search orders"
                  placeholder="Search orders, names or areas"
                  value={term}
                  onChange={(e) => search(e.target.value)}
                />
              </label>
            </div>
            {listed.length > 0 ? (
              <div className="listOrders">
                {listed.map((x) => (
                  <button
                    key={x.id}
                    className={'job ' + (o === x ? 'chosen' : '')}
                    onClick={() => focus(x.id)}
                  >
                    <img alt="" src={'/food/' + x.restaurant + '.jpg'} />
                    <span>
                      <b>{shops[x.restaurant].name}</b>
                      <small>
                        {code(x.id)} · {time(x.events[0][1])}
                      </small>
                    </span>
                    <span>
                      <small>Customer</small>
                      {x.customer}
                    </span>
                    <span>
                      <small>Rider</small>
                      {driver(data, x)?.name || 'Unassigned'}
                    </span>
                    <b>₹{x.total}</b>
                    <Status order={x} data={data} />
                    <ChevronRight size={16} />
                  </button>
                ))}
              </div>
            ) : (
              <div className="emptyQueue row">
                <i>
                  <Package size={19} />
                </i>
                <div>
                  <h4>
                    {term
                      ? 'No matching orders'
                      : filter === 'Active'
                        ? 'No active orders'
                        : filter === 'Attention'
                          ? 'Nothing needs attention'
                          : 'No orders here yet'}
                  </h4>
                  <p>
                    {term
                      ? 'Try a different name, area or order number.'
                      : 'Create a demo order or place one from the customer menu.'}
                  </p>
                </div>
                <a href="/customer" className="link">
                  Browse restaurants <ArrowUpRight size={16} />
                </a>
              </div>
            )}
          </>
        )}
      </section>
    </main>
  )
}
