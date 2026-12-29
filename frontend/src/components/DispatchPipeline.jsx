import { Mic, Play, ArrowRight, AudioLines, ChevronRight } from 'lucide-react'
import { WaveArt } from '../delivery/Guidance'
import { useState } from 'react'

import { callCustomer, createSession, simulateCall } from '../api/client.js'
import { isDraft, isPipelineRunning, LANGUAGES } from '../utils/languages.js'

const STAGES = [
  { id: 'CALLING', label: 'Call' },
  { id: 'STT', label: 'STT' },
  { id: 'LANDMARK_EXTRACTION', label: 'Landmark extraction' },
  { id: 'TRANSLATION', label: 'Translation' },
  { id: 'TTS', label: 'TTS' },
  { id: 'READY', label: 'Ready' },
]

const STAGE_STYLES = {
  waiting: { circle: 'border-neutral-300 bg-white text-neutral-500', text: 'Waiting' },
  running: { circle: 'border-black bg-neutral-200 text-black animate-pulse', text: 'Running' },
  done: { circle: 'border-black bg-black text-white', text: 'Done' },
  skipped: { circle: 'border-black bg-white text-black', text: 'Skipped' },
  error: { circle: 'border-dashed border-black bg-white text-black', text: 'Failed' },
}

const EMPTY_FORM = {
  order_id: '',
  customer_name: '',
  customer_phone: '',
  call_consent: false,
  customer_language: 'hi-IN',
  rider_name: '',
  rider_language: 'ta-IN',
  raw_address: '',
  building_name: '',
  pin_code: '',
}

const TEXT_FIELDS = [
  { name: 'order_id', label: 'Order ID', placeholder: 'GG-1050' },
  { name: 'customer_name', label: 'Customer name', placeholder: 'Priya Sharma' },
  {
    name: 'customer_phone',
    label: 'Customer phone',
    placeholder: '+91 90000 00000',
    type: 'tel',
    pattern: '\\+?[0-9][0-9 \\-]{7,15}',
    title: '8 to 16 digits, spaces or dashes, with an optional leading +',
  },
  { name: 'rider_name', label: 'Rider name', placeholder: 'Murugan' },
]

const PLACE_FIELDS = [
  { name: 'building_name', label: 'Building and block', placeholder: 'Shanti Apartments, A' },
  {
    name: 'pin_code',
    label: 'PIN code',
    placeholder: '201309',
    inputMode: 'numeric',
    pattern: '[1-9][0-9]{5}',
    title: '6 digits',
  },
]

function Stepper({ trace }) {
  return (
    <ol className="flex overflow-x-auto pb-1">
      {STAGES.map(({ id, label }, index) => {
        const status = trace[id]?.status ?? 'waiting'
        const reached = status !== 'waiting'
        return (
          <li key={id} className="relative flex min-w-[88px] flex-1 flex-col items-center text-center">
            {index > 0 && (
              <span
                className={`absolute right-1/2 top-[18px] h-0.5 w-full transition-colors duration-500 ${
                  reached ? 'bg-black' : 'bg-neutral-200'
                }`}
              />
            )}
            <span className="relative z-[1] rounded-full bg-white">
              <span
                className={`flex h-9 w-9 items-center justify-center rounded-full border-2 text-sm font-bold transition-colors duration-500 ${STAGE_STYLES[status].circle}`}
              >
                {index + 1}
              </span>
            </span>
            <span className="mt-2 text-sm text-black">{label}</span>
            <span className="text-xs text-neutral-600">{STAGE_STYLES[status].text}</span>
          </li>
        )
      })}
    </ol>
  )
}

function JsonPanel({ title, meta, data }) {
  return (
    <details className="group border-t border-neutral-200 first:border-t-0">
      <summary className="flex cursor-pointer items-center justify-between py-3 text-sm hover:underline">
        <span className="font-medium">{title}</span>
        <span className="text-neutral-600">{meta}</span>
      </summary>
      <pre className="mb-3 max-h-80 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-neutral-100 p-3 text-xs leading-relaxed text-neutral-800">
        {JSON.stringify(data, null, 2)}
      </pre>
    </details>
  )
}

function CueResults({ session, goTo }) {
  return (
    <section className="card">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-semibold">Cues in {LANGUAGES[session.rider_language]}</h2>
        <span className={`text-sm ${session.fallback_needed ? 'font-bold' : 'text-neutral-600'}`}>
          Confidence {Math.round(session.confidence * 100)}%
        </span>
      </div>
      {session.fallback_needed && (
        <p className="mt-3 rounded-lg border border-black px-3 py-2 text-sm font-medium">
          {session.fallback_reason}. Call the customer again for better landmarks.
        </p>
      )}
      {session.trace.TRANSLATION?.output?.warnings?.map((warning) => (
        <p key={warning} role="status" className="mt-3 rounded-lg border border-black px-3 py-2 text-sm">
          {warning}
        </p>
      ))}
      <ol className="mt-4 space-y-3">
        {session.cues.map((cue, index) => (
          <li key={cue.id} className="flex gap-3">
            <span className="w-5 shrink-0 font-bold">{cue.position}</span>
            <div>
              <p lang={cue.language}>{cue.text}</p>
              <p className="text-sm text-neutral-600">
                {cue.english_text}
                {session.landmarks[index].is_placeholder && ' (generic cue, no landmark found)'}
              </p>
            </div>
          </li>
        ))}
      </ol>
      <div className="mt-5 flex flex-wrap gap-3">
        <button type="button" className="btn-primary" onClick={() => goTo('rider')}>
          Open rider earbud
        </button>
        {session.status === 'READY_FOR_RIDER' && (
          <button type="button" className="btn-secondary" onClick={() => goTo('call')}>
            Update directions
          </button>
        )}
      </div>
    </section>
  )
}

function HelpAlert({ session, goTo }) {
  const cue = session.cues[session.current_cue_index]
  if (session.help_requested && cue) {
    return (
      <section role="alert" className="rounded-xl border-2 border-black bg-neutral-100 p-5">
        <h2 className="font-semibold">
          {session.rider_name} needs help at cue {cue.position}
        </h2>
        <p className="mt-1 text-sm">
          They could not find “{cue.english_text}” and have paused. Ask {session.customer_name} again.
        </p>
        <button type="button" className="btn-primary mt-4" onClick={() => goTo('call')}>
          Add new directions
        </button>
      </section>
    )
  }
  if (session.status === 'NAVIGATING' && cue?.clarified) {
    return (
      <p role="status" className="rounded-xl border border-black px-5 py-3 text-sm">
        {session.rider_name} asked for help. Cue {cue.position} was replaced after a simulated call.
      </p>
    )
  }
  return null
}

export default function DispatchPipeline({
  mode,
  session,
  scenarios,
  run,
  applySession,
  openSession,
  goTo,
}) {
  const [form, setForm] = useState(EMPTY_FORM)
  const [custom, showCustom] = useState(false)
  const [busy, setBusy] = useState(false)

  const setField = (event) => setForm({ ...form, [event.target.name]: event.target.value })

  async function submitForm(event) {
    event.preventDefault()
    setBusy(true)
    const created = await run(() => createSession(form))
    setBusy(false)
    if (created) {
      openSession(created)
      setForm(EMPTY_FORM)
      if (!created.cache_hit) goTo('call')
    }
  }

  const example = {
    session: {
      ...scenarios[0]?.session,
      order_id: 'GG-2081',
      customer_language: 'en-IN',
      rider_language: 'ta-IN',
      customer_name: 'Priya Raman',
      rider_name: 'Arun Kumar',
      raw_address: '14, Kaveri Apartments, Mylapore, Chennai',
    },
    transcript:
      'Turn left at the red gate. Go straight past the temple. Stop opposite the medical shop under the street light.',
  }

  async function recordExample() {
    setBusy(true)
    const created = await run(() =>
      createSession({
        ...scenarios[0].session,
        customer_language: 'hi-IN',
        rider_language: 'kn-IN',
        raw_address: 'Flat 5, Lake View Apartments, Indiranagar, Bengaluru',
      }),
    )
    if (created) {
      openSession(created)
      if (!created.cache_hit) goTo('call')
    }
    setBusy(false)
  }

  async function runScenario(scenario) {
    setBusy(true)
    await run(async () => {
      const created = await createSession(scenario.session)
      openSession(created)
      if (created.cache_hit) return // The backend is already preparing the cached cues.
      if (scenario.dial) {
        applySession(await callCustomer(created.id))
        goTo('call')
        return
      }
      const result = await simulateCall(created.id, { transcript: scenario.transcript })
      applySession(result)
      if (isDraft(result.status)) goTo('call')
    })
    setBusy(false)
  }

  return (
    <div className="studioGrid grid gap-6 lg:grid-cols-[360px_1fr]">
      <div className="space-y-4">
        <div className="sessionSwitch">
          <button aria-pressed={!custom} onClick={() => showCustom(false)}>
            Scenarios
          </button>
          <button aria-pressed={custom} onClick={() => showCustom(true)}>
            New delivery
          </button>
        </div>
        <section className="card scenarioList" hidden={custom}>
          <h2 className="font-semibold">Try a scenario</h2>
          <p className="mt-1 text-sm text-neutral-600">
            {' '}
            {mode?.mock
              ? 'Sample data and browser speech. No calls are placed.'
              : 'Process sample text using Sarvam. No phone call is placed.'}
          </p>
          <button
            type="button"
            className="btn-primary mt-4 w-full"
            disabled={busy || !scenarios.length}
            onClick={recordExample}
          >
            <Mic size={16} />
            Try Hindi to Kannada
          </button>
          <div className="mt-4 space-y-2">
            {scenarios.map((scenario) => (
              <button
                key={scenario.id}
                type="button"
                disabled={busy}
                onClick={() => runScenario(scenario)}
                className="w-full rounded-lg border border-neutral-300 bg-white px-4 py-3 text-left transition-colors hover:border-black disabled:opacity-40"
              >
                <span className="flex justify-between items-center text-sm font-bold">
                  {scenario.title}
                  <ChevronRight size={15} />
                </span>
                <span className="block text-sm text-neutral-600">{scenario.description}</span>
              </button>
            ))}
          </div>
        </section>

        <form className="card space-y-4" hidden={!custom} onSubmit={submitForm}>
          <h2 className="font-semibold">New delivery</h2>
          {TEXT_FIELDS.map(({ name, label, ...input }) => (
            <label key={name} className="field-label">
              {label}
              <input
                {...input}
                className="field"
                name={name}
                value={form[name]}
                onChange={setField}
                maxLength={120}
                required
              />
            </label>
          ))}
          <div className="grid grid-cols-2 gap-3">
            {['customer', 'rider'].map((person) => (
              <label key={person} className="field-label">
                {person === 'customer' ? 'Customer speaks' : 'Rider speaks'}
                <select
                  className="field"
                  name={`${person}_language`}
                  value={form[`${person}_language`]}
                  onChange={setField}
                >
                  {Object.entries(LANGUAGES).map(([code, name]) => (
                    <option key={code} value={code}>
                      {name}
                    </option>
                  ))}
                </select>
              </label>
            ))}
          </div>
          <label className="field-label">
            Address
            <textarea
              className="field"
              name="raw_address"
              rows={2}
              value={form.raw_address}
              onChange={setField}
              maxLength={500}
              placeholder="Flat 302, Shanti Apartments, Sector 62, Noida"
              required
            />
          </label>
          <div className="grid grid-cols-2 gap-3">
            {PLACE_FIELDS.map(({ name, label, ...input }) => (
              <label key={name} className="field-label">
                {label}
                <input
                  {...input}
                  className="field"
                  name={name}
                  value={form[name]}
                  onChange={setField}
                  maxLength={120}
                />
              </label>
            ))}
          </div>
          <p className="text-xs text-neutral-600">
            Optional. Add both to reuse confirmed cues for every flat in the building.
          </p>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={form.call_consent} onChange={(e) => setForm({ ...form, call_consent: e.target.checked })} />
            Customer has agreed to a call for directions
          </label>
          <button type="submit" className="btn-primary w-full" disabled={busy}>
            Create session
          </button>
        </form>
      </div>

      <div className="min-w-0 space-y-6">
        {!session && (
          <section className="studioExample">
            <WaveArt />
            <div className="flex items-center gap-2">
              <AudioLines size={20} />
              Sample delivery
            </div>
            <h2>
              English <ArrowRight size={22} /> Tamil
            </h2>
            <p>“{example.transcript}”</p>
            <button disabled={busy || !scenarios.length} onClick={() => runScenario(example)}>
              <Play size={15} fill="currentColor" />
              Run example
            </button>
            <small>
              {mode?.mock ? 'Mock voice · Browser speech' : 'Uses Sarvam credits · No phone call'}
            </small>
          </section>
        )}
        {session && <HelpAlert session={session} goTo={goTo} />}
        <section className="card">
          <div className="mb-6">
            <h2 className="font-semibold">
              {session ? `${session.order_id} for ${session.customer_name}` : 'Live pipeline'}
            </h2>
            <p className="mt-1 text-sm text-neutral-600">
              {session
                ? session.raw_address
                : 'Run a demo delivery or create one to watch each stage light up.'}
            </p>
          </div>
          <Stepper trace={session?.trace ?? {}} />
          {(['CREATED', 'AWAITING_VOICE_NOTE'].includes(session?.status) || isDraft(session?.status)) &&
            !busy && (
              <button type="button" className="btn-primary mt-6" onClick={() => goTo('call')}>
                {isDraft(session.status) ? 'Review directions' : 'Add directions'}
              </button>
            )}
        </section>

        {session?.cues.length > 0 && !isPipelineRunning(session.status) && (
          <CueResults session={session} goTo={goTo} />
        )}

        {session && (
          <section className="card">
            <h2 className="mb-2 font-semibold">Trace</h2>
            {STAGES.filter(({ id }) => session.trace[id]).map(({ id, label }) => {
              const { status, duration_ms: duration, output } = session.trace[id]
              return (
                <JsonPanel
                  key={id}
                  title={label}
                  meta={duration ? `${duration} ms` : STAGE_STYLES[status].text}
                  data={output ?? { status }}
                />
              )
            })}
            <JsonPanel title="Event log" meta={session.events.length} data={session.events} />
          </section>
        )}
      </div>
    </div>
  )
}
