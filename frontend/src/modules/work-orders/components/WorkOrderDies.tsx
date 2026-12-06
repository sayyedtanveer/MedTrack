import { useQuery } from '@tanstack/react-query'
import { dieApi } from '../services/dies'
import { DieDetails } from './DieDetails'
import { historyError } from '@/modules/sales/components/ClientHistoryFiles'
export function WorkOrderDies({ id }: { id: string }) {
  const result = useQuery({ queryKey: ['work-order-dies', id], queryFn: () => dieApi.linked(id), retry: false })
  return <div className="rounded-2xl border bg-white p-5 space-y-4"><h3 className="font-semibold">Linked Dies</h3>
    {result.isPending && <p>Loading dies…</p>}{result.error && <p role="alert">{historyError(result.error)}</p>}
    {result.data?.length === 0 && <p className="text-sm text-muted-foreground">No dies selected for this work order.</p>}
    {result.data?.map(link => <div key={link.id} className="rounded-lg border p-4"><DieDetails die={link.specification} /></div>)}
    {!!result.data?.length && <p className="text-xs text-muted-foreground">Specifications captured when the work order was created.</p>}
  </div>
}
