import { useState, useEffect } from 'react'
import {
  ArrowUp,
  ArrowRight,
  ArrowUpRight,
  ArrowLeftRight,
  CornerUpLeft,
  CornerUpRight,
  Headphones,
  MapPin,
  Volume2,
  Square,
  Play,
  AudioLines,
  CircleCheck,
  CircleHelp,
} from 'lucide-react'
import { useSessionSocket } from '../hooks/useSessionSocket'
import { LANGUAGES, STATUS_LABELS } from '../utils/languages'
import { clipUrl } from '../api/client'
import { speak, cancelSpeech } from '../utils/speech'

const samples = [
  ['LEFT', 'Turn left at the red gate', 'சிவப்பு கேட் அருகில் இடதுபுறம் திரும்பவும்'],
  ['STRAIGHT', 'Go straight past the temple', 'கோவிலைத் தாண்டி நேராகச் செல்லவும்'],
  ['STOP', 'Stop opposite the medical shop', 'மருந்துக் கடை எதிரில் நிறுத்தவும்'],
]
const icons = { LEFT: CornerUpLeft, RIGHT: CornerUpRight, STRAIGHT: ArrowUp, PASS: ArrowUp }
/** Where the customer request stands, in dispatch's words. */
function requestStatus(s) {
  const asked = s.events.some((e) => e.event_type === 'DIRECTIONS_REQUESTED')
  if (s.cache_hit) return 'Used saved directions. The customer was not asked.'
  if (s.help_requested) return 'Rider is lost. Asking the customer again.'
  switch (s.status) {
    case 'CREATED':
      return asked ? 'Voice request sent. Waiting for the customer.' : 'Not asked yet'
    case 'CALLING_CUSTOMER':
      return 'Listening to the customer'
    case 'AWAITING_CONFIRMATION':
      return 'Customer is checking the directions'
    case 'READY_FOR_RIDER':
    case 'NAVIGATING':
    case 'COMPLETED':
      return s.cues.length ? 'Customer gave directions' : 'Finished without directions'
    default:
      return STATUS_LABELS[s.status]
  }
}

/** Whether the customer described this landmark, and whether the rider then got past it. */
function landmarkCheck(s, i) {
  const started = s.events.some((e) => e.event_type === 'NAVIGATION_STARTED')
  if (s.help_requested && i === s.current_cue_index) return ['lost', 'Rider cannot find this']
  if (started && (i < s.current_cue_index || s.status === 'COMPLETED' && i === s.current_cue_index))
    return ['found', 'Rider passed this']
  if (s.landmarks[i]?.is_placeholder) return ['', 'General advice, not a landmark']
  if (s.cache_hit) return ['', 'From saved directions']
  if (s.events.some((e) => e.event_type === 'ROUTE_CONFIRMED')) return ['', 'Customer confirmed']
  return ['', 'Demo directions, not confirmed']
}

const wave = Array.from({ length: 25 }, (_, i) => {
  const t = i / 24
  return (
    'M0 ' +
    (56 + t * 14) +
    ' C 55 ' +
    (20 + t * 125) +
    ' 88 ' +
    (156 - 170 * t) +
    ' 151 ' +
    (75 - t * 10) +
    ' S 242 ' +
    (40 + t * 100) +
    ' 320 ' +
    (62 - t * 15) +
    ' S 380 ' +
    (5 + t * 158) +
    ' 462 ' +
    (47 + t * 7)
  )
})

export function WaveArt() {
  return (
    <svg
      className="waveArt"
      viewBox="0 0 460 130"
      preserveAspectRatio="none"
      fill="none"
      aria-hidden="true"
    >
      {wave.map((d, i) => (
        <path d={d} key={i} stroke="currentColor" strokeWidth=".9" />
      ))}
    </svg>
  )
}

export default function Guidance({ id, orderId }) {
  const { session: s } = useSessionSocket(id)
  const [reverse, flip] = useState(false)
  const [playing, select] = useState(-1)
  const [notice, setNotice] = useState(null)
  const [all, sequence] = useState(false)
  const target = s?.rider_language || (reverse ? 'en-IN' : 'ta-IN')
  const source = s?.customer_language || (reverse ? 'ta-IN' : 'en-IN')
  const cues = id
    ? s?.cues || []
    : samples.map(([action, en, ta]) => ({
        action,
        text: reverse ? en : ta,
        english_text: en,
        subtitle: reverse ? ta : en,
      }))
  const stop = () => {
    cancelSpeech()
    select(-1)
    sequence(false)
  }
  useEffect(() => () => cancelSpeech(), [])
  function listen(i, through = false) {
    if ((through && all) || (!through && playing === i)) {
      stop()
      return
    }
    const cue = cues[i]
    let failed = false
    select(i)
    sequence(through)
    setNotice(null)
    speak({
      audioUrl: clipUrl(cue.audio?.audio_url),
      text: cue.text,
      englishText: cue.english_text,
      language: target,
      onStart: () => {},
      onNotice: (message) => {
        setNotice(message)
        if (message === 'silent' || message === 'retry') {
          failed = true
          stop()
        }
      },
      onEnd: () => {
        if (!failed && through && i + 1 < cues.length) listen(i + 1, true)
        else stop()
      },
    })
  }
  return (
    <div className="guidance">
      <div className="voiceHead">
        <WaveArt />
        <div className="between">
          <h2>
            <AudioLines size={21} />
            Voice guidance
          </h2>
          {id ? (
            <a href={'/studio?session=' + id}>
              Trace <ArrowUpRight size={15} />
            </a>
          ) : (
            <span>Preview</span>
          )}
        </div>
        <div className="voiceLang row">
          {LANGUAGES[source]} <ArrowRight size={16} /> {LANGUAGES[target]}
          {!id && (
            <button
              title="Swap languages"
              onClick={() => {
                stop()
                flip(!reverse)
                setNotice(null)
              }}
            >
              <ArrowLeftRight size={15} />
            </button>
          )}
        </div>
      </div>
      <div className="cueBody">
        <div className="between">
          <h3>
            <Headphones size={17} />
            {cues.length ? 'Rider cues' : 'Voice session'}
          </h3>
          {cues.length > 0 && (
            <button className="link" onClick={() => listen(0, true)}>
              {all ? <Square size={12} fill="currentColor" /> : <Play size={13} fill="currentColor" />}
              {all ? 'Stop' : 'Listen to all'}
            </button>
          )}
        </div>
        {id && s && <p className="requestStatus">{requestStatus(s)}</p>}
        {s?.help_requested && (
          <strong className="warning">Help requested at cue {s.current_cue_index + 1}</strong>
        )}
        {!cues.length &&
          (['COMPLETED', 'CLOSED'].includes(s?.status) ? (
            <p>No voice directions were used.</p>
          ) : (
            <div className="waitingVoice">
              <Headphones size={26} />
              <b>
                {s?.status === 'CREATED'
                  ? 'Waiting for directions'
                  : s
                    ? STATUS_LABELS[s.status]
                    : 'Loading voice session…'}
              </b>
              {s && (
                <>
                  <p>
                    {s.follow_up_question ||
                      'Voice directions start by themselves near the customer. They appear here when ready.'}
                  </p>
                  <a className="link" href={'/customer?order=' + orderId}>
                    Open customer view <ArrowUpRight size={16} />
                  </a>
                </>
              )}
            </div>
          ))}
        {cues.map((cue, i) => {
          const Icon = icons[cue.action || s?.landmarks[i]?.action] || (i === 2 ? MapPin : ArrowUp)
          const selected =
            i === playing || (playing < 0 && s?.status === 'NAVIGATING' && i === s.current_cue_index)
          return (
            <button
              key={cue.id || i}
              className={'cue' + (selected ? ' sounding' : '')}
              onClick={() => listen(i)}
              aria-label={(playing === i ? 'Stop' : 'Hear') + ' cue ' + (i + 1)}
            >
              <i>
                <Icon size={19} strokeWidth={2.3} />
              </i>
              <span>
                <b lang={target}>{cue.text}</b>
                {id && s && (
                  <em className={landmarkCheck(s, i)[0]}>
                    {landmarkCheck(s, i)[0] === 'lost' ? <CircleHelp size={13} /> : <CircleCheck size={13} />}
                    {landmarkCheck(s, i)[1]}
                  </em>
                )}
                {(cue.subtitle || cue.text !== cue.english_text) && (
                  <small>{cue.subtitle || cue.english_text}</small>
                )}
              </span>
              {playing === i ? <Square size={15} fill="currentColor" /> : <Volume2 size={18} />}
            </button>
          )
        })}
        {notice && (
          <p role="status">
            {notice === 'english'
              ? LANGUAGES[target] + ' voice unavailable. Playing English.'
              : 'Playback unavailable. Check your audio settings.'}
          </p>
        )}
        {s?.transcript && (
          <details open>
            <summary>Customer transcript</summary>
            <p>{s.transcript}</p>
          </details>
        )}
        {!id && <small className="voiceFoot">Sample directions · Device speech</small>}
      </div>
    </div>
  )
}
