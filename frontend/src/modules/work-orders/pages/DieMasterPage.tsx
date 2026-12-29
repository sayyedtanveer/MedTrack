import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { PageHeader } from '@/components/layout/PageHeader'
import { Input } from '@/components/ui/input'
import { Button } from '@/components/ui/button'
import { usePermissions } from '@/hooks/usePermissions'
import { historyError } from '@/modules/sales/components/ClientHistoryFiles'
import { dieApi } from '../services/dies'
import { DieForm } from '../components/DieForm'
import { DieDetails } from '../components/DieDetails'
export default function DieMasterPage() {
  const { isAdmin } = usePermissions(), cache = useQueryClient()
  const [params] = useSearchParams()
  const search = params.get('search') || ''
  const [input, setInput] = useState(search), [query, setQuery] = useState(search), [offset, setOffset] = useState(0)
  useEffect(() => { setInput(search) }, [search])
  useEffect(() => { const timer = setTimeout(() => { setQuery(input); setOffset(0) }, 300); return () => clearTimeout(timer) }, [input])
  const result = useQuery({ queryKey: ['die-master', query, offset], queryFn: () => dieApi.search(query, offset), retry: false })
  return <div className="space-y-6"><PageHeader title="Die Master" description="Find reusable dies by code, description, dimensions, raw model or glass size." action={isAdmin() ? <DieForm onCreated={() => { void cache.invalidateQueries({ queryKey: ['die-master'] }) }} /> : undefined} />
    <Input aria-label="Search dies" placeholder="Search code, description, ID1, ID2, length, raw model or glass size…" value={input} onChange={e => setInput(e.target.value)} />
    {result.isPending && <p>Loading dies…</p>}{result.error && <p role="alert" className="text-destructive">{historyError(result.error)}</p>}
    {result.data && <><p className="text-sm text-muted-foreground">{result.data.total} dies found</p><div className="grid gap-4 md:grid-cols-2">{result.data.items.map(die => <div key={die.id} className="rounded-xl border bg-white p-5"><DieDetails die={die} photo={die} /></div>)}</div>
      {!result.data.total && <p>No dies found. Add an existing die to start your master.</p>}
      <div className="flex gap-3"><Button variant="outline" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 30))}>Previous</Button><Button variant="outline" disabled={offset + 30 >= result.data.total} onClick={() => setOffset(offset + 30)}>Next</Button></div>
    </>}
  </div>
}
