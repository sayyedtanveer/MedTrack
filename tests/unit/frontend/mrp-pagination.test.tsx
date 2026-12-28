import React from "react"
import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { afterEach, expect, it, vi } from "vitest"
import MRPDashboard from "@/modules/mrp/pages/MRPDashboard"
import { mrpApi, type MRPSuggestionsPage } from "@/services/mrp.service"

vi.stubGlobal("React", React)
afterEach(() => vi.restoreAllMocks())

it("loads only the visible MRP page and keeps tenant-wide summary and filters", async () => {
  const page = (number: number): MRPSuggestionsPage => ({
    items: [{
      id: String(number), material_id: "material", material_code: "MAT", material_name: "Material page " + number,
      gross_requirement: 10, current_stock: 1, open_po_qty: 0, reserved_stock: 0, net_requirement: 9,
      suggested_qty: 9, lead_time_days: 7, order_by_date: "2026-12-28", need_by_date: "2027-01-04",
      supplier_id: null, supplier_name: "No Supplier", status: "pending", created_at: "2026-12-28",
    }],
    page: number, page_size: 50, total: 120,
    summary: { total: 120, pending: 119, approved: 1, rejected: 0, converted: 0, totalNet: 1080 },
    exceptions: { overdue: 0, no_supplier: 119, lead_time_risk: 0 },
  })
  const getPage = vi.spyOn(mrpApi, "getSuggestionsPage").mockImplementation(async (number) => page(number))
  vi.spyOn(mrpApi, "getMaterialRequests").mockResolvedValue([])
  render(<MemoryRouter><MRPDashboard /></MemoryRouter>)
  await screen.findByText("Material page 1")
  expect(screen.getByText("Page 1 of 3", { exact: false })).toBeTruthy()
  expect(getPage).toHaveBeenCalledWith(1, undefined)
  fireEvent.click(screen.getByRole("button", { name: "Next" }))
  await screen.findByText("Material page 2")
  expect(screen.getByText("Page 2 of 3", { exact: false })).toBeTruthy()
  expect(getPage).toHaveBeenCalledWith(2, undefined)
  fireEvent.click(screen.getByRole("button", { name: "Pending", exact: true }))
  await waitFor(() => expect(getPage).toHaveBeenCalledWith(1, "pending"))
  expect(await screen.findByText("Material page 1")).toBeTruthy()
})
