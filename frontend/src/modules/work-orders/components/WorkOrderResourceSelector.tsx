import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Input } from '@/components/ui/input'
import { Button } from '@/components/ui/button'
import { usePermissions } from '@/hooks/usePermissions'
import { historyError } from '@/modules/sales/components/ClientHistoryFiles'
import type { LibraryFile } from '../services/designLibrary'
import { dieApi, type Die } from '../services/dies'
import { DieForm } from './DieForm'

export interface ResourceSelection { documents: LibraryFile[]; dies: Die[]; confirmed: boolean }

export function WorkOrderResourceSelector({ value, onChange, disabled }: { value: ResourceSelection; onChange: (value: ResourceSelection) => void; disabled: boolean }) {
  const { isAdmin } = usePermissions()
  const [dieInput, setDieInput] = useState('')
  const [dieQuery, setDieQuery] = useState('')
  const [dieOffset, setDieOffset] = useState(0)

  useEffect(() => {
    const timer = setTimeout(() => { setDieQuery(dieInput); setDieOffset(0) }, 300)
    return () => clearTimeout(timer)
  }, [dieInput])

  const dies = useQuery({ queryKey: ['resource-dies', dieQuery, dieOffset], queryFn: () => dieApi.search(dieQuery, dieOffset), retry: false })

  const selectDie = (die: Die) => onChange({
    ...value,
    dies: value.dies.some(item => item.id === die.id)
      ? value.dies.filter(item => item.id !== die.id)
      : [...value.dies, die],
  })

  return (
    <section className="rounded-2xl border bg-card p-6 shadow-sm space-y-5">
      <div>
        <h2 className="text-lg font-semibold">Dies</h2>
        <p className="text-sm text-muted-foreground">Optional. Selected dies will be linked when this work order is saved.</p>
      </div>
      <fieldset disabled={disabled} className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Input
            aria-label="Search work order dies"
            placeholder="Search die code, description or glass size…"
            value={dieInput}
            onChange={e => setDieInput(e.target.value)}
            className="flex-1"
          />
          {isAdmin() && (
            <DieForm onCreated={die => { onChange({ ...value, dies: [...value.dies, die] }); void dies.refetch() }} />
          )}
        </div>
        {dies.error && <p role="alert" className="text-destructive">{historyError(dies.error)}</p>}
        {dies.isPending && <p className="text-sm text-muted-foreground">Loading dies…</p>}
        <div className="max-h-48 overflow-auto space-y-2">
          {dies.data?.items.map(die => (
            <label className="flex gap-2 rounded-lg border p-3 text-sm cursor-pointer hover:bg-muted/40" key={die.id}>
              <input type="checkbox" checked={value.dies.some(item => item.id === die.id)} onChange={() => selectDie(die)} />
              <span>
                {die.code} · {die.description}
                <span className="block text-xs text-muted-foreground">
                  ID1 {die.id1 ?? '—'} · ID2 {die.id2 ?? '—'} · Length {die.length ?? '—'} · Glass {die.glass_size || '—'}
                </span>
              </span>
            </label>
          ))}
        </div>
        {dies.data && (
          <div className="flex gap-2">
            <Button type="button" variant="outline" size="sm" disabled={!dieOffset} onClick={() => setDieOffset(Math.max(0, dieOffset - 30))}>Previous</Button>
            <Button type="button" variant="outline" size="sm" disabled={dieOffset + 30 >= dies.data.total} onClick={() => setDieOffset(dieOffset + 30)}>More</Button>
          </div>
        )}
        {value.dies.length > 0 && (
          <div className="flex flex-wrap gap-2 pt-1">
            {value.dies.map(die => (
              <button type="button" key={die.id} className="rounded-md border px-2 py-1 text-xs hover:bg-muted" onClick={() => selectDie(die)}>
                {die.code} ×
              </button>
            ))}
          </div>
        )}
      </fieldset>
    </section>
  )
}
