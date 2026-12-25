import { useEffect, useState } from 'react'

import { simulateCall } from '../api/client.js'
import { isPipelineRunning, LANGUAGES } from '../utils/languages.js'

const MOCK_AUDIO_NOTE =
  'Mock mode: any .wav or .mp3 returns a sample transcript in the customer’s language.'

function Bubble({ from, lang, children }) {
  const isAgent = from === 'agent'
  return (
    <div className={`flex animate-rise ${isAgent ? 'justify-start' : 'justify-end'}`}>
      <div
        className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed ${
          isAgent
            ? 'rounded-bl-sm bg-neutral-100 text-black'
            : 'rounded-br-sm bg-black text-white'
        }`}
      >
        <p className="mb-0.5 text-xs font-semibold opacity-70">{isAgent ? 'GaliGuide' : 'Customer'}</p>
        <p lang={lang}>{children}</p>
      </div>
    </div>
  )
}

function LanguageSelect({ label, value, onChange, disabled }) {
  return (
    <label className="field-label">
      {label}
      <select className="field" value={value} onChange={(e) => onChange(e.target.value)} disabled={disabled}>
        {Object.entries(LANGUAGES).map(([code, name]) => (
          <option key={code} value={code}>
            {name}
          </option>
        ))}
      </select>
    </label>
  )
}

export default function CustomerCallSimulator({ session, scenarios, run, applySession, goTo }) {
  const [customerLanguage, setCustomerLanguage] = useState(session?.customer_language)
  const [riderLanguage, setRiderLanguage] = useState(session?.rider_language)
  const [transcript, setTranscript] = useState('')
  const [audio, setAudio] = useState(null)
  const [busy, setBusy] = useState(false)
  const [seconds, setSeconds] = useState(0)

  const inCall = busy || isPipelineRunning(session?.status)

  useEffect(() => {
    if (!inCall) return undefined
    setSeconds(0)
    const timer = setInterval(() => setSeconds((value) => value + 1), 1000)
    return () => clearInterval(timer)
  }, [inCall])

  if (!session) {
    return (
      <section className="card mx-auto max-w-md text-center">
        <h2 className="font-semibold">No delivery selected</h2>
        <p className="mt-2 text-sm text-neutral-600">Create a delivery first, then call its customer.</p>
        <button type="button" className="btn-primary mt-5" onClick={() => goTo('dispatch')}>
          Go to dispatch
        </button>
      </section>
    )
  }

  const { CALLING: calling, STT: stt, LANDMARK_EXTRACTION: extraction } = session.trace
  const completed = session.status === 'COMPLETED'
  const canCall = !inCall && !completed && (audio || transcript.trim())

  async function placeCall() {
    setBusy(true)
    const updated = await run(() =>
      simulateCall(session.id, { transcript, audio, customerLanguage, riderLanguage }),
    )
    if (updated) applySession(updated)
    setBusy(false)
  }

  let callStatus = 'Not called yet'
  if (inCall) callStatus = `In call, 0:${String(seconds).padStart(2, '0')}`
  else if (calling?.status === 'done') callStatus = 'Call ended'

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <section className="card space-y-5">
        <h2 className="font-semibold">What the customer says</h2>
        <div className="grid grid-cols-2 gap-3">
          <LanguageSelect
            label="Customer speaks"
            value={customerLanguage}
            onChange={setCustomerLanguage}
            disabled={inCall}
          />
          <LanguageSelect
            label="Rider speaks"
            value={riderLanguage}
            onChange={setRiderLanguage}
            disabled={inCall}
          />
        </div>

        <div>
          <p className="text-sm text-neutral-700">Presets</p>
          <div className="mt-2 flex flex-wrap gap-2">
            {scenarios.map((scenario) => (
              <button
                key={scenario.id}
                type="button"
                className="btn-secondary font-normal"
                disabled={inCall}
                onClick={() => {
                  setTranscript(scenario.transcript)
                  setCustomerLanguage(scenario.session.customer_language)
                  setAudio(null)
                }}
              >
                {scenario.title}
              </button>
            ))}
          </div>
        </div>

        <label className="field-label">
          Directions
          <textarea
            className="field"
            rows={6}
            maxLength={4000}
            value={transcript}
            disabled={inCall || Boolean(audio)}
            onChange={(event) => setTranscript(event.target.value)}
            placeholder="Bhaiya, laal gate se left lena, phir mandir ke saamne..."
          />
        </label>

        {audio ? (
          <div className="flex items-center justify-between gap-3 rounded-lg border border-neutral-300 px-3 py-2 text-sm">
            <span className="truncate">{audio.name}</span>
            <button type="button" className="underline" disabled={inCall} onClick={() => setAudio(null)}>
              Remove
            </button>
          </div>
        ) : (
          <label className="field-label">
            Or upload a recording
            <input
              type="file"
              accept=".wav,.mp3"
              disabled={inCall}
              onChange={(event) => setAudio(event.target.files[0] ?? null)}
              className="mt-1 block w-full text-sm text-neutral-600 file:mr-3 file:rounded-lg file:border-0 file:bg-neutral-100 file:px-4 file:py-2 file:text-sm file:text-black"
            />
          </label>
        )}
        <p className="text-sm text-neutral-600">{MOCK_AUDIO_NOTE}</p>
      </section>

      <section className="mx-auto flex min-h-[560px] w-full max-w-sm flex-col rounded-[2rem] border border-neutral-300 bg-white p-5">
        <div className="border-b border-neutral-200 pb-4 text-center">
          <p className="text-lg font-semibold">{session.customer_name}</p>
          <p className="text-sm text-neutral-600">{session.customer_phone}</p>
          <p className={`mt-1 text-sm ${inCall ? 'font-semibold' : 'text-neutral-600'}`}>{callStatus}</p>
        </div>

        <div className="flex-1 space-y-3 overflow-y-auto py-4" aria-live="polite">
          {!calling && (
            <p className="px-4 pt-10 text-center text-sm text-neutral-600">
              Pick a preset, type directions or upload a recording, then place the call.
            </p>
          )}
          {calling?.output?.agent_prompt && (
            <Bubble from="agent" lang={session.customer_language}>
              {calling.output.agent_prompt}
            </Bubble>
          )}
          {stt?.output?.transcript && <Bubble from="customer">{stt.output.transcript}</Bubble>}
          {extraction?.status === 'done' && (
            <Bubble from="agent" lang={session.customer_language}>
              {calling.output.agent_closing}
            </Bubble>
          )}
          {session.fallback_needed && !inCall && (
            <p className="text-center text-sm font-semibold">{session.fallback_reason}</p>
          )}
        </div>

        {session.status === 'READY_FOR_RIDER' && !inCall && (
          <button type="button" className="btn-secondary mb-3" onClick={() => goTo('rider')}>
            Open rider earbud
          </button>
        )}
        <button type="button" className="btn-primary py-3 text-base" disabled={!canCall} onClick={placeCall}>
          {inCall ? 'Call in progress' : completed ? 'Delivered' : calling ? 'Call again' : 'Place call'}
        </button>
      </section>
    </div>
  )
}
