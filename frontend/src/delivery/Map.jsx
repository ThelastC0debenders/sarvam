import { useEffect, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { createPortal } from 'react-dom'
import { moving } from './shared'
import { Motorbike, House, Store, LocateFixed, Maximize, Minimize, Route } from 'lucide-react'

function marker(map, point, Icon, color, title, portals, label) {
  const html = document.createElement('span')
  portals.push(
    createPortal(<Icon size={color === 'bike' ? 22 : 17} strokeWidth={2.5} />, html, color + title),
  )
  const icon = L.divIcon({
    html,
    className: 'gg-marker ' + color,
    iconSize: color === 'bike' ? [44, 44] : [36, 36],
  })
  const item = L.marker(point, { icon, title }).addTo(map)
  return item.bindTooltip(
    title,
    label ? { permanent: true, direction: 'top', offset: [0, -24], className: 'placeName' } : {},
  )
}

export default function RouteMap({ data, order, position, pin, onPin, overview, fleet, onSelect }) {
  const [expanded, expand] = useState(false)
  useEffect(() => {
    if (!expanded) return
    function close(e) {
      if (e.key === 'Escape') expand(false)
    }
    document.addEventListener('keydown', close)
    return () => document.removeEventListener('keydown', close)
  }, [expanded])
  const box = useRef(null)
  const [icons, setIcons] = useState([])
  const map = useRef(null)
  const bike = useRef(null)
  const drop = useRef(null)
  const fit = useRef(null)
  const others = useRef(new Map())
  const [offline, setOffline] = useState(false)
  const [reload, setReload] = useState(0)
  const gps = !!order?.gps
  const near = position && position.remaining <= 500 && !position.stale
  const closeUp = useRef(false)
  const riding = moving(order)
  const toShop = order?.state === 'accepted'
  const leg = riding ? order.state : 'idle'
  useEffect(() => {
    const m = L.map(box.current, {
      zoomControl: false,
      zoomSnap: 0.25,
      zoomAnimation: false,
      scrollWheelZoom: false,
      attributionControl: true,
    })
    map.current = m
    const portals = []
    const labels = overview && m.getSize().x > 490
    L.control.zoom({ position: 'bottomright' }).addTo(m)
    m.attributionControl.setPrefix(false)
    let loaded = false
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      maxZoom: 19,
    })
      .on('tileload', () => {
        loaded = true
        setOffline(false)
      })
      .on('load', () => setOffline(!loaded))
      .addTo(m)
    if (onPin) m.on('click', (e) => onPin([e.latlng.lat, e.latlng.lng]))
    const target = order?.pin || pin || data.pin
    const goal = toShop ? data.shops[order.restaurant].point : target
    const points = order
      ? [...order.path, ...(toShop && order.drop ? order.drop.path : []), target]
      : pin
        ? [pin]
        : Object.values(data.shops)
            .map((s) => s.point)
            .concat([target])
    if (!pin) {
      if (order) {
        if (toShop && order.drop)
          L.polyline(order.drop.path, { color: '#5d7570', weight: 4, dashArray: '3 8' }).addTo(m)
        L.polyline(order.path, { color: 'white', weight: 10 }).addTo(m)
        L.polyline(order.path, {
          color: '#00845f',
          opacity: 0.94,
          weight: 6,
          dashArray: order.source === 'Direct estimate' ? '6 9' : null,
        }).addTo(m)
        const shop = data.shops[order.restaurant]
        marker(m, shop.point, Store, 'shop', shop.name, portals, labels)
        if (riding) {
          if (!toShop)
            L.circle(target, {
              radius: data.limits.radius,
              color: '#178369',
              weight: 1,
              dashArray: '5 5',
              fillOpacity: 0.06,
            }).addTo(m)
          bike.current = marker(m, position.point, Motorbike, 'bike', 'Rider', portals).setZIndexOffset(
            900,
          )
        }
      } else Object.values(data.shops).forEach((s) => marker(m, s.point, Store, 'shop', s.name, portals))
    }
    drop.current = marker(
      m,
      target,
      House,
      'home',
      overview && !order.id ? 'Kaveri Apartments' : 'Drop-off',
      portals,
      labels,
    )
    setIcons(portals)
    fit.current = (focus = false) => {
      if (focus && riding && closeUp.current) {
        m.fitBounds([bike.current.getLatLng(), goal], {
          padding: [52, 52],
          maxZoom: 17,
          animate: false,
        })
        return
      }
      const bounds = riding
        ? [...points, bike.current.getLatLng()]
        : [...points, drop.current.getLatLng()]
      const wide = overview && m.getSize().x > 490
      m.fitBounds(bounds, {
        paddingTopLeft: wide ? [100, 92] : [40, 54],
        paddingBottomRight: wide ? [100, 60] : [40, 40],
        maxZoom: 16,
        animate: false,
      })
    }
    fit.current()
    const observer = new ResizeObserver(() => {
      m.invalidateSize()
      fit.current(true)
    })
    observer.observe(box.current)
    return () => {
      observer.disconnect()
      m.remove()
      map.current = null
      bike.current = null
      drop.current = null
      others.current.clear()
    }
    // Preserve manual pan/zoom while the rider moves or a refreshed snapshot arrives.
  }, [order?.id, leg, reload])
  useEffect(() => {
    // Other riders on the road. Selecting one opens its order.
    const m = map.current
    const seen = new Set()
    for (const { id, point, label } of fleet || []) {
      seen.add(id)
      const existing = others.current.get(id)
      if (existing) {
        existing.setLatLng(point)
        continue
      }
      const icon = L.divIcon({ className: 'gg-marker other', iconSize: [18, 18] })
      const item = L.marker(point, { icon, title: label, alt: label }).addTo(m)
      others.current.set(
        id,
        item.bindTooltip(label).on('click', () => onSelect?.(id)),
      )
    }
    for (const [id, item] of others.current)
      if (!seen.has(id)) {
        item.remove()
        others.current.delete(id)
      }
  }, [fleet, onSelect, order?.id, leg, reload])
  useEffect(() => {
    if (position) bike.current?.setLatLng(position.point)
  }, [position])
  useEffect(() => {
    if (pin) {
      drop.current?.setLatLng(pin)
      const m = map.current
      if (m && !m.getBounds().contains(pin)) m.panTo(pin, { animate: false })
    }
  }, [pin])
  useEffect(() => {
    if (!riding) return
    closeUp.current = near
    fit.current(true)
  }, [near, leg, order?.id, gps, reload])
  return (
    <div className={'mapbox' + (expanded ? ' expanded' : '')}>
      {overview && (
        <>
          <div className="mapLabel">
            <Route size={16} />
            {order.id
              ? 'GG-' +
                String(order.id).padStart(4, '0') +
                ' · ' +
                (gps ? 'GPS' : order.source === 'OSRM' ? 'Road route' : 'Direct estimate')
              : 'Sample route'}
          </div>
          <button
            type="button"
            className="expandMap"
            title={expanded ? 'Close map' : 'Expand map'}
            onClick={() => expand(!expanded)}
          >
            {expanded ? <Minimize size={18} /> : <Maximize size={18} />}
          </button>
        </>
      )}
      {icons}
      <div ref={box} className="routeMap" aria-label={pin ? 'Choose destination' : 'Delivery map'} />
      <button type="button" className="centerMap" title="Fit map" onClick={() => fit.current()}>
        <LocateFixed size={19} />
      </button>
      {offline && (
        <button type="button" className="mapError" onClick={() => setReload((n) => n + 1)}>
          Map tiles offline · Retry
        </button>
      )}
    </div>
  )
}
