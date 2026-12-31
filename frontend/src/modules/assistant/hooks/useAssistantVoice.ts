import { useEffect, useRef, useState } from "react"
import { extractErrorMessage } from "@/services/api-client"
import { assistantApi } from "../services/assistantApi"
import { RECORDING_MS, startVoiceCapture, supportsVoiceCapture, type VoiceCapture } from "../services/voiceCapture"
import type { VoiceLanguage } from "../types/assistantTypes"

interface Recognition extends EventTarget {
  lang: string
  continuous: boolean
  interimResults: boolean
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null
  onerror: ((event: { error: string }) => void) | null
  onend: (() => void) | null
  start(): void
  stop(): void
  abort(): void
}

type RecognitionConstructor = new () => Recognition

interface Recording {
  controller: AbortController
  language: VoiceLanguage
  capture?: VoiceCapture
  timeout?: number
}

const recognitionErrors: Record<string, string> = {
  "audio-capture": "The browser could not access a microphone.",
  "language-not-supported": "Voice input is unavailable for the selected language.",
  "network": "The browser could not reach its speech recognition service.",
  "no-speech": "The browser heard no speech. Check the microphone input and speak after Listening appears.",
  "not-allowed": "Microphone permission was denied.",
  "service-not-allowed": "This browser does not allow its speech recognition service here.",
}

export function useAssistantVoice(onText: (text: string) => void, panelOpen: boolean) {
  const current = useRef<Recognition | null>(null)
  const recording = useRef<Recording | null>(null)
  const announcement = useRef<SpeechSynthesisUtterance | null>(null)
  const playbackTimer = useRef<number | undefined>(undefined)
  const [listening, setListening] = useState(false)
  const [captureStatus, setCaptureStatus] = useState<"starting" | "recording" | "transcribing" | null>(null)
  const [voiceLanguages, setVoiceLanguages] = useState<VoiceLanguage[] | null>(null)
  const [voiceError, setVoiceError] = useState("")
  const [readReplies, setReadReplies] = useState(false)
  const [playbackStatus, setPlaybackStatus] = useState("")
  const [playbackError, setPlaybackError] = useState("")
  const [language, setLanguage] = useState<VoiceLanguage>("en-IN")
  const [microphoneId, setMicrophoneId] = useState("")
  const [microphones, setMicrophones] = useState<MediaDeviceInfo[]>([])
  const [inputLabel, setInputLabel] = useState("")
  const [inputDetected, setInputDetected] = useState(false)
  const browser = window as Window & {
    SpeechRecognition?: RecognitionConstructor
    webkitSpeechRecognition?: RecognitionConstructor
  }
  const Recognition = browser.SpeechRecognition ?? browser.webkitSpeechRecognition
  const localVoice = Boolean(voiceLanguages?.includes(language)) && supportsVoiceCapture()
  const canSpeak = Boolean(browser.speechSynthesis) && typeof SpeechSynthesisUtterance === "function"

  useEffect(() => () => {
    current.current?.abort()
    const session = recording.current
    recording.current = null
    window.clearTimeout(session?.timeout)
    session?.controller.abort()
    window.clearTimeout(playbackTimer.current)
    if (announcement.current) window.speechSynthesis?.cancel()
  }, [])

  useEffect(() => {
    if (!panelOpen) return
    const controller = new AbortController()
    void assistantApi.voiceLanguages(controller.signal).then(languages => {
      if (!controller.signal.aborted) setVoiceLanguages(languages)
    }).catch(() => {
      if (!controller.signal.aborted) setVoiceLanguages([])
    })
    return () => controller.abort()
  }, [panelOpen])

  function stopPlayback(): void {
    const utterance = announcement.current
    announcement.current = null
    window.clearTimeout(playbackTimer.current)
    if (utterance && canSpeak) browser.speechSynthesis.cancel()
    setPlaybackStatus("")
    setPlaybackError("")
  }

  function stopVoice(): void {
    current.current?.abort()
    current.current = null
    setListening(false)
    cancelRecording()
    stopPlayback()
  }

  function cancelRecording(): void {
    const session = recording.current
    recording.current = null
    window.clearTimeout(session?.timeout)
    session?.controller.abort()
    setCaptureStatus(null)
    setVoiceError("")
  }

  function changeReadReplies(enabled: boolean): void {
    setReadReplies(enabled)
    if (!enabled) stopPlayback()
  }

  async function finishRecording(session: Recording): Promise<void> {
    if (recording.current !== session || !session.capture) return
    const capture = session.capture
    session.capture = undefined
    window.clearTimeout(session.timeout)
    setCaptureStatus("transcribing")
    try {
      const audio = await capture.finish()
      const text = await assistantApi.transcribe(audio, session.language, session.controller.signal)
      if (recording.current !== session) return
      if (text) onText(text.slice(0, 320))
      else setVoiceError("The microphone captured sound but no words were recognized. Check the voice language and try speaking closer to the mic.")
    } catch (error) {
      if (recording.current === session) {
        setVoiceError(extractErrorMessage(error, "MedTrack could not transcribe the recording."))
      }
    } finally {
      if (recording.current === session) {
        recording.current = null
        setCaptureStatus(null)
      }
    }
  }

  async function startRecording(): Promise<void> {
    const session: Recording = { controller: new AbortController(), language }
    recording.current = session
    setInputLabel("")
    setInputDetected(false)
    setCaptureStatus("starting")
    session.timeout = window.setTimeout(() => {
      if (recording.current !== session) return
      cancelRecording()
      setVoiceError("The microphone did not open. Check browser permission and retry.")
    }, 25_000)
    try {
      session.capture = await startVoiceCapture(session.controller.signal, microphoneId, () => {
        if (recording.current === session) setInputDetected(true)
      })
      if (recording.current !== session) return
      setInputLabel(session.capture.inputLabel ?? "")
      window.clearTimeout(session.timeout)
      setCaptureStatus("recording")
      session.timeout = window.setTimeout(() => void finishRecording(session), RECORDING_MS)
      if (navigator.mediaDevices?.enumerateDevices) {
        void navigator.mediaDevices.enumerateDevices().then(devices => {
          if (recording.current === session) setMicrophones(devices.filter(device => device.kind === "audioinput" && device.deviceId))
        }).catch(() => undefined)
      }
    } catch (error) {
      if (recording.current !== session) return
      recording.current = null
      window.clearTimeout(session.timeout)
      setCaptureStatus(null)
      const cause = error instanceof DOMException ? error.name : ""
      setVoiceError(cause === "NotAllowedError" ? "Microphone permission was denied."
        : cause === "OverconstrainedError" ? "The selected microphone is unavailable. Select the default or another microphone."
        : cause === "NotFoundError" || cause === "NotReadableError" ? "The browser could not access a microphone."
        : "Voice recording could not start. Try the microphone again or type your command.")
    }
  }

  function toggleListening(): void {
    if (recording.current) {
      if (captureStatus === "starting") cancelRecording()
      else void finishRecording(recording.current)
      return
    }
    if (current.current) {
      current.current.stop()
      return
    }
    setVoiceError("")
    stopPlayback()
    if (localVoice) {
      void startRecording()
      return
    }
    if (!Recognition) return
    const recognition = new Recognition()
    recognition.lang = language
    recognition.continuous = false
    recognition.interimResults = false
    recognition.onresult = ({ results }) => {
      if (current.current !== recognition) return
      const transcript = results[0]?.[0]?.transcript
      if (transcript) onText(transcript.slice(0, 320))
    }
    recognition.onerror = ({ error }) => {
      if (error === "aborted" || current.current !== recognition) return
      setVoiceError(recognitionErrors[error] ?? "Voice input failed. Try again or type your command.")
    }
    recognition.onend = () => {
      if (current.current !== recognition) return
      current.current = null
      setListening(false)
    }
    try {
      current.current = recognition
      recognition.start()
      setListening(true)
    } catch {
      current.current = null
      setVoiceError("Voice input could not start.")
    }
  }

  function speak(text: string, requested = false): void {
    if (!canSpeak || (!requested && !readReplies)) return
    const segments = text.replace(/\s+/g, " ").trim().match(/.{1,160}(?= |$)|\S{1,160}/g)
    if (!segments?.length) return
    stopPlayback()
    const parts = segments.map(part => part.trim())
    const synthesis = browser.speechSynthesis
    const voices = synthesis.getVoices?.() ?? []

    function readPart(index: number): void {
      const part = parts[index]
      const utterance = new SpeechSynthesisUtterance(part)
      utterance.lang = /[\u0900-\u097f]/.test(part) ? "hi-IN" : "en-IN"
      const language = utterance.lang.toLowerCase()
      const matches = voices.filter(voice => voice.lang.toLowerCase().split("-")[0] === language.split("-")[0])
      const preferredVoice = matches.find(voice => voice.localService && voice.lang.toLowerCase() === language)
        ?? matches.find(voice => voice.localService)
        ?? matches.find(voice => voice.lang.toLowerCase() === language)
        ?? matches[0]
      if (preferredVoice) utterance.voice = preferredVoice
      announcement.current = utterance
      const fail = (message: string) => {
        if (announcement.current !== utterance) return
        stopPlayback()
        setPlaybackError(message)
      }
      utterance.onstart = () => {
        if (announcement.current !== utterance) return
        window.clearTimeout(playbackTimer.current)
        playbackTimer.current = window.setTimeout(() => {
          fail("Playback stopped before the reply finished. Tap Play reply to retry.")
        }, 30_000)
        setPlaybackStatus("Reading reply aloud…")
      }
      utterance.onend = () => {
        if (announcement.current !== utterance) return
        window.clearTimeout(playbackTimer.current)
        if (index + 1 < parts.length) readPart(index + 1)
        else {
          announcement.current = null
          setPlaybackStatus("Finished reading reply.")
        }
      }
      utterance.onerror = event => {
        fail(event.error === "language-unavailable" || event.error === "voice-unavailable"
          ? "A voice for this language is unavailable on this device."
          : "The browser could not read this reply. Tap Play reply to try again.")
      }
      playbackTimer.current = window.setTimeout(() => {
        fail("Playback did not start. Tap Play reply to try again.")
      }, 8000)
      try {
        if (synthesis.paused) synthesis.resume()
        synthesis.speak(utterance)
      } catch {
        fail("The browser could not read this reply. Tap Play reply to try again.")
      }
    }

    setPlaybackStatus("Starting playback…")
    readPart(0)
  }

  return {
    canRecognize: Boolean(Recognition) || localVoice, canSpeak, voiceError, playbackStatus, playbackError,
    microphones: localVoice ? microphones : [], microphoneId, setMicrophoneId,
    listening: listening || captureStatus === "recording",
    voicePending: voiceLanguages === null || captureStatus === "transcribing",
    openingMicrophone: captureStatus === "starting",
    captureStatus: captureStatus === "recording" ? [
      inputDetected ? "Mic input detected. Tap the microphone again when you finish." : "Listening… speak now.",
      inputLabel && `Input: ${inputLabel}`,
    ].filter(Boolean).join(" ")
      : captureStatus === "transcribing" ? "Transcribing your command…"
      : captureStatus === "starting" ? "Opening microphone… Allow access if your browser asks." : "",
    language, setLanguage, readReplies, changeReadReplies, toggleListening, speak, stopVoice,
  }
}
