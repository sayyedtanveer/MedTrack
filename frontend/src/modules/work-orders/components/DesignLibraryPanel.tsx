import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Input } from '@/components/ui/input'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from '@/components/ui/dialog'
import { ClientHistoryFiles, historyError } from '@/modules/sales/components/ClientHistoryFiles'
import { DesignLibraryUpload } from './DesignLibraryUpload'
import { designLibraryApi, type LibraryFile } from '../services/designLibrary'
export function DesignLibraryPanel({ workOrderId = '', lines = [], onLinked, initialSearch = '' }: {
  workOrderId?: string; lines?: { id: string; product_name?: string; product_id?: string }[]; onLinked?: () => void; initialSearch?: string
}) {
  const cache = useQueryClient()
  const [input, setInput] = useState(initialSearch), [query, setQuery] = useState(initialSearch), [offset, setOffset] = useState(0)
  const [selected, setSelected] = useState<LibraryFile | null>(null), [target, setTarget] = useState(workOrderId)
  const [woInput, setWoInput] = useState(''), [woQuery, setWoQuery] = useState(''), [line, setLine] = useState('')
  const [permission, setPermission] = useState(false), [print, setPrint] = useState(true), [pack, setPack] = useState(false)
  const [busy, setBusy] = useState(false), [error, setError] = useState(''), [message, setMessage] = useState('')
  useEffect(() => { setInput(initialSearch) }, [initialSearch])
  useEffect(() => { const timer = setTimeout(() => { setQuery(input); setOffset(0) }, 300); return () => clearTimeout(timer) }, [input])
  useEffect(() => { const timer = setTimeout(() => setWoQuery(woInput), 300); return () => clearTimeout(timer) }, [woInput])
  const result = useQuery({ queryKey: ['design-library', query, offset], queryFn: () => designLibraryApi.search(query, offset), staleTime: 0 })
  const workOrders = useQuery({ queryKey: ['design-library-work-orders', woQuery], queryFn: () => designLibraryApi.workOrders(woQuery), enabled: Boolean(selected) && !workOrderId })
  const refresh = () => { void cache.invalidateQueries({ queryKey: ['design-library'] }) }
  const link = async () => {
    setBusy(true); setError('')
    try {
      const result = await designLibraryApi.link(selected!.id, target, line, permission, print, pack)
      setMessage(result.duplicate ? 'This revision is already linked to the selected work order.' : 'Design linked to work order. It is now available in Documents and the related client history.')
      setSelected(null); refresh(); void cache.invalidateQueries({ queryKey: ['client-history'] }); onLinked?.()
    } catch (error) { setError(historyError(error)) } finally { setBusy(false) }
  }
  return <div className="space-y-5">
    <div className="flex flex-wrap gap-3"><Input className="flex-1 min-w-56" aria-label="Search design library" placeholder="Search design, product, filename, reference or linked work-order number…" value={input} onChange={event => setInput(event.target.value)} />{!workOrderId && <DesignLibraryUpload onSaved={refresh} />}</div>
    {message && <p role="status" className="text-sm text-green-700">{message}</p>}
    {result.isPending && <p>Loading designs…</p>}{result.error && <p role="alert">{historyError(result.error)}</p>}
    {result.data && <><p className="text-sm text-muted-foreground">{result.data.total} document revisions · Independent of clients until linked to a work order</p>
      {!result.data.items.length && <p>No designs match this search. Upload existing files to get started.</p>}
      {result.data.items.map(file => <div key={file.id} className="rounded-xl border bg-white p-4 space-y-3">
        <ClientHistoryFiles files={[file]} /><p className="text-sm text-muted-foreground break-words">{file.category} · {file.status}{file.reference && ` · ${file.reference}`}</p>
        <div className="flex flex-wrap gap-3 items-center"><Button variant="outline" disabled={file.status !== 'APPROVED'} onClick={() => { setSelected(file); setTarget(workOrderId); setLine(''); setPermission(false); setPrint(true); setPack(false); setError('') }}>Link to {workOrderId ? 'this work order' : 'work order'}</Button>
          {file.work_orders.map(wo => <Link className="text-sm text-blue-600 hover:underline" key={wo.id} to={`/work-orders/${wo.id}`}>{wo.number}</Link>)}
        </div>
      </div>)}
      <div className="flex items-center gap-3"><Button variant="outline" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 30))}>Previous</Button><span className="text-sm">{result.data.total ? offset + 1 : 0}–{Math.min(offset + 30, result.data.total)} of {result.data.total}</span><Button variant="outline" disabled={offset + 30 >= result.data.total} onClick={() => setOffset(offset + 30)}>Next</Button></div>
    </>}
    <Dialog open={Boolean(selected)} onOpenChange={open => { if (!open && !busy) setSelected(null) }}><DialogContent><DialogHeader><DialogTitle>Link {selected?.title}</DialogTitle><DialogDescription>Attach revision {selected?.revision} without copying or changing the original file.</DialogDescription></DialogHeader>
      {!workOrderId && <><Input aria-label="Search work orders" placeholder="Search work-order number" value={woInput} onChange={event => setWoInput(event.target.value)} />
        {workOrders.error && <p role="alert">{historyError(workOrders.error)}</p>}
        <select aria-label="Work order" className="h-10 w-full rounded-md border px-2" value={target} onChange={event => setTarget(event.target.value)} disabled={busy}><option value="">Select work order</option>{workOrders.data?.map(wo => <option key={wo.id} value={wo.id}>{wo.number}</option>)}</select></>}
      {workOrderId && <select aria-label="Product line" value={line} onChange={event => setLine(event.target.value)} disabled={busy} className="h-10 w-full rounded-md border px-2"><option value="">Entire work order</option>{lines.map(row => <option key={row.id} value={row.id}>{row.product_name || row.product_id || row.id}</option>)}</select>}
      <label className="flex gap-2 text-sm"><input type="checkbox" checked={permission} disabled={busy} onChange={event => setPermission(event.target.checked)} />I confirm this design may be used for this work order/client.</label>
      <label className="flex gap-2 text-sm"><input type="checkbox" checked={print} disabled={busy} onChange={event => setPrint(event.target.checked)} />Show in work order PDF</label>
      <label className="flex gap-2 text-sm"><input type="checkbox" checked={pack} disabled={busy} onChange={event => setPack(event.target.checked)} />Include in document package</label>
      {error && <p role="alert" className="text-destructive">{error}</p>}<Button disabled={!target || !permission || busy} onClick={() => void link()}>{busy ? 'Linking…' : 'Confirm link'}</Button>
    </DialogContent></Dialog>
  </div>
}
