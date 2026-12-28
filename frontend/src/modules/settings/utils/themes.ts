// Keep preset IDs stable: they are persisted in the existing ui-storage preference.
export const themePresets = [
  { id: "system", name: "System", description: "Follow your device", mode: "system" },
  { id: "light", name: "Classic Light", description: "Clean blue & white", mode: "light" },
  { id: "dark", name: "Classic Dark", description: "Slate & cool blue", mode: "dark" },
  { id: "ocean", name: "Ocean", description: "Blue to teal", mode: "light" },
  { id: "forest", name: "Forest", description: "Emerald to jade", mode: "light" },
  { id: "violet", name: "Violet", description: "Indigo to orchid", mode: "light" },
  { id: "sunset", name: "Sunset", description: "Copper to rose", mode: "light" },
  { id: "midnight", name: "Midnight", description: "Navy to violet", mode: "dark" },
  { id: "aurora", name: "Aurora", description: "Deep teal to emerald", mode: "dark" },
] as const

export type Theme = typeof themePresets[number]["id"]
export type ColorMode = "light" | "dark"

export function normalizeTheme(value: unknown): Theme {
  return themePresets.find(preset => preset.id === value)?.id ?? "system"
}

export function resolveTheme(theme: Theme, systemDark: boolean): ColorMode {
  const mode = themePresets.find(preset => preset.id === theme)?.mode
  return mode === "dark" || (mode === "system" && systemDark) ? "dark" : "light"
}

export function applyTheme(root: HTMLElement, preference: unknown, systemDark: boolean) {
  const theme = normalizeTheme(preference)
  const mode = resolveTheme(theme, systemDark)
  root.dataset.theme = theme
  root.dataset.colorMode = mode
  root.classList.toggle("dark", mode === "dark")
}
