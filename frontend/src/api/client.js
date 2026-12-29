// Empty by default: requests go through the Vite proxy to http://localhost:8000.
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''

function describeError(body, status) {
  if (typeof body?.detail === 'string') return body.detail
  if (Array.isArray(body?.detail)) {
    return body.detail.map((item) => `${item.loc.at(-1)}: ${item.msg}`).join('; ')
  }
  return status >= 500
    ? 'The backend is not responding. Is it running on port 8000?'
    : `Request failed (${status})`
}

export async function request(path, options) {
  let response
  try {
    response = await fetch(`${API_BASE_URL}/api${path}`, options)
  } catch {
    throw new Error('Cannot reach the server. Is it running?')
  }
  const body = await response.json().catch(() => null)
  if (!response.ok) {
    const error = new Error(describeError(body, response.status))
    error.status = response.status
    throw error
  }
  return body
}

const post = (path) => request(path, { method: 'POST' })

export const createSession = (data) =>
  request('/sessions', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })

export const listSessions = () => request('/sessions')
export const getSession = (id) => request(`/sessions/${id}`)
export const getMode = () => request('/mode')
export const clipUrl = (path) => path ? API_BASE_URL + path : null
export const confirmRoute = (id, revision) => request(`/sessions/${id}/confirm`, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ revision }),
})
export const listScenarios = () => request('/scenarios')
export const getMetrics = () => request('/metrics')

// Pass either `transcript` (string) or `audio` (File).
export function simulateCall(
  id,
  { transcript, audio, snrDb, customerLanguage, riderLanguage, replyTo },
) {
  const form = new FormData()
  if (audio) form.append('audio', audio)
  else form.append('transcript', transcript)
  if (audio && snrDb != null) form.append('snr_db', snrDb)
  if (replyTo) form.append('reply_to', replyTo)
  if (customerLanguage) form.append('customer_language', customerLanguage)
  if (riderLanguage) form.append('rider_language', riderLanguage)
  return request(`/sessions/${id}/simulate-call`, { method: 'POST', body: form })
}

// Phones the customer. Returns at once; progress arrives through the session socket.
export const callCustomer = (id) => post(`/sessions/${id}/call`)

export const startNavigation = (id) => post(`/sessions/${id}/start`)
export const nextCue = (id) => post(`/sessions/${id}/next`)
export const repeatCue = (id) => post(`/sessions/${id}/repeat`)
export const clarifyCue = (id) => post(`/sessions/${id}/clarify`)
export function doubtCall(id, audio) {
  const form = new FormData()
  form.append('audio', audio, audio.name || 'doubt.webm')
  return request(`/sessions/${id}/doubt-call`, { method: 'POST', body: form })
}
export const resumeNavigation = (id) => post(`/sessions/${id}/resume`)

// Resolves to { command: 'next' | 'repeat' | 'help' | null }.
export function recogniseCommand(id, clip) {
  const form = new FormData()
  form.append('audio', clip, 'command.wav')
  return request(`/sessions/${id}/voice-command`, { method: 'POST', body: form })
}

export const completeSession = (id) => post(`/sessions/${id}/complete`)
