import { useEffect, useRef } from "react"

interface SiriWaveformProps {
  isListening: boolean
  amplitude?: number
}

/**
 * Siri-like animated waveform
 * 3D rotating effect when listening
 */
export function SiriWaveform({ isListening, amplitude = 1 }: SiriWaveformProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const animationRef = useRef<number>()
  const phaseRef = useRef(0)

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return

    const ctx = canvas.getContext("2d")
    if (!ctx) return

    const dpr = window.devicePixelRatio || 1
    const rect = canvas.getBoundingClientRect()
    
    canvas.width = rect.width * dpr
    canvas.height = rect.height * dpr
    
    ctx.scale(dpr, dpr)

    const centerX = rect.width / 2
    const centerY = rect.height / 2
    const baseRadius = 60

    function drawWave() {
      if (!ctx || !canvas) return

      const rect = canvas.getBoundingClientRect()
      ctx.clearRect(0, 0, rect.width, rect.height)

      phaseRef.current += isListening ? 0.08 : 0.02

      // Multiple concentric circles for 3D effect
      const circles = isListening ? 5 : 3
      
      for (let circle = 0; circle < circles; circle++) {
        const radius = baseRadius + circle * 15
        const opacity = isListening ? 0.6 - circle * 0.1 : 0.3 - circle * 0.08
        
        ctx.beginPath()
        
        // Create wavy circle
        for (let angle = 0; angle <= Math.PI * 2; angle += 0.1) {
          const waveAmplitude = isListening ? amplitude * 8 : 2
          const wave = Math.sin(angle * 4 + phaseRef.current + circle) * waveAmplitude
          
          const x = centerX + (radius + wave) * Math.cos(angle)
          const y = centerY + (radius + wave) * Math.sin(angle)
          
          if (angle === 0) {
            ctx.moveTo(x, y)
          } else {
            ctx.lineTo(x, y)
          }
        }
        
        ctx.closePath()
        
        // Gradient fill
        const gradient = ctx.createRadialGradient(centerX, centerY, 0, centerX, centerY, radius + 20)
        
        if (isListening) {
          gradient.addColorStop(0, `rgba(59, 130, 246, ${opacity})`)  // Blue
          gradient.addColorStop(0.5, `rgba(147, 51, 234, ${opacity})`)  // Purple
          gradient.addColorStop(1, `rgba(236, 72, 153, ${opacity})`)  // Pink
        } else {
          gradient.addColorStop(0, `rgba(59, 130, 246, ${opacity})`)
          gradient.addColorStop(1, `rgba(147, 51, 234, ${opacity})`)
        }
        
        ctx.fillStyle = gradient
        ctx.fill()
        
        // Stroke
        ctx.strokeStyle = isListening 
          ? `rgba(255, 255, 255, ${opacity + 0.2})`
          : `rgba(147, 51, 234, ${opacity + 0.1})`
        ctx.lineWidth = isListening ? 2 : 1
        ctx.stroke()
      }

      animationRef.current = requestAnimationFrame(drawWave)
    }

    drawWave()

    return () => {
      if (animationRef.current) {
        cancelAnimationFrame(animationRef.current)
      }
    }
  }, [isListening, amplitude])

  return (
    <canvas
      ref={canvasRef}
      className="h-full w-full"
      style={{ width: "200px", height: "200px" }}
    />
  )
}
