import { Headphones, LayoutDashboard, ShoppingBag, Motorbike, AudioLines } from 'lucide-react'

const views = [
  ['operations', 'Operations', LayoutDashboard],
  ['customer', 'Customer', ShoppingBag],
  ['rider', 'Rider', Motorbike],
  ['studio', 'Voice studio', Headphones],
]

export default function Header({ path, connection, mode }) {
  // Customers and riders each get their own app, without links to dispatch or the voice tools.
  const app = { customer: 'Order', rider: 'Rider' }[path]
  return (
    <header className="topbar">
      <div className="wrap between">
        <a className="brand" href={'/' + path}>
          <img src="/galiguide.svg" alt="" width="34" />
          GaliGuide {app && <small>{app}</small>}
        </a>
        {!app && <nav aria-label="Workspace">
          {views.map(([id, label, Icon]) => (
            <a key={id} href={'/' + id} aria-current={path === id ? 'page' : undefined}>
              <Icon size={17} />
              {label}
            </a>
          ))}
        </nav>}
        <div className="system">
          {connection && (
            <span role="status">
              <b className={'dot ' + connection} />
              {connection}
            </span>
          )}
          {!app && <a href="/studio" title="Open voice studio">
            <AudioLines size={17} />
            {mode?.mock
              ? 'Mock voice'
              : mode?.configured
                ? 'Sarvam API'
                : mode
                  ? 'Voice offline'
                  : 'Connecting'}
          </a>}
        </div>
      </div>
    </header>
  )
}
