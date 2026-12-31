import recorderUrl from "./assistantRecorder.worklet.js?url&no-inline"

const TRANSCRIPTION_RATE = 16_000
const MIN_SIGNAL_RMS = 0.001
export const RECORDING_MS = 10_000

export interface VoiceCapture {
  finish: () => Promise<Blob>
  inputLabel?: string
}

export function supportsVoiceCapture(): boolean {
  return Boolean(navigator.mediaDevices?.getUserMedia)
    && typeof AudioContext === "function"
    && typeof AudioWorkletNode === "function"
}

export function prepareVoiceRecording(samples: Float32Array, inputRate: number): Blob {
  if (samples.length < inputRate / 8) {
    throw new Error("The recording was too short. Wait for Listening, speak, then tap the mic again.")
  }
  const windowSize = Math.round(inputRate / 50)
  let peak = 0
  let strongestWindow = 0
  for (let start = 0; start < samples.length; start += windowSize) {
    const end = Math.min(start + windowSize, samples.length)
    let energy = 0
    for (let index = start; index < end; index++) {
      const sample = samples[index]
      peak = Math.max(peak, Math.abs(sample))
      energy += sample * sample
    }
    strongestWindow = Math.max(strongestWindow, Math.sqrt(energy / (end - start)))
  }
  if (strongestWindow < MIN_SIGNAL_RMS) {
    throw new Error("The selected microphone picked up almost no sound. Check mute or select a different microphone.")
  }
  const gain = Math.max(1, Math.min(4, 0.35 / peak))
  const inputPerOutput = inputRate / TRANSCRIPTION_RATE
  const view = new DataView(new ArrayBuffer(Math.floor(samples.length / inputPerOutput) * 2))
  for (let i = 0; i < view.byteLength / 2; i++) {
    const start = Math.floor(i * inputPerOutput)
    const end = Math.min(samples.length, Math.max(start + 1, Math.floor((i + 1) * inputPerOutput)))
    let sum = 0
    for (let j = start; j < end; j++) sum += samples[j]
    const sample = Math.max(-1, Math.min(1, gain * sum / (end - start)))
    view.setInt16(i * 2, Math.round(sample * (sample < 0 ? 32768 : 32767)), true)
  }
  return new Blob([view.buffer], { type: "audio/pcm" })
}

export async function startVoiceCapture(
  signal: AbortSignal, deviceId = "", onSignal?: () => void,
): Promise<VoiceCapture> {
  signal.throwIfAborted()
  const context = new AudioContext()
  let stream: MediaStream | undefined
  let signalTimer: number | undefined
  let closed = false
  const close = () => {
    if (closed) return
    closed = true
    window.clearInterval(signalTimer)
    signal.removeEventListener("abort", close)
    stream?.getTracks().forEach(track => track.stop())
    void context.close().catch(() => undefined)
  }
  signal.addEventListener("abort", close, { once: true })

  try {
    const [input] = await Promise.all([
      navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true,
          ...(deviceId ? { deviceId: { exact: deviceId } } : {}),
        },
      }).then(microphone => {
        if (closed) microphone.getTracks().forEach(track => track.stop())
        stream = microphone
        return microphone
      }),
      context.resume(),
      context.audioWorklet.addModule(recorderUrl),
    ])
    signal.throwIfAborted()

    const recorder = new AudioWorkletNode(context, "medtrack-assistant-recorder", {
      channelCount: 1, channelCountMode: "explicit",
    })
    const source = context.createMediaStreamSource(input)
    source.connect(recorder)
    recorder.connect(context.destination)
    if (onSignal) {
      const analyser = context.createAnalyser()
      analyser.fftSize = 2048
      const frame = new Float32Array(analyser.fftSize)
      source.connect(analyser)
      signalTimer = window.setInterval(() => {
        analyser.getFloatTimeDomainData(frame)
        const rms = Math.sqrt(frame.reduce((energy, value) => energy + value * value, 0) / frame.length)
        if (rms >= MIN_SIGNAL_RMS) {
          window.clearInterval(signalTimer)
          onSignal()
        }
      }, 120)
    }

    return {
      inputLabel: input.getAudioTracks()[0]?.label,
      async finish() {
        try {
          signal.throwIfAborted()
          const samples = await new Promise<Float32Array>((resolve, reject) => {
            const timer = window.setTimeout(() => {
              reject(new Error("The browser could not finish recording. Try the microphone again."))
            }, 1500)
            recorder.port.onmessage = (event: MessageEvent<Float32Array>) => {
              window.clearTimeout(timer)
              resolve(event.data)
            }
            recorder.port.postMessage("stop")
          })
          signal.throwIfAborted()
          return prepareVoiceRecording(samples, context.sampleRate)
        } finally {
          recorder.port.close()
          close()
        }
      },
    }
  } catch (error) {
    close()
    throw error
  }
}
