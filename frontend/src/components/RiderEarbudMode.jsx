import { Headphones, ArrowRight, RotateCcw, CircleHelp, CheckCircle } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'

import {
  clarifyCue,
  clipUrl,
  completeSession,
  nextCue,
  recogniseCommand,
  repeatCue,
  resumeNavigation,
  startNavigation,
} from '../api/client.js'
import { useVoiceCommands } from '../hooks/useVoiceCommands.js'
import { isDraft, isPipelineRunning, LANGUAGES } from '../utils/languages.js'
import { cancelSpeech, speak } from '../utils/speech.js'

const KEY_COMMANDS = { ' ': 'next', r: 'repeat', h: 'help' }
const WAVE_BARS = [0, 0.15, 0.3, 0.1, 0.4, 0.2, 0.35, 0.05, 0.25]

function Waveform({ active }) {
  return (
    <div className="flex h-12 items-center justify-center gap-1.5" aria-hidden="true">
      {WAVE_BARS.map((delay, index) => (
        <span
          key={index}
          style={{ animationDelay: `${delay}s` }}
          className={`h-full w-1.5 origin-center rounded-full ${
            active ? 'animate-wave bg-white' : 'scale-y-[0.12] bg-neutral-600'
          }`}
        />
      ))}
    </div>
  )
}

function Message({ title, detail, action, onAction }) {
  return (
    <section className="earCard earStart mx-auto flex min-h-[70vh] max-w-md flex-col items-center justify-center gap-4 rounded-[2rem] border border-black bg-black p-6 text-white text-center">
      <Headphones size={36} />
      <h2 className="text-3xl font-bold">{title}</h2>
      <p className="text-lg text-neutral-300">{detail}</p>
      {action && (
        <button
          type="button"
          onClick={onAction}
          className="mt-4 min-h-24 w-full rounded-2xl bg-white text-2xl font-extrabold text-black active:bg-neutral-300"
        >
          {action}
        </button>
      )}
    </section>
  )
}

export default function RiderEarbudMode({ mode, session, run, applySession, goTo, handsFree = false }) {
  const [speaking, setSpeaking] = useState(false)
  const [notice, setNotice] = useState(null)
  const [pending, setPending] = useState(null)
  const [voiceOn, setVoiceOn] = useState(handsFree)
  const [micError, setMicError] = useState(false)
  const busy = useRef(false)
  const recognising = useRef(false)

  const navigating = session?.status === 'NAVIGATING'
  const cue = session?.cues[session.current_cue_index]
  const { text, english_text: englishText, language } = cue ?? {}

  const audioUrl = clipUrl(cue?.audio.audio_url)
  const playCue = useCallback(() => {
    setSpeaking(false)
    speak({
      audioUrl,
      text,
      englishText,
      language,
      onStart: () => setSpeaking(true),
      onEnd: () => setSpeaking(false),
      onNotice: setNotice,
    })
  }, [text, englishText, language, audioUrl])

  // Auto-play whenever the step or its wording changes (a clarified cue has new text).
  useEffect(() => {
    if (!navigating || !cue?.id) return undefined
    playCue()
    return () => {
      cancelSpeech()
      setSpeaking(false)
    }
  }, [navigating, cue?.id, playCue])

  // The ref blocks a second key press or voice command before React re-renders.
  async function act(name, action) {
    if (busy.current) return null
    busy.current = true
    setPending(name)
    const updated = await run(() => action(session.id))
    if (updated) applySession(updated)
    busy.current = false
    setPending(null)
    return updated
  }

  const helping = Boolean(session?.help_requested)
  const isLast = session?.current_cue_index === session?.cues.length - 1

  // Buttons, keys and voice all end up here.
  async function handleCommand(command) {
    if (!navigating || busy.current) return
    if (command === 'repeat') {
      playCue()
      act('repeat', repeatCue)
    } else if (command === 'help' && !helping) {
      cancelSpeech()
      setSpeaking(false)
      act('clarify', clarifyCue)
    } else if (command === 'next' && helping) {
      // Found it: hear the same cue again before moving on.
      if (await act('resume', resumeNavigation)) playCue()
    } else if (command === 'next' && !isLast) {
      act('next', nextCue)
    }
  }

  const latestCommand = useRef(handleCommand)
  useEffect(() => {
    latestCommand.current = handleCommand
  })

  useEffect(() => {
    if (!navigating) return undefined
    function onKey(event) {
      const command = KEY_COMMANDS[event.key.toLowerCase()]
      if (!command || event.ctrlKey || event.metaKey || event.altKey) return
      if (event.target.closest?.('input, textarea, select')) return
      event.preventDefault() // Space would also press a focused button. Enter still does.
      if (event.type === 'keydown' && !event.repeat) latestCommand.current(command)
    }
    window.addEventListener('keydown', onKey)
    window.addEventListener('keyup', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('keyup', onKey)
    }
  }, [navigating])

  const voiceAvailable = Boolean(mode && !mode.mock && mode.configured)
  useVoiceCommands({
    enabled: voiceOn && navigating && voiceAvailable,
    paused: speaking || Boolean(pending),
    onClip: async (clip) => {
      if (recognising.current) return
      recognising.current = true
      const heard = await run(() => recogniseCommand(session.id, clip))
      recognising.current = false
      if (heard?.command) latestCommand.current(heard.command)
    },
    onError: () => {
      setVoiceOn(false)
      setMicError(true)
    },
  })

  if (!session) {
    return (
      <Message
        title="No delivery yet"
        detail="Pick a delivery from dispatch to hear its cues."
        action="GO TO DISPATCH"
        onAction={() => goTo('dispatch')}
      />
    )
  }
  if (session.status === 'COMPLETED') {
    return (
      <Message
        title="Delivered"
        detail={`${session.order_id} is complete.`}
        action="NEXT DELIVERY"
        onAction={() => goTo('dispatch')}
      />
    )
  }
  if (session.status === 'CLOSED') {
    return <Message title="Delivery closed" detail={`${session.order_id} was not delivered.`} />
  }
  if (isPipelineRunning(session.status)) {
    return <Message title="Getting directions" detail="Processing directions." />
  }
  if (isDraft(session.status)) {
    return (
      <Message
        title="Waiting for confirmation"
        detail={session.fallback_reason || 'Review the route before starting.'}
        action="REVIEW DIRECTIONS"
        onAction={() => goTo('call')}
      />
    )
  }
  if (session.status === 'AWAITING_VOICE_NOTE') {
    return (
      <Message
        title="Waiting for the customer"
        detail="They missed our calls. Dispatch is asking for a voice note."
        action="OPEN DIRECTIONS"
        onAction={() => goTo('call')}
      />
    )
  }
  if (session.status === 'CREATED') {
    return (
      <Message
        title="No cues yet"
        detail="Add directions first."
        action="ADD DIRECTIONS"
        onAction={() => goTo('call')}
      />
    )
  }
  if (session.status === 'READY_FOR_RIDER') {
    return (
      <Message
        title="Ready to ride"
        detail={`${session.cues.length} cues in ${LANGUAGES[session.rider_language]}`}
        action={pending ? 'STARTING' : 'START'}
        onAction={() => !pending && act('start', startNavigation)}
      />
    )
  }

  const button =
    'min-h-24 rounded-2xl px-2 text-xl font-extrabold transition-colors disabled:cursor-not-allowed disabled:opacity-40'

  return (
    <section className="earCard mx-auto flex min-h-[80vh] max-w-md flex-col rounded-[2rem] border border-black bg-black p-5 text-white">
      <div className="earTop">
        <Headphones size={18} />
        {LANGUAGES[cue.language]}
        <span>
          Cue {session.current_cue_index + 1} of {session.cues.length}
        </span>
      </div>
      <div className="earProgress">
        {session.cues.map((c, i) => (
          <span key={c.id} className={i <= session.current_cue_index ? 'reached' : ''} />
        ))}
      </div>

      <div className="flex flex-1 items-center justify-center py-6" aria-live="assertive">
        <p
          key={`${cue.id}-${cue.text}`}
          lang={cue.language}
          className="earText animate-rise text-center text-5xl font-extrabold leading-tight [overflow-wrap:anywhere]"
        >
          {cue.text}
        </p>
      </div>

      <Waveform active={speaking} />
      <p className="mb-4 mt-2 min-h-5 text-center text-sm text-neutral-300" role="status">
        {pending === 'clarify' && 'Alerting dispatch'}
        {helping && pending !== 'clarify' && 'Stop somewhere safe. Dispatch has been alerted.'}
        {pending !== 'clarify' &&
          notice === 'english' &&
          `No ${LANGUAGES[cue.language]} voice on this device, speaking English`}
        {notice === 'retry' && 'Audio could not play. Tap Repeat to retry.'}
        {pending !== 'clarify' && notice === 'silent' && 'This device cannot play speech'}
      </p>

      <div className="grid grid-cols-2 gap-3">
        <button
          type="button"
          disabled={(isLast && !helping) || Boolean(pending)}
          onClick={() => handleCommand('next')}
          className={`${button} bg-white text-black active:bg-neutral-300`}
        >
          <ArrowRight size={22} />
          {helping ? 'FOUND IT' : isLast ? 'LAST CUE' : 'NEXT CUE'}
        </button>
        <button
          type="button"
          disabled={Boolean(pending)}
          onClick={() => handleCommand('repeat')}
          className={`${button} bg-neutral-800 text-white active:bg-neutral-700`}
        >
          <RotateCcw size={20} />
          REPEAT
        </button>
        <button
          type="button"
          disabled={helping || Boolean(pending)}
          onClick={() => handleCommand('help')}
          className={`${button} bg-neutral-800 text-white active:bg-neutral-700`}
        >
          <CircleHelp size={21} />
          {helping ? 'HELP SENT' : 'NEED HELP'}
        </button>
        <button
          type="button"
          disabled={Boolean(pending)}
          onClick={() => act('complete', completeSession)}
          className={`${button} border-2 border-white text-white active:bg-neutral-800`}
        >
          <CheckCircle size={21} />
          MARK DELIVERED
        </button>
      </div>

      <div className="mt-4 space-y-2 text-center text-sm text-neutral-300">
        {voiceAvailable && (
          <button
            type="button"
            aria-pressed={voiceOn}
            className="min-h-11 w-full rounded-xl border border-neutral-500 px-3 font-semibold text-white"
            onClick={() => {
              setMicError(false)
              setVoiceOn(!voiceOn)
            }}
          >
            {voiceOn ? 'Voice commands on' : 'Turn on voice commands'}
          </button>
        )}
        {micError && <p role="alert">Microphone unavailable. Use the buttons or keys.</p>}
        {voiceOn && <p>Say “next”, “repeat” or “help”. Short sounds are sent to Sarvam.</p>}
        <p className="keyHint">Space to advance · R to repeat · H for help</p>
      </div>
    </section>
  )
}
