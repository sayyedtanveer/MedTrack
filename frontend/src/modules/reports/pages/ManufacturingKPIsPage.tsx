import ReportsPage from "./ReportsPage"

// Keep the existing Manufacturing KPIs bookmark and navigation entry.
export default function ManufacturingKPIsPage() {
  return <ReportsPage initialModule="production" initialReport="manufacturing-kpis" />
}
