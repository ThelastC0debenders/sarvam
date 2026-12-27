import { X } from 'lucide-react'
import { useDispatch } from './shared'
import Operations from './Operations'
import Customer from './Customer'
import Rider from './Rider'
import '@fontsource-variable/manrope'
import './delivery.css'

import Header from './Header'

export default function Shell() {
  const app = useDispatch()
  const path = location.pathname.split('/')[1] || 'operations'
  const View = path === 'customer' ? Customer : path === 'rider' ? Rider : Operations
  return (
    <div className="gg">
      <Header path={path} connection={app.connection} mode={app.mode} />
      {app.error && (
        <div role="alert" className="notice between">
          {app.error}
          <button onClick={() => app.setError('')}>
            <X size={18} />
          </button>
        </div>
      )}
      {app.data ? (
        <View {...app} />
      ) : (
        <div className="wrap page">
          {app.connection === 'Offline'
            ? 'Start the backend on port 8000. Reconnecting…'
            : 'Loading deliveries…'}
        </div>
      )}
    </div>
  )
}
