import { type ReactNode } from "react"
import { Sparkles } from "lucide-react"
import { Button } from "@/components/ui/button"

interface FloatingAssistantButtonProps {
  onClick: () => void
  isListening?: boolean
}

/**
 * Siri-like floating assistant button with pulsing animation
 * Optimized for mobile touch interaction
 */
export function FloatingAssistantButton({ onClick, isListening = false }: FloatingAssistantButtonProps): ReactNode {
  return (
    <Button
      onClick={onClick}
      className={`
        group fixed bottom-20 left-1/2 z-50 -translate-x-1/2
        h-16 w-16 rounded-full
        bg-gradient-to-r from-blue-600 via-purple-600 to-pink-600
        shadow-2xl
        transition-all duration-300
        hover:scale-110 hover:shadow-[0_0_40px_rgba(59,130,246,0.6)]
        active:scale-95
        md:bottom-6 md:left-auto md:right-6 md:translate-x-0
        ${isListening ? "animate-pulse scale-110 shadow-[0_0_60px_rgba(239,68,68,0.8)]" : ""}
      `}
      aria-label={isListening ? "Listening - Tap to stop" : "Open AI Assistant"}
    >
      {/* Ripple effect for listening state */}
      {isListening && (
        <div className="absolute inset-0 rounded-full bg-red-500 opacity-30 animate-ping" />
      )}
      
      {/* Icon */}
      <Sparkles 
        className={`h-8 w-8 text-white transition-transform ${
          isListening ? "animate-spin" : "animate-pulse"
        }`}
        aria-hidden="true" 
      />
      
      {/* Glow effect */}
      <div 
        className={`
          absolute -inset-2 -z-10 rounded-full blur-xl
          bg-gradient-to-r from-blue-500 via-purple-500 to-pink-500
          opacity-50 transition-opacity
          ${isListening ? "opacity-80" : "opacity-50"}
        `}
      />
    </Button>
  )
}
