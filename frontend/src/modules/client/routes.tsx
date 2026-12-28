import { lazy, Suspense } from "react"
import type { RouteObject } from "react-router-dom"
import ClientLayout from "./components/ClientLayout"
import ClientProtectedRoute from "./components/ClientProtectedRoute"
const ClientDashboard = lazy(() => import("./pages/ClientDashboard"))
const ClientLogin = lazy(() => import("./pages/ClientLogin"))
const ClientNewOrder = lazy(() => import("./pages/ClientNewOrder"))
const CreditStatus = lazy(() => import("./pages/CreditStatus"))
const InvoicesList = lazy(() => import("./pages/InvoicesList"))
const OrderDetail = lazy(() => import("./pages/OrderDetail"))
const OrdersList = lazy(() => import("./pages/OrdersList"))
const Profile = lazy(() => import("./pages/Profile"))
const Reorder = lazy(() => import("./pages/Reorder"))
const Support = lazy(() => import("./pages/Support"))

const PageLoading = () => <div className="p-8 flex items-center justify-center">Loading...</div>

export const clientRoutes: RouteObject[] = [
  {
    path: "/client/login",
    element: <Suspense fallback={<PageLoading />}><ClientLogin /></Suspense>,
  },
  {
    path: "/client",
    element: <ClientProtectedRoute />,
    children: [
      {
        element: <ClientLayout />,
        children: [
          { index: true, element: <Suspense fallback={<PageLoading />}><ClientDashboard /></Suspense> },
          { path: "orders", element: <Suspense fallback={<PageLoading />}><OrdersList /></Suspense> },
          { path: "orders/new", element: <Suspense fallback={<PageLoading />}><ClientNewOrder /></Suspense> },
          { path: "orders/:id", element: <Suspense fallback={<PageLoading />}><OrderDetail /></Suspense> },
          { path: "invoices", element: <Suspense fallback={<PageLoading />}><InvoicesList /></Suspense> },
          { path: "reorder", element: <Suspense fallback={<PageLoading />}><Reorder /></Suspense> },
          { path: "credit", element: <Suspense fallback={<PageLoading />}><CreditStatus /></Suspense> },
          { path: "profile", element: <Suspense fallback={<PageLoading />}><Profile /></Suspense> },
          { path: "support", element: <Suspense fallback={<PageLoading />}><Support /></Suspense> },
        ],
      },
    ],
  },
]
