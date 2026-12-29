import { useCallback, useEffect, useState } from "react"
import { toast } from "sonner"
import { extractErrorMessage } from "@/services/api-client"
import { assistantApi } from "../services/assistantApi"
import { RECORDING_MS, startVoiceCapture, supportsVoiceCapture, type VoiceCapture } from "../services/voiceCapture"
import type { VoiceLanguage } from "../types/assistantTypes"

interface UseEnhancedVoiceOptions {
  onTranscript: (text: string) => void
  enabled: boolean
}

interface VoiceState {
  isListening: boolean
  isTranscribing: boolean
  isOpening: boolean
  isSpeaking: boolean
  error: string | null
  language: VoiceLanguage
  readRepliesEnabled: boolean
}

interface Recording {
  controller: AbortController
  language: VoiceLanguage
  capture?: VoiceCapture
  timeout?: number
}

/**
 * Enhanced voice assistant hook with mobile-optimized UX
 * Provides Siri-like voice interaction with visual and haptic feedback
 */
export function useEnhancedVoice({ onTranscript, enabled }: UseEnhancedVoiceOptions) {
  const [state, setState] = useState<VoiceState>({
    isListening: false,
    isTranscribing: false,
    isOpening: false,
    isSpeaking: false,
    error: null,
    language: "en-IN",
    readRepliesEnabled: false,
  })
  
  const [recording, setRecording] = useState<Recording | null>(null)
  const [utterance, setUtterance] = useState<SpeechSynthesisUtterance | null>(null)
  const [availableLanguages, setAvailableLanguages] = useState<VoiceLanguage[]>([])

  const canUseVoice = supportsVoiceCapture()
  const canSpeak = typeof window !== "undefined" && "speechSynthesis" in window

  // Load available languages on mount
  useEffect(() => {
    if (!enabled) return
    const controller = new AbortController()
    
    assistantApi.voiceLanguages(controller.signal)
      .then(languages => {
        if (!controller.signal.aborted) {
          setAvailableLanguages(languages)
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setAvailableLanguages([])
        }
      })

    return () => controller.abort()
  }, [enabled])

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      if (recording) {
        window.clearTimeout(recording.timeout)
        recording.controller.abort()
      }
      if (utterance && canSpeak) {
        window.speechSynthesis.cancel()
      }
    }
  }, [recording, utterance, canSpeak])

  // Provide haptic feedback on mobile
  const vibrate = useCallback((pattern: number | number[]) => {
    if ("vibrate" in navigator) {
      navigator.vibrate(pattern)
    }
  }, [])

  // Start recording with visual and haptic feedback
  const startListening = useCallback(async () => {
    if (!canUseVoice || recording) return

    vibrate(50) // Short vibration on start
    setState(prev => ({ ...prev, isOpening: true, error: null }))

    const newRecording: Recording = {
      controller: new AbortController(),
      language: state.language,
    }
    
    setRecording(newRecording)

    // Timeout to show error if mic doesn't open
    newRecording.timeout = window.setTimeout(() => {
      if (recording === newRecording) {
        stopListening()
        setState(prev => ({ ...prev, error: "Microphone permission denied or unavailable" }))
        toast.error("Could not access microphone. Please check your browser permissions.")
      }
    }, 25_000)

    try {
      const capture = await startVoiceCapture(newRecording.controller.signal)
      
      window.clearTimeout(newRecording.timeout)
      newRecording.capture = capture
      
      setState(prev => ({ ...prev, isOpening: false, isListening: true }))
      vibrate([50, 50, 50]) // Double vibration to confirm listening
      toast.success("Listening... Speak now!", { duration: 2000 })

      // Auto-stop after recording duration
      newRecording.timeout = window.setTimeout(() => {
        finishRecording(newRecording)
      }, RECORDING_MS)

    } catch (error) {
      window.clearTimeout(newRecording.timeout)
      setRecording(null)
      
      const errorMessage = error instanceof DOMException && error.name === "NotAllowedError"
        ? "Microphone permission denied"
        : "Could not access microphone"
      
      setState(prev => ({ ...prev, isOpening: false, error: errorMessage }))
      toast.error(errorMessage)
      vibrate(200) // Long vibration for error
    }
  }, [canUseVoice, recording, state.language, vibrate])

  // Finish recording and transcribe
  const finishRecording = useCallback(async (recordingToFinish: Recording) => {
    if (!recordingToFinish.capture) return

    const capture = recordingToFinish.capture
    recordingToFinish.capture = undefined
    window.clearTimeout(recordingToFinish.timeout)

    setState(prev => ({ ...prev, isListening: false, isTranscribing: true }))
    vibrate(100) // Vibration on stop

    try {
      const audio = await capture.finish()
      
      if (audio.size) {
        toast.info("Transcribing...", { duration: 1500 })
        const text = await assistantApi.transcribe(
          audio, 
          recordingToFinish.language, 
          recordingToFinish.controller.signal
        )
        
        if (text) {
          onTranscript(text.slice(0, 320))
          vibrate([50, 50]) // Success vibration
          toast.success("Got it! Processing your request...", { duration: 2000 })
        } else {
          setState(prev => ({ ...prev, error: "No speech detected" }))
          toast.warning("No speech detected. Try again!")
          vibrate(200)
        }
      } else {
        setState(prev => ({ ...prev, error: "No audio recorded" }))
        toast.warning("No audio recorded. Try again!")
      }
    } catch (error) {
      const message = extractErrorMessage(error, "Transcription failed")
      setState(prev => ({ ...prev, error: message }))
      toast.error(message)
      vibrate(200)
    } finally {
      setRecording(null)
      setState(prev => ({ ...prev, isTranscribing: false }))
    }
  }, [onTranscript, vibrate])

  // Stop listening
  const stopListening = useCallback(() => {
    if (!recording) return
    
    if (state.isOpening) {
      // Cancel opening
      window.clearTimeout(recording.timeout)
      recording.controller.abort()
      setRecording(null)
      setState(prev => ({ ...prev, isOpening: false }))
      vibrate(50)
    } else {
      // Finish recording
      finishRecording(recording)
    }
  }, [recording, state.isOpening, finishRecording, vibrate])

  // Toggle listening state
  const toggleListening = useCallback(() => {
    if (state.isListening || state.isOpening) {
      stopListening()
    } else {
      startListening()
    }
  }, [state.isListening, state.isOpening, stopListening, startListening])

  // Speak text aloud
  const speak = useCallback((text: string) => {
    if (!state.readRepliesEnabled || !canSpeak) return

    // Cancel any ongoing speech
    if (utterance) {
      window.speechSynthesis.cancel()
    }

    const newUtterance = new SpeechSynthesisUtterance(text)
    newUtterance.lang = /[\u0900-\u097f]/.test(text) ? "hi-IN" : "en-IN"
    newUtterance.rate = 0.9
    newUtterance.pitch = 1.0
    
    newUtterance.onstart = () => {
      setState(prev => ({ ...prev, isSpeaking: true }))
    }
    
    newUtterance.onend = () => {
      setState(prev => ({ ...prev, isSpeaking: false }))
      setUtterance(null)
    }
    
    newUtterance.onerror = () => {
      setState(prev => ({ ...prev, isSpeaking: false }))
      setUtterance(null)
    }
    
    setUtterance(newUtterance)
    window.speechSynthesis.speak(newUtterance)
  }, [state.readRepliesEnabled, canSpeak, utterance])

  // Stop speaking
  const stopSpeaking = useCallback(() => {
    if (utterance && canSpeak) {
      window.speechSynthesis.cancel()
      setUtterance(null)
      setState(prev => ({ ...prev, isSpeaking: false }))
    }
  }, [utterance, canSpeak])

  // Change language
  const setLanguage = useCallback((language: VoiceLanguage) => {
    setState(prev => ({ ...prev, language }))
  }, [])

  // Toggle read replies
  const toggleReadReplies = useCallback(() => {
    setState(prev => {
      const newEnabled = !prev.readRepliesEnabled
      if (!newEnabled) {
        stopSpeaking()
      }
      return { ...prev, readRepliesEnabled: newEnabled }
    })
  }, [stopSpeaking])

  // Stop all voice activities
  const stopAll = useCallback(() => {
    stopListening()
    stopSpeaking()
  }, [stopListening, stopSpeaking])

  return {
    // State
    isListening: state.isListening,
    isTranscribing: state.isTranscribing,
    isOpening: state.isOpening,
    isSpeaking: state.isSpeaking,
    isVoiceActive: state.isListening || state.isTranscribing || state.isOpening,
    error: state.error,
    language: state.language,
    readRepliesEnabled: state.readRepliesEnabled,
    
    // Capabilities
    canUseVoice,
    canSpeak,
    availableLanguages,
    
    // Actions
    startListening,
    stopListening,
    toggleListening,
    speak,
    stopSpeaking,
    setLanguage,
    toggleReadReplies,
    stopAll,
    
    // Status text for UI
    statusText: state.isOpening
      ? "Opening microphone... Allow access if prompted"
      : state.isListening
      ? "Listening... Tap again when done"
      : state.isTranscribing
      ? "Transcribing your command..."
      : state.isSpeaking
      ? "Reading reply aloud..."
      : null,
  }
}
