const PRE_ROLL_MS = 300 // Kept from before speech starts, so the first syllable survives.
const SILENCE_MS = 500 // Ends an utterance.
const MIN_SPEECH_MS = 150 // Shorter sounds are knocks and clicks.
const MAX_UTTERANCE_MS = 4000 // Longer speech is conversation, not a command.
const MIN_LEVEL = 0.02
const NOISE_RATIO = 3

function toWav(chunks, sampleRate) {
  const length = chunks.reduce((total, chunk) => total + chunk.length, 0)
  const view = new DataView(new ArrayBuffer(44 + length * 2))
  const writeText = (offset, text) =>
    [...text].forEach((letter, index) => view.setUint8(offset + index, letter.charCodeAt(0)))
  writeText(0, 'RIFF')
  view.setUint32(4, 36 + length * 2, true)
  writeText(8, 'WAVEfmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true) // PCM
  view.setUint16(22, 1, true) // Mono
  view.setUint32(24, sampleRate, true)
  view.setUint32(28, sampleRate * 2, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  writeText(36, 'data')
  view.setUint32(40, length * 2, true)
  let offset = 44
  for (const chunk of chunks) {
    for (const sample of chunk) {
      view.setInt16(offset, Math.max(-1, Math.min(1, sample)) * 0x7fff, true)
      offset += 2
    }
  }
  return new Blob([view], { type: 'audio/wav' })
}

/** Finds short utterances in a stream of samples and passes each to onClip as a WAV blob. */
export function createVoiceDetector(sampleRate, onClip) {
  let noise = 0
  let chunks = []
  let speaking = false
  let speechMs = 0
  let silenceMs = 0
  let totalMs = 0

  function reset() {
    chunks = []
    speaking = false
    speechMs = silenceMs = totalMs = 0
  }

  function push(chunk) {
    const ms = (1000 * chunk.length) / sampleRate
    const level = Math.sqrt(chunk.reduce((sum, value) => sum + value * value, 0) / chunk.length)
    const loud = level > Math.max(MIN_LEVEL, noise * NOISE_RATIO)
    chunks.push(chunk)

    if (!speaking) {
      if (loud) {
        speaking = true
      } else {
        noise = noise * 0.95 + level * 0.05
        if (chunks.length * ms > PRE_ROLL_MS) chunks.shift()
        return
      }
    }

    totalMs += ms
    if (loud) speechMs += ms
    silenceMs = loud ? 0 : silenceMs + ms
    if (totalMs > MAX_UTTERANCE_MS) {
      noise = Math.max(noise, level / 2) // Adapt when the street itself is this loud.
      reset()
    } else if (silenceMs >= SILENCE_MS) {
      if (speechMs >= MIN_SPEECH_MS) onClip(toWav(chunks, sampleRate))
      reset()
    }
  }

  return { push, reset }
}
