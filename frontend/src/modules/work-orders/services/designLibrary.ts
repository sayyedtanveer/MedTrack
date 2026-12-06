import api from '@/services/api-client'
import type { HistoryFile } from '@/modules/sales/types/clientHistory'
export interface LibraryFile extends HistoryFile {
  category: string
  status: string
  reference: string
  work_orders: { id: string; number: string }[]
}
export interface LibraryMetadata { title: string; category: string; revision: string; reference: string }
export const designLibraryApi = {
  async search(q: string, offset: number): Promise<{ items: LibraryFile[]; total: number }> {
    return (await api.get('/design-library', { params: { q, offset } })).data
  },
  async workOrders(q: string): Promise<{ id: string; number: string }[]> {
    return (await api.get('/design-library/work-orders', { params: { q } })).data
  },
  async upload(file: File, metadata: LibraryMetadata): Promise<{ duplicate: boolean }> {
    const body = new FormData(); body.append('file', file); body.append('metadata', JSON.stringify(metadata))
    return (await api.post('/design-library/files', body)).data
  },
  async link(revision: string, workOrder: string, line: string, permission: boolean, print: boolean, pack: boolean): Promise<{ duplicate: boolean }> {
    return (await api.post(`/design-library/revisions/${revision}/link`, {
      work_order_id: workOrder, work_order_line_id: line || null, permission_confirmed: permission,
      show_on_wo: print, include_in_package: pack,
    })).data
  },
}
