import { useQuery } from "@tanstack/react-query"
import { Link } from "react-router-dom"
import { Button } from "@/components/ui/button"
import { supplyChainApi } from "@/services/supply-chain.service"

type Props = { salesOrderId?: string; workOrderId?: string; status: string; pending?: boolean }

export function OrderPurchaseLinks({ salesOrderId, workOrderId, status, pending }: Props) {
  const { data, isError, refetch } = useQuery({
    queryKey: ["order-purchases", salesOrderId, workOrderId, status],
    queryFn: async () => (await supplyChainApi.listPurchaseOrders({
      sales_order_id: salesOrderId, work_order_id: workOrderId, limit: 100,
    })).data,
    refetchOnMount: "always",
  })
  if (isError) return <Button variant="outline" onClick={() => refetch()}>Retry loading POs</Button>
  if (pending && data?.length === 0) return (
    <span className="text-sm text-amber-800">No linked PO. Check incoming stock and active suppliers.</span>
  )
  return <>{data?.map(po => (
    <Button key={po.id} variant={po.status === "draft" ? "default" : "outline"} asChild>
      <Link to={`/procurement/purchase-orders/${po.id}`}>
        {po.status === "draft" ? "Raise PO" : "View PO"} · {po.po_number}
      </Link>
    </Button>
  ))}</>
}
