import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { useToast } from "@/hooks/use-toast"
import { usePermissions } from "@/hooks/usePermissions"
import { supplyChainApi } from "@/services/supply-chain.service"

export function ReceiptHistory({ poId, names }: { poId: string; names: Record<string, string> }) {
  const { toast } = useToast()
  const { canProcurementWrite } = usePermissions()
  const [references, setReferences] = useState<Record<string, string>>({})
  const [saving, setSaving] = useState(false)
  const { data, isError, refetch } = useQuery({
    queryKey: ["po-receipts", poId],
    queryFn: async () => (await supplyChainApi.poReceipts(poId)).data,
    refetchOnMount: "always",
  })
  const confirm = async (id: string) => {
    if (saving || !references[id]?.trim()) return
    setSaving(true)
    try {
      await supplyChainApi.returnRejected(id, references[id].trim())
      toast({ title: "Supplier return recorded" })
    } catch {
      toast({ title: "Could not confirm pickup. Check the return status.", variant: "destructive" })
    } finally {
      await refetch()
      setSaving(false)
    }
  }
  if (isError) return <Button variant="outline" onClick={() => refetch()}>Retry loading receipt history</Button>
  if (!data?.length) return null
  return (
    <section className="space-y-3">
      <h2 className="font-semibold">Receipts and supplier returns</h2>
      {data.map(grn => (
        <article key={grn.id} className="rounded-xl border bg-white p-4 text-sm space-y-3">
          <div className="flex flex-wrap justify-between gap-2">
            <strong>{grn.grn_number}</strong>
            <span>{grn.actual_receipt_date?.slice(0, 10)} · {grn.status.replaceAll("_", " ")}</span>
          </div>
          {grn.lines.map(l => (
            <div key={l.id} className="border-t pt-2">
              <div className="grid gap-1 sm:grid-cols-4 tabular-nums">
                <strong>{names[l.material_id] ?? l.material_id}</strong>
                <span>{grn.status === "pending_receipt" ? "Expected" : "Delivered"} {l.received_quantity}</span>
                <span>Accepted {l.accepted_quantity}</span>
                <span className={l.rejected_quantity ? "text-red-700" : ""}>Rejected {l.rejected_quantity}</span>
              </div>
              {l.balance_after !== undefined && (
                <p className="text-xs text-slate-600 mt-1">
                  Short {l.short_quantity} · Replacement {l.rejected_quantity} · Due after this receipt {l.balance_after}
                </p>
              )}
              {l.rejected_quantity > 0 && l.remarks && <p className="text-red-700 break-words">Reason · {l.remarks}</p>}
            </div>
          ))}
          {grn.remarks && <p className="text-slate-700 break-words">{grn.remarks}</p>}
          {grn.return_pending && canProcurementWrite() && (
            <div className="flex flex-wrap items-end gap-3">
              <label className="flex-1 min-w-48">Pickup or return challan reference
                <Input maxLength={120} value={references[grn.id] ?? ""} disabled={saving}
                  onChange={e => setReferences({ ...references, [grn.id]: e.target.value })} />
              </label>
              <Button variant="outline" disabled={saving || !references[grn.id]?.trim()} onClick={() => confirm(grn.id)}>
                Confirm pickup of all rejected units
              </Button>
            </div>
          )}
        </article>
      ))}
    </section>
  )
}
