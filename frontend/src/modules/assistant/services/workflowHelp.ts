import { assistantDestinations } from "./erpActions"
import type { SearchResult } from "../types/assistantTypes"

interface Topic {
  label: string
  guidance: string
}

const topics: Record<string, Topic> = {
  sales: { label: "Sales Orders", guidance: "Open Sales → Sales Orders. Open the order to review its lines, pricing, delivery date, and status. The order page shows the actions available at its current stage. To start a draft, ask “create a sales order”." },
  clients: { label: "Customers", guidance: "Open Sales → Customers. Search by customer name or code and open the customer to view their details. Use the customer record when preparing a sales order." },
  inventory: { label: "Inventory and Materials", guidance: "Open Inventory → Materials. Search by name or item code and check available, reserved, and warehouse stock. Ask “stock for [material name]” to look up a material from the assistant." },
  manufacturing: { label: "Work Orders", guidance: "Open Manufacturing → Work Orders. Select an order to review the product, BOM, material issues, job cards, and production. Ask “what is the next step?” or “show this work order progress” on the order page." },
  procurement: { label: "Purchase Orders", guidance: "Open Procurement → Purchase Orders. Open the PO to review the supplier, line items, and status. Ask “create a purchase order” to start the standard form." },
  quality: { label: "Quality Control", guidance: "Open Quality Control to see inspections. Find the inspection by its reference, then review the results and status. Use the inspection screen to record or review a decision according to your role." },
  finance: { label: "Customer Invoices", guidance: "Open Finance → Invoices. Find the invoice by number and open it to view line items, amounts, and payment status. Use the available actions on the invoice for stage-specific work." },
  bom: { label: "Bills of Materials", guidance: "A bill of materials specifies the components, quantities, and operations required to make a product. Open the BOM list and select a product or variant’s version. Use Components Builder for the lines, Multi-level Tree for nested components, and Cost Breakdown for standard cost. Use New BOM or Copy for a new version, then Activate after reviewing it." },
  products: { label: "Products", guidance: "Open the product catalog and find the product by name or code. Open the product to see its variants and BOMs. Ask “which BOM version is active for [product or variant code]?” for a specific item." },
  deliveries: { label: "Deliveries", guidance: "Open Delivery to review the dispatch queue and shipments. For an individual shipment, look up its delivery or tracking number, then review the linked sales order." },
  suppliers: { label: "Suppliers", guidance: "Open Procurement → Suppliers. Search by supplier name or code and open the record to review its details and status before selecting it on a purchase order." },
  receipts: { label: "Goods Receipts", guidance: "Open Procurement → Goods Receipts. Start from the purchase order you are receiving against, verify the line quantities against the delivery, and submit the receipt. Review its inspection status where applicable." },
  rfqs: { label: "Requests for Quotation", guidance: "Open Procurement → RFQ to find or create a request. Review the requested lines and supplier quotations before deciding how to proceed with purchasing." },
  material_requests: { label: "Material Requests", guidance: "Open the procurement planning screen to review the material, required quantity, and request status. Follow the linked supply or work order where available." },
  supplier_invoices: { label: "Supplier Invoices", guidance: "Open Finance → Supplier Invoices. Search by invoice or supplier, then open the record to review the purchase order, totals, and payment status." },
  design_documents: { label: "Design Library", guidance: "Open the Design Library and search by drawing or document name. Open the document to check its details and linked records." },
  dies: { label: "Die Master", guidance: "Open Die Master and search by die name or code. Open the record to review its details and status." },
  reports: { label: "Reports", guidance: "Open Reports, choose the report for the module you need, then set its date or record filters. To ask the assistant for booked sales, include the product, category, or customer name and the period." },
  planning: { label: "Material Requirements Planning", guidance: "Open MRP and review material recommendations against demand and stock. Open the underlying items before acting on the suggested quantity." },
}

export function workflowHelp(
  topic: string, availableActions: string[], canOpenProductMaster: boolean,
): { text: string; results: SearchResult[] } {
  const results = Object.entries(topics).flatMap(([id, entry]) => {
    if (!availableActions.includes(id) || (topic && topic !== id)) return []
    const href = id === "products" && !canOpenProductMaster ? "/inventory/products" : assistantDestinations[id].href
    return [{ id: `help:${id}`, label: entry.label, detail: "", href }]
  })
  return {
    results,
    text: topic && results.length ? topics[topic].guidance
      : "Ask how to use an ERP workflow, or choose a module you can access. For details on a record, open it or include its name or number in your question.",
  }
}
