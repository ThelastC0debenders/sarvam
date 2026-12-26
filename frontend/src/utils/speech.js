let playing = null

const synth = window.speechSynthesis
let latestRequest = 0

// Some browsers fill the voice list only after the first request.
synth?.getVoices()

function findVoice(language) {
  const prefix = language.split('-')[0]
  const voices = synth.getVoices()
  const normalise = (voice) => voice.lang.replace('_', '-').toLowerCase()
  return (
    voices.find((voice) => normalise(voice) === language.toLowerCase()) ??
    voices.find((voice) => normalise(voice).split('-')[0] === prefix)
  )
}

/**
 * Speak a cue, replacing anything already playing.
 * Without a voice for the rider's language, the English text is spoken instead.
 * onNotice receives 'english' (fallback used), 'silent' (nothing can play) or null.
 */
export function speak({ audioUrl, text, englishText, language, onStart, onEnd, onNotice }) {
  cancelSpeech()
  const request = latestRequest
  const isCurrent = () => request === latestRequest

  if (audioUrl) {
    const clip = new Audio(audioUrl)
    playing = clip
    clip.onplaying = () => {
      if (!isCurrent()) return
      onNotice(null)
      onStart()
    }
    clip.onended = () => isCurrent() && onEnd()
    clip.play().catch(() => {
      if (!isCurrent()) return
      onNotice('retry')
      onEnd()
    })
    return
  }

  if (!synth) {
    onNotice('silent')
    return
  }

  const voice = findVoice(language)
  const englishVoice = voice ? null : findVoice('en-IN')
  const utterance = new SpeechSynthesisUtterance(englishVoice ? englishText : text)
  utterance.lang = (voice ?? englishVoice)?.lang ?? language
  if (voice ?? englishVoice) utterance.voice = voice ?? englishVoice
  utterance.rate = 0.9
  utterance.onstart = () => {
    if (!isCurrent()) return
    onNotice(englishVoice ? 'english' : null)
    onStart()
  }
  utterance.onend = () => isCurrent() && onEnd()
  utterance.onerror = () => {
    if (!isCurrent()) return
    onNotice('silent')
    onEnd()
  }
  synth.speak(utterance)
}

export function cancelSpeech() {
  latestRequest += 1
  playing?.pause()
  playing = null
  synth?.cancel()
}
