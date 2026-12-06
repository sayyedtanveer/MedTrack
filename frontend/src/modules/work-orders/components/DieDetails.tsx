import { ClientHistoryFiles } from '@/modules/sales/components/ClientHistoryFiles'
import type { Die, DieFields } from '../services/dies'
export function DieDetails({ die, photo }: { die: DieFields; photo?: Die }) {
  return <div className="space-y-3"><p className="font-semibold">{die.code}</p><p className="text-sm break-words">{die.description}</p>
    <dl className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-sm">{[
      ['ID1', die.id1], ['ID2', die.id2], ['Length', die.length], ['Raw Model', die.raw_model], ['Price', die.price], ['Glass Size', die.glass_size],
    ].map(([label, value]) => <div key={label}><dt className="text-muted-foreground">{label}</dt><dd>{value || '—'}</dd></div>)}</dl>
    {photo?.has_image && <ClientHistoryFiles files={[{ id: photo.id, title: 'Die photo / chart', file_name: `${photo.code}-chart`, content_type: photo.image_type || 'image/png', revision: 'Master', source: 'Die Master', download_url: `/dies/${photo.id}/image`, reusable: false, order_reference: '', product_name: '', historical_year: null, created_at: null }]} />}
  </div>
}
