import { StrictMode, lazy, Suspense } from 'react'
import { createRoot } from 'react-dom/client'

import './index.css'
import Shell from './delivery/Shell'

const App = lazy(() => import('./App.jsx'))

createRoot(document.getElementById('root')).render(
  <StrictMode>
    {location.pathname.startsWith('/studio') ? (
      <Suspense fallback="Loading studio…">
        <App />
      </Suspense>
    ) : (
      <Shell />
    )}
  </StrictMode>,
)
