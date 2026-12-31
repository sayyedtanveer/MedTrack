import { bomService } from "@/services/bom.service"
import { deliveryService } from "@/services/delivery.service"
import { financeService } from "@/services/finance.service"
import { materialService } from "@/services/material.service"
import { productService } from "@/services/product.service"
import { clientsApi, ordersApi } from "@/services/sales.service"
import { supplyChainApi } from "@/services/supply-chain.service"
import workOrderService from "@/services/work-order.service"
import { designLibraryApi } from "@/modules/work-orders/services/designLibrary"
import { dieApi } from "@/modules/work-orders/services/dies"
import { reportHref, reportModules } from "@/modules/reports/utils/reportCatalog"
import { buildReportView, formatReportValue } from "@/modules/reports/utils/reportView"
import { apiClient } from "@/services/api-client"
import type { SearchResult } from "../types/assistantTypes"

export async function readAssistantQueue(query: string) {
  const [from, to] = query.split("/")
  const validDate = (value: string) => {
    const date = new Date(value)
    return /^\d{4}-\d{2}-\d{2}$/.test(value) && Number.isFinite(date.valueOf())
      && date.toISOString().slice(0, 10) === value
  }
  if (query && (!validDate(from) || !validDate(to ?? "") || from > to)) {
    return { text: "Ask for overdue invoices with an optional due-date range like from 2026-01-01 to 2026-01-31." }
  }
  const {items, total} = await financeService.listInvoices({
    overdue_only: true, page_size: 10, due_from: from || undefined, due_to: to,
  })
  return {
    text: [
      `Overdue customer invoices: ${total}`,
      query ? `Due dates: ${from} to ${to}` : "",
      total > items.length ? `Showing ${items.length} of ${total} records.` : "",
    ].filter(Boolean).join("\n"),
    results: items.map(invoice => ({
      id: invoice.id, label: invoice.invoice_number,
      detail: details(invoice.client_name, `Due ${invoice.due_date}`, `Balance ${formatReportValue(invoice.balance_due, "amount")}`),
      href: `/finance/invoices/${invoice.id}`,
    })),
    destination: "/finance/invoices",
  }
}

export async function readAssistantReport(actionId: string): Promise<{
  text: string
  destination?: string
  details?: { label: string; lines: string[] }[]
}> {
  const reportId = actionId.replace(/^report_/, "").replace(/_/g, "-")
  for (const module of reportModules) {
    const report = module.reports.find(item => item.id === reportId)
    if (!report?.path) continue
    const { data } = await apiClient.get<unknown>(`/reports${report.path}`)
    const view = buildReportView(report.id, data)
    const destination = reportHref(module.id, report.id)
    if (!view) return { text: `MedTrack could not read the ${report.title} response.`, destination }
    if (view.empty) return { text: `${report.title}\n${report.scope}\nNo records were returned.`, destination }
    const metrics = view.metrics.map(metric => {
      const value = formatReportValue(metric.value, metric.kind)
      return `${metric.label}: ${value}${metric.detail ? ` (${metric.detail})` : ""}`
    })
    const details = view.tables.filter(table => table.rows.length).map(table => ({
      label: `${table.title}${table.rows.length > 5 ? ` (first 5 of ${table.rows.length})` : ""}`,
      lines: table.rows.slice(0, 5).map(row => table.columns.map(column =>
        `${column.label}: ${formatReportValue(row[column.key], column.kind)}`,
      ).join(" · ")),
    }))
    const scope = report.scope === "Selected date range" ? "Default reporting period" : report.scope
    return { text: [report.title, scope, ...metrics, view.note].filter(Boolean).join("\n"), destination, details }
  }
  return { text: "That report is unavailable in the assistant." }
}

interface Destination {
  href: string
  checklist?: string[]
}

export const assistantDestinations: Record<string, Destination> = {
  sales: { href: "/sales/orders" },
  clients: { href: "/sales/clients" },
  inventory: { href: "/inventory/materials" },
  manufacturing: { href: "/work-orders" },
  procurement: { href: "/procurement/purchase-orders" },
  quality: { href: "/procurement/quality?tab=history" },
  finance: { href: "/finance/invoices" },
  bom: { href: "/bom/list" },
  products: { href: "/products" },
  deliveries: { href: "/delivery" },
  suppliers: { href: "/procurement/suppliers" },
  receipts: { href: "/procurement/grn" },
  rfqs: { href: "/procurement/rfq" },
  material_requests: { href: "/procurement/mrp" },
  supplier_invoices: { href: "/finance/supplier-invoices" },
  design_documents: { href: "/design-library" },
  dies: { href: "/dies" },
  reports: { href: "/reports" },
  planning: { href: "/mrp" },
  create_sales: {
    href: "/sales/orders/new?assistant=1",
    checklist: ["Select the customer and delivery date.", "Review the order header and create the draft.", "Add products, quantities, and prices on the order detail page."],
  },
  create_purchase: {
    href: "/procurement/purchase-orders?create=1",
    checklist: ["Select the supplier and expected delivery date.", "Add materials, quantities, and unit prices.", "Review and submit using the purchase order form."],
  },
  create_work: {
    href: "/work-orders/new?assistant=1",
    checklist: ["Go to Manufacturing → Work Orders → New Work Order.", "Select a product and BOM, then enter the quantity, priority, and dates.", "Review material availability and confirm to create the work order."],
  },
}

type SearchSource = {
  find: (query: string) => Promise<SearchResult[]>
}

const MAX_RESULTS = 6

function contains(query: string, ...fields: (string | null | undefined)[]): boolean {
  return !query || fields.some(field => field?.toLowerCase().includes(query.toLowerCase()))
}

function details(...values: (string | null | undefined)[]): string {
  return values.filter(Boolean).join(" · ")
}

function guideLink(action: string, selections: Record<string, string>): string {
  const [path, query] = assistantDestinations[action].href.split("?")
  const params = new URLSearchParams(query)
  Object.entries(selections).forEach(([key, value]) => params.set(key, value))
  return `${path}?${params}`
}

export async function findGuideTargets(action: string, query: string): Promise<SearchResult[]> {
  if (action === "create_sales") {
    const { items } = await clientsApi.list(MAX_RESULTS, undefined, query, true)
    return items.map(client => ({
      id: client.id, label: client.name, detail: client.code,
      href: guideLink(action, { clientId: client.id, clientCode: client.code }),
    }))
  }
  if (action === "create_purchase") {
    const { data } = await supplyChainApi.listSuppliers({ search: query, is_active: true, limit: MAX_RESULTS })
    return data.map(supplier => ({
      id: supplier.id, label: supplier.name, detail: supplier.code,
      href: guideLink(action, { supplierId: supplier.id, supplierCode: supplier.code }),
    }))
  }
  if (action === "create_work") {
    const { items } = await productService.searchVariants({ search: query, is_active: true, page_size: MAX_RESULTS })
    return items.map(variant => ({
      id: variant.id, label: variant.name, detail: variant.code,
      href: guideLink(action, { productId: variant.id, productCode: variant.code }),
    }))
  }
  return []
}

async function findMaterials(query: string, finishedOnly = false): Promise<SearchResult[]> {
  const data = await materialService.getMaterials({
    page: 1, page_size: MAX_RESULTS, query, material_type: finishedOnly ? "finished" : undefined,
  })
  return data.items.map(material => ({
    id: `material:${material.id}`,
    label: `${material.code} · ${material.name}`,
    detail: `Available stock: ${material.available_stock}`,
    href: finishedOnly ? `/inventory/products?productId=${material.id}` : `/inventory/materials?materialId=${material.id}`,
  }))
}

const sources: Record<string, SearchSource> = {
  sales: {
    async find(query) {
      const data = await ordersApi.list(MAX_RESULTS, undefined, undefined, undefined, undefined, undefined, query)
      return data.items.map(order => ({
        id: `sales:${order.id}`, label: order.order_number, detail: details(order.client_name, order.status),
        href: `/sales/orders/${order.id}`,
      }))
    },
  },
  clients: {
    async find(query) {
      const data = await clientsApi.list(MAX_RESULTS, undefined, query)
      return data.items.map(client => ({
        id: `client:${client.id}`, label: client.name, detail: client.code,
        href: `/sales/clients/${client.id}`,
      }))
    },
  },
  inventory: {
    find: findMaterials,
  },
  manufacturing: {
    async find(query) {
      const { data } = await workOrderService.list({ search: query, limit: MAX_RESULTS })
      return data.map(order => ({
        id: `work:${order.id}`, label: order.wo_number, detail: details(order.product_name, order.status),
        href: `/work-orders/${order.id}`,
      }))
    },
  },
  procurement: {
    async find(query) {
      const { data } = await supplyChainApi.listPurchaseOrders({ limit: MAX_RESULTS, search: query })
      return data.map(order => ({
        id: `purchase:${order.id}`, label: order.po_number, detail: details(order.status, order.order_date),
        href: `/procurement/purchase-orders/${order.id}`,
      }))
    },
  },
  quality: {
    async find(query) {
      const { data } = await supplyChainApi.listInspections()
      return data.filter(row => contains(query, row.id, row.reference_type, row.reference_id, row.result, row.inspection_date)).map(row => ({
        id: `inspection:${row.id}`, label: `Inspection ${row.reference_id}`,
        detail: details(row.reference_type, row.result, row.inspection_date),
        href: `/procurement/quality?tab=history&inspection=${row.id}`,
      }))
    },
  },
  finance: {
    async find(query) {
      const data = await financeService.listInvoices({ page: 1, page_size: MAX_RESULTS, search: query })
      return data.items.map(invoice => ({
        id: `invoice:${invoice.id}`, label: invoice.invoice_number,
        detail: details(invoice.client_name, invoice.status), href: `/finance/invoices/${invoice.id}`,
      }))
    },
  },
  products: {
    async find(query) {
      const data = await productService.getTemplates({ page: 1, page_size: MAX_RESULTS, query })
      return data.items.map(product => ({
        id: `product:${product.id}`, label: product.name, detail: product.code,
        href: `/products/${product.id}`,
      }))
    },
  },
  bom: {
    async find(query) {
      const data = await bomService.getTemplates({ page: 1, page_size: MAX_RESULTS, query })
      const matches = await Promise.all(data.items.map(async template => {
        const boms = await bomService.getBOMsForProduct(template.id, true, { page_size: MAX_RESULTS })
        return boms.items.map(bom => ({
          id: `bom:${bom.id}`, label: `${template.name} · BOM ${bom.version}`,
          detail: template.code, href: `/bom/${bom.id}`,
        }))
      }))
      return matches.flat()
    },
  },
  deliveries: {
    async find(query) {
      const rows = await deliveryService.list()
      return rows.filter(row => contains(query, row.delivery_number, row.carrier, row.tracking_number, row.status)).map(row => ({
        id: `delivery:${row.id}`, label: row.delivery_number, detail: details(row.status, row.carrier, row.tracking_number),
        href: `/sales/orders/${row.sales_order_id}`,
      }))
    },
  },
  suppliers: {
    async find(query) {
      const { data } = await supplyChainApi.listSuppliers({ search: query, limit: MAX_RESULTS })
      return data.map(row => ({
        id: `supplier:${row.id}`, label: row.name, detail: row.code,
        href: guideLink("suppliers", { search: row.code }),
      }))
    },
  },
  receipts: {
    async find(query) {
      const { data } = await supplyChainApi.listReceipts({ search: query, limit: MAX_RESULTS })
      return data.map(row => ({
        id: `receipt:${row.id}`, label: row.grn_number, detail: row.status,
        href: `/procurement/purchase-orders/${row.purchase_order_id}`,
      }))
    },
  },
  rfqs: {
    async find(query) {
      const { data } = await supplyChainApi.listRFQs({ search: query, limit: MAX_RESULTS })
      return data.map(row => ({
        id: `rfq:${row.id}`, label: row.rfq_number, detail: details(row.title, row.status),
        href: `/procurement/rfq/${row.id}`,
      }))
    },
  },
  material_requests: {
    async find(query) {
      const { data } = await supplyChainApi.listMaterialRequests({ search: query, limit: MAX_RESULTS })
      return data.map(row => ({
        id: `material-request:${row.id}`, label: `Request ${row.id.slice(0, 8)}`,
        detail: details(row.status, `Required: ${row.required_quantity}`),
        href: guideLink("material_requests", { request: row.id }),
      }))
    },
  },
  supplier_invoices: {
    async find(query) {
      const { items } = await financeService.listSupplierInvoices({ search: query, page_size: MAX_RESULTS })
      return items.map(row => ({
        id: `supplier-invoice:${row.id}`, label: row.invoice_number,
        detail: details(row.supplier_name, row.status), href: guideLink("supplier_invoices", { search: row.invoice_number }),
      }))
    },
  },
  design_documents: {
    async find(query) {
      const { items } = await designLibraryApi.search(query.slice(0, 255), 0)
      return items.map(row => ({
        id: `design:${row.id}`, label: row.title, detail: details(row.reference, row.revision),
        href: guideLink("design_documents", { search: row.title.slice(0, 255) }),
      }))
    },
  },
  dies: {
    async find(query) {
      const { items } = await dieApi.search(query.slice(0, 255))
      return items.map(row => ({
        id: `die:${row.id}`, label: row.code, detail: row.description,
        href: guideLink("dies", { search: row.code }),
      }))
    },
  },
}

const finishedGoods: SearchSource = {
  find: query => findMaterials(query, true),
}

export async function searchErp(
  scopes: string[],
  query: string,
  canOpenProductMaster: boolean,
): Promise<{ results: SearchResult[]; failures: number }> {
  const candidates = scopes.flatMap(scope => {
    if (scope === "products" && !canOpenProductMaster) return [finishedGoods]
    return Object.prototype.hasOwnProperty.call(sources, scope) ? [sources[scope]] : []
  })
  const settled = await Promise.allSettled(candidates.map(item => item.find(query)))
  const matches = settled.flatMap(result => result.status === "fulfilled" ? result.value.slice(0, MAX_RESULTS) : [])
  const unique = new Map(matches.map(result => [result.id, result]))
  return {
    results: [...unique.values()],
    failures: settled.filter(result => result.status === "rejected").length,
  }
}
