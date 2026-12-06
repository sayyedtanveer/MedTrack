import { useRef, useState } from 'react'
import { Upload, Download } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { clientHistoryApi } from '../services/clientHistory'
import type { FileMetadata, HistoryClient, HistoryOrder } from '../types/clientHistory'
import { historyError } from './ClientHistoryFiles'
import { parseHistoryManifest } from '../utils/historyManifest'

interface UploadRow extends FileMetadata { file: File; state: 'pending' | 'uploading' | 'saved' | 'duplicate' | 'failed'; message?: string }
export function ClientHistoryUpload({ client, orders, onSaved }: {
  client: HistoryClient; orders: HistoryOrder[]; onSaved: () => void
}) {
  const [open, setOpen] = useState(false)
  const [rows, setRows] = useState<UploadRow[]>([])
  const [error, setError] = useState('')
  const [running, setRunning] = useState(false)
  const active = useRef(false)
  const update = (index: number, change: Partial<UploadRow>) => setRows(values => values.map((row, i) => i === index ? { ...row, ...change } : row))
  const chooseFiles = (files: FileList | null) => {
    if (!files) return
    if (files.length > 25) { setError('Select up to 25 files per batch'); return }
    if ([...files].some(file => file.size === 0 || file.size > 10 * 1024 * 1024)) {
      setError('Each file must contain data and be no larger than 10 MB'); return
    }
    setError('')
    setRows([...files].map(file => ({ file, title: file.name.replace(/\.[^.]+$/, ''), product_name: '',
      order_reference: '', sales_order_id: null, historical_year: null, revision: 'A', reusable: false, state: 'pending' })))
  }
  const applyManifest = async (file: File | undefined) => {
    if (!file) return
    try {
      const records = parseHistoryManifest(await file.text())
      if (records.some(record => !rows.some(row => row.file.name === record.filename))) throw new Error('CSV contains filenames absent from the selected files')
      const invalidYear = records.some(record => record.historical_year && (!/^\d{4}$/.test(record.historical_year) || Number(record.historical_year) < 1900 || Number(record.historical_year) > new Date().getFullYear()))
      if (invalidYear) throw new Error('Historical year must be between 1900 and this year')
      setRows(values => values.map(row => {
        const record = records.find(record => record.filename === row.file.name)
        return record ? { ...row, title: record.title || row.title, product_name: record.product_name || '',
          order_reference: record.order_reference || '', historical_year: record.historical_year ? Number(record.historical_year) : null,
          revision: record.revision || 'A', reusable: record.reusable?.toLowerCase() === 'true' } : row
      }))
      setError('')
    } catch (error) { setError(historyError(error)) }
  }
  const upload = async () => {
    if (active.current) return
    if (rows.some(row => !row.title.trim() || row.title.length > 255 || row.product_name.length > 255 || row.order_reference.length > 100 || !row.revision.trim() || row.revision.length > 20 || (row.historical_year !== null && (!Number.isInteger(row.historical_year) || row.historical_year < 1900 || row.historical_year > new Date().getFullYear())))) {
      setError('Check titles, reference lengths, revisions and historical years before uploading'); return
    }
    active.current = true; setRunning(true); setError('')
    try {
      for (let index = 0; index < rows.length; index++) {
        const row = rows[index]
        if (row.state === 'saved' || row.state === 'duplicate') continue
        update(index, { state: 'uploading', message: '' })
        try {
          const metadata: FileMetadata = { title: row.title.trim(), product_name: row.product_name.trim(),
            order_reference: row.order_reference.trim(), sales_order_id: row.sales_order_id,
            historical_year: row.historical_year, revision: row.revision.trim(), reusable: row.reusable }
          const result = await clientHistoryApi.upload(client.id, row.file, metadata)
          update(index, { state: result.duplicate ? 'duplicate' : 'saved' })
        } catch (error) { update(index, { state: 'failed', message: historyError(error) }) }
      }
      onSaved()
    } finally { active.current = false; setRunning(false) }
  }
  const template = () => {
    const csv = 'filename,title,product_name,order_reference,historical_year,revision,reusable\nchair.pdf,Chair drawing,Wooden chair,OLD-2008-14,2008,A,false\n'
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }))
    const link = document.createElement('a'); link.href = url; link.download = 'client-history-mapping.csv'; link.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
  return <>
    <Button onClick={() => setOpen(true)}><Upload className="mr-2 h-4 w-4" />Bulk Upload</Button>
    <Dialog open={open} onOpenChange={value => { if (!running) setOpen(value) }}>
      <DialogContent className="max-w-6xl max-h-[90vh] overflow-y-auto" onInteractOutside={event => { if (running) event.preventDefault() }}>
        <DialogHeader><DialogTitle>Bulk upload for {client.name}</DialogTitle>
          <DialogDescription>Select files, check their product/order mapping, then upload. Historical references do not create sales orders or change stock.</DialogDescription>
        </DialogHeader>
        <div className="grid gap-4 md:grid-cols-2">
          <div><Label htmlFor="history-files">Designs and documents (up to 25 files, 10 MB each)</Label>
            <Input id="history-files" type="file" multiple disabled={running} accept=".pdf,.png,.jpg,.jpeg,.gif,.webp,.csv,.xls,.xlsx,.dwg,.dxf,.step,.stp" onChange={event => { chooseFiles(event.target.files); event.target.value = '' }} />
          </div>
          <div><Label htmlFor="history-csv">Optional CSV file mapping</Label>
            <Input id="history-csv" type="file" accept=".csv" disabled={running || rows.length === 0} onChange={event => { void applyManifest(event.target.files?.[0]); event.target.value = '' }} />
            <Button variant="link" size="sm" onClick={template}><Download className="mr-1 h-3 w-3" />Download mapping template</Button>
          </div>
        </div>
        {error && <p role="alert" className="text-destructive">{error}</p>}
        {rows.length > 0 && <div className="overflow-x-auto"><table className="w-full text-sm">
          <thead><tr className="border-b text-left"><th className="p-2">File / title</th><th className="p-2">Product</th><th className="p-2">Order mapping</th><th className="p-2">Year / revision</th><th className="p-2">Reuse</th><th className="p-2">Result</th></tr></thead>
          <tbody>{rows.map((row, index) => {
            const disabled = running || row.state === 'saved' || row.state === 'duplicate'
            return <tr key={`${row.file.name}-${index}`} className="border-b align-top">
              <td className="p-2 min-w-48"><p className="text-xs break-all mb-1">{row.file.name}</p><Input aria-label={`Title for ${row.file.name}`} value={row.title} disabled={disabled} onChange={event => update(index, { title: event.target.value })} /></td>
              <td className="p-2 min-w-40"><Input aria-label={`Product for ${row.file.name}`} value={row.product_name} disabled={disabled} onChange={event => update(index, { product_name: event.target.value })} /></td>
              <td className="p-2 min-w-48 space-y-1"><select aria-label={`Order for ${row.file.name}`} value={row.sales_order_id ?? ''} disabled={disabled} className="h-10 w-full rounded-md border px-2" onChange={event => update(index, { sales_order_id: event.target.value || null })}>
                <option value="">Historical reference / no ERP order</option>{orders.map(order => <option key={order.id} value={order.id}>{order.number}</option>)}</select>
                {!row.sales_order_id && <Input aria-label={`Old order reference for ${row.file.name}`} placeholder="Old order reference (optional)" value={row.order_reference} disabled={disabled} onChange={event => update(index, { order_reference: event.target.value })} />}
              </td>
              <td className="p-2 min-w-28 space-y-1"><Input aria-label={`Year for ${row.file.name}`} type="number" placeholder="Year" value={row.historical_year ?? ''} disabled={disabled} onChange={event => update(index, { historical_year: event.target.value ? Number(event.target.value) : null })} />
                <Input aria-label={`Revision for ${row.file.name}`} value={row.revision} disabled={disabled} onChange={event => update(index, { revision: event.target.value })} /></td>
              <td className="p-2"><label className="flex items-start gap-2"><input type="checkbox" disabled={disabled} checked={row.reusable} onChange={event => update(index, { reusable: event.target.checked })} />Company-owned, reusable</label></td>
              <td className="p-2 min-w-32"><span>{row.state}</span>{row.message && <p className="text-xs text-destructive">{row.message}</p>}</td>
            </tr>
          })}</tbody>
        </table></div>}
        <p className="text-xs text-muted-foreground">Files remain client-specific unless you confirm reuse permission. CAD files can be downloaded; PDF and image files support preview. Each file saves separately; retry uploads only failed files.</p>
        <div className="flex justify-end gap-2"><Button variant="outline" disabled={running} onClick={() => setOpen(false)}>Close</Button>
          <Button disabled={running || rows.length === 0 || rows.every(row => ['saved', 'duplicate'].includes(row.state))} onClick={() => void upload()}>{running ? 'Uploading…' : 'Upload reviewed files'}</Button></div>
      </DialogContent>
    </Dialog>
  </>
}
