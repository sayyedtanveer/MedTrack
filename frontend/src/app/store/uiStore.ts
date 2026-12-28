import { create } from "zustand"
import { persist } from "zustand/middleware"
import { applyTheme, normalizeTheme, type Theme } from "@/modules/settings/utils/themes"

interface UIState {
  isSidebarOpen: boolean
  theme: Theme
  pendingSyncCount: number
  toggleSidebar: () => void
  setSidebarOpen: (isOpen: boolean) => void
  setTheme: (theme: Theme) => void
  incrementSyncQueue: () => void
  clearSyncQueue: () => void
}

export const useUIStore = create<UIState>()(
  persist(
    (set) => ({
      isSidebarOpen: typeof window === "undefined" ? true : window.innerWidth >= 768,
      theme: "system",
      pendingSyncCount: 0,
      toggleSidebar: () => set((state) => ({ isSidebarOpen: !state.isSidebarOpen })),
      setSidebarOpen: (isOpen) => set({ isSidebarOpen: isOpen }),
      setTheme: (theme) => set({ theme: normalizeTheme(theme) }),
      incrementSyncQueue: () => set((state) => ({ pendingSyncCount: state.pendingSyncCount + 1 })),
      clearSyncQueue: () => set({ pendingSyncCount: 0 }),
    }),
    {
      name: "ui-storage",
      merge: (persisted, current) => ({
        ...current,
        theme: normalizeTheme((persisted as Partial<UIState> | undefined)?.theme),
      }),
      partialize: (state) => ({ theme: state.theme }), // Only persist theme, not sidebar state or sync count
    }
  )
)

/** Install once at startup, before the first React render. Works on every route,
 * including login and external portals, and follows live OS changes in System mode. */
export function initializeTheme() {
  const preference = window.matchMedia?.("(prefers-color-scheme: dark)")
  const sync = () => applyTheme(document.documentElement, useUIStore.getState().theme, preference?.matches ?? false)
  sync()
  const unsubscribe = useUIStore.subscribe((state, previous) => {
    if (state.theme !== previous.theme) sync()
  })
  const onSystemChange = () => {
    if (useUIStore.getState().theme === "system") sync()
  }
  preference?.addEventListener?.("change", onSystemChange)
  return () => {
    unsubscribe()
    preference?.removeEventListener?.("change", onSystemChange)
  }
}
