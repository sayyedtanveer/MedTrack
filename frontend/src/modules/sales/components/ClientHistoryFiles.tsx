import { useEffect, useState } from 'react'
import { isAxiosError } from 'axios'
import { Download, Eye, FileText, Copy } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { extractErrorMessage } from '@/services/api-client'
import { clientHistoryApi } from '../services/clientHistory'
import type { HistoryFile } from '../types/clientHistory'

export function historyError(error: unknown): string {
  return isAxiosError(error) ? extractErrorMessage(error) : error instanceof Error ? error.message : 'Request failed'
}

export function ClientHistoryFiles({ files, onReuse }: { files: HistoryFile[]; onReuse?: (file: HistoryFile) => void }) {
  const [preview, setPreview] = useState<{ file: HistoryFile; url: string } | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState('')
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview.url) }, [preview])
  const open = async (file: HistoryFile, download: boolean) => {
    setBusy(file.id); setError('')
    try {
      const content = await clientHistoryApi.file(file)
      const url = URL.createObjectURL(new Blob([content], { type: file.content_type }))
      if (download) {
        const link = document.createElement('a')
        link.href = url; link.download = file.file_name; link.click()
        setTimeout(() => URL.revokeObjectURL(url), 1000)
      } else setPreview({ file, url })
    } catch (error) { setError(historyError(error)) }
    finally { setBusy(null) }
  }
  return <div className="space-y-3">
    {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    {files.length === 0 && <p className="text-sm text-muted-foreground">No linked files recorded.</p>}
    <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
      {files.map(file => <div key={`${file.source}-${file.id}`} className="rounded-xl border bg-white p-4 space-y-3">
        <div className="flex gap-3"><FileText className="mt-1 h-5 w-5 shrink-0 text-blue-600" />
          <div className="min-w-0"><p className="font-medium break-words">{file.title}</p>
            <p className="text-xs text-muted-foreground break-all">{file.file_name}</p></div></div>
        <p className="text-xs text-muted-foreground">{file.source} · Revision {file.revision}</p>
        {(file.product_name || file.order_reference || file.historical_year) && <p className="text-sm">
          {[file.product_name, file.order_reference, file.historical_year].filter(Boolean).join(' · ')}
        </p>}
        <div className="flex flex-wrap gap-2">
          {(file.content_type === 'application/pdf' || file.content_type.startsWith('image/')) &&
            <Button size="sm" variant="outline" disabled={busy === file.id} onClick={() => void open(file, false)}><Eye className="mr-1 h-4 w-4" />Preview</Button>}
          <Button size="sm" variant="outline" disabled={busy === file.id} onClick={() => void open(file, true)}><Download className="mr-1 h-4 w-4" />Download</Button>
          {file.reusable && onReuse && <Button size="sm" variant="outline" onClick={() => onReuse(file)}><Copy className="mr-1 h-4 w-4" />Reuse design</Button>}
        </div>
      </div>)}
    </div>
    <Dialog open={Boolean(preview)} onOpenChange={open => { if (!open) setPreview(null) }}>
      <DialogContent className="max-w-5xl"><DialogHeader><DialogTitle>{preview?.file.title}</DialogTitle></DialogHeader>
        {preview?.file.content_type.startsWith('image/') ? <img src={preview.url} alt={preview.file.title} className="max-h-[70vh] w-full object-contain" />
          : preview && <iframe title={preview.file.title} src={preview.url} className="h-[70vh] w-full rounded border" />}
      </DialogContent>
    </Dialog>
  </div>
}
