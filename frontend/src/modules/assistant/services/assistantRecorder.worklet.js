class AssistantRecorder extends AudioWorkletProcessor {
  constructor() {
    super()
    this.samples = new Float32Array(sampleRate * 11)
    this.length = 0
    this.finished = false
    this.port.onmessage = ({ data }) => {
      if (data !== "stop" || this.finished) return
      this.finished = true
      const samples = this.samples.slice(0, this.length)
      this.port.postMessage(samples, [samples.buffer])
    }
  }

  process(inputs) {
    const channel = inputs[0]?.[0]
    if (channel && !this.finished && this.length < this.samples.length) {
      const sampleCount = Math.min(this.samples.length - this.length, channel.length)
      this.samples.set(channel.subarray(0, sampleCount), this.length)
      this.length += sampleCount
    }
    return !this.finished
  }
}

registerProcessor("medtrack-assistant-recorder", AssistantRecorder)
