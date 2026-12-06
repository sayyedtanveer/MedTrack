import { useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from '@/components/ui/dialog'
import { historyError } from '@/modules/sales/components/ClientHistoryFiles'
import { dieApi, type Die, type DieFields } from '../services/dies'

const generateCode = () => `DIE-${Date.now().toString(36).toUpperCase()}`

const makeEmpty = (): DieFields => ({ code: generateCode(), description: '', id1: null, id2: null, length: null, raw_model: '', price: '0', glass_size: '' })

export function DieForm({ onCreated }: { onCreated: (die: Die) => void }) {
  const [open, setOpen] = useState(false)
  const [value, setValue] = useState<DieFields>(makeEmpty)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const active = useRef(false)

  const field = (key: keyof DieFields, v: string | null) => setValue(current => ({ ...current, [key]: v }))

  const save = async () => {
    if (active.current) return
    if (!value.code.trim() || !value.description.trim()) { setError('Code and description are required'); return }
    active.current = true; setBusy(true); setError('')
    try {
      const die = await dieApi.create({ ...value, code: value.code.trim().toUpperCase(), description: value.description.trim() }, null)
      onCreated(die); setOpen(false); setValue(makeEmpty())
    } catch (err) { setError(historyError(err)) } finally { active.current = false; setBusy(false) }
  }

  const handleOpen = () => { setError(''); setValue(makeEmpty()); setOpen(true) }

  return (
    <>
      <Button type="button" onClick={handleOpen}>Add Die</Button>
      <Dialog open={open} onOpenChange={v => { if (!busy) setOpen(v) }}>
        <DialogContent className="max-w-xl max-h-[90vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Add Die</DialogTitle>
            <DialogDescription>Reusable die master. Keep ID1, ID2 and length in your existing measurement convention.</DialogDescription>
          </DialogHeader>
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="text-sm space-y-1">
              Die ID (auto-generated, editable)
              <Input aria-label="Die code" maxLength={50} value={value.code} disabled={busy} onChange={e => field('code', e.target.value)} placeholder="DIE-ABC123" />
            </label>
            <label className="text-sm space-y-1">
              Glass Size
              <Input maxLength={100} value={value.glass_size} disabled={busy} onChange={e => field('glass_size', e.target.value)} placeholder="H14" />
            </label>
            <label className="text-sm space-y-1 sm:col-span-2">
              Description *
              <Input aria-label="Die description" maxLength={1000} value={value.description} disabled={busy} onChange={e => field('description', e.target.value)} placeholder="7 X 8 310 LG (FLOW STAR)" />
            </label>
            {(['id1', 'id2', 'length'] as const).map(key => (
              <label className="text-sm space-y-1" key={key}>
                {key === 'length' ? 'Length' : key.toUpperCase()}
                <Input type="number" min="0" step="0.001" value={value[key] ?? ''} disabled={busy} onChange={e => field(key, e.target.value || null)} />
              </label>
            ))}
            <label className="text-sm space-y-1">
              Price
              <Input type="number" min="0" step="0.01" value={value.price} disabled={busy} onChange={e => field('price', e.target.value || '0')} />
            </label>
          </div>
          {error && <p role="alert" className="text-destructive">{error}</p>}
          <p className="text-xs text-muted-foreground">Saving a die does not change inventory or create a purchase transaction.</p>
          <Button type="button" disabled={busy} onClick={() => void save()}>{busy ? 'Saving…' : 'Save Die'}</Button>
        </DialogContent>
      </Dialog>
    </>
  )
}
