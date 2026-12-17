import { ReceiptHistory } from "../components/ReceiptHistory"
import { useEffect, useState } from "react"
import { Link, useParams } from "react-router-dom"
import { supplyChainApi, type PurchaseOrder } from "@/services/supply-chain.service"
import { materialService } from "@/services/material.service"
import { documentService } from "@/services/document.service"
import type { Material } from "@/types/material.types"
import { Button } from "@/components/ui/button"
import { AssistantButton } from "@/components/shared/assistant/AssistantButton"
import { AssistantEngine } from "@/lib/assistant/AssistantEngine"
import { MedTrackAssistant } from "@/components/shared/assistant/MedTrackAssistant"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useToast } from "@/hooks/use-toast"
import { usePermissions } from "@/hooks/usePermissions"
import { extractErrorMessage } from "@/services/api-client"
import { isAxiosError } from "axios"

export default function PurchaseOrderDetailPage() {
  const { poId } = useParams<{ poId: string }>()
  const { toast } = useToast()
  const { canProcurementWrite } = usePermissions()
  const [po, setPo] = useState<PurchaseOrder | null>(null)
  const [matMap, setMatMap] = useState<Record<string, string>>({})
  const [documentLoading, setDocumentLoading] = useState(false)
  const [acknowledging, setAcknowledging] = useState(false)

  const [saving, setSaving] = useState(false)
  const [quantities, setQuantities] = useState<Record<string, string>>({})
  const [supplier, setSupplier] = useState("")
  const load = async () => {
    if (!poId) return
    const { data } = await supplyChainApi.getPurchaseOrder(poId)
    setPo(data)
    setQuantities({})
    setSupplier("")
    void supplyChainApi.listSuppliers().then(r => {
      setSupplier(r.data.find(item => item.id === data.supplier_id)?.name ?? "")
    }).catch(() => {})
    const mats = await materialService.getMaterials({ page: 1, page_size: 500 })
    const map: Record<string, string> = {}
    mats.items.forEach((m: Material) => {
      map[m.id] = `${m.code} (${m.name})`
    })
    setMatMap(map)
  }

  useEffect(() => {
    load().catch(() => toast({ title: "Failed to load PO", variant: "destructive" }))
  }, [poId, toast])

  const send = async () => {
    if (!poId) return
    try {
      await supplyChainApi.sendPO(poId)
      toast({ title: "PO sent to supplier" })
      await load()
    } catch {
      toast({ title: "Send failed", variant: "destructive" })
    }
  }

  const acknowledge = async () => {
    if (!poId || acknowledging) return
    setAcknowledging(true)
    try {
      await supplyChainApi.acknowledgePO(poId)
      toast({ title: "PO acknowledged" })
      await load()
    } catch (error) {
      const description = isAxiosError(error) ? extractErrorMessage(error) : undefined
      toast({ title: "Acknowledge failed", description, variant: "destructive" })
    } finally {
      setAcknowledging(false)
    }
  }

  const handleDownloadPDF = async () => {
    if (!poId || documentLoading) return
    setDocumentLoading(true)
    try {
      const document = await documentService.generateDocument('purchase_order', poId)
      await documentService.downloadDocumentByUrl(document.id, `PO-${po?.po_number}.pdf`)
    } catch {
      toast({ title: "Failed to generate PDF", variant: "destructive" })
    } finally {
      setDocumentLoading(false)
    }
  }

  const handlePrintPDF = async () => {
    if (!poId || documentLoading) return
    setDocumentLoading(true)
    try {
      const document = await documentService.generateDocument('purchase_order', poId)
      const previewUrl = await documentService.previewDocument(document.id)
      const printWindow = window.open(previewUrl, '_blank')
      if (printWindow) {
        printWindow.onload = () => {
          printWindow.print()
        }
      }
    } catch {
      toast({ title: "Failed to generate PDF for printing", variant: "destructive" })
    } finally {
      setDocumentLoading(false)
    }
  }

  if (!po) return <p className="text-muted-foreground">Loading…</p>

  const canSend = po.status === "draft" && canProcurementWrite()
  const changed = po.lines.filter(l => quantities[l.id] !== undefined && Number(quantities[l.id]) !== l.quantity)
  const save = async () => {
    if (saving || !po) return
    if (changed.some(l => {
      const qty = Number(quantities[l.id])
      return !Number.isFinite(qty) || qty < l.quantity || qty >= 1e12 || Number(qty.toFixed(3)) !== qty
    })) {
      toast({ title: "Increase the ordered quantity using up to three decimal places", variant: "destructive" })
      return
    }
    setSaving(true)
    try {
      for (const line of changed) {
        await supplyChainApi.updatePoQuantity(po.id, line.id, Number(quantities[line.id]))
      }
      await load()
      toast({ title: "PO quantities saved" })
    } catch (error) {
      toast({ title: "Could not save all quantities", description: isAxiosError(error) ? extractErrorMessage(error) : undefined, variant: "destructive" })
    } finally {
      setSaving(false)
    }
  }
  const canAck = po.status === "sent" && canProcurementWrite()
  const canReceive = ["sent", "acknowledged", "partial"].includes(po.status)

  return (
    <div className="space-y-6 max-w-4xl">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Button variant="ghost" size="sm" asChild className="mb-2 -ml-2">
            <Link to="/procurement/purchase-orders">← Back to list</Link>
          </Button>
          <div className="flex items-center gap-3">
            <h1 className="text-2xl font-bold tracking-tight">Purchase Order {po.po_number}</h1>
            <span className="inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold bg-gray-100 text-gray-800 uppercase tracking-wide">
              {po.status}
            </span>
          </div>
        </div>
      </div>

      {(() => {
        const guidance = AssistantEngine.getGuidance(po);
        return guidance ? <MedTrackAssistant guidance={guidance} /> : null;
      })()}

      <div className="flex flex-wrap gap-4 items-center justify-between bg-gray-50 p-4 rounded-lg border">
        <div>
          <h1 className="text-2xl font-semibold font-mono">{po.po_number}</h1>
          <p className="text-sm text-muted-foreground">
            Status: <strong>{po.status}</strong> · Ordered {po.order_date}
          </p>
          <p className="text-sm mt-1">Supplier · {supplier || po.supplier_id}</p>
          {po.notes && <p className="text-sm mt-1">{po.notes}</p>}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            onClick={handlePrintPDF}
            disabled={documentLoading}
          >
            {documentLoading ? '…' : 'Print'}
          </Button>
          <Button
            variant="outline"
            onClick={handleDownloadPDF}
            disabled={documentLoading}
          >
            {documentLoading ? '…' : 'Download PDF'}
          </Button>
          {canSend && (
            <AssistantButton disabled={saving || changed.length > 0} onClick={send} pulse={AssistantEngine.getGuidance(po)?.pulseActionId === 'send'}>
              Send to Supplier
            </AssistantButton>
          )}
          {canAck && (
            <AssistantButton variant="secondary" onClick={acknowledge} disabled={acknowledging} pulse={AssistantEngine.getGuidance(po)?.pulseActionId === 'acknowledge'}>
              {acknowledging ? 'Acknowledging…' : 'Mark Acknowledged'}
            </AssistantButton>
          )}
          {canReceive && (
            <AssistantButton variant="outline" asChild id="receive_goods" pulse={AssistantEngine.getGuidance(po)?.pulseActionId === 'receive_goods'}>
              <Link to={`/procurement/grn?poId=${po.id}`}>Goods receipt (GRN)</Link>
            </AssistantButton>
          )}
        </div>
      </div>

      {canSend && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm text-muted-foreground">Increase ordered quantities here before sending the PO.</p>
          <Button disabled={saving || !changed.length} onClick={save}>{saving ? "Saving…" : "Save quantities"}</Button>
        </div>
      )}
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Material</TableHead>
            <TableHead className="text-right">Ordered</TableHead>
            <TableHead className="text-right">Accepted</TableHead>
            <TableHead className="text-right">Still due</TableHead>
            <TableHead className="text-right">Unit price</TableHead>
            <TableHead className="text-right">Line total</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {po.lines.map((l) => (
            <TableRow key={l.id}>
              <TableCell>{matMap[l.material_id] || l.material_id}</TableCell>
              <TableCell className="md:text-right text-right tabular-nums">{canSend ? (
                <input type="number" aria-label={`Ordered quantity for ${matMap[l.material_id] || l.material_id}`}
                  className="w-28 rounded-lg border p-2 text-right" disabled={saving} min={l.quantity} step="0.001"
                  value={quantities[l.id] ?? l.quantity}
                  onChange={e => setQuantities({ ...quantities, [l.id]: e.target.value })} />
              ) : l.quantity}</TableCell>
              <TableCell className="md:text-right text-right tabular-nums">{l.received_quantity}</TableCell>
              <TableCell className="md:text-right text-right tabular-nums">{Math.max(0, l.quantity - l.received_quantity).toFixed(3)}</TableCell>
              <TableCell className="md:text-right text-right tabular-nums">
                {new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(l.unit_price)}
              </TableCell>
              <TableCell className="md:text-right text-right tabular-nums">
                {new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(Number(quantities[l.id] === undefined ? l.line_total : Number(quantities[l.id]) * l.unit_price))}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <ReceiptHistory poId={po.id} names={matMap} />
    </div>
  )
}
