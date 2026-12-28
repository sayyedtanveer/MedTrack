import type { ReportFilterKind } from "./reportCatalog"

export interface ReportFilters {
  from: string
  to: string
  months: string
  threshold: string
  period: "daily" | "weekly" | "monthly"
}

export const localDate = (date: Date) =>
  `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`

export function defaultFilters(kind: ReportFilterKind, initial?: URLSearchParams): ReportFilters {
  const now = new Date()
  const start = new Date(now)
  start.setDate(now.getDate() - 30)
  const safeDate = (value: string | null | undefined, fallback: string) =>
    value && /^\d{4}-\d{2}-\d{2}$/.test(value) && Number.isFinite(Date.parse(value)) ? value : fallback
  return {
    from: safeDate(initial?.get("date_from"), kind === "profit-range" ? "" : localDate(start)),
    to: safeDate(initial?.get("date_to"), kind === "profit-range" ? "" : localDate(now)),
    months: "6",
    threshold: "10",
    period: "daily",
  }
}

export function filtersValid(kind: ReportFilterKind, filters: ReportFilters): boolean {
  if (kind === "range" || kind === "output") return !!filters.from && !!filters.to && filters.from <= filters.to
  if (kind === "profit-range") return !filters.from || !filters.to || filters.from <= filters.to
  if (kind === "as-of") return !!filters.to
  if (kind === "threshold") return filters.threshold !== "" && Number(filters.threshold) >= 0 && Number(filters.threshold) <= 100
  if (kind === "months") return Number(filters.months) >= 1 && Number(filters.months) <= 24
  return true
}

export function apiReportParams(kind: ReportFilterKind, filters: ReportFilters): Record<string, string | number> {
  switch (kind) {
    case "range": return { date_from: filters.from, date_to: filters.to }
    case "output": return { date_from: filters.from, date_to: filters.to, period: filters.period }
    case "profit-range": return { ...(filters.from ? { from_date: filters.from } : {}), ...(filters.to ? { to_date: filters.to } : {}) }
    case "as-of": return { as_of: filters.to }
    case "threshold": return { threshold_pct: Number(filters.threshold) }
    case "months": return { months: Number(filters.months) }
    default: return {}
  }
}
