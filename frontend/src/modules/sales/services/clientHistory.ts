import apiClient from '@/services/api-client'
import type { ClientHistory, FileMetadata, HistoryClient, HistoryFile } from '../types/clientHistory'

export const clientHistoryApi = {
  async clients(q: string, offset = 0): Promise<HistoryClient[]> {
    return (await apiClient.get('/sales/client-history/clients', { params: { q, offset } })).data
  },
  async history(id: string, orders_offset = 0, archive_offset = 0, invoice_offset = 0, q = ''): Promise<ClientHistory> {
    return (await apiClient.get(`/sales/client-history/clients/${id}`, {
      params: { orders_offset, archive_offset, invoice_offset, q },
    })).data
  },
  async upload(clientId: string, file: File, metadata: FileMetadata): Promise<{ item: HistoryFile; duplicate: boolean }> {
    const form = new FormData()
    form.append('file', file)
    form.append('metadata', JSON.stringify(metadata))
    return (await apiClient.post(`/sales/client-history/clients/${clientId}/files`, form)).data
  },
  async reuse(id: string, clientId: string, metadata: FileMetadata): Promise<{ item: HistoryFile; duplicate: boolean }> {
    return (await apiClient.post(`/sales/client-history/files/${id}/reuse`, { client_id: clientId, metadata })).data
  },
  async file(file: HistoryFile): Promise<Blob> {
    return (await apiClient.get(file.download_url, { responseType: 'blob' })).data
  },
}
