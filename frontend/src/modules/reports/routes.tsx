/** Reports routes, including previously missing detailed production reports. */
import { lazy, Suspense } from "react"
import type { RouteObject } from "react-router-dom"
import { getRolesForModule } from "@/lib/roles.config"
import { ProtectedRoute } from "@/app/routes/ProtectedRoute"

const ManufacturingKPIsPage = lazy(() => import("./pages/ManufacturingKPIsPage"))
const ReportsPage = lazy(() => import("./pages/ReportsPage"))
const PageLoading = () => <div className="p-8 flex items-center justify-center">Loading report…</div>
const reportsRoles = getRolesForModule("reports")

export const reportsRoutes: RouteObject[] = [
  {
    path: "reports/manufacturing-kpis",
    element: (
      <ProtectedRoute allowedRoles={reportsRoles}>
        <Suspense fallback={<PageLoading />}><ManufacturingKPIsPage /></Suspense>
      </ProtectedRoute>
    ),
  },
  ...["cycle-time", "qc-rate", "output", "material-variance"].map(report => ({
    path: `reports/production/${report}`,
    element: (
      <ProtectedRoute allowedRoles={reportsRoles}>
        <Suspense fallback={<PageLoading />}><ReportsPage initialModule="production" initialReport={report} /></Suspense>
      </ProtectedRoute>
    ),
  })),
]
