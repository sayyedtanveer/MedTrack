import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { ClientHistorySearch } from './ClientHistorySearch'
import { historyError } from './ClientHistoryFiles'
import { clientHistoryApi } from '../services/clientHistory'
import type { HistoryClient, HistoryFile } from '../types/clientHistory'

export function ClientHistoryReuse({ file, onClose, onSaved }: { file: HistoryFile; onClose: () => void; onSaved: () => void }) {
  const [client, setClient] = useState<HistoryClient | null>(null)
  const [reference, setReference] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const save = async () => {
    if (!client) return
    setBusy(true); setError('')
    try {
      await clientHistoryApi.reuse(file.id, client.id, { title: file.title, product_name: file.product_name,
        order_reference: reference, sales_order_id: null, historical_year: null, revision: file.revision, reusable: false })
      onSaved(); onClose()
    } catch (error) { setError(historyError(error)) }
    finally { setBusy(false) }
  }
  return <Dialog open onOpenChange={open => { if (!open && !busy) onClose() }}>
    <DialogContent className="max-w-2xl"><DialogHeader><DialogTitle>Reuse {file.title}</DialogTitle>
      <DialogDescription>Link this approved reusable file to another client’s archive. The original stays preserved. Adapted drawings should be uploaded as a new revision.</DialogDescription></DialogHeader>
      {!busy && <ClientHistorySearch onSelect={setClient} />}
      {client && <p className="font-medium">Selected client: {client.name} · {client.code}</p>}
      <div><Label htmlFor="reuse-reference">New enquiry / order reference (optional)</Label><Input id="reuse-reference" maxLength={100} value={reference} onChange={event => setReference(event.target.value)} disabled={busy} /></div>
      {error && <p role="alert" className="text-destructive">{error}</p>}
      <Button disabled={!client || busy} onClick={() => void save()}>{busy ? 'Linking…' : 'Link design to selected client'}</Button>
    </DialogContent>
  </Dialog>
}
