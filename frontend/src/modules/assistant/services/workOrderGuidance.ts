import { AssistantEngine } from "@/lib/assistant/AssistantEngine"
import { NavigationRegistry } from "@/lib/assistant/NavigationRegistry"
import workOrderService from "@/services/work-order.service"
import type { SearchResult } from "../types/assistantTypes"

const idPattern = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i
const quantity = new Intl.NumberFormat(undefined, { maximumFractionDigits: 3 })

interface WorkOrderAnswer {
  text: string
  results?: SearchResult[]
  workOrderId?: string
}

function numberKey(value: string): string {
  return value.toUpperCase().replace(/\s+/g, "-")
}

export function workOrderPageId(path: string): string | undefined {
  const id = /^\/work-orders\/([^/]+)\/?$/.exec(path)?.[1]
  return id && idPattern.test(id) ? id : undefined
}

export async function workOrderGuidance(reference: string, pageId?: string): Promise<WorkOrderAnswer> {
  let id = reference.trim() || pageId
  if (!id) {
    return { text: "Open the work order you want to check, or enter its work order number." }
  }
  if (!idPattern.test(id)) {
    const referenceKey = numberKey(id)
    const { data } = await workOrderService.list({ search: id, limit: 6 })
    const exact = data.find(order => numberKey(order.wo_number) === referenceKey)
    if (exact || data.length === 1) {
      id = (exact ?? data[0]).id
    } else {
      return {
        text: data.length
          ? "I found several work orders. Open the one you want to check."
          : "I couldn't find that work order. Check the number or open it from Work Orders.",
        results: data.map(order => ({
          id: order.id,
          label: order.wo_number,
          detail: order.product_name ?? order.status.replace(/_/g, " "),
          href: `/work-orders/${order.id}`,
        })),
      }
    }
  }
  const [{ data: order }, { data: progress }] = await Promise.all([
    workOrderService.get(id), workOrderService.getProgress(id),
  ])
  const status = progress.status.replace(/_/g, " ")
  const lines = [
    `${progress.wo_number} · ${status}`,
    `Produced ${quantity.format(progress.produced_quantity)} of ${quantity.format(progress.planned_quantity)} planned (${quantity.format(progress.percent_complete)}%).`,
    `Remaining: ${quantity.format(progress.remaining_quantity)}`,
  ]
  const operations = progress.operations
  if (operations.length) {
    const done = operations.filter(operation => ["DONE", "COMPLETED"].includes(operation.status)).length
    lines.push(`Operations complete: ${done} of ${operations.length}.`)
    const current = operations.find(operation => ["IN_PROGRESS", "QC_PENDING", "PAUSED"].includes(operation.status))
    if (current?.operation_name) lines.push(`${current.operation_name} · ${current.status.replace(/_/g, " ")}`)
  }
  const guidance = order.status === progress.status ? AssistantEngine.getGuidance(order) : null
  if (guidance) lines.push(`Next step: ${guidance.recommendedAction}. ${guidance.reason}`)

  const orderHref = `/work-orders/${id}`
  const actionHref = guidance?.route && NavigationRegistry.resolveUrl(guidance.route)
  return {
    workOrderId: id,
    text: lines.join("\n"),
    results: [
      { id, label: `Open ${progress.wo_number}`, detail: status, href: orderHref },
      ...(actionHref && actionHref !== orderHref && guidance
        ? [{ id: `next:${id}`, label: guidance.recommendedAction, detail: "", href: actionHref }]
        : []),
    ],
  }
}
