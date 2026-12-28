import React from "react"
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { initializeTheme, useUIStore } from "@/app/store/uiStore"
import { ResponsiveDataList } from "@/components/shared/ResponsiveDataList"
import { ThemePicker } from "@/modules/settings/components/ThemePicker"
import { applyTheme, normalizeTheme, resolveTheme, themePresets } from "@/modules/settings/utils/themes"

let systemDark = false
let changeListener: (() => void) | undefined
let dispose: (() => void) | undefined

beforeEach(() => {
  systemDark = false
  changeListener = undefined
  vi.stubGlobal("matchMedia", vi.fn(() => ({
    get matches() { return systemDark },
    addEventListener: (_event: string, listener: () => void) => { changeListener = listener },
    removeEventListener: () => { changeListener = undefined },
  })))
  localStorage.removeItem("ui-storage")
  useUIStore.setState({ theme: "system" })
})

afterEach(() => {
  cleanup()
  dispose?.()
  dispose = undefined
  document.documentElement.classList.remove("dark")
  delete document.documentElement.dataset.theme
  delete document.documentElement.dataset.colorMode
  vi.unstubAllGlobals()
  localStorage.removeItem("ui-storage")
})

describe("workspace appearance", () => {
  it("supports every unique preset and preserves the previous light/dark/system choices", () => {
    expect(new Set(themePresets.map(theme => theme.id)).size).toBe(themePresets.length)
    for (const preset of themePresets) {
      expect(normalizeTheme(preset.id)).toBe(preset.id)
      expect(resolveTheme(preset.id, false)).toBe(preset.mode === "dark" ? "dark" : "light")
      expect(resolveTheme(preset.id, true)).toBe(preset.mode === "light" ? "light" : "dark")
    }
    expect(normalizeTheme("invalid-preset")).toBe("system")
    expect(normalizeTheme(undefined)).toBe("system")
  })

  it("applies stored theme globally and follows device changes only in System mode", () => {
    useUIStore.getState().setTheme("dark")
    dispose = initializeTheme()
    expect(document.documentElement.classList.contains("dark")).toBe(true)
    expect(document.documentElement.dataset.theme).toBe("dark")
    useUIStore.getState().setTheme("ocean")
    expect(document.documentElement.classList.contains("dark")).toBe(false)
    systemDark = true
    changeListener?.()
    expect(document.documentElement.dataset.colorMode).toBe("light")
    useUIStore.getState().setTheme("system")
    expect(document.documentElement.dataset.colorMode).toBe("dark")
    systemDark = false
    changeListener?.()
    expect(document.documentElement.classList.contains("dark")).toBe(false)
    useUIStore.getState().setTheme("midnight")
    expect(document.documentElement.dataset.colorMode).toBe("dark")
    expect(document.documentElement.dataset.theme).toBe("midnight")
    expect(JSON.parse(localStorage.getItem("ui-storage")!).state.theme).toBe("midnight")
  })

  it("rehydrates the saved preference and falls back safely from old invalid values", async () => {
    localStorage.setItem("ui-storage", JSON.stringify({ state: { theme: "aurora", isSidebarOpen: false }, version: 0 }))
    const sidebar = useUIStore.getState().isSidebarOpen
    await useUIStore.persist.rehydrate()
    expect(useUIStore.getState().theme).toBe("aurora")
    expect(useUIStore.getState().isSidebarOpen).toBe(sidebar)
    localStorage.setItem("ui-storage", JSON.stringify({ state: { theme: "unknown" }, version: 0 }))
    await useUIStore.persist.rehydrate()
    expect(useUIStore.getState().theme).toBe("system")
    applyTheme(document.documentElement, "unknown", true)
    expect(document.documentElement.dataset.theme).toBe("system")
    expect(document.documentElement.classList.contains("dark")).toBe(true)
  })

  it("shows previews, applies the selected preset immediately and allows closing the picker", () => {
    dispose = initializeTheme()
    const onOpenChange = vi.fn()
    render(<ThemePicker open onOpenChange={onOpenChange} />)
    expect(screen.getByRole("dialog", { name: "Appearance" })).toBeTruthy()
    for (const preset of themePresets) {
      expect(screen.getByRole("button", { name: new RegExp(preset.name) })).toBeTruthy()
    }
    const aurora = screen.getByRole("button", { name: /Aurora/ })
    act(() => fireEvent.click(aurora))
    expect(aurora.getAttribute("aria-pressed")).toBe("true")
    expect(document.documentElement.dataset.theme).toBe("aurora")
    expect(document.documentElement.classList.contains("dark")).toBe(true)
    fireEvent.click(screen.getByRole("button", { name: "Done" }))
    expect(onOpenChange).toHaveBeenCalledWith(false)
  })

  it("keeps alternating data rows theme-aware, including supplier lists", () => {
    const { container } = render(
      <ResponsiveDataList
        data={[{ id: "1", name: "Supplier A" }, { id: "2", name: "Supplier B" }]}
        columns={[{ key: "name", header: "Name", cell: record => record.name }]}
        getRowKey={record => record.id}
        renderMobileCard={record => <div>{record.name}</div>}
      />
    )
    const rows = container.querySelectorAll("tbody tr")
    expect(rows.length).toBe(2)
    rows.forEach(row => {
      expect(row.classList.contains("odd:bg-card")).toBe(true)
      expect(row.classList.contains("even:bg-muted/50")).toBe(true)
      expect(row.classList.contains("odd:bg-white")).toBe(false)
    })
  })

})
