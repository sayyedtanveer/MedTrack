import api from '@/services/api-client'
export interface DieFields {
  code: string; description: string; id1: string | null; id2: string | null; length: string | null
  raw_model: string; price: string; glass_size: string
}
export interface Die extends DieFields { id: string; is_active: boolean; has_image: boolean; image_type: string | null }
export interface WorkOrderDie { id: string; die_id: string; specification: DieFields }
export const dieApi = {
  async search(q: string, offset = 0): Promise<{ items: Die[]; total: number }> {
    return (await api.get('/dies', { params: { q, offset } })).data
  },
  async create(metadata: DieFields, file: File | null): Promise<Die> {
    const form = new FormData(); form.append('metadata', JSON.stringify(metadata)); if (file) form.append('file', file)
    return (await api.post('/dies', form)).data
  },
  async linked(workOrder: string): Promise<WorkOrderDie[]> { return (await api.get(`/dies/work-orders/${workOrder}`)).data },
}
