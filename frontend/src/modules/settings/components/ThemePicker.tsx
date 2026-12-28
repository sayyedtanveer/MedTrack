import { useEffect, useRef, useState } from "react"
import { Check, Palette } from "lucide-react"
import { useUIStore } from "@/app/store/uiStore"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { resolveTheme, themePresets } from "../utils/themes"
import { cn } from "@/lib/utils"

export function ThemePicker({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const theme = useUIStore(state => state.theme)
  const setTheme = useUIStore(state => state.setTheme)
  const [systemDark, setSystemDark] = useState(() => window.matchMedia?.("(prefers-color-scheme: dark)").matches ?? false)
  const selectedButton = useRef<HTMLButtonElement | null>(null)

  useEffect(() => {
    if (!open) return
    const media = window.matchMedia?.("(prefers-color-scheme: dark)")
    const sync = () => setSystemDark(media?.matches ?? false)
    sync()
    media?.addEventListener?.("change", sync)
    return () => media?.removeEventListener?.("change", sync)
  }, [open])

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent onOpenAutoFocus={(event) => {
        if (selectedButton.current) {
          event.preventDefault()
          selectedButton.current.focus()
        }
      }} className="flex max-h-[calc(100dvh-2rem)] w-[calc(100%-1.5rem)] max-w-[760px] flex-col gap-4 overflow-hidden rounded-2xl bg-card p-4 sm:p-6">
        <DialogHeader className="shrink-0 pr-6">
          <DialogTitle className="flex items-center gap-2 text-xl"><Palette className="h-5 w-5 text-primary" /> Appearance</DialogTitle>
          <DialogDescription>Choose your workspace theme. Changes apply instantly and are saved on this device.</DialogDescription>
        </DialogHeader>
        <div aria-label="Workspace theme" role="group" className="grid min-h-0 grid-cols-2 gap-3 overflow-y-auto p-1 sm:grid-cols-3">
          {themePresets.map(preset => {
            const selected = theme === preset.id
            return (
              <button
                key={preset.id}
                ref={selected ? selectedButton : undefined}
                type="button"
                aria-label={preset.name}
                aria-describedby={`theme-description-${preset.id}`}
                aria-pressed={selected}
                onClick={() => setTheme(preset.id)}
                className={cn("min-w-0 rounded-xl border bg-card p-2 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring", selected ? "border-primary ring-1 ring-primary" : "border-border hover:border-primary/60")}
              >
                {/* The preview uses the very same palette tokens as the workspace. */}
                <div className="theme-preview mb-2.5" data-theme={preset.id} data-color-mode={resolveTheme(preset.id, systemDark)} aria-hidden="true">
                  <div className="theme-preview-sidebar"><i /><i /><i /><i /></div>
                  <div className="theme-preview-main">
                    <div className="theme-preview-top"><i /><i /></div>
                    <div className="theme-preview-cards"><i /><i /></div>
                    <div className="theme-preview-table"><i /><i /><i /></div>
                  </div>
                </div>
                <div className="flex items-center justify-between gap-1">
                  <span className="truncate text-sm font-semibold text-card-foreground">{preset.name}</span>
                  {selected && <Check className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />}
                </div>
                <p id={`theme-description-${preset.id}`} className="mt-0.5 text-xs text-muted-foreground">{preset.description}</p>
              </button>
            )
          })}
        </div>
        <div className="flex shrink-0 justify-end border-t border-border pt-3">
          <Button onClick={() => onOpenChange(false)}>Done</Button>
        </div>
      </DialogContent>
    </Dialog>
  )
}

// For standalone portals without the internal ERP user menu.
export function ThemePickerButton() {
  const [open, setOpen] = useState(false)
  return (
    <>
      <Button variant="outline" size="icon" className="shrink-0 rounded-full" aria-label="Appearance" onClick={() => setOpen(true)}>
        <Palette className="h-4 w-4" />
      </Button>
      <ThemePicker open={open} onOpenChange={setOpen} />
    </>
  )
}
