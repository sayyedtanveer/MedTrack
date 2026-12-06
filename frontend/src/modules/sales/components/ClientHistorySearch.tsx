import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Search } from 'lucide-react'
import { Input } from '@/components/ui/input'
import { Button } from '@/components/ui/button'
import { clientHistoryApi } from '../services/clientHistory'
import { historyError } from './ClientHistoryFiles'
import type { HistoryClient } from '../types/clientHistory'

export function ClientHistorySearch({ onSelect }: { onSelect: (client: HistoryClient) => void }) {
  const [query, setQuery] = useState('')
  const [debounced, setDebounced] = useState('')
  const [offset, setOffset] = useState(0)
  useEffect(() => {
    const timer = setTimeout(() => { setDebounced(query); setOffset(0) }, 250)
    return () => clearTimeout(timer)
  }, [query])
  const results = useQuery({ queryKey: ['client-history-search', debounced, offset],
    queryFn: () => clientHistoryApi.clients(debounced, offset), staleTime: 0 })
  return <div className="space-y-3">
    <div className="relative"><Search className="absolute left-3 top-3 h-4 w-4 text-muted-foreground" />
      <Input aria-label="Search clients" value={query} onChange={event => setQuery(event.target.value)}
        placeholder="Search clients by name, code, phone or email…" className="pl-10" /></div>
    {results.isPending && <p className="text-sm text-muted-foreground">Finding clients…</p>}
    {results.error && <p role="alert" className="text-destructive">{historyError(results.error)}</p>}
    <div className="flex flex-wrap gap-2">
      {results.data?.map(client => <button key={client.id} type="button" onClick={() => onSelect(client)}
        className="rounded-lg border bg-white px-4 py-3 text-left hover:border-blue-500 focus-visible:ring-2 focus-visible:ring-blue-500">
        <span className="block font-medium">{client.name}</span>
        <span className="text-xs text-muted-foreground">{client.code}{!client.is_active ? ' · Inactive' : ''}</span>
      </button>)}
    </div>
    {results.data?.length === 0 && <p className="text-sm text-muted-foreground">No clients match this search.</p>}
    {(offset > 0 || results.data?.length === 30) && <div className="flex gap-2">
      <Button variant="outline" size="sm" disabled={offset === 0} onClick={() => setOffset(value => Math.max(0, value - 30))}>Previous clients</Button>
      <Button variant="outline" size="sm" disabled={results.data?.length !== 30} onClick={() => setOffset(value => value + 30)}>More clients</Button>
    </div>}
  </div>
}
