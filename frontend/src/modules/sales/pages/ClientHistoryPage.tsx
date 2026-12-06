import { useEffect, useState } from 'react'
import { Link, useParams, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Users, ShoppingBag, FileText, IndianRupee } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Badge } from '@/components/ui/badge'
import { usePermissions } from '@/hooks/usePermissions'
import { formatCurrency } from '@/utils/currency'
import { ClientHistorySearch } from '../components/ClientHistorySearch'
import { ClientHistoryFiles, historyError } from '../components/ClientHistoryFiles'
import { clientHistoryApi } from '../services/clientHistory'

function Pagination({ offset, size, total, onChange, name }: {
  offset: number; size: number; total: number; onChange: (offset: number) => void; name: string
}) {
  if (total <= size) return null
  return <div className="mt-4 flex flex-wrap items-center justify-between gap-3 text-sm">
    <span>{offset + 1}–{Math.min(offset + size, total)} of {total} {name}</span>
    <div className="flex gap-2"><Button variant="outline" size="sm" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - size))}>Previous {name}</Button>
      <Button variant="outline" size="sm" disabled={offset + size >= total} onClick={() => onChange(offset + size)}>More {name}</Button></div>
  </div>
}

export default function ClientHistoryPage() {
  const { id = '' } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const { isAdmin } = usePermissions()
  const [ordersOffset, setOrdersOffset] = useState(0)
  const [archiveOffset, setArchiveOffset] = useState(0)
  const [invoiceOffset, setInvoiceOffset] = useState(0)
  const [filter, setFilter] = useState('')
  const [query, setQuery] = useState('')
  useEffect(() => {
    setOrdersOffset(0); setArchiveOffset(0); setInvoiceOffset(0); setFilter(''); setQuery('')
  }, [id])
  useEffect(() => {
    const timer = setTimeout(() => { setQuery(filter); setOrdersOffset(0); setArchiveOffset(0) }, 300)
    return () => clearTimeout(timer)
  }, [filter])
  const history = useQuery({ queryKey: ['client-history', id, ordersOffset, archiveOffset, invoiceOffset, query],
    queryFn: () => clientHistoryApi.history(id, ordersOffset, archiveOffset, invoiceOffset, query),
    enabled: Boolean(id) && isAdmin(), staleTime: 0, retry: false })
  const data = history.data
  if (!isAdmin()) return <p role="alert">Client history is available to administrators only.</p>
  return <div className="space-y-6">
    <PageHeader title="Client History" description="Find a client’s orders, products, designs and documents."
      />
    <Card><CardContent className="pt-6"><ClientHistorySearch onSelect={client => navigate(`/sales/clients/${client.id}`)} /></CardContent></Card>
    {!id && <Card><CardContent className="py-12 text-center"><Users className="mx-auto mb-3 h-10 w-10 text-blue-600" /><h2 className="font-semibold">Choose a client to see their full history</h2><p className="mt-2 text-sm text-muted-foreground">Their orders, ordered products and linked files appear together below.</p></CardContent></Card>}
    {history.isPending && id && <p>Loading client history…</p>}
    {history.error && <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-destructive">
      {historyError(history.error)}<Button variant="outline" className="ml-3" onClick={() => void history.refetch()}>Retry</Button>
    </div>}
    {data && <>
      <Card><CardHeader><div className="flex flex-wrap items-center gap-3"><CardTitle>{data.client.name}</CardTitle><Badge variant="outline">{data.client.code}</Badge><Badge variant="outline">{data.client.is_active ? 'Active' : 'Inactive'}</Badge></div></CardHeader>
        <CardContent><div className="grid gap-4 text-sm md:grid-cols-3">
          <div><p className="text-muted-foreground">Contact</p><p>{data.client.email || 'Email not recorded'}</p><p>{data.client.phone || 'Phone not recorded'}</p></div>
          <div><p className="text-muted-foreground">Address</p><p className="whitespace-pre-wrap">{data.address || 'Not recorded'}</p></div>
          <div><p className="text-muted-foreground">GST / credit</p><p>{data.gst_number || 'GST not recorded'}</p><p>Credit used {formatCurrency(Number(data.credit_used))} · Limit {Number(data.credit_limit) === 0 ? 'Unlimited' : formatCurrency(Number(data.credit_limit))}</p></div>
        </div></CardContent></Card>
      <div className="grid gap-4 sm:grid-cols-3">{[
        { label: 'Orders recorded', value: data.total_orders, icon: ShoppingBag },
        { label: 'Order value', value: formatCurrency(Number(data.total_sales)), icon: IndianRupee },
        { label: 'Archive files matching search', value: data.archive_total, icon: FileText },
      ].map(item => <Card key={item.label}><CardContent className="flex items-center gap-4 pt-6"><item.icon className="h-6 w-6 text-blue-600" /><div><p className="text-sm text-muted-foreground">{item.label}</p><p className="text-2xl font-semibold">{item.value}</p></div></CardContent></Card>)}</div>
      <Input aria-label="Search client products and documents" placeholder="Search this client’s products, order numbers or archive files…" value={filter} onChange={event => setFilter(event.target.value)} />
      <section className="space-y-4" aria-label="Order history"><h2 className="text-xl font-semibold">Order History</h2>
        {data.orders.length === 0 && <p className="text-sm text-muted-foreground">No orders match this client and search.</p>}
        {data.orders.map(order => <Card key={order.id}><CardHeader>
          <div className="flex flex-wrap justify-between gap-3"><div><Link className="font-semibold text-blue-600 hover:underline" to={`/sales/orders/${order.id}`}>{order.number}</Link><p className="text-sm text-muted-foreground">{order.order_date} · {formatCurrency(Number(order.total))}</p></div><Badge variant="outline" className="h-fit">{order.status.replace(/_/g, ' ')}</Badge></div>
        </CardHeader><CardContent className="space-y-4">
          <div className="overflow-x-auto"><table className="w-full text-sm"><thead><tr className="border-b text-left text-muted-foreground"><th className="py-2">Product</th><th>Quantity</th><th>Unit price</th><th>Status</th></tr></thead>
            <tbody>{order.products.map((product, index) => <tr key={`${product.id}-${index}`} className="border-b"><td className="py-3"><p className="font-medium">{product.name}</p><p className="text-xs text-muted-foreground">{product.code}</p></td><td>{Number(product.quantity)}</td><td>{formatCurrency(Number(product.unit_price))}</td><td>{product.status.replace(/_/g, ' ')}</td></tr>)}</tbody>
          </table></div><h3 className="text-sm font-semibold">Linked designs & documents</h3><ClientHistoryFiles files={order.files} />
        </CardContent></Card>)}
        <Pagination offset={ordersOffset} size={20} total={data.matching_orders} onChange={setOrdersOffset} name="orders" />
      </section>
      <Card><CardHeader><CardTitle>Design & Document Archive</CardTitle><p className="text-sm text-muted-foreground">Documents and designs recorded for this client.</p></CardHeader><CardContent>
        <ClientHistoryFiles files={data.archive} /><Pagination offset={archiveOffset} size={30} total={data.archive_total} onChange={setArchiveOffset} name="files" />
      </CardContent></Card>
      <Card><CardHeader><CardTitle>Invoices & Payments</CardTitle></CardHeader><CardContent>
        {data.invoices.length === 0 ? <p className="text-sm text-muted-foreground">No invoices recorded.</p> : <div className="overflow-x-auto"><table className="w-full text-sm"><thead><tr className="border-b text-left"><th className="py-2">Invoice</th><th>Status</th><th>Total</th><th>Paid</th><th>Balance</th></tr></thead><tbody>
          {data.invoices.map(invoice => <tr key={invoice.id} className="border-b"><td className="py-3"><Link className="text-blue-600 hover:underline" to={`/finance/invoices/${invoice.id}`}>{invoice.number}</Link></td><td>{invoice.status}</td><td>{formatCurrency(Number(invoice.total))}</td><td>{formatCurrency(Number(invoice.paid))}</td><td>{formatCurrency(Number(invoice.total) - Number(invoice.paid))}</td></tr>)}
        </tbody></table></div>}
        <Pagination offset={invoiceOffset} size={20} total={data.invoice_total} onChange={setInvoiceOffset} name="invoices" />
      </CardContent></Card>
    </>}
  </div>
}
