import { useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from '@/components/ui/dialog'
import { historyError } from '@/modules/sales/components/ClientHistoryFiles'
import { designLibraryApi, type LibraryMetadata } from '../services/designLibrary'
interface Row extends LibraryMetadata { file: File; state: string; error?: string }
export function DesignLibraryUpload({ onSaved }: { onSaved: () => void }) {
  const [open, setOpen] = useState(false), [rows, setRows] = useState<Row[]>([])
  const [busy, setBusy] = useState(false), [error, setError] = useState('')
  const active = useRef(false)
  const update = (i: number, patch: Partial<Row>) => setRows(values => values.map((row, index) => index === i ? { ...row, ...patch } : row))
  const upload = async () => {
    if (active.current) return
    if (rows.some(row => !row.title.trim() || !row.revision.trim() || !row.category.trim())) { setError('Title, category and revision are required'); return }
    active.current = true; setBusy(true); setError('')
    try {
      for (let i = 0; i < rows.length; i++) {
        const row = rows[i]
        if (['saved', 'duplicate'].includes(row.state)) continue
        update(i, { state: 'uploading', error: '' })
        try {
          const result = await designLibraryApi.upload(row.file, { title: row.title.trim(), category: row.category.trim(), revision: row.revision.trim(), reference: row.reference.trim() })
          update(i, { state: result.duplicate ? 'duplicate' : 'saved' })
        } catch (error) { update(i, { state: 'failed', error: historyError(error) }) }
      }
      onSaved()
    } finally { active.current = false; setBusy(false) }
  }
  return <><Button onClick={() => setOpen(true)}>Bulk Upload</Button>
    <Dialog open={open} onOpenChange={value => { if (!busy) setOpen(value) }}><DialogContent className="max-w-5xl max-h-[90vh] overflow-y-auto">
      <DialogHeader><DialogTitle>Upload to Design Library</DialogTitle><DialogDescription>Store existing documents independently of clients. Link a specific revision to a work order when needed.</DialogDescription></DialogHeader>
      <label className="space-y-2 text-sm font-medium">Select up to 25 files · 10 MB each<Input type="file" multiple disabled={busy} accept=".pdf,.png,.jpg,.jpeg,.gif,.webp,.csv,.doc,.docx,.xls,.xlsx,.dwg,.dxf,.step,.stp" onChange={event => {
        const files = Array.from(event.target.files ?? []); event.target.value = ''
        if (files.length > 25 || files.some(file => !file.size || file.size > 10 * 1024 * 1024)) { setError('Select up to 25 nonempty files, each no larger than 10 MB'); return }
        setError(''); setRows(files.map(file => ({ file, title: file.name.replace(/\.[^.]+$/, ''), category: 'Drawing', revision: 'A', reference: '', state: 'pending' })))
      }} /></label>
      <p className="text-sm text-muted-foreground">Use reference for product name, dimensions, old order/work-order number, year or other search keywords. Upload only documents your organisation may store.</p>
      {error && <p role="alert" className="text-destructive">{error}</p>}
      <div className="overflow-x-auto"><table className="w-full text-sm"><thead><tr className="border-b text-left"><th>File / title</th><th>Category / revision</th><th>Product / old reference / keywords</th><th>Result</th></tr></thead><tbody>
        {rows.map((row, i) => { const disabled = busy || ['saved', 'duplicate'].includes(row.state); return <tr key={i} className="border-b align-top">
          <td className="p-2 min-w-48"><p className="mb-1 text-xs break-all">{row.file.name}</p><Input aria-label={`Title for ${row.file.name}`} maxLength={255} value={row.title} disabled={disabled} onChange={event => update(i, { title: event.target.value })} /></td>
          <td className="p-2 min-w-36 space-y-2"><Input aria-label={`Category for ${row.file.name}`} maxLength={50} value={row.category} disabled={disabled} onChange={event => update(i, { category: event.target.value })} /><Input aria-label={`Revision for ${row.file.name}`} maxLength={20} value={row.revision} disabled={disabled} onChange={event => update(i, { revision: event.target.value })} /></td>
          <td className="p-2 min-w-56"><Input aria-label={`Reference for ${row.file.name}`} maxLength={700} value={row.reference} disabled={disabled} onChange={event => update(i, { reference: event.target.value })} /></td>
          <td className="p-2 min-w-28">{row.state}{row.error && <p className="text-destructive">{row.error}</p>}</td>
        </tr> })}
      </tbody></table></div>
      <p className="text-xs text-muted-foreground">Each file saves separately. Retry skips saved files and duplicates. Uploading does not create orders or link a client.</p>
      <div className="flex justify-end gap-2"><Button variant="outline" disabled={busy} onClick={() => setOpen(false)}>Close</Button><Button onClick={() => void upload()} disabled={busy || !rows.length || rows.every(row => ['saved', 'duplicate'].includes(row.state))}>{busy ? 'Uploading…' : 'Upload reviewed files'}</Button></div>
    </DialogContent></Dialog>
  </>
}
