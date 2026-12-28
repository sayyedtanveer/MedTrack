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
    .mockResolvedValueOnce({data: {session_id:"abc",mode:"CREATE_NEW",potential_duplicates:1,total_rows:3,valid_rows:2,error_rows:1,issues:[bad,{...dup,errors:[{...dup.errors[0],kind:"warning"}]}]}})
    .mockResolvedValueOnce({data: {status:"success",total_rows:3,inserted:1,updated:0,skipped:1,failed:1,not_imported:0,issues:[bad,dup]}})
  const complete = vi.fn()
  const {container} = render(<MasterDataImportWizard moduleName="clients" apiPrefix="/sales/clients" onComplete={complete}/>)
  fireEvent.change(container.querySelector('input[type="file"]')!, {target:{files:[new File(["test"], "clients.xlsx")]}})
  fireEvent.click(screen.getByRole("button",{name:"Preview Import"}))
  expect(await screen.findByText("Maximum 20 characters allowed")).toBeTruthy()
  expect(screen.getByText("Possible duplicate")).toBeTruthy()
  const footer = screen.getByTestId("import-action-footer")
  expect(footer.contains(screen.getByRole("button",{name:"Confirm & Import"}))).toBe(true)
  expect(screen.getByTestId("import-scroll-region").contains(footer)).toBe(false)
  expect(within(screen.getByRole("row",{name:/3 Bad B/})).getByText("Failed")).toBeTruthy()
  fireEvent.click(screen.getByRole("button",{name:"Confirm & Import"}))
  expect(await screen.findByText("Import completed with issues")).toBeTruthy()
  expect(screen.getByText("Duplicate code already exists")).toBeTruthy()
  expect(screen.getByRole("button",{name:"Download Error Report"})).toBeTruthy()
  expect(screen.getByTestId("import-action-footer").contains(screen.getByRole("button",{name:"Finish"}))).toBe(true)
  expect((post.mock.calls[0][1] as FormData).get("mode")).toBe("CREATE_NEW")
  expect((post.mock.calls[1][1] as FormData).get("duplicate_strategy")).toBe("SKIP")
  expect(post).toHaveBeenCalledTimes(2)
  fireEvent.click(screen.getByRole("button",{name:"Finish"}))
  expect(complete).toHaveBeenCalled()
})

it("keeps a blocked duplicate import on preview so the strategy can change", async () => {
  const issue = {row_number: 3, code:"A", name:"Duplicate", errors:[{column:"Code",value:"A",error:"Duplicate code found; entire import was stopped",kind:"failed"}]}
  vi.spyOn(apiClient,"post")
    .mockResolvedValueOnce({data:{session_id:"abc",mode:"CREATE_NEW",potential_duplicates:1,total_rows:2,valid_rows:2,error_rows:0,issues:[]}})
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

it("uses a separate existing-record update mode and cannot create codes from an update", async () => {
  const post = vi.spyOn(apiClient,"post")
    .mockResolvedValueOnce({data:{session_id:"update",mode:"UPDATE_EXISTING",potential_duplicates:0,total_rows:2,valid_rows:1,error_rows:1,issues:[{row_number:3,code:"NOT-FOUND",name:"Unknown",errors:[{column:"Code*",value:"NOT-FOUND",error:"Existing code not found",kind:"failed"}]}]}})
    .mockResolvedValueOnce({data:{status:"success",total_rows:2,inserted:0,updated:1,skipped:0,failed:1,not_imported:0,issues:[]}})
  const {container} = render(<MasterDataImportWizard moduleName="suppliers" apiPrefix="/suppliers"/>)
  expect(screen.getByText(/No ID or Code column is needed/)).toBeTruthy()
  fireEvent.click(screen.getByRole("radio",{name:/Update existing records/}))
  expect(screen.getByRole("button",{name:"Download Existing Records"})).toBeTruthy()
  fireEvent.change(container.querySelector('input[type="file"]')!, {target:{files:[new File(["test"],"suppliers.xlsx")]}})
  fireEvent.click(screen.getByRole("button",{name:"Preview Import"}))
  expect(await screen.findByText("Existing code not found")).toBeTruthy()
  expect(screen.queryByRole("radio",{name:/Skip potential duplicates/})).toBeNull()
  fireEvent.click(screen.getByRole("button",{name:"Confirm & Import"}))
  expect(await screen.findByText("Import completed with issues")).toBeTruthy()
  expect((post.mock.calls[0][1] as FormData).get("mode")).toBe("UPDATE_EXISTING")
  expect((post.mock.calls[1][1] as FormData).get("duplicate_strategy")).toBe("UPDATE")
})
