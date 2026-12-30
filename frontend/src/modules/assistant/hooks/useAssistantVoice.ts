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
  "no-speech": "No speech was detected. Try again when you are ready to speak.",
  "not-allowed": "Microphone permission was denied.",
  "service-not-allowed": "This browser does not allow its speech recognition service here.",
}

export function useAssistantVoice(onText: (text: string) => void, panelOpen: boolean) {
  const current = useRef<Recognition | null>(null)
  const recording = useRef<Recording | null>(null)
  const announcement = useRef<SpeechSynthesisUtterance | null>(null)
  const [listening, setListening] = useState(false)
  const [captureStatus, setCaptureStatus] = useState<"starting" | "recording" | "transcribing" | null>(null)
  const [voiceLanguages, setVoiceLanguages] = useState<VoiceLanguage[] | null>(null)
  const [voiceError, setVoiceError] = useState("")
  const [readReplies, setReadReplies] = useState(false)
  const [playbackStatus, setPlaybackStatus] = useState("")
  const [playbackError, setPlaybackError] = useState("")
  const [language, setLanguage] = useState<VoiceLanguage>("en-IN")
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
      const text = audio.size ? await assistantApi.transcribe(audio, session.language, session.controller.signal) : ""
      if (recording.current !== session) return
      if (text) onText(text.slice(0, 320))
      else setVoiceError("No speech was detected. Try again when you are ready to speak.")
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
    setCaptureStatus("starting")
    session.timeout = window.setTimeout(() => {
      if (recording.current !== session) return
      cancelRecording()
      setVoiceError("The microphone did not open. Check browser permission and retry.")
    }, 25_000)
    try {
      session.capture = await startVoiceCapture(session.controller.signal)
      if (recording.current !== session) return
      window.clearTimeout(session.timeout)
      setCaptureStatus("recording")
      session.timeout = window.setTimeout(() => void finishRecording(session), RECORDING_MS)
    } catch (error) {
      if (recording.current !== session) return
      recording.current = null
      window.clearTimeout(session.timeout)
      setCaptureStatus(null)
      const cause = error instanceof DOMException ? error.name : ""
      setVoiceError(cause === "NotAllowedError" ? "Microphone permission was denied."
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
    // Use hi-IN for better Hindi/Hinglish recognition
    recognition.lang = "hi-IN"
    recognition.continuous = false
    recognition.interimResults = false
    recognition.onresult = ({ results }) => {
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

  function speak(text: string): void {
    // Always speak (not dependent on readReplies for greeting)
    if (!canSpeak) return
    stopPlayback()
    const utterance = new SpeechSynthesisUtterance(text)
    utterance.lang = /[\u0900-\u097f]/.test(text) ? "hi-IN" : "en-IN"
    announcement.current = utterance
    utterance.onstart = () => {
      if (announcement.current === utterance) setPlaybackStatus("Reading reply aloud…")
    }
    utterance.onend = () => {
      if (announcement.current !== utterance) return
      announcement.current = null
      setPlaybackStatus("Finished reading reply.")
    }
    utterance.onerror = () => {
      if (announcement.current !== utterance) return
      announcement.current = null
      setPlaybackStatus("")
      setPlaybackError("The browser could not play the voice reply.")
    }
    browser.speechSynthesis.speak(utterance)
  }

  return {
    canRecognize: Boolean(Recognition) || localVoice, canSpeak, voiceError, playbackStatus, playbackError,
    listening: listening || captureStatus === "recording",
    voicePending: voiceLanguages === null || captureStatus === "transcribing",
    openingMicrophone: captureStatus === "starting",
    captureStatus: captureStatus === "recording" ? "Listening… tap the microphone again when you finish."
      : captureStatus === "transcribing" ? "Transcribing your command…"
      : captureStatus === "starting" ? "Opening microphone… Allow access if your browser asks." : "",
    language, setLanguage, readReplies, changeReadReplies, toggleListening, speak, stopVoice,
  }
}
