import React from "react"
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { MasterDataImportWizard } from "@/components/data/MasterDataImportWizard"
import { apiClient } from "@/services/api-client"

vi.stubGlobal("React", React)
afterEach(() => vi.restoreAllMocks())

it("shows failed Excel rows at preview and accurate partial-save results after confirm", async () => {
  const bad = {row_number: 3, code: "B", name: "Bad", errors: [{column: "Phone", value: "123", error: "Maximum 20 characters allowed", kind: "failed"}]}
  const dup = {row_number: 4, code: "A", name: "Duplicate", errors: [{column: "Code", value: "A", error: "Duplicate code already exists", kind: "skipped"}]}
  const post = vi.spyOn(apiClient, "post")
    .mockResolvedValueOnce({data: {session_id:"abc",total_rows:3,valid_rows:2,error_rows:1,issues:[bad]}})
    .mockResolvedValueOnce({data: {status:"success",total_rows:3,inserted:1,updated:0,skipped:1,failed:1,not_imported:0,issues:[bad,dup]}})
  const complete = vi.fn()
  const {container} = render(<MasterDataImportWizard moduleName="clients" apiPrefix="/sales/clients" onComplete={complete}/>)
  fireEvent.change(container.querySelector('input[type="file"]')!, {target:{files:[new File(["test"], "clients.xlsx")]}})
  fireEvent.click(screen.getByRole("button",{name:"Preview Import"}))
  expect(await screen.findByText("Maximum 20 characters allowed")).toBeTruthy()
  expect(within(screen.getByRole("row",{name:/3 B Bad/})).getByText("Failed")).toBeTruthy()
  fireEvent.click(screen.getByRole("button",{name:"Confirm & Import"}))
  expect(await screen.findByText("Import completed with issues")).toBeTruthy()
  expect(screen.getByText("Duplicate code already exists")).toBeTruthy()
  expect(screen.getByRole("button",{name:"Download Error Report"})).toBeTruthy()
  expect(post).toHaveBeenCalledTimes(2)
  fireEvent.click(screen.getByRole("button",{name:"Finish"}))
  expect(complete).toHaveBeenCalled()
})

it("keeps a blocked duplicate import on preview so the strategy can change", async () => {
  const issue = {row_number: 3, code:"A", name:"Duplicate", errors:[{column:"Code",value:"A",error:"Duplicate code found; entire import was stopped",kind:"failed"}]}
  vi.spyOn(apiClient,"post")
    .mockResolvedValueOnce({data:{session_id:"abc",total_rows:2,valid_rows:2,error_rows:0,issues:[]}})
    .mockResolvedValueOnce({data:{status:"blocked",inserted:0,updated:0,skipped:0,failed:1,not_imported:1,issues:[issue]}})
  const {container} = render(<MasterDataImportWizard moduleName="clients" apiPrefix="/sales/clients"/>)
  fireEvent.change(container.querySelector('input[type="file"]')!, {target:{files:[new File(["test"],"clients.xlsx")]}})
  fireEvent.click(screen.getByRole("button",{name:"Preview Import"}))
  fireEvent.click(await screen.findByRole("radio",{name:/Fail Entire Import/}))
  fireEvent.click(screen.getByRole("button",{name:"Confirm & Import"}))
  await waitFor(() => expect(screen.getByText(/No records imported/)).toBeTruthy())
  expect(screen.getByText("Duplicate code found; entire import was stopped")).toBeTruthy()
  expect(screen.getByRole("button",{name:"Confirm & Import"})).toBeTruthy()
})
