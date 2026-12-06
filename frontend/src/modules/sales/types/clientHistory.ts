export interface HistoryClient {
  id: string; code: string; name: string; email: string | null; phone: string | null; is_active: boolean
}
export interface HistoryFile {
  id: string; title: string; file_name: string; content_type: string; revision: string
  source: string; order_reference: string; product_name: string; historical_year: number | null
  created_at: string | null; reusable: boolean; download_url: string
}
export interface FileMetadata {
  title: string; product_name: string; order_reference: string; sales_order_id: string | null
  historical_year: number | null; revision: string; reusable: boolean
}
export interface HistoryOrder {
  id: string; number: string; order_date: string; status: string; total: string
  products: { id: string; name: string; code: string; quantity: string; unit_price: string; status: string }[]
  files: HistoryFile[]
}
export interface ClientHistory {
  client: HistoryClient; address: string | null; gst_number: string | null
  credit_limit: string; credit_used: string; total_orders: number; total_sales: string
  orders: HistoryOrder[]; orders_offset: number; orders_limit: number; matching_orders: number
  archive: HistoryFile[]; archive_total: number
  invoices: { id: string; number: string; status: string; total: string; paid: string }[]
  invoice_total: number
}
