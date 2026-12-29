import recorderUrl from "./assistantRecorder.worklet.js?url&no-inline"

const TRANSCRIPTION_RATE = 16_000
export const RECORDING_MS = 10_000

export interface VoiceCapture {
  finish: () => Promise<Blob>
}

export function supportsVoiceCapture(): boolean {
  return Boolean(navigator.mediaDevices?.getUserMedia)
    && typeof AudioContext === "function"
    && typeof AudioWorkletNode === "function"
}

function pcm16(samples: Float32Array, inputRate: number): Blob {
  const inputPerOutput = inputRate / TRANSCRIPTION_RATE
  const view = new DataView(new ArrayBuffer(Math.floor(samples.length / inputPerOutput) * 2))
  for (let i = 0; i < view.byteLength / 2; i++) {
    const start = Math.floor(i * inputPerOutput)
    const end = Math.max(start + 1, Math.floor((i + 1) * inputPerOutput))
    let sum = 0
    for (let j = start; j < end; j++) sum += samples[j]
    const sample = Math.max(-1, Math.min(1, sum / (end - start)))
    view.setInt16(i * 2, Math.round(sample * (sample < 0 ? 32768 : 32767)), true)
  }
  return new Blob([view.buffer], { type: "audio/pcm" })
}

export async function startVoiceCapture(signal: AbortSignal): Promise<VoiceCapture> {
  signal.throwIfAborted()
  const context = new AudioContext()
  let stream: MediaStream | undefined
  let closed = false
  const close = () => {
    if (closed) return
    closed = true
    signal.removeEventListener("abort", close)
    stream?.getTracks().forEach(track => track.stop())
    void context.close().catch(() => undefined)
  }
  signal.addEventListener("abort", close, { once: true })

  try {
    const [input] = await Promise.all([
      navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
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
    context.createMediaStreamSource(input).connect(recorder)
    recorder.connect(context.destination)

    return {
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
          return pcm16(samples, context.sampleRate)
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
