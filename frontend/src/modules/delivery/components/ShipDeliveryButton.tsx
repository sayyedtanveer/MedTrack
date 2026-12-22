import { useState } from "react"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog"
import { deliveryService, type Delivery } from "@/services/delivery.service"
import { extractErrorMessage } from "@/services/api-client"
import { toast } from "@/hooks/use-toast"

type Shipment = Pick<Delivery, "id" | "delivery_number" | "carrier" | "tracking_number" | "notes">

export function ShipDeliveryButton({ delivery, disabled }: { delivery: Shipment; disabled?: boolean }) {
  const [open, setOpen] = useState(false)
  const [carrier, setCarrier] = useState("")
  const [tracking, setTracking] = useState("")
  const [notes, setNotes] = useState("")
  const client = useQueryClient()
  const ship = useMutation({
    mutationFn: () => deliveryService.ship(delivery.id, {
      carrier: carrier.trim(), tracking_number: tracking.trim(), notes: notes.trim(),
    }),
    onSuccess: () => {
      setOpen(false)
      toast({ title: "Delivery marked as shipped" })
      for (const key of ["deliveries", "active-deliveries", "delivery-dispatch-queue", "sales-orders", "sales-order"]) {
        void client.invalidateQueries({ queryKey: [key] })
      }
    },
  })
  const ready = !disabled && !ship.isPending && carrier.trim() && tracking.trim() && notes.trim()
  return (
    <>
      <Button size="sm" disabled={disabled || ship.isPending} onClick={() => {
        ship.reset()
        setCarrier(delivery.carrier ?? "")
        setTracking(delivery.tracking_number ?? "")
        setNotes(delivery.notes ?? "")
        setOpen(true)
      }}>Ship</Button>
      <Dialog open={open} onOpenChange={value => { if (!ship.isPending) setOpen(value) }}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Ship {delivery.delivery_number}</DialogTitle>
            <DialogDescription>Confirm the shipping details before stock leaves inventory.</DialogDescription>
          </DialogHeader>
          <label>Carrier *<Input required maxLength={120} value={carrier} onChange={e => setCarrier(e.target.value)} /></label>
          <label>Tracking Number *<Input required maxLength={120} value={tracking} onChange={e => setTracking(e.target.value)} /></label>
          <label>Notes *<Input required value={notes} onChange={e => setNotes(e.target.value)} /></label>
          {ship.isError && <p role="alert">{extractErrorMessage(ship.error)}</p>}
          <Button disabled={!ready} onClick={() => { if (ready) ship.mutate() }}>
            {ship.isPending ? "Shipping…" : "Confirm shipment"}
          </Button>
        </DialogContent>
      </Dialog>
    </>
  )
}
