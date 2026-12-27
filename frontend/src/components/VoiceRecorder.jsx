import { useEffect, useRef, useState } from 'react'

export default function VoiceRecorder({ disabled, onRecorded, onBusy }) {
  const active = useRef(null)
  const [state, setState] = useState('idle')
  const [error, setError] = useState(null)
  const [seconds, setSeconds] = useState(0)

  useEffect(() => () => {
    const capture = active.current
    active.current = null
    capture?.release?.()
  }, [])

  async function record() {
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      setError('Microphone unavailable. Open over HTTPS or localhost, or upload a recording.')
      return
    }
    const capture = {}
    active.current = capture
    setState('waiting')
    setError(null)
    onBusy(true)
    function finish(message) {
      capture.release?.()
      if (active.current !== capture) return
      active.current = null
      setState('idle')
      onBusy(false)
      setError(message)
    }
    try {
      const mimeType = ['audio/webm;codecs=opus', 'audio/mp4'].find(type => MediaRecorder.isTypeSupported(type))
      if (!mimeType) throw new Error()
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true },
      })
      capture.release = () => {
        clearInterval(capture.timer)
        clearTimeout(capture.limit)
        stream.getTracks().forEach(track => track.stop())
      }
      if (active.current !== capture) return capture.release()
      const recorder = new MediaRecorder(stream, { mimeType })
      const chunks = []
      recorder.ondataavailable = event => { if (event.data.size) chunks.push(event.data) }
      recorder.onerror = () => finish('Recording failed. Try again or upload a file.')
      recorder.onstop = () => {
        if (active.current !== capture) return
        if (!chunks.length) return finish('No audio captured. Try again.')
        const extension = mimeType.includes('webm') ? 'webm' : 'mp4'
        onRecorded(new File(chunks, 'directions.' + extension, { type: mimeType }))
        finish(null)
      }
      capture.stop = () => {
        if (recorder.state === 'recording') recorder.stop()
      }
      recorder.start()
      setSeconds(0)
      setState('recording')
      capture.timer = setInterval(() => setSeconds(value => value + 1), 1000)
      capture.limit = setTimeout(capture.stop, 29000)
    } catch {
      finish('Could not record. Allow microphone access or upload an audio file.')
    }
  }

  return (
    <div>
      <button type="button" className="btn-primary w-full" disabled={disabled || state === 'waiting'}
        onClick={state === 'recording' ? active.current.stop : record}>
        {state === 'recording' ? 'Stop recording · ' + seconds + 's' :
          state === 'waiting' ? 'Waiting for microphone…' : 'Record directions'}
      </button>
      {error && <p role="alert" className="mt-2 text-sm text-red-700">{error}</p>}
    </div>
  )
}
