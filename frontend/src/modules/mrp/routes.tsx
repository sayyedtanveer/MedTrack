import { lazy, Suspense } from "react"
import { RouteObject } from "react-router-dom"
const CapacityLoadChart = lazy(() => import("./pages/CapacityLoadChart"))
const MRPDashboard = lazy(() => import("./pages/MRPDashboard"))

const PageLoading = () => <div className="p-8 flex items-center justify-center">Loading...</div>

export const mrpRoutes: RouteObject[] = [
  { path: "mrp", element: <Suspense fallback={<PageLoading />}><MRPDashboard /></Suspense> },
  { path: "mrp/capacity", element: <Suspense fallback={<PageLoading />}><CapacityLoadChart /></Suspense> },
]
