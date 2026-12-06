import React from 'react'
import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ClientHistorySearch } from '../../../frontend/src/modules/sales/components/ClientHistorySearch'
import { parseHistoryManifest } from '../../../frontend/src/modules/sales/utils/historyManifest'
import { clientHistoryApi } from '../../../frontend/src/modules/sales/services/clientHistory'

vi.mock('../../../frontend/src/modules/sales/services/clientHistory', () => ({
  clientHistoryApi: { clients: vi.fn() },
}))

vi.stubGlobal('React', React)

describe('client history', () => {
  it('maps historical filenames with commas, quotes and multiline titles', () => {
    expect(parseHistoryManifest('\uFEFFfilename,title\r\n"chair,1.pdf","Old ""chair""\ndesign"\r\n')).toEqual([
      { filename: 'chair,1.pdf', title: 'Old "chair"\ndesign' },
    ])
    expect(() => parseHistoryManifest('title\nDesign')).toThrow('filename')
    expect(() => parseHistoryManifest('filename\na.pdf\na.pdf')).toThrow('once')
    expect(() => parseHistoryManifest('filename\n"a.pdf')).toThrow('unclosed')
  })

  it('finds a client and opens their history with one click', async () => {
    const client = { id: 'client-one', name: 'Skyk', code: 'CUST-001', email: null, phone: '1234', is_active: true }
    vi.mocked(clientHistoryApi.clients).mockImplementation(async q => q === 'missing' ? [] : [client])
    const onSelect = vi.fn()
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ClientHistorySearch onSelect={onSelect} />
    </QueryClientProvider>)
    fireEvent.click(await screen.findByRole('button', { name: /Skyk/ }))
    expect(onSelect).toHaveBeenCalledWith(client)
    fireEvent.change(screen.getByRole('textbox', { name: 'Search clients' }), { target: { value: 'missing' } })
    await waitFor(() => expect(clientHistoryApi.clients).toHaveBeenCalledWith('missing', 0))
    expect(await screen.findByText('No clients match this search.')).toBeTruthy()
  })
})

vi.mock('../../../frontend/src/modules/work-orders/services/designLibrary', () => ({
  designLibraryApi: { search: vi.fn(), workOrders: vi.fn(), link: vi.fn(), upload: vi.fn() },
}))
vi.mock('@/hooks/usePermissions', () => ({ usePermissions: () => ({ isAdmin: () => true }) }))
import { DesignLibraryPanel } from '../../../frontend/src/modules/work-orders/components/DesignLibraryPanel'
import { designLibraryApi } from '../../../frontend/src/modules/work-orders/services/designLibrary'

it('links a library revision to the current work order only after permission confirmation', async () => {
  vi.mocked(designLibraryApi.search).mockResolvedValue({ total: 1, items: [{
    id: 'rev-one', title: 'Old chair design', file_name: 'chair.pdf', revision: 'B', source: 'Design Library',
    category: 'Drawing', status: 'APPROVED', reference: 'Chair 2005', content_type: 'application/pdf', work_orders: [],
    download_url: '/technical-documents/revisions/rev-one/download', order_reference: '', product_name: '',
    historical_year: null, created_at: '2026-11-28', reusable: false,
  }] })
  vi.mocked(designLibraryApi.link).mockResolvedValue({ duplicate: false })
  const onLinked = vi.fn()
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <DesignLibraryPanel workOrderId="wo-one" lines={[{ id: 'line-one', product_name: 'Chair' }]} onLinked={onLinked} />
  </QueryClientProvider>)
  fireEvent.click(await screen.findByRole('button', { name: 'Link to this work order' }))
  expect((screen.getByRole('button', { name: 'Confirm link' }) as HTMLButtonElement).disabled).toBe(true)
  fireEvent.change(screen.getByRole('combobox', { name: 'Product line' }), { target: { value: 'line-one' } })
  fireEvent.click(screen.getByRole('checkbox', { name: /I confirm/ }))
  fireEvent.click(screen.getByRole('button', { name: 'Confirm link' }))
  await waitFor(() => expect(designLibraryApi.link).toHaveBeenCalledWith('rev-one', 'wo-one', 'line-one', true, true, false))
  expect(await screen.findByRole('status')).toHaveTextContent('Design linked to work order')
  expect(onLinked).toHaveBeenCalled()
})

vi.mock('../../../frontend/src/modules/work-orders/services/dies', () => ({ dieApi: { search: vi.fn(), create: vi.fn() } }))
import { dieApi } from '../../../frontend/src/modules/work-orders/services/dies'
import { WorkOrderResourceSelector, type ResourceSelection } from '../../../frontend/src/modules/work-orders/components/WorkOrderResourceSelector'

it('keeps selected dies when work-order search changes', async () => {
  vi.mocked(designLibraryApi.search).mockResolvedValue({ total: 1, items: [{ id: 'rev-one', title: 'Old chair design', file_name: 'chair.pdf', revision: 'B', source: 'Design Library', category: 'Drawing', status: 'APPROVED', reference: 'Chair 2005', content_type: 'application/pdf', work_orders: [], download_url: '/technical-documents/revisions/rev-one/download', order_reference: '', product_name: '', historical_year: null, created_at: '2026-11-28', reusable: false }] })
  const die = { id: 'die-one', code: 'D-491', description: '7 X 8 310 LG (FLOW STAR)', id1: '7', id2: '8', length: '310',
    raw_model: '', price: '0', glass_size: 'H14', is_active: true, has_image: false, image_type: null }
  vi.mocked(dieApi.search).mockImplementation(async q => ({ total: q === 'missing' ? 0 : 1, items: q === 'missing' ? [] : [die] }))
  const changed = vi.fn()
  function Selector() {
    const [value, setValue] = React.useState<ResourceSelection>({ documents: [], dies: [], confirmed: false })
    return <WorkOrderResourceSelector value={value} disabled={false} onChange={value => { setValue(value); changed(value) }} />
  }
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><Selector /></QueryClientProvider>)
  fireEvent.click(await screen.findByRole('checkbox', { name: /D-491/ }))
  expect(changed).toHaveBeenLastCalledWith(expect.objectContaining({ dies: [die] }))
  fireEvent.change(screen.getByRole('textbox', { name: 'Search work order dies' }), { target: { value: 'missing' } })
  await waitFor(() => expect(dieApi.search).toHaveBeenCalledWith('missing', 0))
  expect(screen.getByRole('button', { name: /D-491 ×/ })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: /D-491 ×/ }))
  expect(changed).toHaveBeenLastCalledWith(expect.objectContaining({ dies: [] }))
})

import { DesignLibraryUpload } from '../../../frontend/src/modules/work-orders/components/DesignLibraryUpload'

it('bulk upload retries failed files while skipping saved files and duplicates', async () => {
  const upload = vi.mocked(designLibraryApi.upload)
  upload.mockReset()
  upload.mockResolvedValueOnce({ duplicate: false }).mockRejectedValueOnce(new Error('Storage temporarily offline')).mockResolvedValueOnce({ duplicate: true })
  const onSaved = vi.fn()
  render(<DesignLibraryUpload onSaved={onSaved} />)
  fireEvent.click(screen.getByRole('button', { name: 'Bulk Upload' }))
  const picker = document.querySelector('input[type="file"]') as HTMLInputElement
  const a = new File(['%PDF-a'], 'a.pdf', { type: 'application/pdf' })
  const b = new File(['%PDF-b'], 'b.pdf', { type: 'application/pdf' })
  const c = new File(['%PDF-c'], 'c.pdf', { type: 'application/pdf' })
  fireEvent.change(picker, { target: { files: [a, b, c] } })
  fireEvent.click(screen.getByRole('button', { name: 'Upload reviewed files' }))
  await screen.findByText('Storage temporarily offline')
  await waitFor(() => expect(upload).toHaveBeenCalledTimes(3))
  await waitFor(() => expect(onSaved).toHaveBeenCalledTimes(1))
  expect(screen.getByText('saved')).toBeTruthy()
  expect(screen.getByText('duplicate')).toBeTruthy()
  upload.mockResolvedValueOnce({ duplicate: false })
  fireEvent.click(screen.getByRole('button', { name: 'Upload reviewed files' }))
  await waitFor(() => expect(onSaved).toHaveBeenCalledTimes(2))
  expect(upload).toHaveBeenCalledTimes(4)
  expect(upload.mock.calls[3][0]).toBe(b)
  expect((screen.getByRole('button', { name: 'Upload reviewed files' }) as HTMLButtonElement).disabled).toBe(true)
})
