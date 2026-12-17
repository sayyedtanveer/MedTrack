import { ReceiptHistory } from "../components/ReceiptHistory"
import { useRef, useEffect, useMemo, useState } from "react"
import { Link, useSearchParams } from "react-router-dom"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { supplyChainApi, type PurchaseOrder } from "@/services/supply-chain.service"
import { materialService } from "@/services/material.service"
import { tenantService } from "@/services/tenant.service"
import type { Location } from "@/types/material.types"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useToast } from "@/hooks/use-toast"

function locKind(l: Location & { location_type?: string }) {
  return l.location_type ?? (l as { type?: string }).type ?? ""
}

type CostDiff = {
  materialId: string
  materialName: string
  currentCost: number
  newPrice: number
  uom: string
}

const remaining = (line: PurchaseOrder["lines"][number]) =>
  Math.max(0, Math.round((line.quantity - line.received_quantity) * 1000) / 1000)

const isOpen = (order: PurchaseOrder) =>
  ["sent", "acknowledged", "partial"].includes(order.status) && order.lines.some(l => remaining(l) > 0)

export default function GrnPage() {
  const { toast } = useToast()
  const [searchParams] = useSearchParams()
  const cache = useQueryClient()
  const [rejects, setRejects] = useState<Record<string, string>>({})
  const [reasons, setReasons] = useState<Record<string, string>>({})
  const accepted = (id: string) => Math.round((Number(qtyByLine[id] || 0) - Number(rejects[id] || 0)) * 1000) / 1000

  const { data: tenantProfile } = useQuery({
    queryKey: ["tenant-profile"],
    queryFn: () => tenantService.getProfile(),
  })
  const currencyCode = tenantProfile?.currency_code ?? ""

  const [posting, setPosting] = useState(false)
  const postingRef = useRef(false)
  const [poList, setPoList] = useState<PurchaseOrder[]>([])
  const [poId, setPoId] = useState("")
  const [po, setPo] = useState<PurchaseOrder | null>(null)
  const [locations, setLocations] = useState<(Location & { location_type?: string })[]>([])
  const [warehouseId, setWarehouseId] = useState("")
  const [qtyByLine, setQtyByLine] = useState<Record<string, string>>({})

  // Material map: keyed by material_id, holds current_cost and name
  const [materialMap, setMaterialMap] = useState<Record<string, { name: string; current_cost: number }>>({})

  // Standard Cost Prompt state
  const [showCostPrompt, setShowCostPrompt] = useState(false)
  const [costDiffs, setCostDiffs] = useState<CostDiff[]>([])
  const [updatingCost, setUpdatingCost] = useState(false)

  useEffect(() => {
    materialService.getLocations().then((locs) => {
      const typed = locs as (Location & { location_type?: string })[]
      setLocations(typed)
      const wh = typed.find((l) => locKind(l) === "warehouse" && l.is_active)
      if (wh) setWarehouseId(wh.id)
    })
  }, [])

  useEffect(() => {
    supplyChainApi
      .listPurchaseOrders()
      .then((r) => {
        setPoList(r.data)
        const receivable = r.data.filter((p) => ["sent", "acknowledged", "partial"].includes(p.status))
        const fromUrl = searchParams.get("poId")
        setPoId((prev) => {
          if (fromUrl) return fromUrl
          if (prev) return prev
          return receivable[0]?.id ?? ""
        })
      })
      .catch(() => {})
  }, [searchParams])

  useEffect(() => {
    if (!poId) {
      setPo(null)
      setMaterialMap({})
      return
    }
    let active = true
    setPo(null)
    setRejects({})
    setReasons({})
    setQtyByLine({})
    supplyChainApi
      .getPurchaseOrder(poId)
      .then(async (r) => {
        if (!active) return
        const poData = r.data
        setPoList(prev => [poData, ...prev.filter(p => p.id !== poData.id)])
        setPo(poData)
        const q: Record<string, string> = {}
        poData.lines.forEach((l) => {
          const max = remaining(l)
          q[l.id] = max > 0 ? String(max) : "0"
        })
        setQtyByLine(q)

        // Task 7.1: Fetch material records for cost comparison
        const uniqueMatIds = [...new Set(poData.lines.map((l) => l.material_id))]
        const matEntries = await Promise.all(
          uniqueMatIds.map(async (matId) => {
            try {
              const mat = await materialService.getMaterial(matId)
              return [matId, { name: (mat as any).name ?? matId, current_cost: Number((mat as any).current_cost ?? 0) }] as const
            } catch {
              return [matId, { name: matId, current_cost: 0 }] as const
            }
          })
        )
        if (active) setMaterialMap(Object.fromEntries(matEntries))
      })
      .catch(() => toast({ title: "Could not load PO", variant: "destructive" }))
    return () => { active = false }
  }, [poId, toast])

  const warehouseLocations = useMemo(
    () => locations.filter((l) => locKind(l) === "warehouse" && l.is_active),
    [locations]
  )

  // Task 7.4: Update Standard Cost for all diffs
  const handleUpdateCost = async () => {
    setUpdatingCost(true)
    try {
      for (const diff of costDiffs) {
        await materialService.updateMaterial(diff.materialId, { current_cost: diff.newPrice } as any)
        // Update local map so re-opens show fresh data
        setMaterialMap((prev) => ({
          ...prev,
          [diff.materialId]: { ...prev[diff.materialId], current_cost: diff.newPrice },
        }))
      }
      toast({ title: "Standard Cost updated successfully" })
      setShowCostPrompt(false)
    } catch {
      toast({ title: "Failed to update Standard Cost. Please try again.", variant: "destructive" })
      // Leave dialog open for retry
    } finally {
      setUpdatingCost(false)
    }
  }

  // Task 7.4: Ignore — close dialog, no changes
  const handleIgnore = () => {
    setShowCostPrompt(false)
    setCostDiffs([])
  }

  const validReceipt = po && po.id === poId && isOpen(po) && warehouseId &&
    po.lines.some(l => Number(qtyByLine[l.id]) > 0) && po.lines.every(l => {
      const qty = Number(qtyByLine[l.id] || 0)
      const rejected = Number(rejects[l.id] || 0)
      return qty >= 0 && qty <= remaining(l) && Number(qty.toFixed(3)) === qty &&
        rejected >= 0 && rejected <= qty && Number(rejected.toFixed(3)) === rejected &&
        (!rejected || !!reasons[l.id]?.trim())
    })

  const syncReceipt = (fresh: PurchaseOrder) => {
    setRejects({})
    setReasons({})
    setPo(fresh)
    setPoList(prev => [fresh, ...prev.filter(p => p.id !== fresh.id)])
    setQtyByLine(Object.fromEntries(fresh.lines.map(l => [l.id, "0"])))
  }

  const submit = async () => {
    if (postingRef.current || !validReceipt) return
    if (!po || !warehouseId) {
      toast({ title: "Select warehouse location", variant: "destructive" })
      return
    }
    const lines = po.lines
      .map((l) => ({
        line_id: l.id,
        quantity: Number(qtyByLine[l.id] || 0),
        expected_remaining: remaining(l),
        rejected_quantity: Number(rejects[l.id] || 0),
        rejection_reason: Number(rejects[l.id]) > 0 ? reasons[l.id]?.trim() : undefined,
      }))
      .filter((x) => x.quantity > 0)
    if (!lines.length) {
      toast({ title: "Enter quantity for at least one line", variant: "destructive" })
      return
    }
    postingRef.current = true
    setPosting(true)
    try {
      await supplyChainApi.receiveGoods(po.id, {
        lines,
        receipt_id: crypto.randomUUID(),
        warehouse_location_id: warehouseId,
      })
      toast({ title: lines.some(l => l.rejected_quantity) ? "Receipt saved. Rejected units await supplier pickup." : "Goods received" })
      const updated = po.lines.map(l => ({
        ...l, received_quantity: l.received_quantity + accepted(l.id),
      }))
      syncReceipt({ ...po, lines: updated, status: updated.some(l => remaining(l)) ? "partial" : "received" })
      await supplyChainApi.getPurchaseOrder(po.id).then(r => syncReceipt(r.data)).catch(() => {})

      // Task 7.2: Build cost diff list after successful GRN acceptance
      const diffs: CostDiff[] = po.lines
        .filter((l) => accepted(l.id) > 0)
        .filter((l) => {
          const mat = materialMap[l.material_id]
          return mat && Number(l.unit_price) !== mat.current_cost
        })
        .map((l) => {
          const mat = materialMap[l.material_id]
          const units = (mat as any)?.uom ?? ""
          return {
            materialId: l.material_id,
            materialName: mat?.name ?? l.material_id,
            currentCost: mat?.current_cost ?? 0,
            newPrice: Number(l.unit_price),
            uom: units,
          }
        })

      // Task 7.2: Show prompt only if there are differences (REQ-SC-003 AC6)
      if (diffs.length > 0) {
        setCostDiffs(diffs)
        setShowCostPrompt(true)
      }
    } catch (e: unknown) {
      const msg = e && typeof e === "object" && "response" in e ? (e as { response?: { data?: { detail?: string } } }).response?.data?.detail : null
      setQtyByLine({})
      const fresh = await supplyChainApi.getPurchaseOrder(po.id).catch(() => null)
      if (fresh) syncReceipt(fresh.data)
      if (fresh?.data.status === "received") {
        toast({ title: "This PO is already fully received" })
      } else {
        toast({ title: typeof msg === "string" ? msg : "Check the receipt history before trying again", variant: "destructive" })
      }
    } finally {
      void cache.invalidateQueries({ queryKey: ["po-receipts", po.id] })
      postingRef.current = false
      setPosting(false)
    }
  }

  return (
    <div className="space-y-6 max-w-6xl">
      <div>
        <Button variant="ghost" size="sm" asChild className="mb-2 -ml-2">
          <Link to="/procurement/purchase-orders">← Purchase orders</Link>
        </Button>
        <h1 className="text-2xl font-semibold">Goods receipt (GRN)</h1>
        <p className="text-sm text-muted-foreground">Enter the quantity delivered, including damaged units. Reject unfit units and keep them separate for pickup. Short and rejected units stay due on this PO.</p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-2">
          <Label>Purchase order</Label>
          <Select disabled={posting} value={poId} onValueChange={setPoId}>
            <SelectTrigger>
              <SelectValue placeholder="Select PO" />
            </SelectTrigger>
            <SelectContent>
              {poList
                .filter(p => p.id === poId || isOpen(p))
                .map((p) => (
                  <SelectItem key={p.id} value={p.id}>
                    {p.po_number} ({p.status})
                  </SelectItem>
                ))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-2">
          <Label>Warehouse location</Label>
          <Select disabled={posting} value={warehouseId} onValueChange={setWarehouseId}>
            <SelectTrigger>
              <SelectValue placeholder="Warehouse" />
            </SelectTrigger>
            <SelectContent>
              {warehouseLocations.map((l) => (
                <SelectItem key={l.id} value={l.id}>
                  {l.name} ({locKind(l)})
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>

      {warehouseLocations.length === 0 && (
        <p className="text-sm text-amber-700">
          No warehouse location found. Create one under Inventory → master data (type: warehouse).
        </p>
      )}

      {po && (
        <>
          {isOpen(po) && (
            <Table className="md:min-w-[860px]">
              <TableHeader>
                <TableRow>
                  <TableHead>Material</TableHead>
                  {["Due", "Delivered", "Reject", "Accept", "Short", "Still due"].map(title =>
                    <TableHead key={title} className="text-right tracking-normal">{title}</TableHead>
                  )}
                </TableRow>
              </TableHeader>
              <TableBody>
                {po.lines.filter(l => remaining(l) > 0).map(l => {
                  const rem = remaining(l)
                  const delivered = Number(qtyByLine[l.id] || 0)
                  const rejected = Number(rejects[l.id] || 0)
                  const name = materialMap[l.material_id]?.name ?? l.material_id
                  const invalid = delivered > rem || delivered < 0 || rejected < 0 || rejected > delivered ||
                    Number(delivered.toFixed(3)) !== delivered || Number(rejected.toFixed(3)) !== rejected
                  const numeric = "text-right md:text-right tabular-nums"
                  return (
                    <TableRow key={l.id}>
                      <TableCell data-label="Material" className="md:max-w-64">
                        <div className="space-y-1">
                          <strong>{name}</strong>
                          <p className="text-xs text-slate-500">Ordered {l.quantity} · Accepted {l.received_quantity} · ₹{l.unit_price.toFixed(2)}</p>
                          {rejected > 0 && (
                            <label className="block text-xs font-medium text-red-700">Rejection reason (required)
                              <textarea className="mt-1 block w-full rounded-lg border p-2 text-sm text-slate-900"
                                maxLength={500} disabled={posting} required placeholder="Damage, wrong size, failed fit…"
                                value={reasons[l.id] ?? ""} onChange={e => setReasons({ ...reasons, [l.id]: e.target.value })} />
                            </label>
                          )}
                          {invalid && <p role="alert" className="text-xs text-red-700">Delivered must be within the balance. Reject up to the delivered quantity. Use up to 3 decimals.</p>}
                        </div>
                      </TableCell>
                      <TableCell data-label="Due" className={numeric}>{rem.toFixed(3)}</TableCell>
                      <TableCell data-label="Delivered" className={numeric}>
                        <Input aria-label={`Delivered ${name}`} type="number" min={0} max={rem} step="0.001"
                          className="ml-auto w-28 text-right" disabled={posting} value={qtyByLine[l.id] ?? ""}
                          onChange={e => setQtyByLine({ ...qtyByLine, [l.id]: e.target.value })} />
                      </TableCell>
                      <TableCell data-label="Reject" className={numeric}>
                        <Input aria-label={`Reject ${name}`} type="number" min={0} max={delivered} step="0.001"
                          className="ml-auto w-28 text-right" disabled={posting} value={rejects[l.id] ?? "0"}
                          onChange={e => setRejects({ ...rejects, [l.id]: e.target.value })} />
                      </TableCell>
                      <TableCell data-label="Accept" className={numeric}>{invalid ? "—" : accepted(l.id).toFixed(3)}</TableCell>
                      <TableCell data-label="Short" className={numeric}>{invalid ? "—" : (rem - delivered).toFixed(3)}</TableCell>
                      <TableCell data-label="Still due" className={numeric}>{invalid ? "—" : (rem - accepted(l.id)).toFixed(3)}</TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          )}
          {isOpen(po) ? (
            <Button disabled={posting || !validReceipt} onClick={submit} className="w-full sm:w-auto">
              {posting ? "Posting…" : "Post receipt"}
            </Button>
          ) : (
            <p role="status" className="text-sm font-medium">
              {po.status === "received" ? "Fully received. No further receipt is needed." : "This PO is closed for receiving."}
              {" "}<Link className="underline" to={`/procurement/purchase-orders/${po.id}`}>View {po.po_number}</Link>
            </p>
          )}
          <ReceiptHistory poId={po.id} names={Object.fromEntries(Object.entries(materialMap).map(([id, mat]) => [id, mat.name]))} />
        </>
      )}

      {/* Task 7.3: StandardCostPromptDialog — REQ-SC-003 */}
      <Dialog open={showCostPrompt} onOpenChange={(open) => { if (!open && !updatingCost) handleIgnore() }}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle>Update Standard Cost?</DialogTitle>
          </DialogHeader>
          <p className="text-sm text-muted-foreground mb-3">
            The purchase prices on this GRN differ from the current Standard Costs.
            Do you want to update the Standard Cost for these materials?
          </p>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Material</TableHead>
                <TableHead className="text-right">Current Std Cost</TableHead>
                <TableHead className="text-right">New Purchase Price</TableHead>
                <TableHead className="text-right">Difference</TableHead>
                <TableHead className="text-right">Change</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {costDiffs.map((d) => {
                const diffAmt = d.newPrice - d.currentCost
                const diffPct = d.currentCost > 0 ? (diffAmt / d.currentCost) * 100 : null
                const isUp = diffAmt > 0
                const isDown = diffAmt < 0
                const fmt = (n: number) =>
                  n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 4 })
                return (
                  <TableRow key={d.materialId}>
                    <TableCell className="text-sm">
                      <div>{d.materialName}</div>
                      {d.uom && <div className="text-xs text-muted-foreground">{d.uom}</div>}
                    </TableCell>
                    <TableCell className="md:text-right text-right text-sm tabular-nums">
                      {currencyCode} {fmt(d.currentCost)}
                    </TableCell>
                    <TableCell className="md:text-right text-right text-sm font-medium tabular-nums">
                      {currencyCode} {fmt(d.newPrice)}
                    </TableCell>
                    <TableCell
                      className={`md:text-right text-right text-sm font-semibold tabular-nums ${
                        isUp ? "text-red-600" : isDown ? "text-green-600" : "text-muted-foreground"
                      }`}
                    >
                      {diffAmt >= 0 ? "+" : ""}{currencyCode} {fmt(Math.abs(diffAmt))}
                    </TableCell>
                    <TableCell
                      className={`md:text-right text-right text-sm tabular-nums ${
                        isUp ? "text-red-500" : isDown ? "text-green-500" : "text-muted-foreground"
                      }`}
                    >
                      {diffPct !== null
                        ? `${diffPct >= 0 ? "+" : ""}${diffPct.toFixed(2)}%`
                        : "—"}
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
          <DialogFooter className="gap-2 mt-4">
            <Button variant="outline" onClick={handleIgnore} disabled={updatingCost}>
              Ignore
            </Button>
            <Button onClick={handleUpdateCost} disabled={updatingCost}>
              {updatingCost ? "Updating…" : "Update Standard Cost"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
