import { finished } from './shared'

const seconds = (from, to) => (Date.parse(to) - Date.parse(from)) / 1000
const average = (list) => (list.length ? list.reduce((a, b) => a + b, 0) / list.length : null)
const share = (part, whole) => (whole ? Math.round((100 * part) / whole) + '%' : '–')
const length = (s) => (s == null ? '–' : s < 90 ? Math.round(s) + ' s' : (s / 60).toFixed(1) + ' min')

function deliveryTime(order) {
  const at = Object.fromEntries(order.events)
  return seconds(at.placed, at.delivered)
}

/** Worked out from the orders in this sandbox, so every figure can be traced to one of them. */
export default function Performance({ data }) {
  const closed = data.orders.filter(finished)
  const delivered = closed.filter((o) => o.state === 'delivered')
  const failed = closed.filter((o) => o.state === 'failed')
  const attempted = delivered.length + failed.length
  const onTime = delivered.filter((o) => Date.parse(o.events.at(-1)[1]) / 1000 <= o.due)
  const reused = data.orders.filter((o) => o.cache_hit && o.cues_ready_at)
  const prepared = data.orders.filter((o) => !o.cache_hit && o.directions_started_at && o.cues_ready_at)
  const played = data.orders.filter((o) => o.guided_at)
  const lost = played.filter((o) => o.clarify_count > 0)
  const tiles = [
    ['Delivered', share(delivered.length, attempted), delivered.length + ' of ' + attempted + ' attempted'],
    ['On time', share(onTime.length, delivered.length), onTime.length + ' of ' + delivered.length + ' delivered'],
    ['Average delivery', length(average(delivered.map(deliveryTime))), 'Order placed to delivered'],
    ['Cancelled', closed.length - attempted, 'Before pickup'],
    ['Voice-guided', played.length, 'Deliveries where directions played'],
    ['Saved directions used', reused.length, 'Customer was not asked again'],
    [
      'Time to prepare directions',
      length(average(prepared.map((o) => seconds(o.directions_started_at, o.cues_ready_at)))),
      'First words to audio ready, new directions only',
    ],
    ['Rider asked for help', share(lost.length, played.length), lost.length + ' of ' + played.length + ' voice-guided'],
  ]
  return (
    <div className="performance">
      <dl>
        {tiles.map(([label, value, note]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>
              {value}
              <small>{note}</small>
            </dd>
          </div>
        ))}
      </dl>
      <table>
        <thead>
          <tr>
            {['Rider', 'Delivered', 'Failed', 'Average delivery', 'Rating'].map((h) => (
              <th key={h}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.riders.map((r) => {
            const own = delivered.filter((o) => o.rider === r.id)
            const rating = average(own.filter((o) => o.rating).map((o) => o.rating))
            return (
              <tr key={r.id}>
                <td>{r.name}</td>
                <td>{own.length}</td>
                <td>{failed.filter((o) => o.rider === r.id).length}</td>
                <td>{length(average(own.map(deliveryTime)))}</td>
                <td>{rating == null ? '–' : rating.toFixed(1)}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
      <small>Demo orders only. Simulated rides are faster than real ones, so these times are not evidence of savings.</small>
    </div>
  )
}
