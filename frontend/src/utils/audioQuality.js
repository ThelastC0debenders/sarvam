const FRAME_MS = 30
const QUIETEST_LEVEL = 0.0001 // Stops digital silence from dividing by zero.
const MAX_SNR_DB = 60

const levelAt = (sorted, share) => sorted[Math.floor((sorted.length - 1) * share)]

/**
 * Estimate how far speech stands above the background, in dB.
 * Pauses set the background level, so constant traffic or TV noise gives a low number.
 */
export function estimateSnr(samples, sampleRate) {
  const size = Math.round((sampleRate * FRAME_MS) / 1000)
  const levels = []
  for (let start = 0; start + size <= samples.length; start += size) {
    let sum = 0
    for (let index = start; index < start + size; index += 1) sum += samples[index] ** 2
    levels.push(Math.max(QUIETEST_LEVEL, Math.sqrt(sum / size)))
  }
  if (!levels.length) return 0
  levels.sort((a, b) => a - b)
  const snr = 20 * Math.log10(levelAt(levels, 0.9) / levelAt(levels, 0.1))
  return Math.round(Math.min(MAX_SNR_DB, snr) * 10) / 10
}

/** Resolves to the SNR of an audio file, or null when the browser cannot decode it. */
export async function measureSnr(file) {
  let context
  try {
    context = new AudioContext()
    const decoded = await context.decodeAudioData(await file.arrayBuffer())
    return estimateSnr(decoded.getChannelData(0), decoded.sampleRate)
  } catch {
    return null
  } finally {
    context?.close()
  }
}
