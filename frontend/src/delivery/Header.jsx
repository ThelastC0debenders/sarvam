import { Headphones, LayoutDashboard, ShoppingBag, Motorbike, AudioLines } from 'lucide-react'

const views = [
  ['operations', 'Operations', LayoutDashboard],
  ['customer', 'Customer', ShoppingBag],
  ['rider', 'Rider', Motorbike],
  ['studio', 'Voice studio', Headphones],
]

export default function Header({ path, connection, mode }) {
  return (
    <header className="topbar">
      <div className="wrap between">
        <a className="brand" href="/operations">
          <img src="/galiguide.svg" alt="" width="34" />
          GaliGuide
        </a>
        <nav aria-label="Workspace">
          {views.map(([id, label, Icon]) => (
            <a key={id} href={'/' + id} aria-current={path === id ? 'page' : undefined}>
              <Icon size={17} />
              {label}
            </a>
          ))}
        </nav>
        <div className="system">
          {connection && (
            <span role="status">
              <b className={'dot ' + connection} />
              {connection}
            </span>
          )}
          <a href="/studio" title="Open voice studio">
            <AudioLines size={17} />
            {mode?.mock
              ? 'Mock voice'
              : mode?.configured
                ? 'Sarvam API'
                : mode
                  ? 'Voice offline'
                  : 'Connecting'}
          </a>
        </div>
      </div>
    </header>
  )
}
