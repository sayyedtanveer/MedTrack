import { lazy, Suspense } from "react"
import { RouteObject } from "react-router-dom"
import { ProtectedRoute } from "@/app/routes/ProtectedRoute"
const ProcurementHubPage = lazy(() => import("./pages/ProcurementHubPage"))
const SuppliersListPage = lazy(() => import("./pages/SuppliersListPage"))
const PurchaseOrdersPage = lazy(() => import("./pages/PurchaseOrdersPage"))
const PurchaseOrderDetailPage = lazy(() => import("./pages/PurchaseOrderDetailPage"))
const GrnPage = lazy(() => import("./pages/GrnPage"))
const QualityModulePage = lazy(() => import("./pages/QualityModulePage"))
const MaterialRequestsPage = lazy(() => import("./pages/MaterialRequestsPage"))
const SubcontractListPage = lazy(() => import("./pages/SubcontractListPage"))
const SubcontractOrderDetailPage = lazy(() => import("./pages/SubcontractOrderDetailPage"))
const SupplierPortalPage = lazy(() => import("./pages/SupplierPortalPage"))
const SupplierPortalPoDetailPage = lazy(() => import("./pages/SupplierPortalPoDetailPage"))
const SupplierPortalProfilePage = lazy(() => import("./pages/SupplierPortalProfilePage"))
const SupplierPortalInvoicesPage = lazy(() => import("./pages/SupplierPortalInvoicesPage"))
const SupplierPortalInvoiceCreatePage = lazy(() => import("./pages/SupplierPortalInvoiceCreatePage"))
const SupplierPortalPaymentsPage = lazy(() => import("./pages/SupplierPortalPaymentsPage"))
const SupplierPortalQuotationsPage = lazy(() => import("./pages/SupplierPortalQuotationsPage"))
const SupplierPortalQuotationDetailPage = lazy(() => import("./pages/SupplierPortalQuotationDetailPage"))
const SupplierPortalReceiptsPage = lazy(() => import("./pages/SupplierPortalReceiptsPage"))
const RFQListPage = lazy(() => import("./pages/RFQListPage"))
const RFQCreatePage = lazy(() => import("./pages/RFQCreatePage"))
const RFQDetailPage = lazy(() => import("./pages/RFQDetailPage"))
const SupplierPerformancePage = lazy(() => import("./pages/SupplierPerformancePage"))
const ProcurementDashboardPage = lazy(() => import("./pages/ProcurementDashboardPage"))
const ProcurementPricingPage = lazy(() => import("./pages/ProcurementPricingPage").then((module) => ({ default: module.ProcurementPricingPage })))
const CostApprovalDashboard = lazy(() => import("./pages/CostApprovalDashboard"))


const PageLoading = () => <div className="p-8 flex items-center justify-center">Loading...</div>

export const procurementRoutes: RouteObject[] = [
  { path: "procurement", element: <Suspense fallback={<PageLoading />}><ProcurementDashboardPage /></Suspense> },
  { path: "procurement/dashboard", element: <Suspense fallback={<PageLoading />}><ProcurementDashboardPage /></Suspense> },
  { path: "procurement/system-map", element: <Suspense fallback={<PageLoading />}><ProcurementHubPage /></Suspense> },
  { path: "procurement/pricing", element: <Suspense fallback={<PageLoading />}><ProcurementPricingPage /></Suspense> },
  { path: "procurement/cost-approvals", element: <Suspense fallback={<PageLoading />}><CostApprovalDashboard /></Suspense> },
  { path: "procurement/suppliers", element: <Suspense fallback={<PageLoading />}><SuppliersListPage /></Suspense> },
  { path: "procurement/purchase-orders", element: <Suspense fallback={<PageLoading />}><PurchaseOrdersPage /></Suspense> },
  { path: "procurement/purchase-orders/:poId", element: <Suspense fallback={<PageLoading />}><PurchaseOrderDetailPage /></Suspense> },
  { path: "procurement/grn", element: <Suspense fallback={<PageLoading />}><GrnPage /></Suspense> },
  { path: "procurement/quality", element: <Suspense fallback={<PageLoading />}><QualityModulePage /></Suspense> },
  { path: "procurement/mrp", element: <Suspense fallback={<PageLoading />}><MaterialRequestsPage /></Suspense> },
  { path: "procurement/subcontract", element: <Suspense fallback={<PageLoading />}><SubcontractListPage /></Suspense> },
  { path: "procurement/subcontract/:orderId", element: <Suspense fallback={<PageLoading />}><SubcontractOrderDetailPage /></Suspense> },
  // ── RFQ ──────────────────────────────────────────────────────────────
  { path: "procurement/rfq", element: <Suspense fallback={<PageLoading />}><RFQListPage /></Suspense> },
  { path: "procurement/rfq/new", element: <Suspense fallback={<PageLoading />}><RFQCreatePage /></Suspense> },
  { path: "procurement/rfq/:rfqId", element: <Suspense fallback={<PageLoading />}><RFQDetailPage /></Suspense> },
  // ── Supplier performance ──────────────────────────────────────────────
  { path: "procurement/supplier-performance", element: <Suspense fallback={<PageLoading />}><SupplierPerformancePage /></Suspense> },
  // ── Supplier portal ───────────────────────────────────────────────────
  {
    path: "supplier-portal",
    element: (
      <ProtectedRoute allowedRoles={["SUPPLIER"]}>
        <Suspense fallback={<PageLoading />}><SupplierPortalPage /></Suspense>
      </ProtectedRoute>
    ),
  },
  {
    path: "supplier-portal/po/:poId",
    element: (
      <ProtectedRoute allowedRoles={["SUPPLIER"]}>
        <Suspense fallback={<PageLoading />}><SupplierPortalPoDetailPage /></Suspense>
      </ProtectedRoute>
    ),
  },
  {
    path: "supplier-portal/profile",
    element: (
      <ProtectedRoute allowedRoles={["SUPPLIER"]}>
        <Suspense fallback={<PageLoading />}><SupplierPortalProfilePage /></Suspense>
      </ProtectedRoute>
    ),
  },
  {
    path: "supplier-portal/quotations",
    element: (
      <ProtectedRoute allowedRoles={["SUPPLIER"]}>
        <Suspense fallback={<PageLoading />}><SupplierPortalQuotationsPage /></Suspense>
      </ProtectedRoute>
    ),
  },
  {
    path: "supplier-portal/quotations/:quotationId",
    element: (
      <ProtectedRoute allowedRoles={["SUPPLIER"]}>
        <Suspense fallback={<PageLoading />}><SupplierPortalQuotationDetailPage /></Suspense>
      </ProtectedRoute>
    ),
  },
  {
    path: "supplier-portal/receipts",
    element: (
      <ProtectedRoute allowedRoles={["SUPPLIER"]}>
        <Suspense fallback={<PageLoading />}><SupplierPortalReceiptsPage /></Suspense>
      </ProtectedRoute>
    ),
  },
  {
    path: "supplier-portal/invoices",
    element: (
      <ProtectedRoute allowedRoles={["SUPPLIER"]}>
        <Suspense fallback={<PageLoading />}><SupplierPortalInvoicesPage /></Suspense>
      </ProtectedRoute>
    ),
  },
  {
    path: "supplier-portal/invoices/new",
    element: (
      <ProtectedRoute allowedRoles={["SUPPLIER"]}>
        <Suspense fallback={<PageLoading />}><SupplierPortalInvoiceCreatePage /></Suspense>
      </ProtectedRoute>
    ),
  },
  {
    path: "supplier-portal/payments",
    element: (
      <ProtectedRoute allowedRoles={["SUPPLIER"]}>
        <Suspense fallback={<PageLoading />}><SupplierPortalPaymentsPage /></Suspense>
      </ProtectedRoute>
    ),
  },
]
