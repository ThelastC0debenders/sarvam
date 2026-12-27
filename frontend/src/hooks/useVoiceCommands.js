import { useEffect, useRef } from 'react'

import { createVoiceDetector } from '../utils/voiceActivity.js'

const ECHO_TAIL_MS = 300

/**
 * While enabled, listens to the microphone and passes each short utterance to onClip.
 * While paused, it ignores sound so the app never reacts to its own cues.
 */
export function useVoiceCommands({ enabled, paused, onClip, onError }) {
  const latest = useRef({})
  const resumeAt = useRef(0)

  useEffect(() => {
    latest.current = { paused, onClip, onError }
  })

  useEffect(() => {
    resumeAt.current = paused ? Infinity : performance.now() + ECHO_TAIL_MS
  }, [paused])

  useEffect(() => {
    if (!enabled) return undefined
    let stopped = false
    let stream
    let context

    function release() {
      stream?.getTracks().forEach((track) => track.stop())
      if (context && context.state !== 'closed') context.close()
    }

    async function listen() {
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          audio: { echoCancellation: true, noiseSuppression: true },
        })
        if (stopped) return release()
        context = new AudioContext()
        await context.audioWorklet.addModule(`${import.meta.env.BASE_URL}voice-worklet.js`)
        if (stopped) return release()
        const detector = createVoiceDetector(context.sampleRate, (clip) =>
          latest.current.onClip(clip),
        )
        const capture = new AudioWorkletNode(context, 'voice-capture')
        capture.port.onmessage = ({ data }) => {
          if (stopped) return
          if (latest.current.paused || performance.now() < resumeAt.current) detector.reset()
          else detector.push(data)
        }
        // The worklet outputs silence. Connecting it keeps the audio graph running.
        context.createMediaStreamSource(stream).connect(capture).connect(context.destination)
      } catch {
        release()
        if (!stopped) latest.current.onError()
      }
      return undefined
    }

    listen()
    return () => {
      stopped = true
      release()
    }
  }, [enabled])
}
