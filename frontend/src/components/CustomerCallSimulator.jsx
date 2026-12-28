import { useEffect, useState } from 'react'

import { callCustomer, confirmRoute, simulateCall } from '../api/client.js'
import QuickLandmarks from './QuickLandmarks.jsx'
import VoiceNoteRequest from './VoiceNoteRequest.jsx'
import VoiceRecorder from './VoiceRecorder.jsx'
import { measureSnr } from '../utils/audioQuality.js'
import { isDraft, isPipelineRunning, LANGUAGES } from '../utils/languages.js'

const CALL_OUTCOMES = {
  no_answer: 'no answer',
  busy: 'busy or declined',
  failed: 'could not connect',
  unknown: 'outcome unknown',
}

const listAttempts = (attempts) =>
  attempts.map(({ status }, index) => `Call ${index + 1}: ${CALL_OUTCOMES[status]}`).join(' · ')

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

export default function CustomerCallSimulator({ mode, session, scenarios, run, applySession, goTo }) {
  const [customerLanguage, setCustomerLanguage] = useState(session?.customer_language)
  const [riderLanguage, setRiderLanguage] = useState(session?.rider_language)
  const [transcript, setTranscript] = useState(() =>
    mode?.mock && session?.status === 'CREATED' && session?.order_id === scenarios[0]?.session.order_id
      ? scenarios[0].transcript : '',
  )
  const [audio, setAudio] = useState(null)
  // undefined while measuring, null when the browser cannot decode the file.
  const [snrDb, setSnrDb] = useState(undefined)
  const [recording, setRecording] = useState(false)
  const [preview, setPreview] = useState(null)
  const [busy, setBusy] = useState(false)
  const [seconds, setSeconds] = useState(0)

  useEffect(() => {
    if (!audio) return
    const url = URL.createObjectURL(audio)
    setPreview(url)
    let ignore = false
    setSnrDb(undefined)
    measureSnr(audio).then((value) => {
      if (!ignore) setSnrDb(value)
    })
    return () => {
      ignore = true
      URL.revokeObjectURL(url)
    }
  }, [audio])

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
        <p className="mt-2 text-sm text-neutral-600">Create a delivery first, then add directions.</p>
        <button type="button" className="btn-primary mt-5" onClick={() => goTo('dispatch')}>
          Go to dispatch
        </button>
      </section>
    )
  }

  const { CALLING: calling, STT: stt, LANDMARK_EXTRACTION: extraction } = session.trace
  const completed = ['COMPLETED', 'CLOSED'].includes(session.status)
  const draft = isDraft(session.status)
  const review = session.status === 'AWAITING_CONFIRMATION'
  const locked = inCall || completed || (session.status === 'NAVIGATING' && !session.help_requested)
  const disabled = locked || recording
  const canCall = !disabled && (audio ? snrDb !== undefined : transcript.trim())
  const question = session.follow_up_question
  const missedCalls = session.status === 'AWAITING_VOICE_NOTE'
  const replyTo = draft || (missedCalls && question) ? session.revision : null
  const canDial = mode?.calls && (session.status === 'CREATED' || draft || missedCalls)
  const noisyAudio = audio && snrDb != null && snrDb < mode?.min_snr_db
  const attempts = calling?.output?.attempts ?? []
  const retrySeconds = calling?.output?.retry_in_seconds

  async function confirm() {
    setBusy(true)
    const updated = await run(() => confirmRoute(session.id, session.revision))
    if (updated) {
      applySession(updated)
      goTo('rider')
    }
    setBusy(false)
  }

  async function dial() {
    setBusy(true)
    const updated = await run(() => callCustomer(session.id))
    if (updated) applySession(updated)
    setBusy(false)
  }

  async function submitDirections(directions) {
    setBusy(true)
    const updated = await run(() =>
      simulateCall(session.id, { customerLanguage, riderLanguage, ...directions }),
    )
    if (updated) {
      applySession(updated)
      setTranscript('')
      setAudio(null)
    }
    setBusy(false)
  }

  const callStatus = inCall
    ? retrySeconds != null
      ? `No answer. Calling again in ${retrySeconds}s`
      : `Processing · ${seconds}s`
    : missedCalls ? 'Customer not reached' : mode?.mock ? 'Simulated call' : 'Route review'

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <section className="card space-y-5">
        <h2 className="font-semibold">What the customer says</h2>
        <div className="grid grid-cols-2 gap-3">
          <LanguageSelect
            label="Customer speaks"
            value={customerLanguage}
            onChange={setCustomerLanguage}
            disabled={disabled}
          />
          <LanguageSelect
            label="Rider speaks"
            value={riderLanguage}
            onChange={setRiderLanguage}
            disabled={disabled}
          />
        </div>

        {mode?.mock ? (
          <p className="text-sm text-neutral-600">Demo recordings use a sample transcript. Enable Sarvam in backend/.env to process your voice.</p>
        ) : (
          <p className="text-sm text-neutral-600">Use a recording under 30 seconds. Submitting sends it to Sarvam. No phone call is placed.</p>
        )}
        {canDial && (
          <button type="button" className="btn-secondary w-full" disabled={disabled} onClick={dial}>
            {question ? 'Call customer with this question' : missedCalls ? 'Call again' : 'Call customer'}
            {mode.mock && ' (simulated)'}
          </button>
        )}
        {session.light === 'night' && !completed && (
          <p className="rounded-lg bg-neutral-100 px-3 py-2 text-sm">
            It is after dark. Ask for something lit, such as an ATM board, street light or neon sign.
          </p>
        )}
        {session.voice_note && !inCall && (
          <VoiceNoteRequest
            request={session.voice_note}
            language={session.customer_language}
            reason={
              missedCalls
                ? listAttempts(attempts)
                : 'The last recordings were too noisy. Ask for a voice note from a quieter place, or use quick landmarks.'
            }
          />
        )}
        {session.voice_note && !missedCalls && !inCall && (
          <QuickLandmarks
            disabled={disabled}
            onUse={(directions) => submitDirections({ transcript: directions })}
          />
        )}
        {!audio && <VoiceRecorder disabled={locked} onBusy={setRecording} onRecorded={setAudio} />}
        {(!replyTo || mode?.mock) && <div>
          <p className="text-sm text-neutral-700">Presets</p>
          <div className="mt-2 flex flex-wrap gap-2">
            {scenarios.map((scenario) => (
              <button
                key={scenario.id}
                type="button"
                className="btn-secondary font-normal"
                disabled={disabled}
                onClick={() => {
                  setTranscript(scenario.transcript)
                  setCustomerLanguage(scenario.session.customer_language)
                  setRiderLanguage(scenario.session.rider_language)
                  setAudio(null)
                }}
              >
                {scenario.title}
              </button>
            ))}
          </div>
        </div>}

        <label className="field-label">
          {question ? 'Customer’s answer' : replyTo ? 'Add a clarification or correction' : 'Directions'}
          <textarea
            className="field"
            rows={3}
            maxLength={4000}
            value={transcript}
            disabled={disabled || Boolean(audio)}
            onChange={(event) => setTranscript(event.target.value)}
            placeholder="Bhaiya, laal gate se left lena, phir mandir ke saamne..."
          />
        </label>

        {audio ? (
          <div className="flex items-center justify-between gap-3 rounded-lg border border-neutral-300 px-3 py-2 text-sm">
            <span className="truncate">{audio.name}</span>
            <button type="button" className="underline" disabled={disabled} onClick={() => setAudio(null)}>
              Remove
            </button>
          </div>
        ) : (
          <label className="field-label">
            Or upload a recording
            <input
              type="file"
              accept=".wav,.mp3,.mp4,.m4a,.webm,.ogg,.opus"
              disabled={disabled}
              onChange={(event) => setAudio(event.target.files[0] ?? null)}
              className="mt-1 block w-full text-sm text-neutral-600 file:mr-3 file:rounded-lg file:border-0 file:bg-neutral-100 file:px-4 file:py-2 file:text-sm file:text-black"
            />
          </label>
        )}
        {audio && preview && <audio controls src={preview} className="w-full" />}
        {noisyAudio && (
          <p role="status" className="rounded-lg border border-black px-3 py-2 text-sm">
            This recording has a lot of background noise. Record it again somewhere quieter if you
            can. If you send it, GaliGuide will ask only for the part it missed.
          </p>
        )}
        <button
          type="button"
          className="btn-primary w-full py-3"
          disabled={!canCall}
          onClick={() => submitDirections({ transcript, audio, snrDb, replyTo })}
        >
          {inCall ? 'Processing…' : completed ? 'Delivered' : replyTo ? 'Submit update' : 'Process directions'}
        </button>
      </section>

      <section className="mx-auto flex min-h-[560px] w-full max-w-sm flex-col rounded-[2rem] border border-neutral-300 bg-white p-5">
        <div className="border-b border-neutral-200 pb-4 text-center">
          <p className="text-lg font-semibold">{session.customer_name}</p>

          <p className={`mt-1 text-sm ${inCall ? 'font-semibold' : 'text-neutral-600'}`}>{callStatus}</p>
        </div>

        <div className="flex-1 space-y-3 overflow-y-auto py-4" aria-live="polite">
          {!calling && (
            <p className="px-4 pt-10 text-center text-sm text-neutral-600">
              Describe the starting point, the turn and the entrance.
            </p>
          )}
          {calling?.output?.agent_prompt && (
            <Bubble from="agent" lang={session.customer_language}>
              {calling.output.agent_prompt}
            </Bubble>
          )}
          {(inCall ? stt?.output?.transcript : session.transcript) && (
            <Bubble from="customer">{inCall ? stt.output.transcript : session.transcript}</Bubble>
          )}
          {calling?.output?.agent_closing && session.cues.length > 0 && !inCall && (
            <Bubble from="agent" lang={session.customer_language}>
              {calling.output.agent_closing}
            </Bubble>
          )}
          {review && !inCall && (
            <>
              <Bubble from="agent" lang={session.customer_language}>{extraction.output.readback}</Bubble>
              <ol className="list-decimal space-y-2 pl-5 text-sm">
                {extraction.output.landmarks.map((step, i) => <li key={i}>{step.cue}</li>)}
              </ol>
            </>
          )}
          {question && !inCall && (
            <Bubble from="agent" lang={session.customer_language}>{question}</Bubble>
          )}
          {review && session.noisy_recordings > 0 && !inCall && (
            <p className="text-center text-sm font-semibold">
              The recording was noisy. Read every step back to the customer.
            </p>
          )}
          {review && extraction.output.is_ambiguous && !inCall && (
            <p className="text-center text-sm font-semibold">
              These directions are uncertain. Check every step with the customer.
            </p>
          )}
          {session.fallback_needed && !question && !inCall && (
            <p className="text-center text-sm font-semibold">{session.fallback_reason}</p>
          )}
        </div>

        {session.status === 'READY_FOR_RIDER' && !inCall && (
          <button type="button" className="btn-secondary mb-3" onClick={() => goTo('rider')}>
            Open rider earbud
          </button>
        )}
        {review && (
          <button type="button" className="btn-primary" disabled={disabled || !!audio || !!transcript.trim()} onClick={confirm}>
            Confirm route and prepare audio
          </button>
        )}
      </section>
    </div>
  )
}
