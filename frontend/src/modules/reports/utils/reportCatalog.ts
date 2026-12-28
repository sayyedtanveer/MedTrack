import { ClipboardCheck, Factory, IndianRupee, Package, ShoppingCart, Truck } from "lucide-react"
import type { LucideIcon } from "lucide-react"

export type ReportModuleId = "inventory" | "production" | "sales" | "procurement" | "quality" | "finance"
export type ReportFilterKind = "none" | "range" | "output" | "as-of" | "months" | "profit-range" | "threshold"
export interface ReportDefinition {
  id: string
  title: string
  description: string
  path?: string
  filter?: ReportFilterKind
  scope: string
}
export interface ReportModule {
  id: ReportModuleId
  label: string
  icon: LucideIcon
  permission: string
  reports: ReportDefinition[]
}

// Endpoints and permission names come from the existing reporting API. Only
// reports that accept dates receive date filters.
export const reportModules: ReportModule[] = [
  { id: "inventory", label: "Inventory", icon: Package, permission: "inventory:read", reports: [
    { id: "inventory-summary", title: "Stock Summary", description: "Available stock, reservations and reorder risks.", path: "/inventory/summary", scope: "Current stock snapshot" },
    { id: "near-empty-batches", title: "Near-empty Batches", description: "Find batches with little remaining stock.", path: "/inventory/near-empty-batches", filter: "threshold", scope: "Current batch stock snapshot" },
    { id: "inventory-turnover", title: "Consumption & Turnover", description: "Material consumption and average monthly usage.", path: "/inventory/turnover", scope: "Reporting view • recorded consumption" },
  ]},
  { id: "production", label: "Production", icon: Factory, permission: "manufacturing:read", reports: [
    { id: "production-summary", title: "Work Order Summary", description: "Work order status, cycle time and quality performance.", path: "/production/summary", scope: "All work orders • rework count covers last 30 days" },
    { id: "manufacturing-kpis", title: "Manufacturing KPIs", description: "Estimated OEE, yield, scrap, rework and inventory turnover.", path: "/manufacturing-kpis", filter: "range", scope: "Selected date range" },
    { id: "production-efficiency", title: "Scrap & Efficiency", description: "Monthly scrap percentage and production quantity.", path: "/production/efficiency", scope: "Up to 12 months in reporting view" },
    { id: "cycle-time", title: "Cycle Time", description: "Average, minimum and maximum completion time by product.", path: "/production/cycle-time", filter: "range", scope: "Selected date range" },
    { id: "qc-rate", title: "QC Pass / Fail", description: "Inspection quality by product and overall pass rate.", path: "/production/qc-rate", filter: "range", scope: "Selected date range" },
    { id: "output", title: "Production Output", description: "Compare planned quantity with actual production.", path: "/production/output", filter: "output", scope: "Selected date range" },
    { id: "material-variance", title: "Material Variance", description: "Over- and under-consumption relative to plan.", path: "/production/material-variance", filter: "range", scope: "Selected date range" },
    { id: "bom-cost", title: "BOM Cost Analysis", description: "Cost composition and component hierarchy by BOM version.", scope: "Current calculated cost by selected version" },
  ]},
  { id: "sales", label: "Sales", icon: ShoppingCart, permission: "sales:read", reports: [
    { id: "sales-summary", title: "Sales Summary", description: "Order values, monthly performance and order status.", path: "/sales/summary", scope: "All orders • monthly trend covers last 6 months" },
    { id: "sales-fulfillment", title: "Sales Fulfillment", description: "Delivered orders and delivery timing by customer.", path: "/sales/fulfillment", filter: "range", scope: "Orders created in selected date range" },
    { id: "top-clients", title: "Top Clients", description: "Customer ranking by recorded sales order value.", path: "/sales/top-clients", scope: "Top 10 clients by order value" },
  ]},
  { id: "procurement", label: "Procurement", icon: Truck, permission: "procurement:read", reports: [
    { id: "procurement-summary", title: "Purchase Order Summary", description: "Purchase order pipeline and order values by status.", path: "/procurement/summary", scope: "All purchase orders" },
  ]},
  { id: "quality", label: "Quality", icon: ClipboardCheck, permission: "quality:read", reports: [
    { id: "quality-summary", title: "Inspection Results", description: "Inspection result distribution and counts.", path: "/quality/summary", scope: "All recorded inspections" },
  ]},
  { id: "finance", label: "Finance", icon: IndianRupee, permission: "report.view_financial", reports: [
    { id: "finance-summary", title: "AR / AP Summary", description: "Receivables, payables, profit and cash movement.", path: "/finance/summary", scope: "Current totals • cash flow covers 6 months" },
    { id: "finance-ar-aging", title: "AR Aging", description: "Outstanding customer invoices by days overdue.", path: "/finance/ar-aging", scope: "Outstanding receivables as of today" },
    { id: "finance-ap-aging", title: "AP Aging", description: "Outstanding supplier invoices by days overdue.", path: "/finance/ap-aging", scope: "Outstanding payables as of today" },
    { id: "finance-trial-balance", title: "Trial Balance", description: "Account debit and credit balances with reconciliation.", path: "/finance/trial-balance", filter: "as-of", scope: "As-of date" },
    { id: "finance-profit-loss", title: "Profit & Loss", description: "Income, expenses and net profit or loss.", path: "/finance/profit-loss", filter: "profit-range", scope: "Selected accounting period" },
    { id: "finance-balance-sheet", title: "Balance Sheet", description: "Assets, liabilities and equity at a point in time.", path: "/finance/balance-sheet", filter: "as-of", scope: "As-of date" },
    { id: "finance-cash-flow", title: "Cash Flow", description: "Monthly cash inflow, outflow and net movement.", path: "/finance/cash-flow", filter: "months", scope: "Selected number of months" },
  ]},
]

export function reportHref(module: ReportModuleId, report: string) {
  return `/reports?module=${module}&report=${report}`
}

export function allowedReportModules(hasPermission: (permission: string) => boolean) {
  return reportModules.filter(module => hasPermission(module.permission))
}

export function selectReport(modules: ReportModule[], moduleId: string | null, reportId: string | null) {
  const module = modules.find(item => item.id === moduleId)
    ?? modules.find(item => item.reports.some(report => report.id === reportId))
    ?? modules.find(item => item.id === "sales") ?? modules[0]
  return module ? { module, report: module.reports.find(item => item.id === reportId) ?? module.reports[0] } : undefined
}
