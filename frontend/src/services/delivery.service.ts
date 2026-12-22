import { apiClient } from "./api-client"

export type DeliveryLine = {
  id: string
  sales_order_line_id: string
  variant_id: string
  quantity: number
  created_at: string
}

export type Delivery = {
  id: string
  delivery_number: string
  sales_order_id: string
  status: "DRAFT" | "PACKING" | "SHIPPED" | "DELIVERED" | string
  carrier?: string | null
  tracking_number?: string | null
  shipped_at?: string | null
  delivered_at?: string | null
  notes?: string | null
  lines: DeliveryLine[]
  created_at: string
  updated_at: string
}

function normalizeDelivery(delivery: any): Delivery {
  return {
    ...delivery,
    status: String(delivery.status || "DRAFT").toUpperCase(),
    lines: Array.isArray(delivery.lines)
      ? delivery.lines.map((line: any) => ({ ...line, quantity: Number(line.quantity || 0) }))
      : [],
  }
}

export const deliveryService = {
  async list(params?: { sales_order_id?: string }): Promise<Delivery[]> {
    const { data } = await apiClient.get("/deliveries", { params })
    return (Array.isArray(data) ? data : []).map(normalizeDelivery)
  },

  async ship(deliveryId: string, payload: { carrier: string; tracking_number: string; notes: string }) {
    const { data } = await apiClient.post(`/deliveries/${deliveryId}/ship`, payload)
    return normalizeDelivery(data)
  },

  async deliver(deliveryId: string) {
    const { data } = await apiClient.post(`/deliveries/${deliveryId}/deliver`)
    return normalizeDelivery(data)
  },
}
