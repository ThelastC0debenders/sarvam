// Runs on the audio thread: batches microphone samples for useVoiceCommands.
class VoiceCapture extends AudioWorkletProcessor {
  chunk = new Float32Array(2048)
  filled = 0

  process([input]) {
    if (!input[0]) return true
    this.chunk.set(input[0], this.filled)
    this.filled += input[0].length
    if (this.filled >= this.chunk.length) {
      this.port.postMessage(this.chunk.slice())
      this.filled = 0
    }
    return true
  }
}

registerProcessor('voice-capture', VoiceCapture)
