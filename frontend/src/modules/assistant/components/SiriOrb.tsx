import { type ReactNode } from "react"
import { SiriWaveform } from "./SiriWaveform"

interface SiriOrbProps {
  isListening: boolean
  isOpening: boolean
  onTap: () => void
}

/**
 * 3D Siri-like orb with rotating animation
 * Shows when assistant is active
 */
export function SiriOrb({ isListening, isOpening, onTap }: SiriOrbProps): ReactNode {
  return (
    <div className="flex flex-col items-center justify-center gap-4 p-8">
      {/* 3D Orb Container */}
      <button
        onClick={onTap}
        className={`
          group relative flex h-48 w-48 items-center justify-center rounded-full
          transition-all duration-300
          ${isListening || isOpening ? "scale-110" : "scale-100 hover:scale-105"}
        `}
        aria-label={isListening ? "Listening - Tap to stop" : "Tap to start voice input"}
      >
        {/* Background glow */}
        <div 
          className={`
            absolute inset-0 rounded-full blur-3xl transition-all duration-500
            ${isListening 
              ? "bg-gradient-to-r from-red-500 via-purple-500 to-pink-500 opacity-70 animate-pulse" 
              : isOpening
              ? "bg-gradient-to-r from-blue-500 via-purple-500 to-blue-500 opacity-50 animate-pulse"
              : "bg-gradient-to-r from-blue-500 via-purple-500 to-pink-500 opacity-30"
            }
          `}
        />
        
        {/* Rotating rings */}
        <div className={`
          absolute inset-4 rounded-full border-2 transition-all duration-1000
          ${isListening 
            ? "animate-spin border-red-400" 
            : "animate-spin-slow border-blue-400/30"
          }
        `} 
        style={{ animationDuration: isListening ? "2s" : "8s" }}
        />
        
        <div className={`
          absolute inset-8 rounded-full border-2 transition-all duration-1000
          ${isListening 
            ? "animate-spin-reverse border-purple-400" 
            : "animate-spin-slow-reverse border-purple-400/30"
          }
        `}
        style={{ animationDuration: isListening ? "3s" : "10s" }}
        />

        {/* Siri Waveform */}
        <div className="relative z-10">
          <SiriWaveform 
            isListening={isListening || isOpening} 
            amplitude={isListening ? 1.5 : 0.8}
          />
        </div>

        {/* Center gradient orb */}
        <div 
          className={`
            absolute h-24 w-24 rounded-full transition-all duration-300
            ${isListening 
              ? "bg-gradient-to-br from-red-500 to-pink-600 shadow-[0_0_60px_rgba(239,68,68,0.8)]" 
              : isOpening
              ? "bg-gradient-to-br from-blue-500 to-purple-600 shadow-[0_0_40px_rgba(59,130,246,0.6)] animate-pulse"
              : "bg-gradient-to-br from-blue-500 to-purple-600 shadow-[0_0_30px_rgba(147,51,234,0.5)]"
            }
          `}
        />
      </button>

      {/* Status Text */}
      <div className="text-center">
        {isListening && (
          <p className="animate-pulse text-lg font-semibold text-red-600 dark:text-red-400">
            🎤 Listening... Speak now!
          </p>
        )}
        {isOpening && !isListening && (
          <p className="animate-pulse text-lg font-semibold text-blue-600 dark:text-blue-400">
            🔓 Opening microphone...
          </p>
        )}
        {!isListening && !isOpening && (
          <p className="text-lg font-medium text-gray-600 dark:text-gray-400">
            Tap to speak
          </p>
        )}
      </div>

      {/* Add custom animations */}
      <style dangerouslySetInnerHTML={{ __html: `
        @keyframes spin-slow {
          from { transform: rotate(0deg); }
          to { transform: rotate(360deg); }
        }
        @keyframes spin-slow-reverse {
          from { transform: rotate(360deg); }
          to { transform: rotate(0deg); }
        }
        @keyframes spin-reverse {
          from { transform: rotate(360deg); }
          to { transform: rotate(0deg); }
        }
        .animate-spin-slow {
          animation: spin-slow 8s linear infinite;
        }
        .animate-spin-slow-reverse {
          animation: spin-slow-reverse 10s linear infinite;
        }
        .animate-spin-reverse {
          animation: spin-reverse 2s linear infinite;
        }
      `}} />
    </div>
  )
}
